"""Prove TDD per il punto 2.6 (Rapporto Claude 29/12/2026):
durante upload, valutazione vocale o webhook lenti 3 secondi,
GET /health in parallelo sullo stesso event loop ASGI deve rispondere in < 1 secondo.
"""
from __future__ import annotations

import asyncio
import json
import time
import uuid

import httpx
import jwt

from formazione_api.account.db import db_transaction, open_db, resolve_db_path
from formazione_api.account.pagamenti import firma_webhook
from formazione_api.main import create_app

SUPABASE_URL = "https://medulla-2-6.supabase.co"
JWT_SECRET = "segreto_jwt_claude_2_6_async_2026!!"
WEBHOOK_SECRET = "whsec_claude_2_6_async!!"


def _jwt(uid: str, email: str) -> str:
    return jwt.encode(
        {
            "sub": uid,
            "email": email,
            "role": "authenticated",
            "aud": "authenticated",
            "iss": f"{SUPABASE_URL}/auth/v1",
            "iat": int(time.time()),
            "exp": int(time.time()) + 3600,
        },
        JWT_SECRET,
        algorithm="HS256",
    )


async def _misura_health_in_parallelo(app, slow_coro) -> tuple[httpx.Response, httpx.Response, float]:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        t0 = time.monotonic()
        slow_task = asyncio.create_task(slow_coro(client))

        async def _check_health() -> tuple[httpx.Response, float]:
            await asyncio.sleep(0.05)
            resp = await client.get("/health")
            return resp, time.monotonic() - t0

        health_task = asyncio.create_task(_check_health())
        slow_resp, (health_resp, health_elapsed) = await asyncio.gather(slow_task, health_task)
        return slow_resp, health_resp, health_elapsed


def test_2_6_upload_lento_3s_non_blocca_health(tmp_path, monkeypatch):
    app = create_app(str(tmp_path))
    orig_save_bytes = app.state.store.save_bytes

    def slow_save_bytes(*args, **kwargs):
        time.sleep(3.0)
        return orig_save_bytes(*args, **kwargs)

    monkeypatch.setattr(app.state.store, "save_bytes", slow_save_bytes)

    async def _run():
        return await _misura_health_in_parallelo(
            app,
            lambda c: c.post("/documents", files={"file": ("lento.txt", b"Testo di prova upload lento.")}),
        )

    slow_resp, health_resp, health_s = asyncio.run(_run())
    assert slow_resp.status_code == 201, slow_resp.text
    assert health_resp.status_code == 200
    assert health_s < 1.0, f"GET /health bloccato dall'upload lento: {health_s:.2f}s"


def test_2_6_voice_recall_lento_3s_non_blocca_health(tmp_path, monkeypatch):
    monkeypatch.setenv("AUTH_REQUIRED", "true")
    monkeypatch.setenv("SUPABASE_URL", SUPABASE_URL)
    monkeypatch.setenv("SUPABASE_JWT_SECRET", JWT_SECRET)
    monkeypatch.setenv("GENERATION_MAX_USD_PER_COURSE", "5.00")
    monkeypatch.setenv("GENERATION_BUDGET_USD", "50.00")

    app = create_app(str(tmp_path))
    uid = str(uuid.uuid4())
    headers = {"Authorization": f"Bearer {_jwt(uid, 'voice26@medulla.test')}"}

    # Provisiona utente Ultra + estrazione + mappa concettuale
    async def _seed():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as c:
            assert (await c.get("/me", headers=headers)).status_code == 200

    asyncio.run(_seed())
    conn = open_db(resolve_db_path(tmp_path))
    with db_transaction(conn):
        conn.execute("UPDATE utenti SET piano = 'ultra' WHERE user_id = ?", (uid,))
    conn.close()

    ext_id = uuid.uuid4().hex
    user_store = app.state.store.per_utente(uid)
    user_store.save(
        ext_id,
        "extraction.json",
        {
            "id": ext_id,
            "documentId": "doc-v26",
            "status": "ready",
            "warnings": [],
            "pageCount": 1,
            "blocks": [{"id": "b1", "page": 1, "label": "Cap 1", "text": "La Fotosintesi trasforma luce in energia chimica."}],
        },
    )
    user_store.save(
        ext_id,
        "concept-tree.json",
        {
            "tree": {
                "rootTitle": "Biologia",
                "branches": [
                    {
                        "id": "br-1",
                        "title": "Fotosintesi",
                        "nodes": [
                            {
                                "id": "nd-1",
                                "title": "Fase luminosa",
                                "summary": "Conversione energia solare",
                                "sourceRefs": ["b1"],
                                "keyTerms": ["clorofilla"],
                            }
                        ],
                    }
                ],
            },
            "complete": True,
            "treeHash": "h26",
            "warnings": [],
        },
    )

    from formazione_api.voice_recall import ValutazioneOraleLLM

    class SlowVoiceEvaluator:
        provider_name = "groq"
        model = "openai/gpt-oss-20b"
        last_usage = {"inputTokens": 100, "outputTokens": 50, "cachedInputTokens": None, "retriesTaken": 0}

        def valuta(self, prompt: str):
            time.sleep(3.0)
            return ValutazioneOraleLLM(
                score=85,
                covered=["clorofilla"],
                missing=[],
                advice="Esposizione chiara e sintetica.",
            )

    app.state.voice_evaluator = SlowVoiceEvaluator()

    async def _run():
        return await _misura_health_in_parallelo(
            app,
            lambda c: c.post(
                f"/extractions/{ext_id}/voice-recall",
                data={"text": "La fotosintesi usa la clorofilla per convertire luce.", "branchId": "br-1", "nodeId": "nd-1"},
                headers=headers,
            ),
        )

    slow_resp, health_resp, health_s = asyncio.run(_run())
    assert slow_resp.status_code == 200, slow_resp.text
    assert health_resp.status_code == 200
    assert health_s < 1.0, f"GET /health bloccato da voice-recall lento: {health_s:.2f}s"


def test_2_6_webhook_lento_3s_non_blocca_health(tmp_path, monkeypatch):
    monkeypatch.setenv("BILLING_WEBHOOK_SECRET", WEBHOOK_SECRET)
    app = create_app(str(tmp_path))

    from formazione_api.account import routes_commerciale

    def slow_elabora(*args, **kwargs):
        time.sleep(3.0)
        return {"idempotent": False, "ok": True}

    monkeypatch.setattr(routes_commerciale, "elabora_evento_webhook", slow_elabora)

    raw = json.dumps(
        {
            "event_type": "payment.completed",
            "event_id": "ev-26-slow",
            "transaction_id": "tx-26-slow",
            "user_id": str(uuid.uuid4()),
            "piano": "pro",
        }
    ).encode("utf-8")
    sig = firma_webhook(raw, WEBHOOK_SECRET)

    async def _run():
        return await _misura_health_in_parallelo(
            app,
            lambda c: c.post(
                "/billing/webhook",
                content=raw,
                headers={"Content-Type": "application/json", "X-Billing-Signature": sig},
            ),
        )

    slow_resp, health_resp, health_s = asyncio.run(_run())
    assert slow_resp.status_code == 200, slow_resp.text
    assert health_resp.status_code == 200
    assert health_s < 1.0, f"GET /health bloccato dal webhook lento: {health_s:.2f}s"
