import '@testing-library/jest-dom/vitest';
import { render, screen } from '@testing-library/react';
import { App } from 'antd';
import { describe, expect, it } from 'vitest';

import { HttpError } from '@enterprise-rag/api-client';

import { notifyHttpError } from './bus';
import { ErrorNotificationBridge } from './ErrorNotificationBridge';

function renderBridge() {
  return render(
    <App>
      <ErrorNotificationBridge />
    </App>,
  );
}

describe('ErrorNotificationBridge', () => {
  it('routes 403 and server failures to app notifications, but leaves 401 to session handling', async () => {
    renderBridge();
    notifyHttpError(new HttpError(401), {
      method: 'GET',
      path: 'auth/admin/me',
    });
    notifyHttpError(new HttpError(403), {
      method: 'GET',
      path: 'admin/providers',
    });
    expect(await screen.findByText('暂无访问权限')).toBeInTheDocument();

    notifyHttpError(new HttpError(503), {
      method: 'GET',
      path: 'admin/audit-logs',
    });
    expect(
      await screen.findByText('服务暂时不可用，请稍后重试'),
    ).toBeInTheDocument();
    expect(
      screen.queryByText('HTTP request failed (401)'),
    ).not.toBeInTheDocument();
  });

  it('deduplicates repeated failures for the same operation', async () => {
    renderBridge();
    const context = { method: 'GET', path: 'admin/providers' };
    notifyHttpError(new HttpError(403), context);
    notifyHttpError(new HttpError(403), context);

    expect(await screen.findAllByText('暂无访问权限')).toHaveLength(1);
  });
});
