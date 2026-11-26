import { Alert, Button } from 'antd';
import { Navigate } from 'react-router';

import { AccessScreen } from '@enterprise-rag/ui';

import { AdminLoginForm } from './components/AdminLoginForm';

import {
  SessionBoundary,
  SessionLogoutButton,
  useSessionActions,
  useSessionState,
} from '@/app/session';
import { useLogin } from '@/modules/auth';
import type { LoginAction } from '@/modules/auth';

interface LoginPageProps {
  readonly onLogin?: LoginAction;
}

export function LoginPage({ onLogin }: LoginPageProps) {
  const session = useSessionState();
  const actions = useSessionActions();
  const { handleLogin, isSubmitting, hasError } = useLogin(onLogin);
  const hasPasswordLogin =
    actions.mode === 'local' || actions.mode === 'platform';

  const loginForm = (
    <AccessScreen
      title="登录管理后台"
      description="使用管理员账号访问企业知识管理台。"
      footer="账号或访问权限有问题，请联系管理员。"
    >
      {session.status === 'anonymous' && session.reason === 'expired' ? (
        <Alert type="warning" showIcon title="登录已过期，请重新登录。" />
      ) : null}
      {actions.mode === 'local' ? (
        <Alert
          type="info"
          showIcon
          title="本地测试身份源"
          description="仅用于开发与测试，不代表企业 SSO 已接入。"
        />
      ) : null}
      {!onLogin && !hasPasswordLogin ? (
        <Alert type="info" showIcon title="企业登录暂未开放，请联系管理员。" />
      ) : null}
      {hasError ? (
        <Alert
          type="error"
          showIcon
          title="暂时无法登录，请重试或联系管理员。"
        />
      ) : null}
      {hasPasswordLogin ? (
        <AdminLoginForm
          accountLabel={actions.mode === 'local' ? '测试账号' : '平台账号'}
          onLogin={actions.login}
        />
      ) : (
        <Button
          type="primary"
          size="large"
          block
          aria-label="使用企业账号登录"
          disabled={!onLogin}
          loading={isSubmitting}
          onClick={() => {
            void handleLogin();
          }}
        >
          使用企业账号登录
        </Button>
      )}
    </AccessScreen>
  );
  return (
    <SessionBoundary
      loginFallback={loginForm}
      recoveryAction={
        <>
          <SessionLogoutButton />
          <a href="/user/login">重新加载</a>
        </>
      }
    >
      <Navigate to="/welcome" replace />
    </SessionBoundary>
  );
}

export default LoginPage;
