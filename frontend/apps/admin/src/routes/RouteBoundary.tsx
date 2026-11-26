import type React from 'react';
import { Link, Navigate, Outlet } from 'react-router';

import { SessionBoundary, SessionLogoutButton } from '@admin/app/session';
import { AccessScreen } from '@enterprise-rag/ui';

export function RequireSession() {
  return (
    <SessionBoundary
      loginFallback={<Navigate to="/user/login" replace />}
      recoveryAction={
        <>
          <SessionLogoutButton />
          <Link to="/user/login">返回登录</Link>
        </>
      }
    >
      <Outlet />
    </SessionBoundary>
  );
}

export function RequirePermission({
  permission,
  children,
}: {
  readonly permission: string;
  readonly children: React.ReactNode;
}) {
  return (
    <SessionBoundary
      loginFallback={<Navigate to="/user/login" replace />}
      recoveryAction={
        <>
          <SessionLogoutButton />
          <Link to="/user/login">返回登录</Link>
        </>
      }
      requiredPermission={permission}
      renderStatus={(status) =>
        status.kind === 'forbidden' ? (
          <AccessScreen
            title="暂无访问权限"
            description="请联系管理员确认账号的后台角色权限。"
          >
            <Link to="/dashboard">返回仪表盘</Link>
          </AccessScreen>
        ) : (
          <AccessScreen title={status.title} description={status.description}>
            {status.children}
          </AccessScreen>
        )
      }
    >
      {children}
    </SessionBoundary>
  );
}
