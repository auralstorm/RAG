import { Spin } from 'antd';
import type { ReactNode } from 'react';

import { AccessScreen } from '@enterprise-rag/ui';

import { useSessionState } from './session-context';

export interface SessionStatusProps {
  readonly kind: 'checking' | 'error' | 'forbidden';
  readonly title: string;
  readonly description: string;
  readonly children: ReactNode;
}

export function SessionBoundary({
  children,
  loginFallback,
  recoveryAction,
  requiredPermission,
  renderStatus,
}: {
  readonly children: ReactNode;
  readonly loginFallback: ReactNode;
  readonly recoveryAction: ReactNode;
  readonly requiredPermission?: string;
  readonly renderStatus?: (props: SessionStatusProps) => ReactNode;
}) {
  const state = useSessionState();
  if (state.status === 'anonymous') return loginFallback;
  if (
    state.status === 'authenticated' &&
    state.subjectId.trim() &&
    state.canAccessApplication &&
    state.authorization?.policyVersion &&
    Array.isArray(state.authorization.permissionCodes) &&
    (!requiredPermission ||
      state.authorization.permissionCodes.includes(requiredPermission))
  ) {
    return (
      <div key={`${state.subjectId}:${state.authorization.policyVersion}`}>
        {children}
      </div>
    );
  }
  if (state.status === 'checking') {
    const props: SessionStatusProps = {
      kind: 'checking',
      title: '正在确认登录状态',
      description: '请稍候。',
      children: (
        <div role="status">
          <Spin aria-label="正在确认登录状态" />
        </div>
      ),
    };
    return renderStatus ? renderStatus(props) : <AccessScreen {...props} />;
  }
  const props: SessionStatusProps = {
    kind: state.status === 'error' ? 'error' : 'forbidden',
    title: state.status === 'error' ? '暂时无法确认登录状态' : '暂无访问权限',
    description:
      state.status === 'error'
        ? '请刷新页面重试，或联系管理员。'
        : '请联系管理员确认账号和应用访问权限。',
    children: (
      <>
        {state.status === 'error' && state.requestId ? (
          <p>请求编号：{state.requestId}</p>
        ) : null}
        {recoveryAction}
      </>
    ),
  };
  return renderStatus ? renderStatus(props) : <AccessScreen {...props} />;
}
