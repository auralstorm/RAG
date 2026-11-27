"""Serialize per-model admission across processes and durably settle content-free call facts."""

from datetime import timedelta
from uuid import UUID, uuid4

from app.adapters.postgres import postgres_transaction
from app.core.config import Settings
from app.modules.model_gateway.domain.contracts import ModelErrorCode, PreparedModelCall, model_request_hash
from app.modules.model_gateway.domain.runtime import (
    ModelCallCompletion,
    ModelCallRefusedError,
    ModelRuntimeUnavailable,
)
from psycopg import Error
from psycopg.errors import UniqueViolation
from psycopg.types.json import Jsonb


class PostgresModelCallJournal:
    """Rolling 60-second RPM and deadline-bounded concurrency leases.

    Model-row locks serialize admission with configuration writes. Provider-reported
    usage is recorded after execution and is never a token reservation or TPM limit.
    Finishing never refunds RPM or makes the request ID replayable.
    """

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    async def reserve(self, call: PreparedModelCall) -> UUID:
        if call.request_sha256 != model_request_hash(call.request):
            raise ModelCallRefusedError(ModelErrorCode.INVALID_REQUEST)
        reservation = uuid4()
        deadline = min(call.request.deadline_at, call.prepared_at + timedelta(seconds=call.timeout_seconds))
        try:
            async with postgres_transaction(self.settings) as connection:
                await connection.execute("SET LOCAL lock_timeout='5s'")
                await connection.execute("SET LOCAL statement_timeout='5s'")
                cursor = await connection.execute(
                    "SELECT config_version,status,deleted_at,rpm_limit,max_concurrency FROM models WHERE id=%s FOR UPDATE",
                    (call.model.id,),
                )
                model = await cursor.fetchone()
                if model is None or model[1] != "ACTIVE" or model[2] is not None:
                    raise ModelCallRefusedError(ModelErrorCode.MODEL_DISABLED)
                if model[0] != call.model.config_version:
                    raise ModelCallRefusedError(ModelErrorCode.CONFIG_MISMATCH)
                cursor = await connection.execute("SELECT clock_timestamp()")
                row = await cursor.fetchone()
                assert row is not None
                now = row[0]
                if deadline <= now:
                    raise ModelCallRefusedError(ModelErrorCode.DEADLINE_EXCEEDED)
                # After a crash an expired lease is an unknown outcome, never a safe retry.
                await connection.execute(
                    "UPDATE model_call_logs SET status='UNKNOWN',outcome_unknown=true,error_code='OUTCOME_UNKNOWN',"
                    "finished_at=%s,elapsed_ms=GREATEST(0,EXTRACT(epoch FROM (%s-started_at))*1000) "
                    "WHERE model_id=%s AND status='RUNNING' AND lease_expires_at<=%s",
                    (now, now, call.model.id, now),
                )
                cursor = await connection.execute(
                    "SELECT count(*) FILTER (WHERE started_at>%s-interval '60 seconds'),"
                    "count(*) FILTER (WHERE (status='RUNNING' OR outcome_unknown) AND lease_expires_at>%s) "
                    "FROM model_call_logs WHERE model_id=%s AND "
                    "(started_at>%s-interval '60 seconds' OR lease_expires_at>%s)",
                    (now, now, call.model.id, now, now),
                )
                usage = await cursor.fetchone()
                assert usage is not None
                rpm = model[3] or self.settings.model_default_rpm_limit
                concurrency = model[4] or self.settings.model_default_max_concurrency
                if usage[0] >= rpm or usage[1] >= concurrency:
                    raise ModelCallRefusedError(ModelErrorCode.RATE_LIMITED)
                await connection.execute(
                    "INSERT INTO model_call_logs(reservation_id,request_id,trace_id,model_id,config_version,"
                    "provider_id,provider_config_version,actor_ref,purpose,operation,request_sha256,reserved_tokens,admission_limits,"
                    "status,started_at,lease_expires_at) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'RUNNING',%s,%s)",
                    (
                        reservation,
                        call.request.request_id,
                        call.request.trace_id,
                        call.model.id,
                        call.model.config_version,
                        call.provider.id,
                        call.provider.config_version,
                        call.context.actor_ref,
                        call.context.purpose.value,
                        call.request.operation,
                        call.request_sha256,
                        None,
                        Jsonb({"rpm": rpm, "max_concurrency": concurrency, "window_seconds": 60}),
                        now,
                        deadline,
                    ),
                )
        except UniqueViolation:
            raise ModelCallRefusedError(ModelErrorCode.INVALID_REQUEST) from None
        except Error as error:
            raise ModelRuntimeUnavailable() from error
        return reservation

    async def finish(self, reservation_id: UUID, completion: ModelCallCompletion) -> None:
        try:
            async with postgres_transaction(self.settings) as connection:
                await connection.execute("SET LOCAL statement_timeout='5s'")
                cursor = await connection.execute(
                    "UPDATE model_call_logs SET status=%s,error_code=%s,outcome_unknown=%s,usage=%s,"
                    "finished_at=clock_timestamp(),elapsed_ms=GREATEST(0,EXTRACT(epoch FROM (clock_timestamp()-started_at))*1000) "
                    "WHERE reservation_id=%s AND status='RUNNING' RETURNING reservation_id",
                    (
                        completion.status,
                        completion.error_code.value if completion.error_code else None,
                        completion.outcome_unknown,
                        Jsonb(completion.usage.model_dump(mode="json")) if completion.usage else None,
                        reservation_id,
                    ),
                )
                if await cursor.fetchone() is None:
                    raise ModelRuntimeUnavailable()
        except Error as error:
            raise ModelRuntimeUnavailable() from error
