import { App } from 'antd';
import { useEffect, useRef, useState } from 'react';

import type { LoginAction } from './auth.types';
import { describeLoginError } from './loginError';

export function useLogin(onLogin?: LoginAction) {
  const { notification } = App.useApp();
  const request = useRef<AbortController | null>(null);
  const [isSubmitting, setSubmitting] = useState(false);

  useEffect(
    () => () => {
      request.current?.abort();
      request.current = null;
    },
    [],
  );

  async function handleLogin() {
    if (!onLogin || request.current) return;
    const controller = new AbortController();
    request.current = controller;
    setSubmitting(true);
    try {
      await onLogin(controller.signal);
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
      }
    }
  }

  return { handleLogin, isSubmitting };
}
