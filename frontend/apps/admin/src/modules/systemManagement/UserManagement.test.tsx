import '@testing-library/jest-dom/vitest';
import { QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { App as AntdApp, ConfigProvider } from 'antd';
import { beforeEach, expect, it, vi } from 'vitest';

import { createAdminQueryClient } from '@admin/app/query';
import { SessionContext } from '@admin/app/session/session-context';
import type { UserDirectoryEntry } from '@enterprise-rag/api-client';

const { businessClient } = vi.hoisted(() => ({
  businessClient: {
    directory: {
      users: vi.fn(),
      departments: vi.fn(),
      createUser: vi.fn(),
      updateUser: vi.fn(),
      updateApplications: vi.fn(),
      assignRoles: vi.fn(),
    },
    roles: { list: vi.fn() },
  },
}));

vi.mock('@admin/api/businessClient', () => ({ businessClient }));

import { UserManagement } from './UserManagement';

const user: UserDirectoryEntry = {
  schema_version: '1.0',
  id: '00000000-0000-4000-8000-000000000001',
  username: 'lihua',
  display_name: '李华',
  gender: 'female',
  status: 'ACTIVE',
  created_at: '2026-11-28T00:00:00Z',
  departments: [
    {
      schema_version: '1.0',
      id: '00000000-0000-4000-8000-000000000002',
      name: '人力资源部',
    },
  ],
  applications: ['chat'],
  role_ids: [],
  role_names: [],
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
                  'user.read',
                  'user.manage',
                  'role.manage',
                  'role.read',
                  'employee.read',
                ],
              },
            }}
          >
            <UserManagement />
          </SessionContext.Provider>
        </AntdApp>
      </ConfigProvider>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  vi.clearAllMocks();
  businessClient.directory.users.mockResolvedValue({
    items: [user],
    total: 1,
    page: 1,
    page_size: 20,
  });
  businessClient.directory.departments.mockResolvedValue({
    items: [],
    total: 0,
  });
  businessClient.roles.list.mockResolvedValue([]);
  businessClient.directory.createUser.mockResolvedValue({
    user,
    initial_password: 'secret-initial-password',
  });
});

it('loads the directory and shows the server generated initial password only after creation', async () => {
  renderPage();

  expect(await screen.findByText('李华')).toBeVisible();
  expect(screen.getByText('lihua')).toBeVisible();
  expect(screen.getByText('人力资源部')).toBeVisible();
  expect(screen.getByText('已开通')).toBeVisible();

  fireEvent.click(screen.getByRole('button', { name: '新建用户' }));
  fireEvent.change(screen.getByLabelText('登录名'), {
    target: { value: 'zhangsan' },
  });
  fireEvent.change(screen.getByLabelText('显示名称'), {
    target: { value: '张三' },
  });
  fireEvent.click(screen.getByRole('button', { name: '创建用户' }));

  await waitFor(() =>
    expect(businessClient.directory.createUser).toHaveBeenCalledWith(
      expect.objectContaining({
        expected_policy_version: 'policy-v1:1',
        confirm: true,
        username: 'zhangsan',
        display_name: '张三',
        status: 'ACTIVE',
        department_ids: [],
      }),
    ),
  );
  expect((await screen.findByLabelText('初始密码')).getAttribute('value')).toBe(
    'secret-initial-password',
  );
});

it('does not show a created password when the server rejects account creation', async () => {
  businessClient.directory.createUser.mockRejectedValue(new Error('conflict'));
  renderPage();
  fireEvent.click(await screen.findByRole('button', { name: '新建用户' }));
  fireEvent.change(screen.getByLabelText('登录名'), {
    target: { value: 'lihua' },
  });
  fireEvent.change(screen.getByLabelText('显示名称'), {
    target: { value: '李华' },
  });
  fireEvent.click(screen.getByRole('button', { name: '创建用户' }));
  await waitFor(() =>
    expect(businessClient.directory.createUser).toHaveBeenCalled(),
  );
  expect(screen.queryByLabelText('初始密码')).not.toBeInTheDocument();
});
