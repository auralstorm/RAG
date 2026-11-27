"""PostgreSQL implementation of versioned ModelConfig persistence."""

from uuid import UUID

from app.modules.model_gateway.domain.contracts import ModelCapability, RegistryStatus
from app.modules.model_gateway.domain.model_registry import ModelConflict, ModelPage, RegisteredModel
from app.modules.model_gateway.infrastructure.postgres_registry import PostgresProviderRepository
from psycopg.errors import UniqueViolation
from psycopg.types.json import Jsonb

MODEL_JSON = """
jsonb_build_object(
    'schema_version', '1.0',
    'id', m.id,
    'provider_id', m.provider_id,
    'config_version', m.config_version,
    'vendor_model_key', m.vendor_model_key,
    'display_name', m.display_name,
    'status', m.status,
    'capabilities', m.capabilities,
    'tokenizer_version', m.tokenizer_version,
    'max_input_tokens', m.max_input_tokens,
    'context_window', m.context_window,
    'max_output_tokens', m.max_output_tokens,
    'embedding_dimension', m.embedding_dimension,
    'max_batch_size', m.max_batch_size,
    'rpm_limit', m.rpm_limit,
    'tpm_limit', m.tpm_limit,
    'max_concurrency', m.max_concurrency,
    'is_default', m.is_default,
    'weight', m.weight,
    'created_at', m.created_at,
    'updated_at', m.updated_at
)
"""


class PostgresModelRegistryRepository(PostgresProviderRepository):
    async def models(
        self,
        *,
        provider_id: UUID | None,
        page: int,
        page_size: int,
        name: str | None,
        status: RegistryStatus | None,
        capability: ModelCapability | None,
    ) -> ModelPage:
        filters = "WHERE m.deleted_at IS NULL AND (%s::uuid IS NULL OR m.provider_id=%s) "
        filters += "AND (%s::text IS NULL OR position(lower(%s) in lower(m.display_name)) > 0) "
        filters += "AND (%s::text IS NULL OR m.status=%s) AND (%s::text IS NULL OR %s=ANY(m.capabilities))"
        arguments = (
            provider_id,
            provider_id,
            name,
            name,
            status.value if status else None,
            status.value if status else None,
            capability.value if capability else None,
            capability.value if capability else None,
        )
        cursor = await self.connection.execute(
            f"""WITH filtered AS MATERIALIZED (SELECT m.* FROM models m {filters}),
            page AS (
                SELECT {MODEL_JSON} AS item,m.created_at,m.id FROM filtered m
                ORDER BY m.created_at DESC,m.id LIMIT %s OFFSET %s
            )
            SELECT (SELECT count(*) FROM filtered),
                COALESCE((SELECT jsonb_agg(item ORDER BY created_at DESC,id) FROM page),'[]'::jsonb)
            """,
            (*arguments, page_size, (page - 1) * page_size),
        )
        row = await cursor.fetchone()
        assert row is not None
        return ModelPage(tuple(RegisteredModel.model_validate(item) for item in row[1]), int(row[0]))

    async def model(self, model_id: UUID, *, lock: bool = False) -> RegisteredModel | None:
        cursor = await self.connection.execute(
            f"SELECT {MODEL_JSON} FROM models m WHERE m.id=%s AND m.deleted_at IS NULL"
            + (" FOR UPDATE OF m" if lock else ""),
            (model_id,),
        )
        row = await cursor.fetchone()
        return RegisteredModel.model_validate(row[0]) if row else None

    async def has_active_default(self) -> bool:
        cursor = await self.connection.execute(
            "SELECT EXISTS(SELECT 1 FROM models WHERE is_default AND status='ACTIVE' AND deleted_at IS NULL)"
        )
        row = await cursor.fetchone()
        assert row is not None
        return bool(row[0])

    async def create_model(self, model: RegisteredModel) -> None:
        try:
            await self._insert_model(model)
        except UniqueViolation as error:
            if error.diag.constraint_name in {"uq_models_provider_vendor_key", "uq_models_active_default"}:
                raise ModelConflict() from None
            raise

    async def update_model(self, model: RegisteredModel) -> None:
        try:
            await self._insert_model(model, update=True)
        except UniqueViolation as error:
            if error.diag.constraint_name in {"uq_models_provider_vendor_key", "uq_models_active_default"}:
                raise ModelConflict() from None
            raise

    async def archive_model(self, model: RegisteredModel) -> None:
        try:
            await self._insert_model(model, update=True)
            await self.connection.execute("UPDATE models SET deleted_at=clock_timestamp() WHERE id=%s", (model.id,))
        except UniqueViolation as error:
            if error.diag.constraint_name in {"uq_models_provider_vendor_key", "uq_models_active_default"}:
                raise ModelConflict() from None
            raise

    async def _insert_model(self, model: RegisteredModel, *, update: bool = False) -> None:
        if update:
            await self.connection.execute(
                "UPDATE models SET provider_id=%s,vendor_model_key=%s,display_name=%s,status=%s,capabilities=%s,"
                "tokenizer_version=%s,max_input_tokens=%s,context_window=%s,max_output_tokens=%s,"
                "embedding_dimension=%s,max_batch_size=%s,rpm_limit=%s,tpm_limit=%s,max_concurrency=%s,"
                "is_default=%s,weight=%s,config_version=%s,updated_at=%s WHERE id=%s AND deleted_at IS NULL",
                self._values(model, include_id=False),
            )
        else:
            await self.connection.execute(
                "INSERT INTO models(id,provider_id,vendor_model_key,display_name,status,capabilities,tokenizer_version,"
                "max_input_tokens,context_window,max_output_tokens,embedding_dimension,max_batch_size,rpm_limit,tpm_limit,"
                "max_concurrency,is_default,weight,config_version,created_at,updated_at) "
                "VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                self._values(model, include_id=True),
            )
        await self.connection.execute(
            "INSERT INTO model_config_versions(model_id,config_version,configuration) VALUES(%s,%s,%s)",
            (model.id, model.config_version, Jsonb(model.model_dump(mode="json"))),
        )

    @staticmethod
    def _values(model: RegisteredModel, *, include_id: bool) -> tuple[object, ...]:
        values: tuple[object, ...] = (
            model.provider_id,
            model.vendor_model_key,
            model.display_name,
            model.status.value,
            sorted(item.value for item in model.capabilities),
            model.tokenizer_version,
            model.max_input_tokens,
            model.context_window,
            model.max_output_tokens,
            model.embedding_dimension,
            model.max_batch_size,
            model.rpm_limit,
            model.tpm_limit,
            model.max_concurrency,
            model.is_default,
            model.weight,
            model.config_version,
        )
        return (
            (
                model.id,
                *values,
                model.created_at,
                model.updated_at,
            )
            if include_id
            else (*values, model.updated_at, model.id)
        )
