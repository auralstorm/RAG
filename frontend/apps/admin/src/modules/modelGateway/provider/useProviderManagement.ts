import { useEffect, useRef, useState } from 'react';

import { businessClient } from '@admin/api/businessClient';
import { useSessionState } from '@admin/app/session';
import {
  HttpError,
  type ProviderAdminView,
  type CreateProvider,
  type UpdateProvider,
} from '@enterprise-rag/api-client';

import { useProviderList, type ProviderListQuery } from './useProviderList';

export interface ProviderFormValues {
  readonly name: string;
  readonly provider_type: string;
  readonly base_url: string;
  readonly timeout_seconds: number;
  readonly remarks?: string;
  readonly credential?: string | undefined;
  readonly proxy_url?: string | undefined;
  readonly clear_proxy?: boolean;
  readonly confirm: boolean;
}

export function useProviderManagement() {
  const session = useSessionState();
  const policyVersion =
    session.status === 'authenticated'
      ? session.authorization.policyVersion
      : undefined;
  const canManage =
    session.status === 'authenticated' &&
    session.authorization.permissionCodes.includes('provider.manage');
  const [query, setQuery] = useState<ProviderListQuery>({
    page: 1,
    page_size: 20,
  });
  const [revision, setRevision] = useState(0);
  const state = useProviderList(query, revision);
  const [editor, setEditor] = useState<{ provider?: ProviderAdminView } | null>(
    null,
  );
  const [busy, setBusy] = useState(false);
  const [denied, setDenied] = useState<401 | 403>();
  const pending = useRef(false);
  const active = useRef(false);
  const mutation = useRef<AbortController | null>(null);
  const listDenied = state.status === 'error' ? state.accessDenied : undefined;
  const accessDenied = denied ?? listDenied;

  useEffect(() => {
    active.current = true;
    return () => {
      active.current = false;
      mutation.current?.abort();
    };
  }, []);

  function refresh() {
    setRevision((value) => value + 1);
  }
  function closeEditor() {
    if (!pending.current) setEditor(null);
  }

  async function write(
    operation: (signal: AbortSignal) => Promise<unknown>,
    after?: () => void,
  ) {
    if (pending.current || !policyVersion || !canManage || accessDenied) return;
    pending.current = true;
    const controller = new AbortController();
    mutation.current = controller;
    setBusy(true);
    try {
      await operation(controller.signal);
      if (!active.current) return;
      setEditor(null);
      after?.();
      refresh();
    } catch (error) {
      if (!active.current) return;
      setEditor(null);
      if (
        error instanceof HttpError &&
        (error.status === 401 || error.status === 403)
      )
        setDenied(error.status);
      else refresh();
    } finally {
      pending.current = false;
      mutation.current = null;
      if (active.current) setBusy(false);
    }
  }

  function save(values: ProviderFormValues) {
    if (!policyVersion || !canManage || !editor || !values.confirm) return;
    const common: CreateProvider = {
      name: values.name.trim(),
      provider_type: values.provider_type,
      base_url: values.base_url,
      timeout_seconds: values.timeout_seconds,
      remarks: values.remarks ?? '',
      expected_policy_version: policyVersion,
      confirm: true,
      ...(values.credential ? { credential: values.credential } : {}),
      ...(values.proxy_url ? { proxy_url: values.proxy_url } : {}),
    };
    const provider = editor.provider;
    return write((signal) =>
      provider
        ? businessClient.providers.update(
            provider.id,
            {
              ...common,
              expected_config_version: provider.config_version,
              clear_proxy: values.clear_proxy ?? false,
            },
            signal,
          )
        : businessClient.providers.create(common, signal),
    );
  }

  function changeStatus(provider: ProviderAdminView) {
    if (!policyVersion || !canManage) return;
    const payload: UpdateProvider = {
      expected_policy_version: policyVersion,
      expected_config_version: provider.config_version,
      confirm: true,
      clear_proxy: false,
      status: provider.status === 'ACTIVE' ? 'DISABLED' : 'ACTIVE',
    };
    return write((signal) =>
      businessClient.providers.update(provider.id, payload, signal),
    );
  }

  function remove(provider: ProviderAdminView) {
    if (!policyVersion || !canManage) return;
    return write(
      (signal) =>
        businessClient.providers.delete(
          provider.id,
          {
            expected_policy_version: policyVersion,
            expected_config_version: provider.config_version,
            confirm: true,
          },
          signal,
        ),
      () => {
        if (state.items.length === 1 && query.page > 1)
          setQuery((current) => ({ ...current, page: current.page - 1 }));
      },
    );
  }

  return {
    state,
    query,
    setQuery,
    busy,
    accessDenied,
    editor: canManage && !accessDenied ? editor : null,
    openEditor: (provider?: ProviderAdminView) => {
      if (!accessDenied && canManage && !pending.current)
        setEditor(provider ? { provider } : {});
    },
    closeEditor,
    refresh,
    save,
    changeStatus,
    remove,
    canManage,
  };
}
