import '@testing-library/jest-dom/vitest';
import { QueryClientProvider } from '@tanstack/react-query';
import {
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from '@testing-library/react';
import { App as AntdApp, ConfigProvider } from 'antd';
import { type ReactNode } from 'react';
import { createMemoryRouter, RouterProvider } from 'react-router';
import { beforeEach, expect, it, vi } from 'vitest';

import { createAdminQueryClient } from '@admin/app/query';
import { SessionContext } from '@admin/app/session/session-context';
import type {
  DepartmentDirectory,
  GrantView,
  KnowledgeBaseAdminView,
  RoleView,
} from '@enterprise-rag/api-client';

const { businessClient } = vi.hoisted(() => ({
  businessClient: {
    knowledgeBases: {
      list: vi.fn(),
      get: vi.fn(),
      embeddingModels: vi.fn(),
      create: vi.fn(),
      update: vi.fn(),
      delete: vi.fn(),
    },
    knowledgeAccess: {
      grants: vi.fn(),
      batch: vi.fn(),
      put: vi.fn(),
      revoke: vi.fn(),
    },
    directory: { users: vi.fn(), departments: vi.fn() },
    roles: { list: vi.fn() },
  },
}));

vi.mock('@admin/api/businessClient', () => ({ businessClient }));

import { KnowledgeBasePermissions } from '../KnowledgeBasePermissions';

import { KnowledgeBaseManagement } from './KnowledgeBaseManagement';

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

const role: RoleView = {
  role: {
    schema_version: '1.0',
    id: '00000000-0000-4000-8000-000000000006',
    code: 'KB_ADMIN',
    name: '知识库管理员',
    is_system: true,
    protected: true,
  },
  permission_codes: ['kb.read'],
};

const employeeRole: RoleView = {
  role: {
    schema_version: '1.0',
    id: '00000000-0000-4000-8000-000000000008',
    code: 'EMPLOYEE',
    name: '员工',
    is_system: false,
    protected: false,
  },
  permission_codes: [],
};

const superAdminRole: RoleView = {
  role: {
    schema_version: '1.0',
    id: '00000000-0000-4000-8000-000000000009',
    code: 'SUPER_ADMIN',
    name: '超级管理员',
    is_system: true,
    protected: true,
  },
  permission_codes: ['kb.manage'],
};

const departments: DepartmentDirectory = {
  items: [
    {
      schema_version: '1.0',
      id: '00000000-0000-4000-8000-000000000011',
      name: '人力资源部',
      parent_id: null,
      description: '',
      status: 'ACTIVE',
      leader_ids: [],
      deputy_ids: [],
      leader_names: ['张三'],
      deputy_names: [],
      member_count: 2,
      created_at: '2026-11-27T00:00:00Z',
      children: [],
    },
  ],
  total: 1,
};

const grant: GrantView = {
  application: 'chat',
  grant: {
    schema_version: '1.0',
    id: '00000000-0000-4000-8000-000000000007',
    kb_id: kb.id,
    principal_type: 'ROLE',
    principal_id: role.role.id,
    permission: 'READ',
  },
};

const adminGrant: GrantView = {
  application: 'admin',
  grant: {
    schema_version: '1.0',
    id: '00000000-0000-4000-8000-000000000010',
    kb_id: kb.id,
    principal_type: 'ROLE',
    principal_id: role.role.id,
    permission: 'MANAGE',
  },
};

const queryClient = createAdminQueryClient();

function QueryWrapper({ children }: { children: ReactNode }) {
  return (
    <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
  );
}

function renderWithSession(
  element: ReactNode,
  permissionCodes: readonly string[],
) {
  vi.stubGlobal('__APP_VERSION__', '0.1.0');
  vi.stubGlobal('__REACT_VERSION__', '19.3.1');
  vi.stubGlobal('__VITE_VERSION__', '8.3.6');
  const router = createMemoryRouter([{ path: '*', element }], {
    initialEntries: ['/knowledge-bases'],
  });
  return render(
    <QueryWrapper>
      <ConfigProvider>
        <AntdApp>
          <SessionContextProvider permissionCodes={permissionCodes}>
            <RouterProvider router={router} />
          </SessionContextProvider>
        </AntdApp>
      </ConfigProvider>
    </QueryWrapper>,
  );
}

function SessionContextProvider({
  permissionCodes,
  children,
}: {
  readonly permissionCodes: readonly string[];
  readonly children: ReactNode;
}) {
  return (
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
      {children}
    </SessionContext.Provider>
  );
}

beforeEach(() => {
  queryClient.clear();
  vi.clearAllMocks();
  businessClient.knowledgeBases.list.mockResolvedValue({
    items: [kb],
    total: 1,
    page: 1,
    page_size: 20,
  });
  businessClient.knowledgeBases.embeddingModels.mockResolvedValue([
    {
      id: kb.embedding.embedding_model_id,
      display_name: 'text-embedding-v3',
      dimensions: 1024,
    },
  ]);
  businessClient.knowledgeAccess.grants.mockResolvedValue([grant, adminGrant]);
  businessClient.directory.users.mockResolvedValue({
    items: [],
    total: 0,
    page: 1,
    page_size: 100,
  });
  businessClient.directory.departments.mockResolvedValue(departments);
  businessClient.knowledgeAccess.batch.mockResolvedValue(undefined);
  businessClient.roles.list.mockResolvedValue([
    role,
    employeeRole,
    superAdminRole,
  ]);
});

it('renders only persisted KB metadata and echoes it in the edit drawer', async () => {
  renderWithSession(<KnowledgeBaseManagement />, ['kb.read', 'kb.manage']);

  expect(await screen.findByText('产品资料')).toBeInTheDocument();
  expect(screen.getByText('text-embedding-v3')).toBeInTheDocument();
  expect(screen.queryByText(/篇文档|可检索/)).not.toBeInTheDocument();
  expect(screen.getByRole('button', { name: '新建知识库' })).toBeEnabled();

  fireEvent.click(screen.getByRole('button', { name: '编辑' }));
  expect(await screen.findByRole('dialog')).toBeVisible();
  expect(screen.getByLabelText('名称')).toHaveValue('产品资料');
  expect(screen.getByLabelText('描述')).toHaveValue('仅供授权用户检索');
}, 30_000);

it('aggregates Admin and Chat grants by principal and pins the built-in Super Admin row', async () => {
  renderWithSession(<KnowledgeBasePermissions knowledgeBaseId={kb.id} />, [
    'kb.read',
    'acl.read',
    'role.read',
  ]);

  expect(await screen.findByText('知识库管理员')).toBeInTheDocument();
  expect(screen.getByText('可检索')).toBeInTheDocument();
  expect(screen.getAllByText('管理')).toHaveLength(2);
  expect(screen.getByText('超级管理员')).toBeInTheDocument();
  expect(screen.getByText('内置')).toBeInTheDocument();
  expect(screen.getByText('系统策略')).toBeInTheDocument();
  expect(screen.getByRole('table')).toBeInTheDocument();
  expect(
    screen.queryByRole('button', { name: '添加授权' }),
  ).not.toBeInTheDocument();
  await waitFor(() =>
    expect(businessClient.knowledgeAccess.grants).toHaveBeenCalledOnce(),
  );
});

it('defaults to department Chat access and saves Admin plus Chat grants atomically', async () => {
  businessClient.knowledgeAccess.grants.mockResolvedValue([]);
  renderWithSession(<KnowledgeBasePermissions knowledgeBaseId={kb.id} />, [
    'kb.read',
    'acl.read',
    'acl.manage',
    'role.read',
  ]);

  fireEvent.click(await screen.findByRole('button', { name: '添加授权' }));

  expect(await screen.findByRole('dialog')).toBeVisible();
  expect(screen.getByRole('radio', { name: '部门' })).toBeChecked();
  expect(screen.getByText(/部门成员随当前组织关系获得检索权/)).toBeVisible();
  expect(screen.getByRole('switch', { name: 'Chat 检索' })).toBeChecked();
  expect(screen.getByRole('button', { name: '确认授权' })).toBeEnabled();

  fireEvent.mouseDown(screen.getByLabelText('授权部门'));
  fireEvent.click(await screen.findByText('人力资源部（2 人）'));
  fireEvent.mouseDown(screen.getByLabelText('Admin 管理'));
  fireEvent.click(await screen.findByText('读取'));
  fireEvent.click(screen.getByRole('button', { name: '确认授权' }));

  await waitFor(() =>
    expect(businessClient.knowledgeAccess.batch).toHaveBeenCalledOnce(),
  );
  expect(businessClient.knowledgeAccess.batch).toHaveBeenCalledWith(
    kb.id,
    {
      expected_policy_version: 'rbac-v1:1',
      confirm: true,
      upsert: [
        {
          application: 'admin',
          principal_type: 'DEPARTMENT',
          principal_id: departments.items[0]?.id,
          permission: 'READ',
        },
        {
          application: 'chat',
          principal_type: 'DEPARTMENT',
          principal_id: departments.items[0]?.id,
          permission: 'READ',
        },
      ],
      revoke_ids: [],
    },
    expect.any(AbortSignal),
  );
});

it('shows the built-in Super Admin as global Admin manager with no change action', async () => {
  businessClient.knowledgeAccess.grants.mockResolvedValue([]);
  renderWithSession(<KnowledgeBasePermissions knowledgeBaseId={kb.id} />, [
    'kb.read',
    'acl.read',
    'acl.manage',
    'role.read',
  ]);

  const superAdmin = await screen.findByText('超级管理员');
  const row = superAdmin.closest('tr');
  expect(row).not.toBeNull();
  if (!row) return;
  expect(within(row).getByText('内置')).toBeInTheDocument();
  expect(within(row).getByText('管理')).toBeInTheDocument();
  expect(within(row).queryByRole('button')).not.toBeInTheDocument();
});
