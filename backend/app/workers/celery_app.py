"""Celery application configured for durable RabbitMQ task delivery."""

from urllib.parse import quote

from celery import Celery
from celery.schedules import schedule
from kombu import Exchange, Queue

from app.core.config import Settings, load_settings

QUEUES = ("ingestion", "evaluation", "cleanup")


def broker_url(settings: Settings) -> str:
    """Build an AMQP URL while safely escaping credentials and keeping them out of logs."""
    user = quote(settings.rabbitmq_user, safe="")
    password = quote(settings.rabbitmq_password.get_secret_value(), safe="")
    return f"amqp://{user}:{password}@{settings.rabbitmq_host}:{settings.rabbitmq_port}//"


def create_celery_app(settings: Settings) -> Celery:
    """Create an app whose queue declarations and retry behavior match the DB outbox."""
    app = Celery("enterprise_rag", broker=broker_url(settings), include=["app.workers.tasks"])
    exchange = Exchange("enterprise-rag", type="direct", durable=True)
    app.conf.update(
        accept_content=["json"],
        task_serializer="json",
        result_serializer="json",
        timezone="UTC",
        enable_utc=True,
        task_ignore_result=True,
        task_default_delivery_mode="persistent",
        task_default_exchange=exchange.name,
        task_default_exchange_type=exchange.type,
        task_default_queue="ingestion",
        task_default_routing_key="ingestion",
        task_queues=tuple(Queue(name, exchange=exchange, routing_key=name, durable=True) for name in QUEUES),
        task_routes={
            "app.workers.tasks.execute_ingestion_job": {"queue": "ingestion", "routing_key": "ingestion"},
            "app.workers.tasks.dispatch_due_outbox": {"queue": "ingestion", "routing_key": "ingestion"},
            "app.workers.tasks.recover_expired_jobs": {"queue": "ingestion", "routing_key": "ingestion"},
        },
        task_acks_late=True,
        task_acks_on_failure_or_timeout=False,
        # Database lease recovery avoids an unbounded RabbitMQ redelivery loop on worker crashes.
        task_reject_on_worker_lost=False,
        worker_prefetch_multiplier=1,
        worker_hijack_root_logger=False,
        broker_connection_retry_on_startup=True,
        broker_transport_options={"confirm_publish": True, "max_retries": 5},
        task_soft_time_limit=1800,
        task_time_limit=1860,
        beat_schedule={
            "dispatch-ingestion-outbox": {
                "task": "app.workers.tasks.dispatch_due_outbox",
                "schedule": schedule(5.0),
            },
            "recover-expired-ingestion-leases": {
                "task": "app.workers.tasks.recover_expired_jobs",
                "schedule": schedule(15.0),
            },
        },
    )
    return app


celery_app = create_celery_app(load_settings())
