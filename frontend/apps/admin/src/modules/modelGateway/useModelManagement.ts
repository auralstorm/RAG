import { App as AntdApp } from 'antd';
import { useState } from 'react';

import { businessClient } from '@admin/api/businessClient';
import { useSessionState } from '@admin/app/session';
import {
  HttpError,
  type CreateModel,
  type ModelAdminView,
  type ModelCapability,
  type UpdateModel,
} from '@enterprise-rag/api-client';

import type { ModelType } from './modelMeta';
import { useModelList, useProviderOptions } from './useModelList';

export interface ModelFormValues {
  readonly provider_id?: string | undefined;
  readonly vendor_model_key: string;
  readonly display_name: string;
  readonly model_type: ModelType;
  readonly status: 'ACTIVE' | 'DISABLED';
  readonly supports_streaming: boolean;
  readonly supports_function_call: boolean;
  readonly supports_json_mode: boolean;
  readonly tokenizer_version?: string | undefined;
  readonly max_input_tokens: number;
  readonly context_window?: number | undefined;
  readonly max_output_tokens?: number | undefined;
  readonly embedding_dimension?: number | undefined;
  readonly max_batch_size?: number | undefined;
  readonly rpm_limit?: number | undefined;
  readonly tpm_limit?: number | undefined;
  readonly max_concurrency?: number | undefined;
  readonly is_default: boolean;
  readonly weight: number;
}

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
  const activeProviders = providerOptions.providers.filter(
    (provider) => provider.status === 'ACTIVE',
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

    const capabilities: ModelCapability[] =
      editor !== 'create' && values.model_type === 'mixed'
        ? [...editor.capabilities]
        : values.model_type === 'llm'
          ? [
              'chat',
              ...(values.supports_streaming ? (['streaming'] as const) : []),
              ...(values.supports_function_call
                ? (['tool_call'] as const)
                : []),
              ...(values.supports_json_mode ? (['json_mode'] as const) : []),
            ]
          : values.model_type === 'embedding'
            ? ['embedding']
            : ['reranker'];

    const hasChat = capabilities.includes('chat');
    const hasBatch =
      capabilities.includes('embedding') || capabilities.includes('reranker');
    const common = {
      vendor_model_key: values.vendor_model_key.trim(),
      display_name: values.display_name.trim(),
      capabilities,
      ...(values.tokenizer_version === undefined
        ? {}
        : { tokenizer_version: values.tokenizer_version.trim() || null }),
      max_input_tokens: values.max_input_tokens,
      context_window: hasChat ? (values.context_window ?? null) : null,
      max_output_tokens: hasChat ? (values.max_output_tokens ?? null) : null,
      embedding_dimension: capabilities.includes('embedding')
        ? (values.embedding_dimension ?? null)
        : null,
      max_batch_size: hasBatch ? (values.max_batch_size ?? null) : null,
      ...(values.rpm_limit ? { rpm_limit: values.rpm_limit } : {}),
      ...(values.tpm_limit ? { tpm_limit: values.tpm_limit } : {}),
      ...(values.max_concurrency
        ? { max_concurrency: values.max_concurrency }
        : {}),
      status: values.status,
      is_default: values.is_default,
      weight: values.weight,
    };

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
        status: model.status === 'ACTIVE' ? 'DISABLED' : 'ACTIVE',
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
