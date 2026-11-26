import { App, Button, Form, Input } from 'antd';
import { useEffect, useRef, useState } from 'react';

import { describeLoginError } from '@admin/modules/auth';
import type { SessionCredentials } from '@enterprise-rag/shared';

export function AdminLoginForm({
  onLogin,
  accountLabel,
}: {
  readonly onLogin?:
    | ((credentials: SessionCredentials, signal: AbortSignal) => Promise<void>)
    | undefined;
  readonly accountLabel: string;
}) {
  const { notification } = App.useApp();
  const [form] = Form.useForm<SessionCredentials>();
  const request = useRef<AbortController | null>(null);
  const [isSubmitting, setSubmitting] = useState(false);
  useEffect(
    () => () => {
      request.current?.abort();
      request.current = null;
    },
    [],
  );
  async function submit(values: SessionCredentials) {
    if (!onLogin || request.current) return;
    const controller = new AbortController();
    request.current = controller;
    setSubmitting(true);
    try {
      await onLogin(values, controller.signal);
    } catch (error) {
      if (!controller.signal.aborted) {
        const notice = describeLoginError(error);
        notification.error({
          title: notice.title,
          description: notice.description,
          placement: 'topRight',
          duration: 4.5,
        });
      }
    } finally {
      if (request.current === controller) {
        request.current = null;
        setSubmitting(false);
        form.resetFields(['password']);
      }
    }
  }
  return (
    <Form<SessionCredentials>
      form={form}
      name="admin-account-login"
      layout="vertical"
      requiredMark={false}
      disabled={!onLogin || isSubmitting}
      clearOnDestroy
      onFinish={(values) => {
        void submit(values);
      }}
    >
      <Form.Item
        name="username"
        label={accountLabel}
        rules={[
          {
            required: true,
            whitespace: true,
            message: `请输入${accountLabel}。`,
          },
        ]}
      >
        <Input autoComplete="username" size="large" maxLength={128} />
      </Form.Item>
      <Form.Item
        name="password"
        label="密码"
        rules={[{ required: true, message: '请输入密码。' }]}
      >
        <Input.Password
          autoComplete="current-password"
          size="large"
          maxLength={1024}
        />
      </Form.Item>
      <Button
        type="primary"
        size="large"
        block
        htmlType="submit"
        aria-label="登录"
        disabled={!onLogin || isSubmitting}
        loading={isSubmitting}
      >
        登录
      </Button>
    </Form>
  );
}
