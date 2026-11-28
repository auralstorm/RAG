import type {
  ModelAdminView,
  ModelCapability,
} from '@enterprise-rag/api-client';

import type { RegistryStatus } from '../registryMeta';

import type { ModelFormValues } from './modelForms';

/** 依据模型类型与开关解析能力清单；mixed 编辑保留原能力。 */
function resolveCapabilities(
  values: ModelFormValues,
  editor: ModelAdminView | 'create',
): ModelCapability[] {
  if (editor !== 'create' && values.model_type === 'mixed') {
    return [...editor.capabilities];
  }
  if (values.model_type === 'llm') {
    return [
      'chat',
      ...(values.supports_streaming ? (['streaming'] as const) : []),
      ...(values.supports_function_call ? (['tool_call'] as const) : []),
      ...(values.supports_json_mode ? (['json_mode'] as const) : []),
    ];
  }
  if (values.model_type === 'embedding') return ['embedding'];
  return ['reranker'];
}

/** 表单草稿 → 模型公共请求字段（创建/更新共用）。 */
export interface ModelCommonPayload {
  readonly vendor_model_key: string;
  readonly display_name: string;
  readonly capabilities: ModelCapability[];
  readonly tokenizer_version?: string | null;
  readonly max_input_tokens: number;
  readonly context_window: number | null;
  readonly max_output_tokens: number | null;
  readonly embedding_dimension: number | null;
  readonly max_batch_size: number | null;
  readonly rpm_limit?: number | null;
  readonly tpm_limit?: number | null;
  readonly max_concurrency?: number | null;
  readonly status: RegistryStatus;
  readonly is_default: boolean;
  readonly weight: number;
}

export function buildModelCommonPayload(
  values: ModelFormValues,
  editor: ModelAdminView | 'create',
): ModelCommonPayload {
  const capabilities = resolveCapabilities(values, editor);
  const hasChat = capabilities.includes('chat');
  const hasBatch =
    capabilities.includes('embedding') || capabilities.includes('reranker');
  return {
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
}
