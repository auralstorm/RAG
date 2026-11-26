import { Link, Navigate, Outlet } from 'react-router';

import { SessionBoundary, SessionLogoutButton } from '@/app/session';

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
