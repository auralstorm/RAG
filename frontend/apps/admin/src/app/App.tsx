import { QueryClientProvider } from '@tanstack/react-query';
import { App as AntdApp, ConfigProvider } from 'antd';
import zhCN from 'antd/locale/zh_CN';
import { HelmetProvider } from 'react-helmet-async';
import { RouterProvider } from 'react-router';
import type { DataRouter } from 'react-router';

import { ErrorNotificationBridge } from '@admin/app/error-notification';
import { ErrorBoundary, OfflineBanner } from '@admin/components';
import useGlobalStyles from '@admin/global.style';
import { UNCONNECTED_SESSION } from '@enterprise-rag/shared';
import type { SessionActions, SessionState } from '@enterprise-rag/shared';

import { createAdminQueryClient } from './query';
import { SessionProvider } from './session';

const queryClient = createAdminQueryClient();

export function App({
  router,
  session = UNCONNECTED_SESSION,
  actions,
}: {
  readonly router: DataRouter;
  readonly session?: SessionState;
  readonly actions?: SessionActions;
}) {
  useGlobalStyles();

  return (
    <ConfigProvider
      locale={zhCN}
      theme={{
        token: {
          fontFamily: 'AlibabaSans, sans-serif',
        },
      }}
    >
      <AntdApp>
        <ErrorNotificationBridge />
        <HelmetProvider>
          <ErrorBoundary>
            <OfflineBanner />
            <QueryClientProvider client={queryClient}>
              <SessionProvider state={session} actions={actions}>
                <RouterProvider router={router} />
              </SessionProvider>
            </QueryClientProvider>
          </ErrorBoundary>
        </HelmetProvider>
      </AntdApp>
    </ConfigProvider>
  );
}
