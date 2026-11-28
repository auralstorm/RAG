import { App as AntdApp } from 'antd';
import { useState } from 'react';

import { businessClient } from '@admin/api/businessClient';
import { useSessionState } from '@admin/app/session';
import {
  HttpError,
  type CreateModel,
  type ModelAdminView,
  type UpdateModel,
} from '@enterprise-rag/api-client';

import { isActiveStatus, toggleStatus } from '../registryMeta';

import type { ModelFormValues } from './modelForms';
import { buildModelCommonPayload } from './modelPayload';
import { useModelList, useProviderOptions } from './useModelList';

type DeniedStatus = 401 | 403;

function deniedStatus(error: unknown): DeniedStatus | undefined {
  return error instanceof HttpError &&
    (error.status === 401 || error.status === 403)
    ? error.status
    : undefined;
}

export function useModelManagement() {
  const session = useSessionState();
  const policyVersion =
    session.status === 'authenticated'
      ? session.authorization.policyVersion
      : undefined;
  const canManage =
    session.status === 'authenticated' &&
    session.authorization.permissionCodes.includes('model.manage');

  const [selectedProviderId, setSelectedProviderId] = useState<string>();
  const [page, setPage] = useState(1);
  const [busy, setBusy] = useState(false);
  const [denied, setDenied] = useState<DeniedStatus>();
  const [editor, setEditor] = useState<ModelAdminView | 'create' | null>(null);
  const [refreshKey, setRefreshKey] = useState(0);
  const { message } = AntdApp.useApp();

  const providerOptions = useProviderOptions();
  const providerId = selectedProviderId ?? providerOptions.providers[0]?.id;
  const modelList = useModelList(providerId, page, refreshKey);

  const accessDenied =
    denied ?? providerOptions.accessDenied ?? modelList.accessDenied;
  const activeProviders = providerOptions.providers.filter((provider) =>
    isActiveStatus(provider.status),
  );
  const selectedProvider = providerOptions.providers.find(
    (provider) => provider.id === providerId,
  );

  function refresh() {
    setRefreshKey((value) => value + 1);
  }

  function openEditor(model?: ModelAdminView) {
    if (accessDenied || !canManage) return;
    setEditor(model ?? 'create');
  }

  function closeEditor() {
    if (!busy) setEditor(null);
  }

  async function save(values: ModelFormValues) {
    const targetProviderId =
      editor === 'create' ? values.provider_id : editor?.provider_id;
    if (!targetProviderId || !policyVersion || !canManage || !editor) return;

    const common = buildModelCommonPayload(values, editor);

    setBusy(true);
    try {
      if (editor === 'create') {
        const payload: CreateModel = {
          ...common,
          expected_policy_version: policyVersion,
          confirm: true,
        };
        await businessClient.models.create(targetProviderId, payload);
      } else {
        const payload: UpdateModel = {
          ...common,
          expected_policy_version: policyVersion,
          expected_config_version: editor.config_version,
          confirm: true,
        };
        await businessClient.models.update(editor.id, payload);
      }
      setEditor(null);
      setPage(1);
      if (providerId !== targetProviderId)
        setSelectedProviderId(targetProviderId);
      refresh();
      message.success('模型配置已保存');
    } catch (error) {
      const status = deniedStatus(error);
      if (status) setDenied(status);
    } finally {
      setBusy(false);
    }
  }

  async function changeStatus(model: ModelAdminView) {
    if (!policyVersion || !canManage) return;
    setBusy(true);
    try {
      await businessClient.models.update(model.id, {
        expected_policy_version: policyVersion,
        expected_config_version: model.config_version,
        confirm: true,
        status: toggleStatus(model.status),
      });
      refresh();
    } catch (error) {
      const status = deniedStatus(error);
      if (status) setDenied(status);
    } finally {
      setBusy(false);
    }
  }

  async function remove(model: ModelAdminView) {
    if (!policyVersion || !canManage) return;
    setBusy(true);
    try {
      await businessClient.models.delete(model.id, {
        expected_policy_version: policyVersion,
        expected_config_version: model.config_version,
        confirm: true,
      });
      if (modelList.items.length === 1 && page > 1)
        setPage((value) => value - 1);
      else refresh();
    } catch (error) {
      const status = deniedStatus(error);
      if (status) setDenied(status);
    } finally {
      setBusy(false);
    }
  }

  return {
    providers: providerOptions.providers,
    activeProviders,
    selectedProvider,
    items: modelList.items,
    total: modelList.total,
    loading: modelList.loading,
    error: modelList.error,
    accessDenied,
    providerId,
    setProviderId: setSelectedProviderId,
    page,
    setPage,
    busy,
    editor,
    canManage,
    openEditor,
    closeEditor,
    refresh,
    save,
    changeStatus,
    remove,
  };
}
