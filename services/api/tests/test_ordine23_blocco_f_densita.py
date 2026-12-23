"""Test Blocco F: assemblaggio multi-lezione, densità, copertura per fonte/pagina e testi brevi."""
from __future__ import annotations

from formazione_api.generation.models import ModuleDraft
from formazione_api.generation.pipeline import generate
from test_generation import domande_di_prova


def _testo_pagina(numero: int, chars: int = 1500) -> str:
    base = (
        f'Sezione {numero}: principio operativo sulla sicurezza e tracciabilità dei processi. '
        f'Ogni procedura della fase {numero} richiede verifica documentale, controllo periodico '
        f'degli indicatori e registrazione degli esiti per audit successivo. '
    )
    ripetizioni = (chars // len(base)) + 1
    return (base * ripetizioni)[:chars]


class DenseMockProvider:
    """Restituisce 6-8 slide strutturate che coprono tutte le fonti presenti nel chunk."""

    def __init__(self, slide_count: int = 8):
        self.slide_count = slide_count
        self.calls = []

    def module(self, chunk):
        self.calls.append(chunk)
        refs = list(dict.fromkeys(p.source_id for p in chunk.pieces))
        slides = []
        for idx in range(self.slide_count):
            ref = refs[idx % len(refs)]
            slides.append(
                dict(
                    heading=f'Concetto chiave {idx + 1}',
                    body=f'Spiegazione sintetica basata sulla fonte {ref}, elemento {idx + 1}.',
                    highlight=f'Punto operativo {idx + 1}',
                    sourceRefs=[ref],
                )
            )
        return ModuleDraft(
            title='Modulo denso di prova',
            objectives=['Comprendere tutti i concetti del blocco'],
            slides=slides,
            questions=domande_di_prova(refs)[:4],
        )


def test_f1_blocco_con_6_o_piu_slide_genera_piu_lezioni_con_id_e_fonti_coerenti():
    ext = {
        'id': 'ext-f1',
        'documentId': 'doc-f1',
        'status': 'ready',
        'warnings': [],
        'blocks': [
            {'id': 'b1', 'page': 1, 'label': 'Pagina 1', 'text': _testo_pagina(1, 1400)},
            {'id': 'b2', 'page': 2, 'label': 'Pagina 2', 'text': _testo_pagina(2, 1400)},
        ],
    }
    res = generate(ext, DenseMockProvider(slide_count=6))
    course = res['course']
    mod = course['modules'][0]

    # 6 slide -> 2 lezioni equilibrate (3 + 3), mai 1×6 né troncate a 3
    assert len(mod['lessons']) == 2
    assert [len(l['slides']) for l in mod['lessons']] == [3, 3]
    assert sum(len(l['slides']) for l in mod['lessons']) == 6

    # ID univoci e ownership coerente fra domande e lezioni
    lesson_ids = {l['id'] for l in mod['lessons']}
    assert len(lesson_ids) == 2
    slide_ids = [s['id'] for l in mod['lessons'] for s in l['slides']]
    assert len(slide_ids) == len(set(slide_ids)) == 6
    lesson_map = {l['id']: set(l['questionIds']) for l in mod['lessons']}
    for q in course['questions']:
        assert q['lessonId'] in lesson_ids
        assert q['id'] in lesson_map[q['lessonId']]

    # Titoli delle lezioni tratti dalle slide generate
    assert mod['lessons'][0]['title'] == 'Concetto chiave 1'
    assert mod['lessons'][1]['title'] == 'Concetto chiave 4'


def test_f2_fixture_4_pagine_dense_almeno_2_lezioni_6_slide_e_tutte_le_pagine_coperte():
    ext = {
        'id': 'ext-f2',
        'documentId': 'doc-f2',
        'status': 'ready',
        'warnings': [],
        'blocks': [
            {'id': f'p{p}', 'page': p, 'label': f'Pagina {p}', 'text': _testo_pagina(p, 1500)}
            for p in range(1, 5)
        ],
    }
    res = generate(ext, DenseMockProvider(slide_count=8))
    course = res['course']
    mod = course['modules'][0]
    total_slides = sum(len(l['slides']) for l in mod['lessons'])

    assert len(mod['lessons']) >= 2
    assert total_slides >= 6
    assert res['coverage']['semanticCompleteness'] == 'not_verified'

    by_page = {row['page']: row for row in res['coverage']['byPage']}
    assert set(by_page) == {1, 2, 3, 4}
    for p in (1, 2, 3, 4):
        assert by_page[p]['slides'] >= 1
        assert by_page[p]['lessons'] >= 1


def test_f4_fixture_molto_breve_nessun_padding_o_duplicazione():
    class ShortMockProvider:
        def module(self, chunk):
            ref = chunk.pieces[0].source_id
            return ModuleDraft(
                title='Nota breve',
                objectives=['Fissare il concetto essenziale'],
                slides=[
                    dict(heading='Definizione', body='Un contratto richiede accordo.', highlight='', sourceRefs=[ref]),
                    dict(heading='Effetto', body='L’accordo vincola le parti.', highlight='', sourceRefs=[ref]),
                    dict(heading='Limite', body='Deve rispettare la legge.', highlight='', sourceRefs=[ref]),
                ],
                questions=domande_di_prova([ref])[:2],
            )

    ext = {
        'id': 'ext-short',
        'documentId': 'doc-short',
        'status': 'ready',
        'warnings': [],
        'blocks': [{'id': 'b1', 'page': 1, 'label': 'Pagina 1', 'text': 'Un contratto è un accordo tra parti.'}],
    }
    res = generate(ext, ShortMockProvider())
    mod = res['course']['modules'][0]
    assert len(mod['lessons']) == 1
    assert len(mod['lessons'][0]['slides']) == 3
    headings = [s['heading'] for s in mod['lessons'][0]['slides']]
    assert len(headings) == len(set(headings))
    assert res['coverage']['bySource'] == [{'sourceId': 'b1', 'page': 1, 'slides': 3, 'lessons': 1}]
