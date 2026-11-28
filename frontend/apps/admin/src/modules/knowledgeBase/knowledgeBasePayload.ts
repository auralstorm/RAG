import type {
  CreateKnowledgeBase,
  EmbeddingModelOption,
  KnowledgeBaseAdminView,
  UpdateKnowledgeBase,
} from '@enterprise-rag/api-client';

import type { KnowledgeBaseFormValues } from './knowledgeBaseForms';
import { STATUS_ACTIVE, STATUS_DISABLED } from './knowledgeBaseMeta';

/** 已保存记录 → 表单草稿；非停用状态归一为启用。 */
export function valuesFromKnowledgeBase(
  record: KnowledgeBaseAdminView,
): KnowledgeBaseFormValues {
  return {
    name: record.name,
    description: record.description,
    status: record.status === STATUS_DISABLED ? STATUS_DISABLED : STATUS_ACTIVE,
    embedding_model_id: record.embedding.embedding_model_id,
  };
}

/** 新建知识库初始草稿。 */
export function createKnowledgeBaseInitialValues(
  models: readonly EmbeddingModelOption[],
): KnowledgeBaseFormValues {
  return {
    name: '',
    description: '',
    status: STATUS_ACTIVE,
    embedding_model_id: models[0]?.id ?? '',
  };
}

/** 表单草稿 → 新建知识库请求体。 */
export function buildCreateKnowledgeBasePayload(
  values: KnowledgeBaseFormValues,
  policyVersion: string,
): CreateKnowledgeBase {
  return {
    expected_policy_version: policyVersion,
    confirm: true,
    name: values.name.trim(),
    description: values.description.trim(),
    embedding_model_id: values.embedding_model_id,
  };
}

/** 表单草稿 → 更新知识库请求体；嵌入模型未变化时不下发该字段。 */
export function buildUpdateKnowledgeBasePayload(
  values: KnowledgeBaseFormValues,
  record: KnowledgeBaseAdminView,
  policyVersion: string,
): UpdateKnowledgeBase {
  return {
    expected_policy_version: policyVersion,
    expected_updated_at: record.updated_at,
    confirm: true,
    name: values.name.trim(),
    description: values.description.trim(),
    status: values.status === STATUS_DISABLED ? STATUS_DISABLED : STATUS_ACTIVE,
    ...(values.embedding_model_id === record.embedding.embedding_model_id
      ? {}
      : { embedding_model_id: values.embedding_model_id }),
  };
}
