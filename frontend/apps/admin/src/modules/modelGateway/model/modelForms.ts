import type { RegistryStatus } from '../registryMeta';

import type { ModelType } from './modelMeta';

/** 模型抽屉表单草稿值，与后台 DTO 分离。 */
export interface ModelFormValues {
  readonly provider_id?: string | undefined;
  readonly vendor_model_key: string;
  readonly display_name: string;
  readonly model_type: ModelType;
  readonly status: RegistryStatus;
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
