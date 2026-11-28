import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { createMemoryRouter, MemoryRouter } from 'react-router';
import { describe, expect, it, vi } from 'vitest';

import { App as AdminApp } from '@admin/app/App';
import { createAdminRoutes } from '@admin/routes';
import { AppProviders as ChatProviders } from '@chat/app/AppProviders';
import { SessionProvider } from '@chat/app/session';
import { LoginPage as ChatLoginPage } from '@chat/pages/auth/LoginPage';

describe('login forms', () => {
  it('submits Admin platform credentials and clears the password after success', async () => {
    const onLogin = vi.fn().mockResolvedValue(undefined);
    const router = createMemoryRouter(createAdminRoutes(), {
      initialEntries: ['/user/login'],
    });
    render(
      <AdminApp
        router={router}
        session={{ status: 'anonymous' }}
        actions={{ mode: 'platform', login: onLogin }}
      />,
    );
    await screen.findByRole('heading', { level: 1, name: '登录管理后台' });
    fireEvent.change(screen.getByLabelText('平台账号'), {
      target: { value: 'platform-admin' },
    });
    fireEvent.change(screen.getByLabelText('密码', { exact: true }), {
      target: { value: 'transient-admin-password' },
    });
    fireEvent.click(screen.getByRole('button', { name: '登录' }));
    await waitFor(() => expect(onLogin).toHaveBeenCalledTimes(1));
    expect(onLogin.mock.calls[0]?.[0]).toEqual({
      username: 'platform-admin',
      password: 'transient-admin-password',
    });
    await waitFor(() =>
      expect(screen.getByLabelText('密码', { exact: true })).toHaveValue(''),
    );
  });

  it('keeps successful SSO initiation separate from an authenticated session', async () => {
    const onLogin = vi.fn().mockResolvedValue(undefined);
    render(
      <MemoryRouter>
        <ChatProviders>
          <ChatLoginPage onLogin={onLogin} />
        </ChatProviders>
      </MemoryRouter>,
    );
    fireEvent.click(screen.getByRole('button', { name: '使用企业账号登录' }));
    await waitFor(() => expect(onLogin).toHaveBeenCalledTimes(1));
    expect(
      screen.getByRole('heading', { name: '登录企业知识助手' }),
    ).toBeInTheDocument();
  });

  it('shows username and password fields for the platform login mode', async () => {
    const onLogin = vi.fn().mockResolvedValue(undefined);
    render(
      <MemoryRouter>
        <ChatProviders>
          <SessionProvider
            state={{ status: 'anonymous' }}
            actions={{ mode: 'platform', login: onLogin }}
          >
            <ChatLoginPage />
          </SessionProvider>
        </ChatProviders>
      </MemoryRouter>,
    );
    expect(screen.getByLabelText('平台账号')).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText('平台账号'), {
      target: { value: 'platform-user' },
    });
    fireEvent.change(screen.getByLabelText('密码', { exact: true }), {
      target: { value: 'transient-fixture-password' },
    });
    fireEvent.click(screen.getByRole('button', { name: '登录' }));
    await waitFor(() => expect(onLogin).toHaveBeenCalledTimes(1));
    expect(onLogin.mock.calls[0]?.[0]).toMatchObject({
      username: 'platform-user',
    });
  });

  it('prevents duplicate login and aborts a pending request on unmount', async () => {
    const onLogin = vi
      .fn<(signal: AbortSignal) => Promise<void>>()
      .mockReturnValue(new Promise(() => {}));
    const { unmount } = render(
      <MemoryRouter>
        <ChatProviders>
          <ChatLoginPage onLogin={onLogin} />
        </ChatProviders>
      </MemoryRouter>,
    );
    const button = screen.getByRole('button', { name: '使用企业账号登录' });
    fireEvent.click(button);
    fireEvent.click(button);
    expect(onLogin).toHaveBeenCalledTimes(1);
    const signal = onLogin.mock.calls[0]?.[0];
    unmount();
    expect(signal?.aborted).toBe(true);
  });

  it('shows a recoverable failure without echoing credential or provider errors', async () => {
    render(
      <MemoryRouter>
        <ChatProviders>
          <SessionProvider state={{ status: 'anonymous' }}>
            <ChatLoginPage
              onLogin={async () => {
                throw new Error('private-provider-error');
              }}
            />
          </SessionProvider>
        </ChatProviders>
      </MemoryRouter>,
    );
    fireEvent.click(screen.getByRole('button', { name: '使用企业账号登录' }));
    await screen.findByText('暂时无法登录，请稍后重试或联系管理员。');
    expect(
      screen.queryByText('private-provider-error'),
    ).not.toBeInTheDocument();
    expect(
      screen.getByRole('button', { name: '使用企业账号登录' }),
    ).toBeEnabled();
  });
});
