"""Check the fixed worker topology without contacting the broker at import time."""

from urllib.parse import quote

from app.core.config import Settings
from app.workers.celery_app import QUEUES, broker_url, create_celery_app
from pydantic import SecretStr


def test_broker_credentials_are_url_encoded_and_worker_queues_are_durable() -> None:
    settings = Settings(
        rabbitmq_host="rabbit.internal",
        rabbitmq_port=5672,
        rabbitmq_user="worker@enterprise",
        rabbitmq_password=SecretStr("p/a:ss?word"),
    )

    assert broker_url(settings) == (
        f"amqp://{quote('worker@enterprise', safe='')}:{quote('p/a:ss?word', safe='')}@rabbit.internal:5672//"
    )

    app = create_celery_app(settings)
    assert tuple(queue.name for queue in app.conf.task_queues) == QUEUES
    assert all(queue.durable for queue in app.conf.task_queues)
    assert app.conf.task_acks_late is True
    assert app.conf.task_reject_on_worker_lost is False
    assert app.conf.broker_transport_options["confirm_publish"] is True
    assert app.conf.task_serializer == "json"
    assert set(app.conf.beat_schedule) == {
        "dispatch-ingestion-outbox",
        "recover-expired-ingestion-leases",
    }
