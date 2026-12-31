"""Test backend D3: allineamento domande eleggibili tra /account/courses e /duels + completamento 2 partecipanti."""
from __future__ import annotations

import time
import uuid

from fastapi.testclient import TestClient
import jwt

from formazione_api.account.corsi import salva_corso_utente
from formazione_api.account.db import db_transaction, open_db, resolve_db_path
from formazione_api.main import create_app

SUPABASE_URL = "https://medulla-d3.supabase.co"
JWT_SECRET = "segreto_jwt_d3_duelli_eleggibili!!"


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
            "is_anonymous": False,
        },
        JWT_SECRET,
        algorithm="HS256",
    )


def _corso_misto(n_single: int) -> dict:
    questions = [
        {
            "id": f"q-s-{i}",
            "moduleId": "module-1",
            "lessonId": "lesson-1",
            "kind": "single",
            "prompt": f"Domanda singola eleggibile {i}?",
            "options": [
                {"id": "option-0", "text": "Risposta corretta"},
                {"id": "option-1", "text": "Risposta errata"},
            ],
            "correctOptionId": "option-0",
            "explanation": f"Spiegazione {i}.",
            "sourceRefs": ["p1"],
        }
        for i in range(1, n_single + 1)
    ]
    # Aggiunge 3 domande NON eleggibili al duello (truefalse, multiple, matching)
    questions.extend([
        {
            "id": "q-tf",
            "moduleId": "module-1",
            "lessonId": "lesson-1",
            "kind": "truefalse",
            "prompt": "Affermazione vera.",
            "options": [{"id": "option-0", "text": "Vero"}, {"id": "option-1", "text": "Falso"}],
            "correctOptionId": "option-0",
            "explanation": "Vero.",
            "sourceRefs": ["p1"],
        },
        {
            "id": "q-mul",
            "moduleId": "module-1",
            "lessonId": "lesson-1",
            "kind": "multiple",
            "prompt": "Scelta multipla?",
            "options": [
                {"id": "option-0", "text": "A"},
                {"id": "option-1", "text": "B"},
                {"id": "option-2", "text": "C"},
                {"id": "option-3", "text": "D"},
            ],
            "correctOptionIds": ["option-0", "option-1"],
            "explanation": "A e B.",
            "sourceRefs": ["p1"],
        },
        {
            "id": "q-mat",
            "moduleId": "module-1",
            "lessonId": "lesson-1",
            "kind": "matching",
            "prompt": "Abbina.",
            "options": [{"id": "option-0", "text": "D1"}, {"id": "option-1", "text": "D2"}, {"id": "option-2", "text": "D3"}],
            "pairs": [
                {"id": "pair-0", "left": "T1", "rightOptionId": "option-0"},
                {"id": "pair-1", "left": "T2", "rightOptionId": "option-1"},
                {"id": "pair-2", "left": "T3", "rightOptionId": "option-2"},
            ],
            "explanation": "Abbinamenti.",
            "sourceRefs": ["p1"],
        },
    ])
    return {
        "schemaVersion": 1,
        "id": str(uuid.uuid4()),
        "version": 1,
        "title": f"Corso con {n_single} eleggibili",
        "description": "Corso test",
        "objectives": ["Obiettivo"],
        "sources": [{"id": "p1", "documentId": "doc1", "page": 1, "label": "P1", "excerpt": "Testo"}],
        "modules": [{"id": "module-1", "title": "M1", "lessons": [{"id": "lesson-1", "title": "L1", "slides": [{"id": "s1", "heading": "H1", "body": "Contenuto reale", "highlight": "", "sourceRefs": ["p1"]}], "questionIds": [q["id"] for q in questions]}], "exam": None}],
        "questions": questions,
    }


def _setup(tmp_path, monkeypatch):
    monkeypatch.setenv("AUTH_REQUIRED", "true")
    monkeypatch.setenv("SUPABASE_URL", SUPABASE_URL)
    monkeypatch.setenv("SUPABASE_JWT_SECRET", JWT_SECRET)
    app = create_app(str(tmp_path))
    return app, TestClient(app)


def _set_plan(tmp_path, uid: str, plan: str):
    conn = open_db(resolve_db_path(tmp_path))
    with db_transaction(conn):
        conn.execute("UPDATE utenti SET piano = ? WHERE user_id = ?", (plan, uid))
    conn.close()


def test_d3_differenza_totali_ed_eleggibili_e_ciclo_completo_due_partecipanti(tmp_path, monkeypatch):
    app, client = _setup(tmp_path, monkeypatch)
    u_ultra = str(uuid.uuid4())
    u_base = str(uuid.uuid4())
    h_ultra = {"Authorization": f"Bearer {_jwt(u_ultra, 'ultra@medulla.test')}"}
    h_base = {"Authorization": f"Bearer {_jwt(u_base, 'base@medulla.test')}"}

    assert client.get("/me", headers=h_ultra).status_code == 200
    assert client.get("/me", headers=h_base).status_code == 200
    _set_plan(tmp_path, u_ultra, "ultra")

    user_store = app.state.store.per_utente(u_ultra)
    ext_4 = "1" * 32
    ext_5 = "2" * 32
    user_store.save(ext_4, "course.json", {"id": ext_4, "status": "published", "course": _corso_misto(4)})
    user_store.save(ext_5, "course.json", {"id": ext_5, "status": "published", "course": _corso_misto(5)})
    salva_corso_utente(tmp_path, u_ultra, ext_4, "ultra", tipo="corso")
    salva_corso_utente(tmp_path, u_ultra, ext_5, "ultra", tipo="corso")

    # 1) /account/courses espone sia questionsCount (totali) sia duelEligibleQuestionsCount (eleggibili)
    courses = {c["extractionId"]: c for c in client.get("/account/courses", headers=h_ultra).json()["courses"]}
    assert courses[ext_4]["questionsCount"] == 7
    assert courses[ext_4]["duelEligibleQuestionsCount"] == 4
    assert courses[ext_5]["questionsCount"] == 8
    assert courses[ext_5]["duelEligibleQuestionsCount"] == 5

    # 2) Corso con 4 eleggibili: server rifiuta autorevolmente con 409 DUEL_NOT_ENOUGH_QUESTIONS
    r_fail = client.post("/duels", json={"extraction_id": ext_4, "n_domande": 5}, headers=h_ultra)
    assert r_fail.status_code == 409
    assert r_fail.json()["detail"]["code"] == "DUEL_NOT_ENOUGH_QUESTIONS"
    assert r_fail.json()["detail"]["eleggibili"] == 4

    # 3) Corso con 5 eleggibili: creazione consentita -> codice invito -> 2° account entra -> entrambi completano
    r_ok = client.post("/duels", json={"extraction_id": ext_5, "n_domande": 5}, headers=h_ultra)
    assert r_ok.status_code == 201, r_ok.text
    duello_id = r_ok.json()["duello_id"]
    codice = r_ok.json()["codice_invito"]

    # Secondo account (Base) legge anteprima e accetta tramite codice
    assert client.get(f"/duels/invite/{codice}", headers=h_base).status_code == 200
    assert client.post(f"/duels/{duello_id}/accept", json={"codice_invito": codice}, headers=h_base).status_code == 200

    # Entrambi avviano e consegnano
    start_u = client.post(f"/duels/{duello_id}/start", headers=h_ultra).json()
    start_b = client.post(f"/duels/{duello_id}/start", headers=h_base).json()
    assert len(start_u["domande"]) == 5 and len(start_b["domande"]) == 5

    risposte_u = [{"domanda_id": q["domanda_id"], "scelta": 0, "ms": 1200} for q in start_u["domande"]]
    risposte_b = [{"domanda_id": q["domanda_id"], "scelta": (0 if i < 3 else 1), "ms": 1500} for i, q in enumerate(start_b["domande"])]

    sub_u = client.post(f"/duels/{duello_id}/submit", json={"risposte": risposte_u}, headers=h_ultra)
    assert sub_u.status_code == 200 and sub_u.json()["duello_chiuso"] is False
    # Doppio submit dello stesso partecipante bloccato (nessuna duplicazione)
    assert client.post(f"/duels/{duello_id}/submit", json={"risposte": risposte_u}, headers=h_ultra).status_code == 409

    sub_b = client.post(f"/duels/{duello_id}/submit", json={"risposte": risposte_b}, headers=h_base)
    assert sub_b.status_code == 200 and sub_b.json()["duello_chiuso"] is True

    # Risultato e storico coerenti per entrambi senza duplicazioni
    res_u = client.get(f"/duels/{duello_id}/result", headers=h_ultra).json()
    res_b = client.get(f"/duels/{duello_id}/result", headers=h_base).json()
    assert res_u["stato"] == "completato" and res_b["stato"] == "completato"
    assert res_u["esito"]["vincitore_id"] == u_ultra
    assert res_b["esito"]["vincitore_id"] == u_ultra
    assert res_u["esito"]["punteggi"][u_ultra]["corrette"] == 5
    assert res_u["esito"]["punteggi"][u_base]["corrette"] == 3

    list_u = client.get("/duels", headers=h_ultra).json()["duelli"]
    list_b = client.get("/duels", headers=h_base).json()["duelli"]
    assert len(list_u) == 1 and list_u[0]["stato"] == "completato"
    assert len(list_b) == 1 and list_b[0]["stato"] == "completato"
