"""Test Blocco C (Ordine 17): distinzione nel refusal del preventivo tra documento troppo grande e altri rifiuti."""
from decimal import Decimal
import pytest
from fastapi.testclient import TestClient

from formazione_api.main import create_app
from formazione_api.spesa_generazione import registro


class _FornitorePrezzato:
    provider_name = 'anthropic'
    model = 'claude-haiku-5-5'
    last_usage = None


@pytest.fixture
def client_spesa(tmp_path, monkeypatch):
    monkeypatch.setenv('AUTH_REQUIRED', 'false')
    monkeypatch.setenv('GENERATION_MAX_USD_PER_COURSE', '0.50')
    monkeypatch.setenv('GENERATION_BUDGET_USD', '5.00')
    monkeypatch.delenv('VALIDATION_PROVIDER', raising=False)
    app = create_app(tmp_path)
    app.state.generation_provider = _FornitorePrezzato()
    return TestClient(app)


def _salva_estrazione(client: TestClient, blocks: list[dict]) -> str:
    store = client.app.state.store
    ext_id = store.new_id()
    store.save(ext_id, 'extraction.json', {
        'id': ext_id,
        'documentId': 'doc-test',
        'status': 'ready',
        'engine': 'native',
        'warnings': [],
        'blocks': blocks,
    })
    return ext_id


def test_preventivo_documento_lungo_senza_tetto_di_blocchi(client_spesa):
    # Versione di sviluppo (3 dicembre 2026): il tetto di 40 blocchi è rimosso; un documento lungo
    # non è più rifiutato per dimensione (document_too_large) e il preventivo porta il contatore
    # token e il confronto costi dei modelli per il pannello di sviluppo.
    blocks = [{'id': f'p-{i}', 'page': i, 'label': f'Pagina {i}', 'text': 'A' * 9000} for i in range(1, 45)]
    ext_id = _salva_estrazione(client_spesa, blocks)
    res = client_spesa.get(f'/extractions/{ext_id}/generation-estimate')
    assert res.status_code == 200
    body = res.json()
    assert body['available'] is True
    assert body.get('refusal', {}).get('code') != 'document_too_large'
    assert body['tokens']['total'] == body['tokens']['input'] + body['tokens']['output']
    labels = [m['label'] for m in body['modelCosts']]
    assert labels == ['Kimi', 'Haiku', 'Luna', 'Gemini Neon', 'Groq']


def test_preventivo_oltre_limite_corso_porta_reason_document_too_large(client_spesa, monkeypatch):
    monkeypatch.setenv('GENERATION_MAX_USD_PER_COURSE', '0.0001')
    blocks = [{'id': 'p-1', 'page': 1, 'label': 'Pagina 1', 'text': 'Contenuto di studio.' * 20}]
    ext_id = _salva_estrazione(client_spesa, blocks)
    res = client_spesa.get(f'/extractions/{ext_id}/generation-estimate')
    assert res.status_code == 200
    body = res.json()
    assert body['available'] is True
    assert body['allowed'] is False
    assert body['refusal']['code'] == 'over_course_limit'
    assert body['refusal']['reason'] == 'document_too_large'


def test_preventivo_oltre_budget_globale_non_e_document_too_large(client_spesa, monkeypatch):
    monkeypatch.setenv('GENERATION_BUDGET_USD', '1.00')
    registro(client_spesa.app.state.store).aggiorna_corsa(
        dict(id='corsa-prev', addebitatoUSD=Decimal('0.9999'), chiamate=[])
    )
    blocks = [{'id': 'p-1', 'page': 1, 'label': 'Pagina 1', 'text': 'Contenuto di studio.' * 20}]
    ext_id = _salva_estrazione(client_spesa, blocks)
    res = client_spesa.get(f'/extractions/{ext_id}/generation-estimate')
    assert res.status_code == 200
    body = res.json()
    assert body['allowed'] is False
    assert body['refusal']['code'] == 'over_budget'
    assert body['refusal'].get('reason') != 'document_too_large'
