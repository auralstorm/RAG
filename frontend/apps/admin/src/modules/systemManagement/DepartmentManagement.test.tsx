import '@testing-library/jest-dom/vitest';
import { QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { App as AntdApp, ConfigProvider } from 'antd';
import { beforeEach, expect, it, vi } from 'vitest';

import { createAdminQueryClient } from '@admin/app/query';
import { SessionContext } from '@admin/app/session/session-context';
import type {
  DepartmentNode,
  UserDirectoryEntry,
} from '@enterprise-rag/api-client';

const { businessClient } = vi.hoisted(() => ({
  businessClient: {
    directory: {
      departments: vi.fn(),
      users: vi.fn(),
      createDepartment: vi.fn(),
      updateDepartment: vi.fn(),
    },
  },
}));

vi.mock('@admin/api/businessClient', () => ({ businessClient }));

import { DepartmentManagement } from './DepartmentManagement';

const leader: UserDirectoryEntry = {
  schema_version: '1.0',
  id: '00000000-0000-4000-8000-000000000001',
  username: 'lihua',
  display_name: '李华',
  gender: null,
  status: 'ACTIVE',
  created_at: '2026-11-28T00:00:00Z',
  departments: [],
  applications: ['chat'],
  role_ids: [],
  role_names: [],
};

const department: DepartmentNode = {
  schema_version: '1.0',
  id: '00000000-0000-4000-8000-000000000002',
  name: '人力资源部',
  parent_id: null,
  description: '',
  status: 'ACTIVE',
  leader_ids: [leader.id],
  deputy_ids: [],
  leader_names: ['李华'],
  deputy_names: [],
  member_count: 1,
  created_at: '2026-11-28T00:00:00Z',
  children: [],
};

function renderPage() {
  const queryClient = createAdminQueryClient();
  return render(
    <QueryClientProvider client={queryClient}>
      <ConfigProvider>
        <AntdApp>
          <SessionContext.Provider
            value={{
              status: 'authenticated',
              subjectId: 'fixture-user',
              canAccessApplication: true,
              authorization: {
                policyVersion: 'policy-v1:1',
                permissionCodes: [
                  'employee.read',
                  'employee.manage',
                  'user.read',
                ],
              },
            }}
          >
            <DepartmentManagement />
          </SessionContext.Provider>
        </AntdApp>
      </ConfigProvider>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  vi.clearAllMocks();
  businessClient.directory.departments.mockResolvedValue({
    items: [department],
    total: 1,
  });
  businessClient.directory.users.mockResolvedValue({
    items: [leader],
    total: 1,
    page: 1,
    page_size: 100,
  });
  businessClient.directory.createDepartment.mockResolvedValue(department);
});

it('renders the department tree and submits selected leader and policy version', async () => {
  renderPage();
  expect(await screen.findByText('人力资源部')).toBeVisible();
  expect(screen.getByText('李华')).toBeVisible();
  expect(screen.getByText('1', { selector: 'td' })).toBeVisible();

  fireEvent.click(screen.getByRole('button', { name: '新建部门' }));
  fireEvent.change(screen.getByLabelText('部门名称'), {
    target: { value: '财务部' },
  });
  fireEvent.click(screen.getByRole('button', { name: /保\s*存/ }));

  await waitFor(() =>
    expect(businessClient.directory.createDepartment).toHaveBeenCalledWith(
      expect.objectContaining({
        expected_policy_version: 'policy-v1:1',
        confirm: true,
        name: '财务部',
        parent_id: null,
        status: 'ACTIVE',
        leader_ids: [],
        deputy_ids: [],
      }),
    ),
  );
});
