import type {
  ModelAdminView,
  ModelCapability,
} from '@enterprise-rag/api-client';

export type ModelType = 'llm' | 'embedding' | 'reranker' | 'mixed';

export const CAPABILITIES: { label: string; value: ModelCapability }[] = [
  { label: 'LLM 对话', value: 'chat' },
  { label: 'Embedding 向量', value: 'embedding' },
  { label: 'Reranker 重排', value: 'reranker' },
];

export const MODEL_CAPABILITY_LABELS: Record<ModelCapability, string> = {
  chat: 'LLM 对话',
  streaming: '流式输出',
  embedding: 'Embedding 向量',
  reranker: 'Reranker 重排',
  tool_call: 'FunctionCall',
  json_mode: 'JSON 模式',
};

export const MODEL_TYPE_OPTIONS: { label: string; value: ModelType }[] = [
  { label: 'LLM 对话', value: 'llm' },
  { label: 'Embedding 向量', value: 'embedding' },
  { label: 'Reranker 重排', value: 'reranker' },
];

export function modelTypeFor(model: ModelAdminView): ModelType {
  const core = model.capabilities.filter((capability) =>
    CAPABILITIES.some((item) => item.value === capability),
  );
  if (core.length !== 1) return 'mixed';
  if (core[0] === 'chat') return 'llm';
  if (core[0] === 'embedding') return 'embedding';
  return 'reranker';
}
