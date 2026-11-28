import '@testing-library/jest-dom/vitest';
import { render, screen } from '@testing-library/react';
import { createMemoryRouter } from 'react-router';
import { describe, expect, it, vi } from 'vitest';

import { App } from '@admin/app/App';

import { RequirePermission } from './RouteBoundary';

import { createAdminRoutes } from './index';

describe('admin route permissions', () => {
  it('renders allowed pages and removes them after permission revocation', async () => {
    vi.stubGlobal('__APP_VERSION__', '0.1.0');
    vi.stubGlobal('__REACT_VERSION__', '19.3.1');
    vi.stubGlobal('__VITE_VERSION__', '8.3.6');
    const router = createMemoryRouter(
      [
        {
          path: '/protected',
          element: (
            <RequirePermission permission="dashboard.read">
              <div data-testid="protected-admin-content">
                Protected admin content
              </div>
            </RequirePermission>
          ),
        },
      ],
      {
        initialEntries: ['/protected'],
      },
    );
    const { rerender } = render(
      <App
        router={router}
        session={{
          status: 'authenticated',
          subjectId: 'fixture-subject',
          canAccessApplication: true,
          authorization: {
            policyVersion: 'p1',
            permissionCodes: ['dashboard.read'],
          },
        }}
      />,
    );
    expect(await screen.findByTestId('protected-admin-content')).toBeVisible();
    rerender(
      <App
        router={router}
        session={{
          status: 'authenticated',
          subjectId: 'fixture-subject',
          canAccessApplication: true,
          authorization: { policyVersion: 'p2', permissionCodes: [] },
        }}
      />,
    );
    expect(
      await screen.findByRole('heading', { name: '暂无访问权限' }),
    ).toBeVisible();
    expect(
      screen.queryByTestId('protected-admin-content'),
    ).not.toBeInTheDocument();
  });

  it.each([
    [
      'account without a role',
      {
        status: 'authenticated' as const,
        subjectId: 'fixture-subject',
        canAccessApplication: true,
        authorization: { policyVersion: 'p1', permissionCodes: [] },
      },
    ],
    [
      'account without Admin application access',
      {
        status: 'authenticated' as const,
        subjectId: 'fixture-subject',
        canAccessApplication: false,
        authorization: {
          policyVersion: 'p1',
          permissionCodes: ['dashboard.read'],
        },
      },
    ],
  ])('denies %s from protected Admin routes', async (_label, session) => {
    vi.stubGlobal('__APP_VERSION__', '0.1.0');
    vi.stubGlobal('__REACT_VERSION__', '19.3.1');
    vi.stubGlobal('__VITE_VERSION__', '8.3.6');
    const router = createMemoryRouter(createAdminRoutes(), {
      initialEntries: ['/dashboard'],
    });
    render(<App router={router} session={session} />);
    expect(
      await screen.findByRole('heading', { name: '暂无访问权限' }),
    ).toBeVisible();
    expect(
      screen.queryByRole('heading', { name: '仪表盘' }),
    ).not.toBeInTheDocument();
  });

  it('denies direct access to model management without model.read', async () => {
    vi.stubGlobal('__APP_VERSION__', '0.1.0');
    vi.stubGlobal('__REACT_VERSION__', '19.3.1');
    vi.stubGlobal('__VITE_VERSION__', '8.3.6');
    const router = createMemoryRouter(createAdminRoutes(), {
      initialEntries: ['/model-gateway/models'],
    });
    render(
      <App
        router={router}
        session={{
          status: 'authenticated',
          subjectId: 'fixture-subject',
          canAccessApplication: true,
          authorization: {
            policyVersion: 'p1',
            permissionCodes: ['provider.read'],
          },
        }}
      />,
    );
    expect(
      await screen.findByRole('heading', { name: '暂无访问权限' }),
    ).toBeVisible();
    expect(
      screen.queryByRole('button', { name: '注册模型' }),
    ).not.toBeInTheDocument();
  });

  it('denies direct access to knowledge bases without kb.read', async () => {
    vi.stubGlobal('__APP_VERSION__', '0.1.0');
    vi.stubGlobal('__REACT_VERSION__', '19.3.1');
    vi.stubGlobal('__VITE_VERSION__', '8.3.6');
    const router = createMemoryRouter(createAdminRoutes(), {
      initialEntries: ['/knowledge-bases'],
    });
    render(
      <App
        router={router}
        session={{
          status: 'authenticated',
          subjectId: 'fixture-subject',
          canAccessApplication: true,
          authorization: {
            policyVersion: 'p1',
            permissionCodes: ['provider.read'],
          },
        }}
      />,
    );
    expect(
      await screen.findByRole('heading', { name: '暂无访问权限' }),
    ).toBeVisible();
    expect(
      screen.queryByRole('button', { name: '新建知识库' }),
    ).not.toBeInTheDocument();
  });

  it.each([
    ['/system-management/users', 'user.read', '搜索用户', 'input'],
    ['/system-management/roles', 'role.read', '角色页面尚未接入管理 API'],
    ['/system-management/departments', 'employee.read', '搜索部门', 'input'],
    [
      '/system-management/menus',
      'role.read',
      '当前菜单由前端路由元数据和服务端权限快照生成',
    ],
  ])(
    'renders %s with its read permission',
    async (path, permission, status, selector = 'text') => {
      vi.stubGlobal('__APP_VERSION__', '0.1.0');
      vi.stubGlobal('__REACT_VERSION__', '19.3.1');
      vi.stubGlobal('__VITE_VERSION__', '8.3.6');
      const router = createMemoryRouter(createAdminRoutes(), {
        initialEntries: [path],
      });
      render(
        <App
          router={router}
          session={{
            status: 'authenticated',
            subjectId: 'fixture-subject',
            canAccessApplication: true,
            authorization: {
              policyVersion: 'p1',
              permissionCodes: [permission],
            },
          }}
        />,
      );
      expect(
        selector === 'input'
          ? await screen.findByRole('textbox', { name: status })
          : await screen.findByText(status),
      ).toBeVisible();
    },
  );

  it('denies direct access to user management without user.read', async () => {
    vi.stubGlobal('__APP_VERSION__', '0.1.0');
    vi.stubGlobal('__REACT_VERSION__', '19.3.1');
    vi.stubGlobal('__VITE_VERSION__', '8.3.6');
    const router = createMemoryRouter(createAdminRoutes(), {
      initialEntries: ['/system-management/users'],
    });
    render(
      <App
        router={router}
        session={{
          status: 'authenticated',
          subjectId: 'fixture-subject',
          canAccessApplication: true,
          authorization: {
            policyVersion: 'p1',
            permissionCodes: ['role.read'],
          },
        }}
      />,
    );
    expect(
      await screen.findByRole('heading', { name: '暂无访问权限' }),
    ).toBeVisible();
    expect(
      screen.queryByText('用户目录管理接口尚未接入'),
    ).not.toBeInTheDocument();
  });
});
