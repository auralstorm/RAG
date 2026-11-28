"""FastAPI application factory and ASGI entry point."""

import asyncio
import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.adapters.infrastructure import InfrastructureMonitor
from app.adapters.telemetry import OpenTelemetry
from app.api.errors import common_error_responses, install_error_handlers
from app.api.health import create_health_router
from app.api.middleware.failures import SafeFailureMiddleware
from app.api.middleware.request_context import RequestContextMiddleware
from app.api.v1.router import router as api_router
from app.core.auditing import create_audit_service
from app.core.authentication import create_iam_services
from app.core.config import Settings, load_settings
from app.core.conversations import create_conversation_service
from app.core.documents import create_document_service
from app.core.knowledge_base import create_knowledge_base_service
from app.core.model_gateway import create_model_gateway
from app.core.model_registry import create_model_registry
from app.core.provider_registry import create_provider_registry
from app.modules.audit.api.routes import create_audit_router
from app.modules.conversations.api.routes import create_conversation_router
from app.modules.documents.api.routes import create_document_router
from app.modules.iam.api.directory_routes import create_directory_router
from app.modules.iam.api.rbac_routes import create_rbac_router
from app.modules.iam.api.routes import create_auth_router
from app.modules.knowledge_base.api.routes import create_knowledge_base_router
from app.modules.model_gateway.api.model_routes import create_model_router
from app.modules.model_gateway.api.routes import create_provider_router


def create_app(settings: Settings | None = None, *, telemetry: OpenTelemetry | None = None) -> FastAPI:
    """Assemble the HTTP application from validated configuration."""
    configuration = settings if settings is not None else load_settings()
    observer = telemetry if telemetry is not None else OpenTelemetry(configuration)
    monitor = InfrastructureMonitor(configuration, observer)
    iam = create_iam_services(configuration)
    sessions, rbac = iam.sessions, iam.rbac
    conversations = create_conversation_service(configuration, rbac)
    providers, provider_calls = create_provider_registry(configuration, rbac)
    models = create_model_registry(configuration, rbac)
    gateway = create_model_gateway(configuration, models, provider_calls)
    knowledge_bases = create_knowledge_base_service(configuration, rbac)
    documents = create_document_service(configuration, rbac)

    async def sample_metrics() -> None:
        while True:
            try:
                await monitor.sample_metrics()
            except Exception:
                logging.getLogger(__name__).warning("telemetry_sampler_failed")
            await asyncio.sleep(configuration.telemetry_interval_seconds)

    @asynccontextmanager
    async def lifespan(_application: FastAPI) -> AsyncGenerator[None, None]:
        task: asyncio.Task[None] | None = None
        try:
            observer.start()
            await monitor.start()
            if configuration.telemetry_enabled:
                task = asyncio.create_task(sample_metrics())
            yield
        finally:
            if task is not None:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
            try:
                await monitor.close()
            finally:
                await observer.close()

    application = FastAPI(
        title=configuration.app_name, version="0.1.0", lifespan=lifespan, responses=common_error_responses()
    )
    application.state.provider_call_resolver = provider_calls
    application.state.model_gateway = gateway
    install_error_handlers(application)
    application.add_middleware(SafeFailureMiddleware)
    application.add_middleware(
        CORSMiddleware,
        allow_origins=configuration.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "Authorization", "Idempotency-Key", "traceparent", "X-CSRF-Token"],
        expose_headers=["X-Request-ID", "X-Trace-ID", "traceparent"],
    )
    application.add_middleware(RequestContextMiddleware, telemetry=observer)
    application.include_router(create_health_router(monitor.check))
    application.include_router(api_router)
    application.include_router(
        create_knowledge_base_router(
            knowledge_bases,
            {"chat": configuration.auth_chat_origins, "admin": configuration.auth_admin_origins},
        )
    )
    application.include_router(
        create_document_router(
            documents,
            {"chat": configuration.auth_chat_origins, "admin": configuration.auth_admin_origins},
        )
    )
    application.include_router(
        create_conversation_router(
            conversations,
            {"chat": configuration.auth_chat_origins, "admin": configuration.auth_admin_origins},
        )
    )
    application.include_router(
        create_auth_router(
            sessions,
            {"chat": configuration.auth_chat_origins, "admin": configuration.auth_admin_origins},
            secure_cookies=configuration.environment == "production",
            password_login=iam.password_login,
            password_login_mode=iam.password_login_mode,
        )
    )
    application.include_router(
        create_rbac_router(rbac, {"chat": configuration.auth_chat_origins, "admin": configuration.auth_admin_origins})
    )
    application.include_router(
        create_directory_router(
            iam.directory,
            {"chat": configuration.auth_chat_origins, "admin": configuration.auth_admin_origins},
        )
    )
    application.include_router(
        create_audit_router(
            create_audit_service(configuration, rbac),
            {"chat": configuration.auth_chat_origins, "admin": configuration.auth_admin_origins},
        )
    )
    application.include_router(
        create_provider_router(
            providers,
            {"chat": configuration.auth_chat_origins, "admin": configuration.auth_admin_origins},
        )
    )
    application.include_router(
        create_model_router(
            models,
            {"chat": configuration.auth_chat_origins, "admin": configuration.auth_admin_origins},
        )
    )
    return application


app = create_app()
