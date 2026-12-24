"""Helper di risoluzione scope e gestione errori spesa per il Coach Orale (Voice Recall)."""
from __future__ import annotations

from typing import Any

from fastapi import HTTPException

from .spesa_generazione import SpesaRifiuto


def risolvi_scope_e_dati(
    tree: dict,
    branch_id: str | None,
    node_id: str | None,
    estrazione: dict,
):
    """Risolve branchId, nodeId, titolo, summary, keyTerms e blocchi sorgente."""
    branches = tree.get('branches', [])
    nodo_trovato = None
    branch_trovato = None

    if node_id:
        for b in branches:
            for n in b.get('nodes', []):
                if n.get('id') == node_id:
                    nodo_trovato = n
                    branch_trovato = b
                    break
            if nodo_trovato:
                break
        if not nodo_trovato:
            raise HTTPException(
                404,
                detail={'code': 'NODE_NOT_FOUND', 'message': f'Nodo {node_id} non trovato.'},
            )
        if branch_id and branch_trovato.get('id') != branch_id:
            raise HTTPException(
                404,
                detail={
                    'code': 'NODE_NOT_FOUND',
                    'message': f'Nodo {node_id} non appartiene al ramo {branch_id}.',
                },
            )
        branch_id_effettivo = branch_trovato.get('id')
        titolo = nodo_trovato.get('title', '')
        summary = nodo_trovato.get('summary', '')
        key_terms = list(nodo_trovato.get('keyTerms', []))
        origin_blocks = list(nodo_trovato.get('originBlocks', []))
    else:
        for b in branches:
            if b.get('id') == branch_id:
                branch_trovato = b
                break
        if not branch_trovato:
            raise HTTPException(
                404,
                detail={'code': 'BRANCH_NOT_FOUND', 'message': f'Ramo {branch_id} non trovato.'},
            )
        branch_id_effettivo = branch_id
        titolo = branch_trovato.get('title', '')
        nodi_ramo = branch_trovato.get('nodes', [])
        summary = '\n\n'.join(n.get('summary', '') for n in nodi_ramo if n.get('summary'))
        visti = set()
        key_terms = []
        for n in nodi_ramo:
            for kt in n.get('keyTerms', []):
                if kt not in visti:
                    visti.add(kt)
                    key_terms.append(kt)
        origin_blocks = []
        for n in nodi_ramo:
            origin_blocks.extend(n.get('originBlocks', []))

    blocchi_estrazione = estrazione.get('blocks', [])
    blocchi_sel = []
    if origin_blocks:
        ids_origin = {b_id for b_id in origin_blocks if isinstance(b_id, str)}
        blocchi_sel = [b for b in blocchi_estrazione if b.get('id') in ids_origin][:3]
    if not blocchi_sel and blocchi_estrazione:
        blocchi_sel = blocchi_estrazione[:3]

    return branch_id_effettivo, node_id, titolo, summary, key_terms, blocchi_sel


def spesa_rifiuto_voice_http(rifiuto: SpesaRifiuto, *, is_admin: bool) -> HTTPException:
    if is_admin:
        detail: dict[str, Any] = {'code': rifiuto.code, 'message': str(rifiuto)}
        if getattr(rifiuto, 'scope', None):
            detail['scope'] = rifiuto.scope
        return HTTPException(rifiuto.status, detail=detail)
    return HTTPException(
        rifiuto.status,
        detail={
            'code': rifiuto.code,
            'message': 'La valutazione orale non è al momento disponibile. Riprova più tardi.',
        },
    )
