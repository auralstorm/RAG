import { expect, it } from 'vitest';

import type { ModelAdminView } from '@enterprise-rag/api-client';

import type { ModelFormValues } from './modelForms';
import { buildModelCommonPayload } from './modelPayload';

function makeValues(overrides: Partial<ModelFormValues> = {}): ModelFormValues {
  return {
    vendor_model_key: '  chat-1  ',
    display_name: '  Chat  ',
    model_type: 'llm',
    status: 'ACTIVE',
    supports_streaming: true,
    supports_function_call: false,
    supports_json_mode: false,
    max_input_tokens: 32000,
    context_window: 32768,
    max_output_tokens: 4096,
    embedding_dimension: undefined,
    max_batch_size: undefined,
    is_default: false,
    weight: 1,
    ...overrides,
  };
}

const mixedModel = {
  id: 'model-1',
  capabilities: ['chat', 'embedding'],
} as unknown as ModelAdminView;

it('LLM 汇总对话能力并保留对话上下文字段', () => {
  const payload = buildModelCommonPayload(
    makeValues({
      supports_function_call: true,
      supports_json_mode: true,
    }),
    'create',
  );
  expect(payload.capabilities).toEqual([
    'chat',
    'streaming',
    'tool_call',
    'json_mode',
  ]);
  expect(payload.context_window).toBe(32768);
  expect(payload.max_output_tokens).toBe(4096);
  expect(payload.embedding_dimension).toBeNull();
  expect(payload.max_batch_size).toBeNull();
});

it('Embedding 汇总向量能力并保留维度与批次字段', () => {
  const payload = buildModelCommonPayload(
    makeValues({
      model_type: 'embedding',
      embedding_dimension: 1024,
      max_batch_size: 32,
    }),
    'create',
  );
  expect(payload.capabilities).toEqual(['embedding']);
  expect(payload.context_window).toBeNull();
  expect(payload.max_output_tokens).toBeNull();
  expect(payload.embedding_dimension).toBe(1024);
  expect(payload.max_batch_size).toBe(32);
});

it('Reranker 汇总重排能力并保留批次字段', () => {
  const payload = buildModelCommonPayload(
    makeValues({ model_type: 'reranker', max_batch_size: 16 }),
    'create',
  );
  expect(payload.capabilities).toEqual(['reranker']);
  expect(payload.max_batch_size).toBe(16);
});

it('mixed 编辑保留原有能力清单', () => {
  const payload = buildModelCommonPayload(
    makeValues({ model_type: 'mixed' }),
    mixedModel,
  );
  expect(payload.capabilities).toEqual(['chat', 'embedding']);
});

it('未填 tokenizer 不下发，空串归一为 null', () => {
  expect(buildModelCommonPayload(makeValues(), 'create')).not.toHaveProperty(
    'tokenizer_version',
  );
  const cleared = buildModelCommonPayload(
    makeValues({ tokenizer_version: '   ' }),
    'create',
  );
  expect(cleared.tokenizer_version).toBeNull();
});

it('限流额度为空时不下发对应字段', () => {
  const payload = buildModelCommonPayload(makeValues(), 'create');
  expect(payload).not.toHaveProperty('rpm_limit');
  expect(payload).not.toHaveProperty('tpm_limit');
  expect(payload).not.toHaveProperty('max_concurrency');
});
