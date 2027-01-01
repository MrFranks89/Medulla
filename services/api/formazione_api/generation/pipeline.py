import logging
from uuid import uuid4
from time import perf_counter
from pydantic import ValidationError
from .chunks import Chunk, SourcePiece, dimezza_chunk, plan_chunks
from .bozze import errore_forma
from .errors import GenerationError
from .lezioni import calcola_copertura_fonti, raggruppa_slide_in_lezioni
from .models import OPZIONI_VERO_FALSO, Course, ModuleDraft, Source, violazioni_domanda
from .qualita_contenuto import (
    chunk_correttivo_qualita,
    chunk_correttivo_schema,
    e_errore_schema_400,
    errori_qualita_bozza_blocco,
    errori_qualita_corso,
    errori_qualita_voce_blocco,
)
from .rate_limit_coord import attendi_prima_di_dimezzare, esegui_con_coordinamento_rate_limit, is_rate_limit_error
from .selection import create_provider
from .soglia import SOGLIA_SUPERAMENTO_PERCENTO, errore_soglia_minima, soglia_minima, soglia_predefinita  # noqa: F401 (letti anche come pipeline.*)
from .source_refs import ripara_lista_refs
from .telemetry import aggregate_usage, call_usage

logger = logging.getLogger(__name__)


def avviso_scarti(n: int) -> str:
    """Avviso della bozza per n > 0 domande scartate (elenco completo in `scarti` del risultato)."""
    return f"{n} {'domanda scartata' if n == 1 else 'domande scartate'} dai controlli di qualità"


def domanda_del_contratto(question, qid: str, module_id: str, lesson_id: str) -> dict:
    """Una bozza di domanda (QuestionDraft, forma piatta) nella forma del contratto Course.

    I campi che il tipo non usa arrivano con un valore neutro (bozze.py). Un campo neutro resta fuori
    dalla domanda; un campo pieno che il tipo non usa entra com'è, così violazioni_domanda scarta la
    domanda con il codice di regole.py invece di perderlo in silenzio: situation, sentence o wrong fuori
    tipo → campo_di_altro_tipo; correctIndexes fuori da multiple → giuste_multiple_fuori_tipo; opzioni
    scritte in truefalse → vero_falso_opzioni. Il campo del tipo lasciato vuoto resta fuori, e la regola
    del tipo lo segnala (situazione_mancante, frase_mancante, parte_sbagliata_mancante).
    """
    # Motivazione vuota = assente: il contratto rifiuta un testo vuoto.
    options = [dict(id=f'option-{k}', text=text, **({'rationale': why} if why.strip() else {}))
               for k, (text, why) in enumerate(zip(question.options, question.rationales))]
    if question.kind == 'truefalse':
        # Opzioni fisse nell'ordine Vero, Falso (OPZIONI_VERO_FALSO): non le scrive il modello.
        options = options or [dict(id=f'option-{k}', text=text) for k, text in enumerate(OPZIONI_VERO_FALSO)]
        correct = 0 if question.correct else 1
    else:
        correct = question.correctIndex
    extra = {name: getattr(question, name) for name in ('situation', 'sentence', 'wrong') if getattr(question, name).strip()}
    giuste = {}
    if question.kind == 'multiple' or question.correctIndexes:
        giuste['correctOptionIds'] = [f'option-{i}' for i in question.correctIndexes]
    if question.kind not in ('multiple', 'matching'):
        giuste['correctOptionId'] = f'option-{correct}'
    if question.pairTerms:
        # La corrispondenza giusta è per indice (bozze.py): pairTerms[k] si abbina a option-k.
        # Su un tipo diverso da matching entra com'è e violazioni_domanda scarta con campo_di_altro_tipo.
        extra['pairs'] = [dict(id=f'pair-{k}', left=term, rightOptionId=f'option-{k}')
                          for k, term in enumerate(question.pairTerms)]
    return dict(id=qid, moduleId=module_id, lessonId=lesson_id, kind=question.kind, prompt=question.prompt, **extra,
                difficulty=question.difficulty, options=options, **giuste,
                explanation=question.explanation, sourceRefs=question.sourceRefs)


def _e_errore_tpm_o_413(error: BaseException) -> bool:
    """Verifica se l'errore è un 413 Payload Too Large o rate limit TPM (dimensione richiesta)."""
    raw_causa = getattr(error, 'causa', None) if isinstance(error, GenerationError) else None
    causa = raw_causa if isinstance(raw_causa, dict) else {}
    stato = causa.get('statoHttp') if causa else getattr(error, 'status_code', None)
    msg = causa.get('messaggio') or ''
    testo = f"{msg} {error}".lower()
    if stato == 413 or '413' in testo or 'too large' in testo:
        return True
    if 'tpm' in testo or 'tokens per minute' in testo:
        return True
    return False


def _puo_dimezzare(chunk: Chunk) -> bool:
    return len(chunk.pieces) > 1 or sum(len(p.text) for p in chunk.pieces) >= 20


def _chiama_provider_con_dimezzamento(
    chunk, provider, dimezzamenti: int = 0, *,
    on_waiting_retry=None, sleep_fn=None, clock_fn=None, jitter_fn=None,
) -> tuple[ModuleDraft, list[dict]]:
    """Chiamata al provider con coordinamento 429/Retry-After e dimezzamento adattivo (max 2)."""
    def _chiama_singolo() -> tuple[ModuleDraft, list[dict]]:
        started = perf_counter()
        draft = ModuleDraft.model_validate(provider.module(chunk))
        return draft, [call_usage(provider, chunk.id, round((perf_counter() - started) * 1000, 3))]

    try:
        return _chiama_singolo()
    except BaseException as error:
        if _e_errore_tpm_o_413(error) and dimezzamenti < 2 and _puo_dimezzare(chunk):
            attendi_prima_di_dimezzare(
                error, chunk_id=chunk.id, dimezzamento=dimezzamenti + 1,
                on_waiting_retry=on_waiting_retry, sleep_fn=sleep_fn, clock_fn=clock_fn, jitter_fn=jitter_fn,
            )
            logger.info('Errore 413/TPM nel blocco %s: dimezzamento adattivo (livello %d)', chunk.id, dimezzamenti + 1)
            chunk_a, chunk_b = dimezza_chunk(chunk)
            if hasattr(provider, 'registra_figlio'):
                provider.registra_figlio(chunk_a)
                provider.registra_figlio(chunk_b)
            kw = dict(on_waiting_retry=on_waiting_retry, sleep_fn=sleep_fn, clock_fn=clock_fn, jitter_fn=jitter_fn)
            draft_a, usage_a = _chiama_provider_con_dimezzamento(chunk_a, provider, dimezzamenti + 1, **kw)
            draft_b, usage_b = _chiama_provider_con_dimezzamento(chunk_b, provider, dimezzamenti + 1, **kw)
            unito = ModuleDraft(
                title=draft_a.title,
                objectives=list(dict.fromkeys(list(draft_a.objectives) + list(draft_b.objectives))),
                slides=list(draft_a.slides) + list(draft_b.slides),
                questions=list(draft_a.questions) + list(draft_b.questions),
            )
            return unito, usage_a + usage_b
        if is_rate_limit_error(error) and (on_waiting_retry is not None or sleep_fn is not None):
            attendi_prima_di_dimezzare(
                error, chunk_id=chunk.id, dimezzamento=dimezzamenti,
                on_waiting_retry=on_waiting_retry, sleep_fn=sleep_fn, clock_fn=clock_fn, jitter_fn=jitter_fn,
            )
            return esegui_con_coordinamento_rate_limit(
                _chiama_singolo, chunk_id=chunk.id,
                on_waiting_retry=on_waiting_retry, sleep_fn=sleep_fn, clock_fn=clock_fn, jitter_fn=jitter_fn,
            )
        raise


def _ottieni_bozza_blocco(chunk: Chunk, provider, usage: list[dict], *, verifica_lease=None,
                          on_waiting_retry=None, sleep_fn=None, clock_fn=None, jitter_fn=None) -> ModuleDraft:
    schema_retried = False
    for attempt in range(2):
        if verifica_lease is not None and verifica_lease():
            raise GenerationError('generation_lease_lost', 'Coordinamento generazione perso durante l’elaborazione: riprova per riprendere dai blocchi salvati.')
        call_chunk = chunk_correttivo_schema(chunk) if schema_retried else chunk
        try:
            d_out, uso = _chiama_provider_con_dimezzamento(
                call_chunk, provider, on_waiting_retry=on_waiting_retry, sleep_fn=sleep_fn, clock_fn=clock_fn, jitter_fn=jitter_fn,
            )
            usage.extend(uso)
            return d_out
        except GenerationError as error:
            if not schema_retried and e_errore_schema_400(error):
                schema_retried = True
                logger.warning('Errore schema 400 nel blocco %s: avvio 1 solo retry correttivo mirato', chunk.id)
                continue
            raise
        except (ValidationError, ValueError) as error:
            logger.warning('Validazione bozza fallita nel blocco %s (tentativo %d/2): %s', chunk.id, attempt + 1, error)
            if attempt == 1:
                raise GenerationError('invalid_generated_content', f'Contenuto AI non valido nel blocco {chunk.id}: {error}') from error
    raise GenerationError('invalid_generated_content', f'Contenuto AI non valido nel blocco {chunk.id}')


def _genera_blocco(i: int, chunk, provider, validator, questions_per_check: int | None = None,
                   passing_score_check: int | None = None, passing_score_gate: int | None = None,
                   fine_capitolo: bool = True, exam_mode: str = 'auto',
                   max_attempts: int | None = None, verifica_lease=None,
                   on_waiting_retry=None, sleep_fn=None, clock_fn=None, jitter_fn=None) -> dict:
    """Genera il blocco i con retry correttivo 400/qualità, coordinamento 429, regole qualità e validatore."""
    usage: list[dict] = []
    allowed = {p.source_id for p in chunk.pieces}
    module_id, lesson_id = f'module-{i}', f'lesson-{i}'
    min_domande = questions_per_check if (questions_per_check is not None and questions_per_check > 0) else 1
    call_kw = dict(verifica_lease=verifica_lease, on_waiting_retry=on_waiting_retry, sleep_fn=sleep_fn, clock_fn=clock_fn, jitter_fn=jitter_fn)

    def _valida_e_ripara(d) -> bool:
        for item in [*d.slides, *d.questions]:
            item.sourceRefs = ripara_lista_refs(item.sourceRefs, allowed, logger=logger)
            if not item.sourceRefs or not set(item.sourceRefs) <= allowed:
                return False
        return True

    def _valuta_domande(d: ModuleDraft):
        ids_loc, scarti_loc, accettate_loc, domande_loc = [], [], [], []
        for position, question in enumerate(d.questions, 1):
            if errore := errore_forma(question):
                scarti_loc.append(dict(moduleId=module_id, chunkId=chunk.id, position=position, kind=question.kind,
                                       prompt=question.prompt, rule='forma_non_valida', message=errore, otherRules=[]))
                continue
            domanda = domanda_del_contratto(question, '', module_id, lesson_id)
            if violazioni := violazioni_domanda(domanda):
                (rule, message), *altre = violazioni
                scarti_loc.append(dict(moduleId=module_id, chunkId=chunk.id, position=position, kind=question.kind,
                                       prompt=question.prompt, rule=rule, message=message,
                                       otherRules=[dict(rule=r, message=m) for r, m in altre]))
                continue
            accettate_loc.append((position, question, domanda))
        if validator is not None and accettate_loc:
            started = perf_counter()
            non_concordi = set(validator.verifica(chunk, [d_it for _, _, d_it in accettate_loc]))
            usage.append(call_usage(validator, chunk.id, round((perf_counter() - started) * 1000, 3)))
            rimaste = []
            for k, (position, question, domanda) in enumerate(accettate_loc):
                if k in non_concordi:
                    scarti_loc.append(dict(moduleId=module_id, chunkId=chunk.id, position=position, kind=question.kind,
                                           prompt=question.prompt, rule='validazione_incrociata',
                                           message='Il validatore indipendente non concorda con la risposta della bozza',
                                           otherRules=[]))
                    continue
                rimaste.append((position, question, domanda))
            accettate_loc = rimaste
        for _, _, domanda in accettate_loc:
            qid = f'question-{i}-{len(ids_loc) + 1}'
            ids_loc.append(qid)
            domande_loc.append({**domanda, 'id': qid})
        return ids_loc, scarti_loc, domande_loc

    draft = _ottieni_bozza_blocco(chunk, provider, usage, **call_kw)
    if not _valida_e_ripara(draft):
        logger.info('sourceRefs non concordi nel blocco %s: avvio retry riparatore con istruzioni esplicite', chunk.id)
        pezzo_guida = SourcePiece(list(allowed)[0], 0, 0, f"\n\n[ID FONTI VALIDI PER QUESTO BLOCCO: {', '.join(sorted(allowed))}. USA ESCLUSIVAMENTE QUESTI ID IN sourceRefs]\n")
        try:
            started = perf_counter()
            draft_rip = ModuleDraft.model_validate(provider.module(Chunk(chunk.id, chunk.pieces + (pezzo_guida,))))
            usage.append(call_usage(provider, chunk.id, round((perf_counter() - started) * 1000, 3)))
            if not _valida_e_ripara(draft_rip):
                raise GenerationError('invented_source', 'La risposta AI cita una fonte assente dal blocco')
            draft = draft_rip
        except Exception:
            raise GenerationError('invented_source', 'La risposta AI cita una fonte assente dal blocco')

    problemi_qualita = errori_qualita_bozza_blocco(draft)
    ids, scarti_blocco, domande = _valuta_domande(draft)
    if problemi_qualita or (0 < len(ids) < min_domande):
        motivo = '; '.join(problemi_qualita[:3]) if problemi_qualita else f'solo {len(ids)} domande valide su {min_domande} richieste'
        logger.warning('Blocco %s non supera qualità/completezza (%s): avvio 1 retry correttivo', chunk.id, motivo)
        draft_retry = _ottieni_bozza_blocco(chunk_correttivo_qualita(chunk, motivo=motivo, min_domande=min_domande), provider, usage, **call_kw)
        if _valida_e_ripara(draft_retry):
            draft = draft_retry
            problemi_qualita = errori_qualita_bozza_blocco(draft)
            ids, scarti_blocco, domande = _valuta_domande(draft)

    if problemi_qualita:
        raise GenerationError('invalid_generated_content', f"Contenuto AI non valido nel blocco {chunk.id}: rilevati testi segnaposto o incompleti ({'; '.join(problemi_qualita[:3])}). Nessun corso è stato marcato pronto.")
    if not ids:
        raise GenerationError('invalid_generated_content', f'Contenuto AI non valido: {avviso_scarti(len(scarti_blocco))} nel blocco {chunk.id} ({", ".join(s["rule"] for s in scarti_blocco)}), nessuna rimasta')
    if len(ids) < min_domande:
        raise GenerationError('incomplete_quiz_generation', f"Generazione incompleta nel blocco {chunk.id}: richieste {min_domande} domande valide per verifica, ma ne {'è stata prodotta solo 1' if len(ids) == 1 else f'sono state prodotte solo {len(ids)}'}. Nessun corso è stato marcato pronto.")
    # Conserva l'intero pool valido di domande del modulo (Blocco E): niente taglio distruttivo.
    pool_size = len(ids)
    questions_per_attempt = (
        min(pool_size, questions_per_check)
        if questions_per_check is not None and questions_per_check > 0
        else None
    )
    # Blocco F: assemblaggio multi-lezione quando il blocco è denso (>= 6 slide).
    lezioni, proprietario_lezione = raggruppa_slide_in_lezioni(i, draft.title, list(draft.slides), ids)
    domande = [{**d, 'lessonId': proprietario_lezione[d['id']]} for d in domande]
    if exam_mode in ('practice', 'gate'):
        resolved_mode = exam_mode
    elif passing_score_gate is not None:
        resolved_mode = 'gate'
    else:
        # Domande di due tipi (richiesta del committente del 3 dicembre 2026): normali (practice)
        # alla fine di ogni paragrafo, bloccanti (gate) alla fine di ogni capitolo — o gruppo di
        # paragrafi dello stesso capitolo — e comunque nell'ultimo modulo del corso.
        resolved_mode = 'gate' if fine_capitolo else 'practice'

    n_eff = questions_per_attempt if questions_per_attempt is not None else pool_size
    if resolved_mode == 'gate':
        if passing_score_gate is not None:
            if passing_score_gate > n_eff:
                raise GenerationError(
                    'invalid_exam_rules',
                    f"La soglia dell'esame di sbarramento ({passing_score_gate}) supera le domande somministrate ({n_eff}).",
                )
            if err := errore_soglia_minima(passing_score_gate, n_eff):
                raise GenerationError('invalid_exam_rules', f'Esame di sbarramento: {err}.')
            p_score = passing_score_gate
        else:
            p_score = soglia_predefinita(n_eff)
    else:
        if passing_score_check is not None:
            if passing_score_check > n_eff:
                raise GenerationError(
                    'invalid_exam_rules',
                    f'La soglia del test di controllo ({passing_score_check}) supera le domande somministrate ({n_eff}).',
                )
            if err := errore_soglia_minima(passing_score_check, n_eff):
                raise GenerationError('invalid_exam_rules', f'Test di controllo: {err}.')
            p_score = passing_score_check
        else:
            p_score = soglia_predefinita(n_eff)

    exam_payload = dict(
        id=f'exam-{i}',
        questionIds=ids,
        mode=resolved_mode,
        passingScore=p_score,
        maxAttempts=max_attempts,
    )
    if questions_per_attempt is not None and questions_per_attempt < pool_size:
        exam_payload['questionsPerAttempt'] = questions_per_attempt
    modulo = dict(id=module_id, title=draft.title, lessons=lezioni, exam=exam_payload)
    copertura = dict(chunkId=chunk.id, moduleId=module_id, pieces=[dict(sourceId=p.source_id, start=p.start, end=p.end) for p in chunk.pieces])
    return dict(chunkId=chunk.id, modulo=modulo, domande=domande, obiettivi=list(draft.objectives), copertura=copertura,
                scarti=scarti_blocco, usage=usage)


def generate(extraction: dict, provider=None, *, title='Corso dal documento', max_chars=8000, max_chunks=None, acknowledge_warnings: bool = False, validator=None, ripresa=None, questions_per_check: int | None = None, passing_score_check: int | None = None, passing_score_gate: int | None = None, exam_mode: str = 'auto', max_attempts: int | None = None, annullamento=None, verifica_lease=None, on_progress=None, on_waiting_retry=None, sleep_fn=None, clock_fn=None, jitter_fn=None):
    """Generazione bozza a blocchi con ripresa, annullamento, lease e coordinamento 429."""
    if questions_per_check is not None and questions_per_check > 0:
        for label, score in (
            ('Test di controllo', passing_score_check),
            ('Esame di sbarramento', passing_score_gate),
        ):
            if score is not None:
                if score > questions_per_check:
                    raise GenerationError(
                        'invalid_exam_rules',
                        f'{label}: la soglia ({score}) supera le domande per verifica ({questions_per_check}).',
                    )
                if err := errore_soglia_minima(score, questions_per_check):
                    raise GenerationError('invalid_exam_rules', f'{label}: {err}.')
    status = extraction.get('status')
    if status not in ('ready', 'needs_review') or (status == 'needs_review' and acknowledge_warnings is not True):
        raise GenerationError('needs_review', 'Verificare prima i problemi di estrazione')
    blocks = extraction.get('blocks', [])
    if not blocks or any(not b.get('text', '').strip() for b in blocks):
        raise GenerationError('empty_extraction', 'Estrazione priva di testo utilizzabile')
    if len({b['id'] for b in blocks}) != len(blocks):
        raise GenerationError('invalid_sources', 'ID fonte duplicati')
    try:
        sources = [Source(id=b['id'], documentId=extraction['documentId'], page=b['page'], label=b['label'], excerpt=b['text']) for b in blocks]
    except (ValidationError, KeyError) as error:
        raise GenerationError('invalid_sources', 'Metadati delle fonti non validi') from error
    chunks = plan_chunks(blocks, max_chars, max_chunks)
    provider = provider or create_provider()
    # Capitolo di ogni blocco: la sezione (extractors.py / docling_adapter.py) dell'ultimo pezzo.
    # Un blocco è «fine capitolo» se il blocco successivo appartiene a un capitolo diverso o se è
    # l'ultimo: le sue domande diventano bloccanti (gate), le altre restano normali (practice).
    sezione_per_fonte = {b['id']: b.get('section') for b in blocks}

    def _capitolo(chunk) -> object:
        return sezione_per_fonte.get(chunk.pieces[-1].source_id)

    fine_capitolo = [
        pos == len(chunks) - 1 or _capitolo(chunk) != _capitolo(chunks[pos + 1])
        for pos, chunk in enumerate(chunks)
    ]
    modules, questions, objectives, coverage, usage_calls, scarti = [], [], [], [], [], []
    try:
        for i, chunk in enumerate(chunks, 1):
            if verifica_lease is not None and verifica_lease():
                raise GenerationError(
                    'generation_lease_lost',
                    'Coordinamento generazione perso durante l’elaborazione: riprova per riprendere dai blocchi salvati.',
                )
            if annullamento is not None and annullamento():
                raise GenerationError('cancelled',
                                      'Generazione interrotta su richiesta: i blocchi già salvati restano riutilizzabili.')
            voce = ripresa.riprendi(i, chunk) if ripresa is not None else None
            if voce is not None:
                min_chk = questions_per_check if (questions_per_check is not None and questions_per_check > 0) else 1
                if err_chk := errori_qualita_voce_blocco(voce, min_domande=min_chk):
                    logger.warning('Checkpoint blocco %s scartato per qualità (%s): rigenero', chunk.id, '; '.join(err_chk[:2]))
                    voce = None
            if voce is None:
                voce = _genera_blocco(i, chunk, provider, validator, questions_per_check=questions_per_check,
                                      passing_score_check=passing_score_check, passing_score_gate=passing_score_gate,
                                      fine_capitolo=fine_capitolo[i - 1], exam_mode=exam_mode, max_attempts=max_attempts,
                                      verifica_lease=verifica_lease, on_waiting_retry=on_waiting_retry,
                                      sleep_fn=sleep_fn, clock_fn=clock_fn, jitter_fn=jitter_fn)
                # Subito, prima del blocco successivo: il blocco pagato sopravvive anche a un processo morto.
                if ripresa is not None:
                    ripresa.conserva(i, chunk, voce)
            if on_progress is not None:
                on_progress(i, len(chunks))
            modules.append(voce['modulo'])
            questions.extend(voce['domande'])
            objectives.extend(voce['obiettivi'])
            coverage.append(voce['copertura'])
            scarti.extend(voce['scarti'])
            usage_calls.extend(voce['usage'])
    except GenerationError as error:
        if ripresa is not None:
            if error.resume_at or error.retry_after_seconds:
                ripresa.registra_attesa(error.resume_at, error.retry_after_seconds)
            error.ripresa = ripresa.stato()
        raise
    try:
        course = Course.model_validate(dict(schemaVersion=1, id=str(uuid4()), version=1, title=title,
                                           description='Bozza generata dal materiale selezionato. Revisione umana richiesta.',
                                           objectives=list(dict.fromkeys(objectives)), sources=[s.model_dump() for s in sources],
                                           modules=modules, questions=questions))
    except ValidationError as error:
        raise GenerationError('invalid_course', 'Corso assemblato non valido') from error
    course_dict = course.model_dump()
    if problemi_corso := errori_qualita_corso(course_dict):
        raise GenerationError('invalid_generated_content', f"Contenuto AI non valido nel corso assemblato ({'; '.join(problemi_corso[:3])}). Nessun corso è stato marcato pronto.")
    fonti_copertura = calcola_copertura_fonti([s.model_dump() for s in sources], modules)
    return dict(status='draft', course=course_dict, usage=aggregate_usage(usage_calls), coverage=dict(
        processedChunks=len(chunks), totalChunks=len(chunks), processedCharacters=sum(len(b['text']) for b in blocks),
        semanticCompleteness='not_verified', chunks=coverage, **fonti_copertura), scarti=scarti, warnings=[
            *extraction.get('warnings', []), *([avviso_scarti(len(scarti))] if scarti else []),
            'Bozza da revisionare: il tracciamento del testo non certifica completezza o correttezza didattica.'])
