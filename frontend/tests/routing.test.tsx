import { render, screen, waitFor } from '@testing-library/react';
import { createMemoryRouter } from 'react-router';
import { describe, expect, it, vi } from 'vitest';

import { App as ChatApp } from '@chat/app/App';
import { createChatRoutes } from '@chat/routes/routes';
import type { SessionState } from '@enterprise-rag/shared';

import { waitForRouter } from './router';

// TODO(R2): Admin 权限访问控制用例待 Admin 接入统一 Auth/Permissions 后重写。
it.skip('uses operation permissions for Admin access', () => {});

it('leaves Chat accessible without a KB grant', async () => {
  const session: SessionState = {
    status: 'authenticated',
    subjectId: 'fixture-subject',
    canAccessApplication: true,
    authorization: { policyVersion: 'p1', permissionCodes: [] },
  };
  const chatRouter = createMemoryRouter(createChatRoutes(), {
    initialEntries: ['/chat'],
  });
  await waitForRouter(chatRouter);
  render(<ChatApp router={chatRouter} session={session} />);
  await screen.findByRole('heading', { name: '新对话' });
}, 15_000);

// TODO(R2): Admin 权限撤销后卸载受保护 UI 的用例待重写。
it.skip('unmounts Admin content when current permissions are revoked', () => {});

// TODO(R2): Admin 路由访问控制用例待 Admin 接入统一 Auth/Permissions 后补充。
describe.each([
  ['Chat', ChatApp, createChatRoutes, '/chat', '新对话'],
] as const)(
  '%s route access',
  (_label, App, createRoutes, protectedPath, heading) => {
    it.each([
      [{ status: 'checking' }, '正在确认登录状态'],
      [{ status: 'forbidden' }, '暂无访问权限'],
      [
        {
          status: 'authenticated',
          subjectId: 'fixture-subject',
          canAccessApplication: false,
          authorization: {
            policyVersion: 'p1',
            permissionCodes: ['dashboard.read'],
          },
        },
        '暂无访问权限',
      ],
      [
        { status: 'error', requestId: 'request-reference' },
        '暂时无法确认登录状态',
      ],
      [
        {
          status: 'authenticated',
          subjectId: '',
          canAccessApplication: true,
          authorization: { policyVersion: 'p1', permissionCodes: [] },
        },
        '暂无访问权限',
      ],
    ] satisfies [SessionState, string][])(
      'hides protected content in %j state',
      async (session, expectedHeading) => {
        const router = createMemoryRouter(createRoutes(), {
          initialEntries: [protectedPath],
        });
        await waitForRouter(router);
        render(<App router={router} session={session} />);
        await screen.findByRole('heading', { name: expectedHeading });
        expect(
          screen.queryByRole('heading', { name: heading }),
        ).not.toBeInTheDocument();
      },
      15_000,
    );

    it('redirects expired sessions to login with a clear message', async () => {
      const router = createMemoryRouter(createRoutes(), {
        initialEntries: [protectedPath],
      });
      await waitForRouter(router);
      render(
        <App
          router={router}
          session={{ status: 'anonymous', reason: 'expired' }}
        />,
      );
      await screen.findByText('登录已过期，请重新登录。');
      expect(router.state.location.pathname).toBe('/login');
      expect(
        screen.queryByRole('heading', { name: heading }),
      ).not.toBeInTheDocument();
    }, 15_000);

    it('uses a trusted supplied session and removes protected UI when it expires', async () => {
      const router = createMemoryRouter(createRoutes(), {
        initialEntries: ['/login'],
      });
      await waitForRouter(router);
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
      await screen.findByRole('heading', { level: 1, name: heading });
      expect(router.state.location.pathname).toBe(protectedPath);
      rerender(
        <App
          router={router}
          session={{ status: 'anonymous', reason: 'expired' }}
        />,
      );
      await screen.findByText('登录已过期，请重新登录。');
      expect(
        screen.queryByRole('heading', { name: heading }),
      ).not.toBeInTheDocument();
    }, 15_000);

    it('does not treat URL parameters or browser storage as a session', async () => {
      localStorage.setItem('token', 'untrusted-fixture');
      const router = createMemoryRouter(createRoutes(), {
        initialEntries: [
          `${protectedPath}?authenticated=true&next=https://example.com`,
        ],
      });
      await waitForRouter(router);
      render(<App router={router} />);
      await waitFor(() =>
        expect(router.state.location.pathname).toBe('/login'),
      );
      expect(
        screen.queryByRole('heading', { name: heading }),
      ).not.toBeInTheDocument();
      localStorage.clear();
    }, 15_000);
  },
);

it.each([
  [ChatApp, createChatRoutes],
] as const)(
  'does not expose developer preview routes in production',
  async (App, createRoutes) => {
    vi.stubEnv('DEV', false);
    vi.stubEnv('MODE', 'production');
    try {
      const router = createMemoryRouter(createRoutes(), {
        initialEntries: ['/preview'],
      });
      await waitForRouter(router);
      render(<App router={router} />);
      await screen.findByRole('heading', { name: '页面不存在' });
      expect(
        screen.queryByRole('textbox', { name: '输入你的 IT 问题' }),
      ).not.toBeInTheDocument();
      expect(screen.queryByText('打开开发预览')).not.toBeInTheDocument();
    } finally {
      vi.unstubAllEnvs();
    }
  },
  15_000,
);
