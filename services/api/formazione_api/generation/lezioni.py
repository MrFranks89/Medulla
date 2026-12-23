"""Assemblaggio semantico di un blocco in più lezioni e misura della copertura per fonte/pagina.

Supera il vincolo rigido «1 chunk = 1 lezione»: un blocco denso con almeno 6 slide viene
suddiviso in più lezioni coerenti (3–5 slide per lezione come riferimento), conservando
tutte le slide, le fonti reali e il collegamento alle domande. Nessun contenuto inventato.
"""
from __future__ import annotations


def raggruppa_slide_in_lezioni(
    module_index: int,
    module_title: str,
    draft_slides: list,
    question_ids: list[str],
    *,
    max_per_lezione: int = 5,
    soglia_divisione: int = 6,
) -> tuple[list[dict], dict[str, str]]:
    """Costruisce la lista delle lezioni e la mappa `question_id -> lesson_id`.

    - Se il blocco ha meno di `soglia_divisione` slide (es. 1..5), resta 1 lezione.
    - Con >= 6 slide divide in lezioni equilibrate da 3–5 slide (es. 6 -> 3+3, 7 -> 4+3,
      8 -> 4+4, 9 -> 3+3+3, 10 -> 5+5), mai lasciando code da 1 o 2 slide.
    - Il titolo di ogni lezione deriva dalla prima slide del gruppo (contenuto reale).
    """
    n_slides = len(draft_slides)
    if n_slides < soglia_divisione:
        lesson_id = f'lesson-{module_index}'
        slides = [
            dict(id=f'slide-{module_index}-{j}', **slide.model_dump())
            for j, slide in enumerate(draft_slides, 1)
        ]
        lesson = dict(
            id=lesson_id,
            title=module_title,
            slides=slides,
            questionIds=list(question_ids),
        )
        return [lesson], {qid: lesson_id for qid in question_ids}

    n_lezioni = max(2, (n_slides + max_per_lezione - 1) // max_per_lezione)
    # Ripartizione uniforme: evita lezioni finali da 1-2 slide (es. 6 -> [3, 3], 7 -> [4, 3]).
    base, resto = divmod(n_slides, n_lezioni)
    taglie = [base + (1 if k < resto else 0) for k in range(n_lezioni)]

    # Distribuisce le domande sulle lezioni rispettando l'ordine delle slide.
    domande_per_lezione: list[list[str]] = [[] for _ in range(n_lezioni)]
    for idx, qid in enumerate(question_ids):
        domande_per_lezione[idx % n_lezioni].append(qid)

    lezioni: list[dict] = []
    proprietario: dict[str, str] = {}
    slide_offset = 0
    for k, taglia in enumerate(taglie, 1):
        gruppo = draft_slides[slide_offset:slide_offset + taglia]
        slide_offset += taglia
        lesson_id = f'lesson-{module_index}-{k}'
        slides = [
            dict(id=f'slide-{module_index}-{k}-{j}', **slide.model_dump())
            for j, slide in enumerate(gruppo, 1)
        ]
        titolo_lezione = gruppo[0].heading.strip() or f'{module_title} ({k})'
        qids = domande_per_lezione[k - 1]
        for qid in qids:
            proprietario[qid] = lesson_id
        lezioni.append(dict(id=lesson_id, title=titolo_lezione, slides=slides, questionIds=qids))
    return lezioni, proprietario


def calcola_copertura_fonti(sources: list[dict], modules: list[dict]) -> dict:
    """Report deterministico per fonte e per pagina: quante slide e lezioni citano ciascuna."""
    per_fonte: dict[str, dict] = {}
    for src in sources:
        per_fonte[src['id']] = {
            'sourceId': src['id'],
            'page': src.get('page'),
            'slides': 0,
            'lessons': 0,
        }

    per_pagina: dict[int, dict] = {}
    for module in modules:
        for lesson in module['lessons']:
            fonti_lezione: set[str] = set()
            pagine_lezione: set[int] = set()
            for slide in lesson['slides']:
                refs = set(slide.get('sourceRefs', []))
                for ref in refs:
                    if ref in per_fonte:
                        per_fonte[ref]['slides'] += 1
                        fonti_lezione.add(ref)
                        pg = per_fonte[ref]['page']
                        if pg is not None:
                            entry = per_pagina.setdefault(pg, {'page': pg, 'slides': 0, 'lessons': 0})
                            entry['slides'] += 1
                            pagine_lezione.add(pg)
            for ref in fonti_lezione:
                per_fonte[ref]['lessons'] += 1
            for pg in pagine_lezione:
                per_pagina[pg]['lessons'] += 1

    return {
        'bySource': list(per_fonte.values()),
        'byPage': [per_pagina[pg] for pg in sorted(per_pagina)],
    }
