"""Test di verifica per l'integrazione errori beta 2026-12-24 (Caso A 400, Caso B 429, checkpoint remoto, lease DB)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
import json
from pathlib import Path
from types import SimpleNamespace
import uuid

from fastapi.testclient import TestClient
import httpx
import pytest

from formazione_api.account.db import applica_migrazioni, db_transaction, open_db, resolve_db_path
from formazione_api.account.percorsi import radice_utente
from formazione_api.generation.bozze import QuestionDraft, errore_forma
from formazione_api.generation.causa import errore_fornitore, parse_retry_after
from formazione_api.generation.chunks import Chunk, plan_chunks
from formazione_api.generation.coordinatore import (
    GenerationLeaseConflict,
    acquisisci_lease_generazione,
)
from formazione_api.generation.errors import GenerationError
from formazione_api.generation.pipeline import generate
from formazione_api.main import create_app
from formazione_api.ripresa_generazione import Ripresa, SUFFISSO, impronta_comune
from formazione_api.storage import Store
from formazione_api.storage_backend import InMemoryStorageBackend, StorageBackendError
from test_generation import FakeProvider


def _modulo_valido(chunk: Chunk) -> dict:
    return FakeProvider().module(chunk)


def _estrazione_multiblocco(n_blocchi: int, extraction_id: str | None = None) -> dict:
    testo_lungo = ('Contenuto normativo e tecnico dettagliato della sezione. ' * 200)[:8000]
    blocks = [
        {
            'id': f'p{i}-b1',
            'page': i,
            'label': f'Sezione {i}',
            'text': testo_lungo,
        }
        for i in range(1, n_blocchi + 1)
    ]
    return {
        'id': extraction_id or uuid.uuid4().hex,
        'documentId': 'doc-beta-test',
        'status': 'ready',
        'warnings': [],
        'pageCount': n_blocchi,
        'documentPageCount': n_blocchi,
        'blocks': blocks,
    }


def _fake_http_400_prompt_vuoto() -> Exception:
    req = httpx.Request('POST', 'https://api.example.test/v1/chat/completions')
    resp = httpx.Response(
        400,
        request=req,
        headers={'x-request-id': 'req-400-beta'},
        json={
            'error': {
                'message': 'json_validate_failed: /questions/2/prompt: minLength: got 0, want 1',
                'type': 'invalid_request_error',
                'code': 'json_validate_failed',
            }
        },
    )
    err = Exception('Error code: 400 - json_validate_failed: /questions/2/prompt: minLength: got 0, want 1')
    err.status_code = 400
    err.response = resp
    return err


def _fake_http_429(headers: dict[str, str] | None = None) -> Exception:
    req = httpx.Request('POST', 'https://api.example.test/v1/chat/completions')
    resp = httpx.Response(
        429,
        request=req,
        headers=headers or {},
        json={'error': {'message': 'Rate limit reached for model', 'type': 'tokens'}},
    )
    err = Exception('Error code: 429 - Rate limit reached')
    err.status_code = 429
    err.response = resp
    return err


# ---------------------------------------------------------------------------
# CASO A: 400 structured output, whitespace prompt, targeted 1-shot retry
# ---------------------------------------------------------------------------


def test_caso_a_rifiuta_prompt_e_explanation_solo_spazi():
    base = {
        'kind': 'single',
        'prompt': 'Domanda valida?',
        'situation': '',
        'sentence': '',
        'wrong': '',
        'options': ['Opzione A', 'Opzione B', 'Opzione C'],
        'correctIndex': 0,
        'correctIndexes': [],
        'correct': True,
        'pairTerms': [],
        'rationales': [],
        'difficulty': 'base',
        'explanation': 'Spiegazione valida.',
        'sourceRefs': ['p1-b1'],
    }
    q_prompt_spazi = QuestionDraft.model_validate({**base, 'prompt': '   \t\n '})
    err_prompt = errore_forma(q_prompt_spazi)
    assert err_prompt is not None and 'prompt' in err_prompt.lower()

    q_expl_spazi = QuestionDraft.model_validate({**base, 'explanation': '   '})
    err_expl = errore_forma(q_expl_spazi)
    assert err_expl is not None and 'explanation' in err_expl.lower()


def test_caso_a_retry_mirato_400_riesce_in_un_solo_retry_e_questions_per_check_2(caplog):
    ext = _estrazione_multiblocco(2)
    chunks = plan_chunks(ext['blocks'])
    assert len(chunks) >= 2
    chiamate_per_chunk: dict[str, int] = {}

    class Provider400PoiOk:
        provider_name = 'groq'
        model = 'openai/gpt-oss-20b'

        def module(self, chunk: Chunk) -> dict:
            chiamate_per_chunk[chunk.id] = chiamate_per_chunk.get(chunk.id, 0) + 1
            if chunk.id == chunks[1].id and chiamate_per_chunk[chunk.id] == 1:
                raise errore_fornitore(self.provider_name, _fake_http_400_prompt_vuoto())
            return _modulo_valido(chunk)

    with caplog.at_level('WARNING'):
        result = generate(ext, Provider400PoiOk(), title='Corso Beta', questions_per_check=2)
    # Chunk 1: 1 chiamata; Chunk 2: 1 errore 400 + 1 retry mirato riuscito = 2 chiamate.
    assert chiamate_per_chunk[chunks[0].id] == 1
    assert chiamate_per_chunk[chunks[1].id] == 2
    # Invariante questionsPerCheck=2: pool >= 3, somministrate 2.
    moduli = result['course']['modules']
    assert len(moduli) == len(chunks)
    for mod in moduli:
        assert len(mod['exam']['questionIds']) >= 3
        assert mod['exam']['questionsPerAttempt'] == 2
    assert any('retry correttivo' in rec.message.lower() for rec in caplog.records)


def test_caso_a_retry_mirato_fallito_preserva_checkpoint_precedenti(tmp_path):
    ext = _estrazione_multiblocco(2)
    chunks = plan_chunks(ext['blocks'])
    store = Store(tmp_path)
    ripresa = Ripresa(tmp_path, ext['id'], impronta_comune('groq', 'openai/gpt-oss-20b', None, ()), chunks, store=store)
    chiamate_chunk2 = 0

    class Provider400Persistente:
        provider_name = 'groq'
        model = 'openai/gpt-oss-20b'

        def module(self, chunk: Chunk) -> dict:
            nonlocal chiamate_chunk2
            if chunk.id == chunks[1].id:
                chiamate_chunk2 += 1
                raise errore_fornitore(self.provider_name, _fake_http_400_prompt_vuoto())
            return _modulo_valido(chunk)

    with pytest.raises(GenerationError) as exc_info:
        generate(ext, Provider400Persistente(), title='Corso Beta', ripresa=ripresa)
    # Max 1 retry mirato -> esattamente 2 tentativi sul chunk 2.
    assert chiamate_chunk2 == 2
    assert exc_info.value.ripresa == {'savedChunks': 1, 'totalChunks': len(chunks)}
    # Il checkpoint del chunk 1 è integro e ricaricabile.
    ripresa2 = Ripresa(tmp_path, ext['id'], impronta_comune('groq', 'openai/gpt-oss-20b', None, ()), chunks, store=store)
    assert len(ripresa2.validi) == 1
    assert 1 in ripresa2.validi
    assert 2 not in ripresa2.validi


# ---------------------------------------------------------------------------
# CASO B1: Retry-After (secondi, HTTP-date, assente) e header whitelist
# ---------------------------------------------------------------------------


def test_caso_b1_parse_retry_after_e_sanitizzazione_header():
    now = datetime(2026, 12, 24, 10, 0, 0, tzinfo=timezone.utc)
    assert parse_retry_after('120', now_utc=now) == 120
    http_date = format_datetime(now + timedelta(seconds=95), usegmt=True)
    assert parse_retry_after(http_date, now_utc=now) == 95
    assert parse_retry_after(None, now_utc=now) is None
    assert parse_retry_after('valore-invalido', now_utc=now) is None

    err = _fake_http_429(
        {
            'Retry-After': '75',
            'x-ratelimit-remaining-requests': '0',
            'x-ratelimit-remaining-tokens': '120',
            'x-ratelimit-reset-requests': '1m15s',
            'Authorization': 'Bearer sk-super-secret-token',
            'Set-Cookie': 'session=secret',
            'X-Api-Key': 'secret-key',
        }
    )
    gen_err = errore_fornitore('groq', err, now_utc=now)
    causa = gen_err.causa or {}
    assert causa['statoHttp'] == 429
    assert gen_err.retry_after_seconds == 75
    assert gen_err.resume_at == (now + timedelta(seconds=75)).isoformat()
    assert causa['retryAfterSeconds'] == 75
    assert causa['resumeAt'] == (now + timedelta(seconds=75)).isoformat()
    headers_out = causa.get('rateLimitHeaders') or {}
    assert headers_out.get('retry-after') == '75'
    assert headers_out.get('x-ratelimit-remaining-requests') == '0'
    assert headers_out.get('x-ratelimit-remaining-tokens') == '120'
    dumped = json.dumps(causa).lower()
    assert 'sk-super-secret' not in dumped
    assert 'authorization' not in dumped
    assert 'set-cookie' not in dumped
    assert 'x-api-key' not in dumped

    # 429 senza Retry-After: nessuna durata inventata.
    gen_err_senza = errore_fornitore('groq', _fake_http_429({}), now_utc=now)
    assert gen_err_senza.retry_after_seconds is None
    assert gen_err_senza.resume_at is None
    assert 'retryAfterSeconds' not in (gen_err_senza.causa or {})
    assert 'resumeAt' not in (gen_err_senza.causa or {})


# ---------------------------------------------------------------------------
# CASO B2 + B3: 429 dopo 2/22 blocchi, ripresa senza rigenerare 1-2,
#               riavvio processo con Store remoto, errore backend -> 503
# ---------------------------------------------------------------------------


def test_caso_b_429_dopo_2_di_22_blocchi_ripresa_e_riavvio_con_store_remoto(tmp_path, monkeypatch):
    monkeypatch.setenv('GENERATION_MAX_USD_PER_COURSE', '5.00')
    monkeypatch.setenv('GENERATION_BUDGET_USD', '50.00')

    ext = _estrazione_multiblocco(22)
    chunks = plan_chunks(ext['blocks'])
    assert len(chunks) == 22

    # Backend remoto condiviso: simula Render restart svuotando tutti i file locali JSON dal disco
    # effimero (mantenendo solo il DB e il backend remoto).
    remote_backend = InMemoryStorageBackend()
    store1 = Store(tmp_path, backend=remote_backend)
    store1.save(ext['id'], 'extraction.json', ext)

    now_t0 = datetime.now(timezone.utc)
    chiamate_run1: list[str] = []

    class Provider429AlTerzo:
        provider_name = 'groq'
        model = 'openai/gpt-oss-20b'

        def module(self, chunk: Chunk) -> dict:
            chiamate_run1.append(chunk.id)
            if len(chiamate_run1) == 3:
                raise errore_fornitore(
                    self.provider_name,
                    _fake_http_429({'Retry-After': '60', 'x-ratelimit-remaining-tokens': '0'}),
                    now_utc=now_t0,
                )
            return _modulo_valido(chunk)

    app1 = create_app(tmp_path)
    app1.state.store = store1
    app1.state.generation_provider = Provider429AlTerzo()
    client1 = TestClient(app1)

    res1 = client1.post(f"/extractions/{ext['id']}/generate", json={'title': 'Manuale Lungo'})
    assert res1.status_code == 502
    detail1 = res1.json()['detail']
    assert detail1['savedChunks'] == 2
    assert detail1['totalChunks'] == 22
    assert 55 <= detail1['retryAfterSeconds'] <= 60
    assert detail1['resumeAt'] == (now_t0 + timedelta(seconds=60)).isoformat()
    assert len(chiamate_run1) == 3

    # Simula riavvio Render: cancella tutti i file locali JSON (disco effimero perso),
    # poi ricrea Store e App con lo stesso backend remoto.
    for f in tmp_path.glob('*.json'):
        f.unlink()
    assert not store1.path(ext['id'], SUFFISSO).exists()

    store2 = Store(tmp_path, backend=remote_backend)
    chiamate_run2: list[str] = []

    class ProviderOkRipresa:
        provider_name = 'groq'
        model = 'openai/gpt-oss-20b'

        def module(self, chunk: Chunk) -> dict:
            chiamate_run2.append(chunk.id)
            return _modulo_valido(chunk)

    app2 = create_app(tmp_path)
    app2.state.store = store2
    app2.state.generation_provider = ProviderOkRipresa()
    client2 = TestClient(app2)

    # Prima della scadenza di resumeAt: il server rifiuta 429 senza chiamare il provider!
    monkeypatch.setattr(
        Ripresa,
        'attesa_residua',
        lambda self, now_utc=None: Ripresa.attesa_residua.__wrapped__(self, now_t0 + timedelta(seconds=20))
        if hasattr(Ripresa.attesa_residua, '__wrapped__')
        else {
            'retryAfterSeconds': 40,
            'resumeAt': (now_t0 + timedelta(seconds=60)).isoformat(),
        },
    )
    res_premature = client2.post(f"/extractions/{ext['id']}/generate", json={'title': 'Manuale Lungo'})
    assert res_premature.status_code == 429
    assert res_premature.json()['detail']['code'] == 'rate_limit_cooldown'
    assert chiamate_run2 == []

    # Dopo la scadenza di resumeAt: riprende SOLO dai blocchi 3..22 (mai 1 e 2).
    monkeypatch.setattr(Ripresa, 'attesa_residua', lambda self, now_utc=None: None)
    res_ok = client2.post(f"/extractions/{ext['id']}/generate", json={'title': 'Manuale Lungo'})
    assert res_ok.status_code == 201
    assert len(chiamate_run2) == 20
    assert chunks[0].id not in chiamate_run2
    assert chunks[1].id not in chiamate_run2
    assert len(res_ok.json()['course']['modules']) == 22


def test_caso_b3_errore_lettura_remota_ritorna_503_controllato(tmp_path, monkeypatch):
    monkeypatch.setenv('GENERATION_MAX_USD_PER_COURSE', '5.00')
    monkeypatch.setenv('GENERATION_BUDGET_USD', '50.00')
    ext = _estrazione_multiblocco(2)

    class BrokenCheckpointBackend(InMemoryStorageBackend):
        def get_bytes(self, key: str) -> bytes:
            if key.endswith(SUFFISSO):
                raise StorageBackendError('S3 timeout')
            return super().get_bytes(key)

    backend = BrokenCheckpointBackend()
    store = Store(tmp_path, backend=backend)
    store.save(ext['id'], 'extraction.json', ext)
    # Salva un checkpoint remoto e cancella la cache locale per forzare la lettura remota.
    store.save(ext['id'], SUFFISSO, {'schemaVersion': 1, 'blocchi': {}})
    store.path(ext['id'], SUFFISSO).unlink(missing_ok=True)

    class DummyProvider:
        provider_name = 'groq'
        model = 'openai/gpt-oss-20b'

        def module(self, chunk: Chunk) -> dict:
            return _modulo_valido(chunk)

    app = create_app(tmp_path)
    app.state.store = store
    app.state.generation_provider = DummyProvider()
    client = TestClient(app)

    res = client.post(f"/extractions/{ext['id']}/generate", json={'title': 'Test'})
    assert res.status_code == 503
    assert res.json()['detail']['code'] == 'checkpoint_unavailable'


# ---------------------------------------------------------------------------
# CASO B2/B5: Visibilità admin vs non-admin (Ultra non bloccato da quota commerciale)
# ---------------------------------------------------------------------------


def test_caso_b_non_admin_ultra_zero_leak_tecnici_in_stima_e_429(tmp_path, monkeypatch):
    monkeypatch.setenv('GENERATION_MAX_USD_PER_COURSE', '5.00')
    monkeypatch.setenv('GENERATION_BUDGET_USD', '50.00')
    monkeypatch.setenv('AUTH_REQUIRED', 'true')
    monkeypatch.setenv('SUPABASE_URL', 'https://example.supabase.co')
    secret = 'test-secret-integrazione-beta-2026-32chars'
    monkeypatch.setenv('SUPABASE_JWT_SECRET', secret)
    ext = _estrazione_multiblocco(8)
    store = Store(tmp_path)

    import jwt

    uid = str(uuid.uuid4())
    token = jwt.encode(
        {
            'sub': uid,
            'email': 'ultra.tester@example.test',
            'aud': 'authenticated',
            'role': 'authenticated',
            'iss': 'https://example.supabase.co/auth/v1',
            'exp': int((datetime.now(timezone.utc) + timedelta(hours=1)).timestamp()),
        },
        secret,
        algorithm='HS256',
    )
    user_store = store.per_utente(uid)
    user_store.save(ext['id'], 'extraction.json', ext)

    class Provider429:
        provider_name = 'groq'
        model = 'openai/gpt-oss-20b'

        def module(self, chunk: Chunk) -> dict:
            raise errore_fornitore(
                self.provider_name,
                _fake_http_429({'Retry-After': '45', 'x-ratelimit-remaining-requests': '0'}),
            )

    app = create_app(tmp_path)
    app.state.store = store
    app.state.generation_provider = Provider429()

    client = TestClient(app)
    headers = {'Authorization': f'Bearer {token}'}
    # Provvede l'utente lazy e imposta piano Ultra nel DB.
    assert client.get('/account/me', headers=headers).status_code == 200
    conn = open_db(resolve_db_path(tmp_path))
    with db_transaction(conn):
        conn.execute("UPDATE utenti SET piano = 'ultra' WHERE user_id = ?", (uid,))
    conn.close()
    est = client.get(f"/extractions/{ext['id']}/generation-estimate", headers=headers)
    assert est.status_code == 200
    est_json = est.json()
    assert est_json['isLongJob'] is True
    for vietata in ('provider', 'model', 'tokens', 'maxCostUsd', 'upperBoundUsd', 'maxCalls', 'modelCosts', 'limits'):
        assert vietata not in est_json

    gen = client.post(f"/extractions/{ext['id']}/generate", json={'title': 'Corso Ultra'}, headers=headers)
    assert gen.status_code == 502
    detail = gen.json()['detail']
    assert 'cause' not in detail
    assert detail['retryAfterSeconds'] == 45
    assert 'resumeAt' in detail
    msg = detail['message'].lower()
    assert 'temporaneamente occupato' in msg
    assert 'piano' not in msg and 'quota' not in msg and 'groq' not in msg and 'x-ratelimit' not in msg


# ---------------------------------------------------------------------------
# CASO B4: Coordinatore concorrenza DB lease (stessa estrazione, multi-utente, crash TTL)
# ---------------------------------------------------------------------------


def test_caso_b4_lease_db_concorrenza_e_recovery_crash_ttl(tmp_path, monkeypatch):
    monkeypatch.setenv('GENERATION_MAX_CONCURRENT_JOBS', '1')
    monkeypatch.setenv('GENERATION_LEASE_TTL_SECONDS', '120')
    now = datetime(2026, 12, 24, 15, 0, 0, tzinfo=timezone.utc)

    with acquisisci_lease_generazione(tmp_path, user_id='u1', extraction_id='ext-A', now_utc=now):
        # Stessa estrazione -> generation_in_progress
        with pytest.raises(GenerationLeaseConflict) as err_same:
            with acquisisci_lease_generazione(tmp_path, user_id='u1', extraction_id='ext-A', now_utc=now):
                pass
        assert err_same.value.code == 'generation_in_progress'

        # Utente diverso con max_concurrent_jobs=1 -> generation_queued_busy
        with pytest.raises(GenerationLeaseConflict) as err_other:
            with acquisisci_lease_generazione(tmp_path, user_id='u2', extraction_id='ext-B', now_utc=now):
                pass
        assert err_other.value.code == 'generation_queued_busy'

    # Simulazione crash: lease rimasto nel DB con scadenza passata -> recovery automatico!
    conn = open_db(resolve_db_path(tmp_path))
    applica_migrazioni(conn)
    with db_transaction(conn):
        scaduto = (now - timedelta(seconds=10)).isoformat()
        conn.execute(
            """
            INSERT INTO generazione_lease (lease_key, owner_token, user_id, extraction_id, stato, creato_il, scade_il)
            VALUES ('extraction:u1:ext-A', 'dead-owner', 'u1', 'ext-A', 'running', ?, ?),
                   ('provider_slot:0', 'dead-owner', 'u1', 'ext-A', 'running', ?, ?)
            """,
            (scaduto, scaduto, scaduto, scaduto),
        )
    conn.close()

    with acquisisci_lease_generazione(tmp_path, user_id='u1', extraction_id='ext-A', now_utc=now) as token:
        assert token and token != 'dead-owner'
