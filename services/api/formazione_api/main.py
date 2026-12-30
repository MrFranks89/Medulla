from contextlib import asynccontextmanager
import logging
import os
from pathlib import Path

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from . import ambiente
from .account.auth import utente_corrente
from .account.config import is_auth_required, valida_config_avvio
from .account.db import get_db_engine, inizializza_db, resolve_db_path
from .account.email_outbox_worker import EmailOutboxWorker
from .branch_quiz_routes import router as branch_quiz_router
from .editing_routes import router as editing_router
from .funzioni import router as funzioni_router
from .gamification_routes import router as gamification_router
from .generation_routes import router as generation_router
from .generation.jobs_routes import router as generation_jobs_router
from .impostazioni_routes import router as impostazioni_router
from .routes import public_router as health_router, router
from .routes_account import (
    public_router as public_account_router,
    router as account_router,
    self_delete_router as self_delete_account_router,
)
from .account.routes_referral import router as referral_router
from .account.routes_duelli import public_router as public_duelli_router, router as duelli_router
from .account.routes_commerciale import public_router as public_billing_router, router as commerciale_router
from .account.admin_courses_diag import router as admin_courses_diag_router
from .account.admin_dashboard import router as admin_dashboard_router
from .account.admin_email_status import router as admin_email_status_router
from .account.admin_storage_legacy import router as admin_storage_legacy_router
from .storage import Store
from .voice_recall_routes import router as voice_recall_router


def _configura_logging() -> None:
    """Assicura che i log di formazione_api (livello INFO+) siano visibili su console."""
    root = logging.getLogger()
    if not root.handlers:
        logging.basicConfig(
            level=logging.INFO,
            format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
        )
    logging.getLogger("formazione_api").setLevel(logging.INFO)


DEFAULT_CORS_ORIGINS = (
    'http://localhost:8081,http://localhost:8082,'
    'http://127.0.0.1:8081,http://127.0.0.1:8082'
)


def get_cors_origins() -> list[str]:
    """Legge le origini CORS ammesse da CORS_ORIGINS (o FORMAZIONE_CORS_ORIGINS), separate da virgole."""
    raw = os.environ.get('CORS_ORIGINS') or os.environ.get('FORMAZIONE_CORS_ORIGINS') or DEFAULT_CORS_ORIGINS
    return [o.strip() for o in raw.split(',') if o.strip()]


def get_api_host_port() -> tuple[str, int]:
    """Legge host e porta di avvio dell'API da API_HOST e API_PORT (predefiniti 127.0.0.1:8000)."""
    host = os.environ.get('API_HOST', '127.0.0.1').strip() or '127.0.0.1'
    raw_port = os.environ.get('API_PORT', '8000').strip() or '8000'
    return host, int(raw_port)


def _email_outbox_poll_interval() -> float:
    raw = os.environ.get('EMAIL_OUTBOX_POLL_INTERVAL_SECONDS', '15').strip()
    try:
        return max(0.05, min(300.0, float(raw)))
    except ValueError:
        return 15.0


def _email_outbox_worker_enabled() -> bool:
    raw = os.environ.get('EMAIL_OUTBOX_WORKER_ENABLED', 'true').strip().lower()
    return raw not in ('0', 'false', 'no', 'off')


def create_app(storage_dir=None):
    _configura_logging()
    # Prima di tutto il resto: fornitore, chiavi, modello e limiti di spesa vengono dal file .env
    # del server (ambiente.py), senza sovrascrivere le variabili già impostate nel processo.
    env_file = ambiente.percorso()
    ambiente.carica(env_file)
    valida_config_avvio()

    default_root = Path(__file__).resolve().parents[3] / 'var' / 'api'
    target_storage = storage_dir or os.environ.get('FORMAZIONE_DATA_DIR', default_root)

    @asynccontextmanager
    async def _lifespan(app_instance: FastAPI):
        worker: EmailOutboxWorker | None = None
        if _email_outbox_worker_enabled():
            worker = EmailOutboxWorker(
                target_storage,
                provider_getter=lambda: getattr(app_instance.state, 'email_provider', None),
                poll_interval=_email_outbox_poll_interval(),
            )
            app_instance.state.email_outbox_worker = worker
            worker.start()
        try:
            yield
        finally:
            if worker is not None:
                worker.stop(timeout=5.0)

    app = FastAPI(title='Medulla — API', version='0.1.0', lifespan=_lifespan)
    app.state.env_file = env_file
    # Se None, il worker e i flussi risolvono il provider corrente tramite create_email_provider() (mai falso 'sent').
    app.state.email_provider = None
    app.state.email_outbox_worker = None
    app.state.store = Store(target_storage)

    if is_auth_required() or get_db_engine() in ('mysql', 'postgres') or app.state.store.backend.is_remote:
        inizializza_db(resolve_db_path(target_storage))
        if is_auth_required():
            from .account.claim_local import avvisa_se_dati_legacy_non_reclamati
            avvisa_se_dati_legacy_non_reclamati(target_storage)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=get_cors_origins(),
        allow_methods=['GET', 'POST', 'PUT', 'PATCH', 'DELETE'],
        allow_headers=['Content-Type', 'Authorization', 'X-Device-Id'],
    )

    # Rotte pubbliche (nessuna dependency di autenticazione)
    app.include_router(health_router)
    app.include_router(public_account_router)
    app.include_router(public_duelli_router)
    app.include_router(public_billing_router)

    # Rotte protette (richiedono utente_corrente; con AUTH_REQUIRED=false restituisce UTENTE_LOCALE)
    auth_deps = [Depends(utente_corrente)]
    app.include_router(router, dependencies=auth_deps)
    app.include_router(generation_router, dependencies=auth_deps)
    app.include_router(generation_jobs_router, dependencies=auth_deps)
    app.include_router(editing_router, dependencies=auth_deps)
    app.include_router(impostazioni_router, dependencies=auth_deps)
    app.include_router(branch_quiz_router, dependencies=auth_deps)
    app.include_router(gamification_router, dependencies=auth_deps)
    app.include_router(funzioni_router, dependencies=auth_deps)
    app.include_router(voice_recall_router, dependencies=auth_deps)
    app.include_router(account_router, dependencies=auth_deps)
    app.include_router(self_delete_account_router)
    app.include_router(referral_router, dependencies=auth_deps)
    app.include_router(duelli_router, dependencies=auth_deps)
    app.include_router(commerciale_router, dependencies=auth_deps)
    app.include_router(admin_dashboard_router, dependencies=auth_deps)
    app.include_router(admin_courses_diag_router, dependencies=auth_deps)
    app.include_router(admin_email_status_router, dependencies=auth_deps)
    app.include_router(admin_storage_legacy_router, dependencies=auth_deps)
    return app


app = create_app()


if __name__ == '__main__':
    import uvicorn

    host, port = get_api_host_port()
    uvicorn.run('formazione_api.main:app', host=host, port=port)
