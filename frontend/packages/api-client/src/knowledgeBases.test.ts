// @vitest-environment node
import { expect, it, vi } from 'vitest';

import {
  createApiClient,
  type DocumentAdminView,
  type GrantView,
  type KnowledgeBaseAdminView,
} from './index';

const kb: KnowledgeBaseAdminView = {
  schema_version: '1.0',
  id: '00000000-0000-4000-8000-000000000001',
  name: '产品资料',
  description: '仅供授权用户检索',
  status: 'ACTIVE',
  embedding: {
    schema_version: '1.0',
    embedding_model_id: '00000000-0000-4000-8000-000000000002',
    config_version: '00000000-0000-4000-8000-000000000003',
    dimensions: 1024,
  },
  embedding_model_name: 'text-embedding-v3',
  active_index_version_id: null,
  created_by: '00000000-0000-4000-8000-000000000004',
  created_at: '2026-11-27T00:00:00Z',
  updated_at: '2026-11-27T00:00:00Z',
  deleted_at: null,
};

const document: DocumentAdminView = {
  document: {
    schema_version: '1.0',
    id: '00000000-0000-4000-8000-000000000010',
    kb_id: kb.id,
    title: 'guide.md',
    source_type: 'UPLOAD',
    current_version: 1,
    status: 'ACTIVE',
    acl_policy_id: null,
    created_by: '00000000-0000-4000-8000-000000000004',
    created_at: '2026-11-27T00:00:00Z',
    updated_at: '2026-11-27T00:00:00Z',
    deleted_at: null,
  },
  version: {
    schema_version: '1.0',
    document_version_id: '00000000-0000-4000-8000-000000000011',
    document_id: '00000000-0000-4000-8000-000000000010',
    kb_id: kb.id,
    document_version: 1,
    status: 'PARSING',
    mime_type: 'text/markdown',
    file_size: 24,
    file_hash: 'a'.repeat(64),
    pipeline_version: 'pipeline-v1',
    parser_name: null,
    parser_version: null,
    chunking_config_version: null,
    created_at: '2026-11-27T00:00:00Z',
    updated_at: '2026-11-27T00:00:00Z',
    published_at: null,
  },
  ingestion_job: {
    schema_version: '1.0',
    document_version_id: '00000000-0000-4000-8000-000000000011',
    document_id: '00000000-0000-4000-8000-000000000010',
    kb_id: kb.id,
    document_version: 1,
    id: '00000000-0000-4000-8000-000000000012',
    job_type: 'INGEST',
    pipeline_version: 'pipeline-v1',
    terminal_stage: 'PUBLISHING',
    status: 'RUNNING',
    stage: 'EMBEDDING',
    idempotency_key: 'b'.repeat(64),
    requester_subject_id: '00000000-0000-4000-8000-000000000004',
    trace_id: 'c'.repeat(32),
    retry_count: 0,
    max_retries: 3,
    progress: { schema_version: '1.0', completed_units: 1, total_units: 2 },
    failure: null,
    created_at: '2026-11-27T00:00:00Z',
    updated_at: '2026-11-27T00:00:01Z',
    started_at: '2026-11-27T00:00:01Z',
    finished_at: null,
  },
  security_scan_status: 'NOT_CONFIGURED',
};

function json(payload: unknown, status = 200) {
  return new Response(JSON.stringify(payload), { status });
}

it('validates Knowledge Base pages and Embedding options', async () => {
  const fetcher = vi
    .fn<typeof fetch>()
    .mockResolvedValueOnce(
      json({ items: [kb], total: 1, page: 1, page_size: 20 }),
    )
    .mockResolvedValueOnce(
      json({
        items: [
          {
            id: kb.embedding.embedding_model_id,
            display_name: 'text-embedding-v3',
            dimensions: 1024,
          },
        ],
      }),
    );
  const client = createApiClient('https://api.example/backend/', fetcher);
  await expect(
    client.knowledgeBases.list({ page: 1, page_size: 20, name: '产品' }),
  ).resolves.toMatchObject({ total: 1, items: [{ name: '产品资料' }] });
  expect(fetcher.mock.calls[0]?.[0]?.toString()).toContain(
    '/backend/api/v1/admin/knowledge-bases?page=1&page_size=20&name=',
  );
  await expect(client.knowledgeBases.embeddingModels()).resolves.toEqual([
    {
      id: kb.embedding.embedding_model_id,
      display_name: 'text-embedding-v3',
      dimensions: 1024,
    },
  ]);

  fetcher.mockResolvedValueOnce(
    json({
      items: [
        { ...kb, owner_subject_id: '00000000-0000-4000-8000-000000000005' },
      ],
      total: 1,
      page: 1,
      page_size: 20,
    }),
  );
  await expect(
    client.knowledgeBases.list({ page: 1, page_size: 20 }),
  ).rejects.toThrow('Invalid Knowledge Base list response');
});

it('uses fresh CSRF and concurrency facts for Knowledge Base writes', async () => {
  const fetcher = vi
    .fn<typeof fetch>()
    .mockResolvedValueOnce(json({ csrf_token: 'a'.repeat(64) }))
    .mockResolvedValueOnce(json(kb, 201))
    .mockResolvedValueOnce(json({ csrf_token: 'b'.repeat(64) }))
    .mockResolvedValueOnce(new Response(null, { status: 204 }));
  const client = createApiClient('https://api.example/backend/', fetcher);
  await expect(
    client.knowledgeBases.create({
      expected_policy_version: 'rbac-v1:1',
      confirm: true,
      name: kb.name,
      description: kb.description,
      embedding_model_id: kb.embedding.embedding_model_id,
    }),
  ).resolves.toEqual(kb);
  await client.knowledgeBases.delete(kb.id, {
    expected_policy_version: 'rbac-v1:1',
    expected_updated_at: kb.updated_at,
    confirm: true,
  });
  expect(fetcher.mock.calls[1]?.[1]?.method).toBe('POST');
  expect(fetcher.mock.calls[3]?.[1]?.method).toBe('DELETE');
  expect(fetcher.mock.calls[3]?.[0]?.toString()).toContain(
    `/admin/knowledge-bases/${kb.id}`,
  );
  expect(fetcher.mock.calls[3]?.[1]?.body).toBe(
    JSON.stringify({
      expected_policy_version: 'rbac-v1:1',
      expected_updated_at: kb.updated_at,
      confirm: true,
    }),
  );
  expect(
    new Headers(fetcher.mock.calls[3]?.[1]?.headers).get('X-CSRF-Token'),
  ).toBe('b'.repeat(64));
});

it('accepts current ingestion stages and statuses in the document list contract', async () => {
  const fetcher = vi
    .fn<typeof fetch>()
    .mockResolvedValueOnce(
      json({ items: [document], total: 1, page: 1, page_size: 20 }),
    );
  const client = createApiClient('https://api.example/backend/', fetcher);

  await expect(
    client.documents.list(kb.id, { page: 1, page_size: 20 }),
  ).resolves.toMatchObject({
    items: [
      {
        ingestion_job: { status: 'RUNNING', stage: 'EMBEDDING' },
      },
    ],
  });

  fetcher.mockResolvedValueOnce(
    json({
      items: [
        {
          ...document,
          ingestion_job: { ...document.ingestion_job, stage: 'UNKNOWN' },
        },
      ],
      total: 1,
      page: 1,
      page_size: 20,
    }),
  );
  await expect(
    client.documents.list(kb.id, { page: 1, page_size: 20 }),
  ).rejects.toThrow('Invalid document list response');
});

it('loads a single ingestion status without exposing broker identifiers', async () => {
  const fetcher = vi
    .fn<typeof fetch>()
    .mockResolvedValueOnce(json(document.ingestion_job));
  const client = createApiClient('https://api.example/backend/', fetcher);

  await expect(
    client.documents.getJob(kb.id, document.ingestion_job.id),
  ).resolves.toEqual(document.ingestion_job);
  expect(fetcher.mock.calls[0]?.[0]?.toString()).toContain(
    `/backend/api/v1/admin/knowledge-bases/${kb.id}/ingestion-jobs/${document.ingestion_job.id}`,
  );
  expect(fetcher.mock.calls[0]?.[1]?.method).toBeUndefined();
  expect(fetcher.mock.calls[0]?.[0]?.toString()).not.toContain('celery');
});

it('starts a multipart upload with a Unicode title and fresh CSRF', async () => {
  const fetcher = vi
    .fn<typeof fetch>()
    .mockResolvedValueOnce(json({ csrf_token: 'd'.repeat(64) }))
    .mockResolvedValueOnce(
      json(
        {
          session: {
            id: '00000000-0000-4000-8000-000000000013',
            part_size_bytes: 5_242_880,
            expires_at: '2026-11-28T12:00:00Z',
            parts: [
              {
                part_number: 1,
                url: 'http://127.0.0.1:19000/enterprise-rag/upload?sig=1',
              },
            ],
          },
          item: null,
          duplicate: false,
        },
        201,
      ),
    )
    .mockResolvedValueOnce(
      new Response(null, { status: 200, headers: { ETag: '"part-etag"' } }),
    )
    .mockResolvedValueOnce(json({ csrf_token: '3'.repeat(64) }))
    .mockResolvedValueOnce(json({ item: document, duplicate: false }, 201));
  const client = createApiClient('https://api.example/backend/', fetcher);
  const file = new File(['# guide'], '员工手册.md', { type: 'text/markdown' });

  await expect(client.documents.upload(kb.id, file)).resolves.toEqual({
    item: document,
    duplicate: false,
  });

  expect(fetcher.mock.calls[1]?.[0]?.toString()).toContain(
    `/backend/api/v1/admin/knowledge-bases/${kb.id}/document-upload-sessions`,
  );
  const headers = new Headers(fetcher.mock.calls[1]?.[1]?.headers);
  expect(headers.get('Idempotency-Key')).toMatch(
    /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i,
  );
  expect(headers.get('X-CSRF-Token')).toBe('d'.repeat(64));
  expect(JSON.parse(String(fetcher.mock.calls[1]?.[1]?.body))).toMatchObject({
    title: file.name,
    mime_type: 'text/markdown',
    file_size: file.size,
    file_hash: expect.stringMatching(/^[0-9a-f]{64}$/),
  });
  expect(fetcher.mock.calls[2]?.[1]?.credentials).toBe('omit');
});

it('uploads a new document version with an expected-version precondition', async () => {
  const fetcher = vi
    .fn<typeof fetch>()
    .mockResolvedValueOnce(json({ csrf_token: 'e'.repeat(64) }))
    .mockResolvedValueOnce(
      json(
        {
          session: {
            id: '00000000-0000-4000-8000-000000000014',
            part_size_bytes: 5_242_880,
            expires_at: '2026-11-28T12:00:00Z',
            parts: [
              {
                part_number: 1,
                url: 'http://127.0.0.1:19000/enterprise-rag/upload?sig=1',
              },
            ],
          },
          item: null,
          duplicate: false,
        },
        201,
      ),
    )
    .mockResolvedValueOnce(
      new Response(null, { status: 200, headers: { ETag: '"part-etag"' } }),
    )
    .mockResolvedValueOnce(json({ csrf_token: '4'.repeat(64) }))
    .mockResolvedValueOnce(json({ item: document, duplicate: false }, 201));
  const client = createApiClient('https://api.example/backend/', fetcher);
  const file = new File(['# updated guide'], '员工手册.md', {
    type: 'text/markdown',
  });

  await expect(
    client.documents.uploadVersion(kb.id, document.document.id, 1, file),
  ).resolves.toEqual({ item: document, duplicate: false });

  expect(fetcher.mock.calls[1]?.[0]?.toString()).toContain(
    `/backend/api/v1/admin/knowledge-bases/${kb.id}/documents/${document.document.id}/versions/upload-sessions`,
  );
  const headers = new Headers(fetcher.mock.calls[1]?.[1]?.headers);
  expect(headers.get('X-Expected-Document-Version')).toBe('1');
  expect(headers.get('X-CSRF-Token')).toBe('e'.repeat(64));
  expect(fetcher.mock.calls[4]?.[0]?.toString()).toContain('/complete');
});

it('resumes a multipart upload and retries only the failed signed part', async () => {
  const signedUrl =
    'http://127.0.0.1:19000/enterprise-rag/upload?signature=first';
  const fetcher = vi
    .fn<typeof fetch>()
    .mockResolvedValueOnce(json({ csrf_token: 'f'.repeat(64) }))
    .mockResolvedValueOnce(
      json(
        {
          session: {
            id: '00000000-0000-4000-8000-000000000013',
            part_size_bytes: 5_242_880,
            expires_at: '2026-11-28T12:00:00Z',
            parts: [{ part_number: 1, url: signedUrl }],
          },
          item: null,
          duplicate: false,
        },
        201,
      ),
    )
    .mockResolvedValueOnce(new Response('temporary failure', { status: 503 }))
    .mockResolvedValueOnce(json({ csrf_token: '1'.repeat(64) }))
    .mockResolvedValueOnce(
      json({
        part_number: 1,
        url: 'http://127.0.0.1:19000/enterprise-rag/upload?signature=retry',
        expires_at: '2026-11-28T12:00:00Z',
      }),
    )
    .mockResolvedValueOnce(
      new Response(null, { status: 200, headers: { ETag: '"part-etag"' } }),
    )
    .mockResolvedValueOnce(json({ csrf_token: '2'.repeat(64) }))
    .mockResolvedValueOnce(json({ item: document, duplicate: false }, 201));
  const client = createApiClient('https://api.example/backend/', fetcher);
  const file = new File(['# multipart guide'], '员工手册.md', {
    type: 'text/markdown',
  });
  const progress = vi.fn();

  await expect(
    client.documents.upload(kb.id, file, undefined, progress),
  ).resolves.toEqual({ item: document, duplicate: false });

  const startHeaders = new Headers(fetcher.mock.calls[1]?.[1]?.headers);
  expect(startHeaders.get('Idempotency-Key')).toMatch(
    /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i,
  );
  expect(fetcher.mock.calls[2]?.[0]).toBe(signedUrl);
  expect(String(fetcher.mock.calls[5]?.[0])).toContain('signature=retry');
  expect(fetcher.mock.calls[5]?.[1]?.credentials).toBe('omit');
  expect(fetcher.mock.calls[7]?.[1]?.body).toBe(
    JSON.stringify({ parts: [{ part_number: 1, etag: 'part-etag' }] }),
  );
  expect(progress).toHaveBeenLastCalledWith(100);
});

it('skips parts the server confirms are already stored for the same upload key', async () => {
  const fetcher = vi
    .fn<typeof fetch>()
    .mockResolvedValueOnce(json({ csrf_token: 'a'.repeat(64) }))
    .mockResolvedValueOnce(
      json({
        session: {
          id: '00000000-0000-4000-8000-000000000015',
          part_size_bytes: 5_242_880,
          expires_at: '2026-11-28T12:00:00Z',
          parts: [
            {
              part_number: 1,
              url: 'http://127.0.0.1:19000/enterprise-rag/upload?sig=resume',
              uploaded_etag: '"stored-part-etag"',
            },
          ],
        },
        item: null,
        duplicate: false,
      }),
    )
    .mockResolvedValueOnce(json({ csrf_token: 'b'.repeat(64) }))
    .mockResolvedValueOnce(json({ item: document, duplicate: false }));
  const client = createApiClient('https://api.example/backend/', fetcher);
  const file = new File(['# resume'], 'resume.md', { type: 'text/markdown' });
  const progress = vi.fn();

  await expect(
    client.documents.upload(kb.id, file, undefined, progress),
  ).resolves.toEqual({ item: document, duplicate: false });

  expect(fetcher).toHaveBeenCalledTimes(4);
  expect(String(fetcher.mock.calls[3]?.[0])).toContain('/complete');
  expect(fetcher.mock.calls[3]?.[1]?.body).toBe(
    JSON.stringify({
      parts: [{ part_number: 1, etag: 'stored-part-etag' }],
    }),
  );
  expect(progress).toHaveBeenNthCalledWith(1, 99);
  expect(progress).toHaveBeenLastCalledWith(100);
});

it('rejects invalid document version timestamps before rendering them', async () => {
  const fetcher = vi.fn<typeof fetch>();
  const client = createApiClient('https://api.example/backend/', fetcher);
  for (const updatedAt of ['invalid-date', '2020-01-01T00:00:00Z']) {
    fetcher.mockResolvedValueOnce(
      json({
        items: [
          {
            ...document,
            version: { ...document.version, updated_at: updatedAt },
          },
        ],
        total: 1,
        page: 1,
        page_size: 20,
      }),
    );
    await expect(
      client.documents.list(kb.id, { page: 1, page_size: 20 }),
    ).rejects.toThrow('Invalid document list response');
  }
});

it('validates role and grant lists and sends ACL changes with CSRF', async () => {
  const role = {
    role: {
      schema_version: '1.0' as const,
      id: '00000000-0000-4000-8000-000000000006',
      code: 'KB_ADMIN',
      name: '知识库管理员',
      is_system: true,
      protected: true,
    },
    permission_codes: ['kb.read'],
  };
  const grant = {
    application: 'admin' as const,
    grant: {
      schema_version: '1.0' as const,
      id: '00000000-0000-4000-8000-000000000007',
      kb_id: kb.id,
      principal_type: 'ROLE' as const,
      principal_id: role.role.id,
      permission: 'READ' as const,
    },
  };
  const fetcher = vi
    .fn<typeof fetch>()
    .mockResolvedValueOnce(
      json({ items: [role], total: 1, page: 1, page_size: 100 }),
    )
    .mockResolvedValueOnce(
      json({ items: [grant], total: 1, page: 1, page_size: 100 }),
    )
    .mockResolvedValueOnce(json({ csrf_token: 'c'.repeat(64) }))
    .mockResolvedValueOnce(new Response(null, { status: 204 }));
  const client = createApiClient('https://api.example/backend/', fetcher);
  await expect(client.roles.list()).resolves.toEqual([role]);
  await expect(client.knowledgeAccess.grants(kb.id)).resolves.toEqual([grant]);
  await client.knowledgeAccess.put(kb.id, {
    expected_policy_version: 'rbac-v1:1',
    confirm: true,
    application: 'admin',
    principal_type: 'ROLE',
    principal_id: role.role.id,
    permission: 'READ',
  });
  expect(fetcher.mock.calls[3]?.[0]?.toString()).toContain(
    `/admin/kb-access/${kb.id}`,
  );
  expect(fetcher.mock.calls[3]?.[1]?.method).toBe('PUT');
});

it('sends department ACL batches with the current CSRF token', async () => {
  const fetcher = vi
    .fn<typeof fetch>()
    .mockResolvedValueOnce(json({ csrf_token: 'c'.repeat(64) }))
    .mockResolvedValueOnce(new Response(null, { status: 204 }));
  const client = createApiClient('https://api.example/backend/', fetcher);
  const payload = {
    expected_policy_version: 'rbac-v1:4',
    confirm: true as const,
    upsert: [
      {
        application: 'chat' as const,
        principal_type: 'DEPARTMENT' as const,
        principal_id: '00000000-0000-4000-8000-000000000006',
        permission: 'READ' as const,
      },
    ],
    revoke_ids: [],
  };

  await client.knowledgeAccess.batch(kb.id, payload);
  expect(fetcher.mock.calls[1]?.[0]?.toString()).toContain(
    `/admin/kb-access/${kb.id}/batch`,
  );
  expect(fetcher.mock.calls[1]?.[1]?.method).toBe('POST');
  expect(fetcher.mock.calls[1]?.[1]?.headers).toMatchObject({
    'X-CSRF-Token': 'c'.repeat(64),
  });
  expect(fetcher.mock.calls[1]?.[1]?.body).toBe(JSON.stringify(payload));
});

it('loads every ACL page before returning the role grant set', async () => {
  const baseGrant: GrantView = {
    application: 'admin',
    grant: {
      schema_version: '1.0',
      id: '00000000-0000-4000-8000-000000000007',
      kb_id: kb.id,
      principal_type: 'ROLE',
      principal_id: '00000000-0000-4000-8000-000000000006',
      permission: 'READ',
    },
  };
  const makeGrant = (index: number) => ({
    ...baseGrant,
    grant: {
      ...baseGrant.grant,
      id: `00000000-0000-4000-8000-${String(index).padStart(12, '0')}`,
    },
  });
  const firstPage = Array.from({ length: 100 }, (_, index) =>
    makeGrant(index + 1),
  );
  const lastGrant = makeGrant(101);
  const fetcher = vi
    .fn<typeof fetch>()
    .mockResolvedValueOnce(
      json({ items: firstPage, total: 101, page: 1, page_size: 100 }),
    )
    .mockResolvedValueOnce(
      json({ items: [lastGrant], total: 101, page: 2, page_size: 100 }),
    );
  const client = createApiClient('https://api.example/backend/', fetcher);

  await expect(client.knowledgeAccess.grants(kb.id)).resolves.toHaveLength(101);
  expect(fetcher).toHaveBeenCalledTimes(2);
  expect(fetcher.mock.calls[1]?.[0]?.toString()).toContain(
    `/admin/kb-access/${kb.id}?page=2&page_size=100`,
  );
});
