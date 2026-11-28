"""PostgreSQL persistence for Knowledge Base metadata and model bindings."""

from uuid import UUID, uuid4

from app.adapters.rbac import PostgresRbacRepository
from app.modules.iam.domain.rbac import RbacConflict
from app.modules.knowledge_base.domain.contracts import KnowledgeBase, KnowledgeBaseStatus
from app.modules.knowledge_base.domain.repository import (
    EmbeddingModel,
    KnowledgeBasePage,
    KnowledgeBaseRecord,
    KnowledgeBaseUnavailable,
)

KB_JSON = """
jsonb_build_object(
    'schema_version','1.0','id',kb.id,'name',kb.name,'description',kb.description,
    'status',kb.status,
    'embedding',jsonb_build_object('schema_version','1.0','embedding_model_id',kb.embedding_model_id,
        'config_version',kb.embedding_config_version,'dimensions',kb.embedding_dimensions),
    'active_index_version_id',kb.active_index_version_id,'created_by',kb.created_by,
    'created_at',kb.created_at,'updated_at',kb.updated_at,'deleted_at',kb.deleted_at
)
"""


class PostgresKnowledgeBaseRepository(PostgresRbacRepository):
    """Keep ownership, status and visibility predicates in PostgreSQL queries."""

    async def knowledge_bases(
        self,
        *,
        visible_ids: tuple[UUID, ...] | None,
        page: int,
        page_size: int,
        name: str | None,
        status: KnowledgeBaseStatus | None,
    ) -> KnowledgeBasePage:
        filters = "WHERE (%s::uuid[] IS NULL OR kb.id=ANY(%s::uuid[])) "
        filters += "AND (%s::text IS NULL OR position(lower(%s) in lower(kb.name)) > 0) "
        filters += "AND (%s::text IS NULL OR kb.status=%s)"
        values = (
            list(visible_ids) if visible_ids is not None else None,
            list(visible_ids) if visible_ids is not None else None,
            name,
            name,
            status.value if status is not None else None,
            status.value if status is not None else None,
        )
        cursor = await self.connection.execute(
            f"""WITH filtered AS MATERIALIZED (
                    SELECT kb.*,m.display_name AS embedding_model_name FROM knowledge_bases kb
                    JOIN models m ON m.id=kb.embedding_model_id {filters}
                ), page AS (
                    SELECT {KB_JSON} AS item,kb.embedding_model_name,kb.updated_at,kb.id FROM filtered kb
                    ORDER BY kb.updated_at DESC,kb.id LIMIT %s OFFSET %s
                )
                SELECT (SELECT count(*) FROM filtered),
                    COALESCE((SELECT jsonb_agg(jsonb_build_object('kb',item,'model_name',embedding_model_name)
                        ORDER BY updated_at DESC,id) FROM page),'[]'::jsonb)
            """,
            (*values, page_size, (page - 1) * page_size),
        )
        row = await cursor.fetchone()
        if row is None:
            raise KnowledgeBaseUnavailable()
        return KnowledgeBasePage(
            tuple(
                KnowledgeBaseRecord(
                    knowledge_base=KnowledgeBase.model_validate(item["kb"]),
                    embedding_model_name=str(item["model_name"]),
                )
                for item in row[1]
            ),
            int(row[0]),
        )

    async def knowledge_base(self, kb_id: UUID, *, lock: bool = False) -> KnowledgeBaseRecord | None:
        cursor = await self.connection.execute(
            f"""SELECT {KB_JSON},m.display_name FROM knowledge_bases kb
                JOIN models m ON m.id=kb.embedding_model_id
                WHERE kb.id=%s"""
            + (" FOR UPDATE OF kb" if lock else ""),
            (kb_id,),
        )
        row = await cursor.fetchone()
        return (
            KnowledgeBaseRecord(
                knowledge_base=KnowledgeBase.model_validate(row[0]),
                embedding_model_name=str(row[1]),
            )
            if row is not None
            else None
        )

    async def embedding_models(self) -> tuple[EmbeddingModel, ...]:
        cursor = await self.connection.execute(
            "SELECT m.id,m.display_name,m.config_version,m.embedding_dimension FROM models m "
            "JOIN providers p ON p.id=m.provider_id "
            "WHERE m.deleted_at IS NULL AND m.status='ACTIVE' AND p.deleted_at IS NULL AND p.status='ACTIVE' "
            "AND 'embedding'=ANY(m.capabilities) AND m.embedding_dimension IS NOT NULL "
            "ORDER BY m.display_name,m.id"
        )
        rows = await cursor.fetchall()
        return tuple(EmbeddingModel(UUID(str(row[0])), str(row[1]), str(row[2]), int(row[3])) for row in rows)

    async def embedding_model(self, model_id: UUID, *, lock: bool = False) -> EmbeddingModel | None:
        cursor = await self.connection.execute(
            "SELECT m.id,m.display_name,m.config_version,m.embedding_dimension FROM models m "
            "JOIN providers p ON p.id=m.provider_id "
            "WHERE m.id=%s AND m.deleted_at IS NULL AND m.status='ACTIVE' AND p.deleted_at IS NULL "
            "AND p.status='ACTIVE' AND 'embedding'=ANY(m.capabilities) AND m.embedding_dimension IS NOT NULL"
            + (" FOR UPDATE OF m,p" if lock else ""),
            (model_id,),
        )
        row = await cursor.fetchone()
        return EmbeddingModel(UUID(str(row[0])), str(row[1]), str(row[2]), int(row[3])) if row is not None else None

    async def create_knowledge_base(self, record: KnowledgeBaseRecord) -> None:
        kb = record.knowledge_base
        await self.connection.execute(
            "INSERT INTO knowledge_bases(id,name,description,status,embedding_model_id,embedding_config_version,"
            "embedding_dimensions,active_index_version_id,created_by,created_at,updated_at,deleted_at) "
            "VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            self._values(record),
        )
        role = await self.connection.execute("SELECT id FROM roles WHERE code='SUPER_ADMIN' AND deleted_at IS NULL")
        rows = await role.fetchall()
        if not rows:
            raise RbacConflict()
        await self.connection.execute(
            "INSERT INTO kb_resource_grants(id,kb_id,purpose,principal_type,principal_id,permission) "
            "VALUES(%s,%s,'admin','ROLE',%s,'MANAGE')",
            (uuid4(), kb.id, rows[0][0]),
        )

    async def update_knowledge_base(self, record: KnowledgeBaseRecord) -> None:
        await self.connection.execute(
            "UPDATE knowledge_bases SET name=%s,description=%s,status=%s,embedding_model_id=%s,"
            "embedding_config_version=%s,embedding_dimensions=%s,active_index_version_id=%s,"
            "created_by=%s,created_at=%s,updated_at=%s,deleted_at=%s WHERE id=%s",
            (*self._values(record)[1:], record.knowledge_base.id),
        )

    @staticmethod
    def _values(record: KnowledgeBaseRecord) -> tuple[object, ...]:
        kb = record.knowledge_base
        return (
            kb.id,
            kb.name,
            kb.description,
            kb.status.value,
            kb.embedding.embedding_model_id,
            kb.embedding.config_version,
            kb.embedding.dimensions,
            kb.active_index_version_id,
            kb.created_by,
            kb.created_at,
            kb.updated_at,
            kb.deleted_at,
        )
