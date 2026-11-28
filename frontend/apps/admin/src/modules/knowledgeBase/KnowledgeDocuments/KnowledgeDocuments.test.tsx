import '@testing-library/jest-dom/vitest';
import { QueryClientProvider } from '@tanstack/react-query';
import {
  act,
  fireEvent,
  render,
  screen,
  waitFor,
} from '@testing-library/react';
import { App as AntdApp, ConfigProvider } from 'antd';
import { type ReactNode } from 'react';
import { beforeEach, expect, it, vi } from 'vitest';

import { createAdminQueryClient } from '@admin/app/query';
import { SessionContext } from '@admin/app/session/session-context';
import type {
  DocumentAdminView,
  DocumentPageResponse,
  DocumentUploadResponse,
} from '@enterprise-rag/api-client';

const queryClient = createAdminQueryClient();

function QueryWrapper({ children }: { children: ReactNode }) {
  return (
    <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
  );
}

const { businessClient } = vi.hoisted(() => ({
  businessClient: {
    documents: { list: vi.fn(), upload: vi.fn(), uploadVersion: vi.fn() },
  },
}));

vi.mock('@admin/api/businessClient', () => ({ businessClient }));

import { KnowledgeDocuments } from './KnowledgeDocuments';

const document: DocumentAdminView = {
  document: {
    schema_version: '1.0',
    id: '00000000-0000-4000-8000-000000000010',
    kb_id: '00000000-0000-4000-8000-000000000001',
    title: '员工手册.md',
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
    kb_id: '00000000-0000-4000-8000-000000000001',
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
    kb_id: '00000000-0000-4000-8000-000000000001',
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
    progress: { schema_version: '1.0', completed_units: 0, total_units: null },
    failure: null,
    created_at: '2026-11-27T00:00:00Z',
    updated_at: '2026-11-27T00:00:01Z',
    started_at: '2026-11-27T00:00:01Z',
    finished_at: null,
  },
  security_scan_status: 'NOT_CONFIGURED',
};

function withPermissions(
  element: ReactNode,
  permissionCodes: readonly string[],
) {
  vi.stubGlobal('__APP_VERSION__', '0.1.0');
  vi.stubGlobal('__REACT_VERSION__', '19.3.1');
  vi.stubGlobal('__VITE_VERSION__', '8.3.6');
  return (
    <ConfigProvider>
      <AntdApp>
        <SessionContext.Provider
          value={{
            status: 'authenticated',
            subjectId: 'fixture-subject',
            canAccessApplication: true,
            authorization: {
              policyVersion: 'rbac-v1:1',
              permissionCodes,
            },
          }}
        >
          {element}
        </SessionContext.Provider>
      </AntdApp>
    </ConfigProvider>
  );
}

function renderWithPermissions(
  element: ReactNode,
  permissions: readonly string[],
) {
  return render(
    <QueryWrapper>{withPermissions(element, permissions)}</QueryWrapper>,
  );
}

beforeEach(() => {
  vi.useRealTimers();
  queryClient.clear();
  vi.clearAllMocks();
  businessClient.documents.list.mockReset();
  businessClient.documents.upload.mockReset();
  businessClient.documents.uploadVersion.mockReset();
  businessClient.documents.list.mockResolvedValue({
    items: [document],
    total: 1,
    page: 1,
    page_size: 20,
  });
});

it('shows the live ingestion stage and keeps upload controls out of read-only sessions', async () => {
  renderWithPermissions(
    <KnowledgeDocuments knowledgeBaseId={document.document.kb_id} />,
    ['kb.read', 'document.read'],
  );

  expect(await screen.findByText('员工手册.md')).toBeInTheDocument();
  expect(screen.getByText('向量化中')).toBeInTheDocument();
  expect(screen.getByText('未接入扫描器')).toBeInTheDocument();
  expect(
    screen.queryByRole('button', { name: '上传文档' }),
  ).not.toBeInTheDocument();
  expect(businessClient.documents.list).toHaveBeenCalledWith(
    document.document.kb_id,
    { page: 1, page_size: 20 },
    expect.any(AbortSignal),
  );
});

const MANAGE_PERMISSIONS = [
  'kb.read',
  'document.read',
  'kb.manage',
  'document.manage',
];

function pendingResult<T>() {
  let resolve: (value: T) => void = () => {
    throw new Error('Promise executor has not initialized');
  };
  const promise = new Promise<T>((complete) => {
    resolve = complete;
  });
  return { promise, resolve };
}

it('uploads a selected file and reloads persisted documents after success', async () => {
  businessClient.documents.upload.mockResolvedValue({
    item: document,
    duplicate: false,
  });
  const view = renderWithPermissions(
    <KnowledgeDocuments knowledgeBaseId={document.document.kb_id} />,
    MANAGE_PERMISSIONS,
  );
  await screen.findByText('员工手册.md');
  fireEvent.click(screen.getByRole('button', { name: /上传文档/ }));
  expect(
    await screen.findByText('点击或拖拽文件到此处上传'),
  ).toBeInTheDocument();
  const input = view.baseElement.querySelector(
    '.ant-drawer input[type="file"]',
  );
  if (!input) throw new Error('Upload file input is missing');
  const file = new File(['# guide'], '员工手册.md', { type: 'text/markdown' });
  fireEvent.change(input, { target: { files: [file] } });
  await waitFor(() =>
    expect(businessClient.documents.upload).toHaveBeenCalledWith(
      document.document.kb_id,
      file,
      expect.any(AbortSignal),
      expect.any(Function),
    ),
  );
  expect(
    view.baseElement.querySelector('.ant-upload-drag'),
  ).toBeInTheDocument();
  expect(
    await screen.findByText('文档已上传，待处理任务已创建'),
  ).toBeInTheDocument();
  await waitFor(() =>
    expect(businessClient.documents.list).toHaveBeenCalledTimes(2),
  );
});

it('shows the backend upload rejection message to the user', async () => {
  businessClient.documents.upload.mockRejectedValue(
    new Error('文档大小超出限制'),
  );
  const view = renderWithPermissions(
    <KnowledgeDocuments knowledgeBaseId={document.document.kb_id} />,
    MANAGE_PERMISSIONS,
  );
  await screen.findByText('员工手册.md');
  fireEvent.click(screen.getByRole('button', { name: /上传文档/ }));
  await screen.findByText('点击或拖拽文件到此处上传');
  const input = view.baseElement.querySelector(
    '.ant-drawer input[type="file"]',
  );
  if (!input) throw new Error('Upload file input is missing');
  fireEvent.change(input, {
    target: { files: [new File(['%PDF'], 'large-report.pdf', { type: 'application/pdf' })] },
  });

  expect(await screen.findByText('文档大小超出限制')).toBeInTheDocument();
});

it('uploads a replacement as a new version using the current version precondition', async () => {
  businessClient.documents.uploadVersion.mockResolvedValue({
    item: document,
    duplicate: false,
  });
  const view = renderWithPermissions(
    <KnowledgeDocuments knowledgeBaseId={document.document.kb_id} />,
    MANAGE_PERMISSIONS,
  );
  await screen.findByText('员工手册.md');
  const input = view.container.querySelector('input[type="file"]');
  if (!(input instanceof HTMLInputElement))
    throw new Error('Version upload input is missing');
  const file = new File(['# updated guide'], '员工手册-v2.md', {
    type: 'text/markdown',
  });
  fireEvent.change(input, { target: { files: [file] } });

  await waitFor(() =>
    expect(businessClient.documents.uploadVersion).toHaveBeenCalledWith(
      document.document.kb_id,
      document.document.id,
      document.document.current_version,
      file,
      expect.any(AbortSignal),
      expect.any(Function),
    ),
  );
  expect(
    await screen.findByText('新版本已上传，待处理任务已创建'),
  ).toBeInTheDocument();
  await waitFor(() =>
    expect(businessClient.documents.list).toHaveBeenCalledTimes(2),
  );
});

it('aborts old requests on KB switch and discards delayed old content', async () => {
  const pending = pendingResult<DocumentPageResponse>();
  businessClient.documents.list.mockReturnValueOnce(pending.promise);
  const view = renderWithPermissions(
    <KnowledgeDocuments knowledgeBaseId={document.document.kb_id} />,
    MANAGE_PERMISSIONS,
  );
  const oldSignal = businessClient.documents.list.mock.calls[0]?.[2];
  businessClient.documents.list.mockResolvedValueOnce({
    items: [],
    total: 0,
    page: 1,
    page_size: 20,
  });
  view.rerender(
    <QueryWrapper>
      {withPermissions(
        <KnowledgeDocuments knowledgeBaseId="00000000-0000-4000-8000-000000000002" />,
        MANAGE_PERMISSIONS,
      )}
    </QueryWrapper>,
  );
  expect(oldSignal?.aborted).toBe(true);
  await screen.findByText('暂无文档');
  await act(async () =>
    pending.resolve({ items: [document], total: 1, page: 1, page_size: 20 }),
  );
  expect(screen.queryByText('员工手册.md')).not.toBeInTheDocument();
});

it('aborts uploads and hides documents immediately after permissions are revoked', async () => {
  const pending = pendingResult<DocumentUploadResponse>();
  businessClient.documents.upload.mockReturnValueOnce(pending.promise);
  const view = renderWithPermissions(
    <KnowledgeDocuments knowledgeBaseId={document.document.kb_id} />,
    MANAGE_PERMISSIONS,
  );
  await screen.findByText('员工手册.md');
  fireEvent.click(screen.getByRole('button', { name: /上传文档/ }));
  await screen.findByText('点击或拖拽文件到此处上传');
  const input = view.baseElement.querySelector(
    '.ant-drawer input[type="file"]',
  );
  if (!input) throw new Error('Upload file input is missing');
  fireEvent.change(input, {
    target: { files: [new File(['# guide'], 'guide.md')] },
  });
  await waitFor(() =>
    expect(businessClient.documents.upload).toHaveBeenCalledTimes(1),
  );
  const signal = businessClient.documents.upload.mock.calls[0]?.[2];
  view.rerender(
    <QueryWrapper>
      {withPermissions(
        <KnowledgeDocuments knowledgeBaseId={document.document.kb_id} />,
        [],
      )}
    </QueryWrapper>,
  );
  expect(signal?.aborted).toBe(true);
  expect(screen.getByText('暂无文档查看权限')).toBeInTheDocument();
  expect(screen.queryByText('员工手册.md')).not.toBeInTheDocument();
  await act(async () => pending.resolve({ item: document, duplicate: false }));
  expect(
    screen.queryByText('文档已上传，待处理任务已创建'),
  ).not.toBeInTheDocument();
  expect(businessClient.documents.list).toHaveBeenCalledTimes(1);
});

it('shows terminal failure details with retry count and progress', async () => {
  const completed: DocumentAdminView = {
    ...document,
    version: { ...document.version, status: 'FAILED' },
    ingestion_job: {
      ...document.ingestion_job,
      status: 'FAILED',
      retry_count: 2,
      progress: { schema_version: '1.0', completed_units: 4, total_units: 10 },
      failure: {
        schema_version: '1.0',
        code: 'PARSER_FAILED',
        message: '无法读取文档内容',
        retryable: false,
        outcome_unknown: false,
      },
      finished_at: '2026-11-27T00:00:05Z',
    },
  };
  businessClient.documents.list.mockResolvedValue({
    items: [completed],
    total: 1,
    page: 1,
    page_size: 20,
  } satisfies DocumentPageResponse);
  renderWithPermissions(
    <KnowledgeDocuments knowledgeBaseId={document.document.kb_id} />,
    ['kb.read', 'document.read'],
  );

  expect(await screen.findAllByText('处理失败')).toHaveLength(2);
  expect(screen.getByText('已重试 2/3 次')).toBeInTheDocument();
  expect(screen.getByText('已处理 4/10')).toBeInTheDocument();
  expect(screen.getByText('无法读取文档内容')).toBeInTheDocument();
  expect(businessClient.documents.list).toHaveBeenCalledTimes(1);
});
