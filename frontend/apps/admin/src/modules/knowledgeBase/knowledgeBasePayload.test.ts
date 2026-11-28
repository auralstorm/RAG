import { expect, it } from 'vitest';

import type {
  EmbeddingModelOption,
  KnowledgeBaseAdminView,
} from '@enterprise-rag/api-client';

import type { KnowledgeBaseFormValues } from './knowledgeBaseForms';
import {
  buildCreateKnowledgeBasePayload,
  buildUpdateKnowledgeBasePayload,
  createKnowledgeBaseInitialValues,
  valuesFromKnowledgeBase,
} from './knowledgeBasePayload';

function makeRecord(
  overrides: Partial<KnowledgeBaseAdminView> = {},
): KnowledgeBaseAdminView {
  return {
    id: 'kb-1',
    name: '研发库',
    description: '内部资料',
    status: 'ACTIVE',
    updated_at: '2026-11-28T00:00:00Z',
    embedding: { embedding_model_id: 'emb-1' },
    ...overrides,
  } as unknown as KnowledgeBaseAdminView;
}

function makeValues(
  overrides: Partial<KnowledgeBaseFormValues> = {},
): KnowledgeBaseFormValues {
  return {
    name: '  研发库  ',
    description: '  内部资料  ',
    status: 'ACTIVE',
    embedding_model_id: 'emb-1',
    ...overrides,
  };
}

const models: readonly EmbeddingModelOption[] = [
  { id: 'emb-1', name: 'BGE-M3' },
  { id: 'emb-2', name: 'GTE' },
] as unknown as readonly EmbeddingModelOption[];

it('已停用记录映射为停用草稿，其余非停用状态归一为启用', () => {
  expect(valuesFromKnowledgeBase(makeRecord({ status: 'DISABLED' }))).toEqual(
    expect.objectContaining({ status: 'DISABLED' }),
  );
  expect(
    valuesFromKnowledgeBase(makeRecord({ status: 'DELETING' })).status,
  ).toBe('ACTIVE');
  expect(
    valuesFromKnowledgeBase(makeRecord({ status: 'DELETED' })).status,
  ).toBe('ACTIVE');
});

it('记录草稿回填名称、描述与嵌入模型', () => {
  const record = makeRecord();
  expect(valuesFromKnowledgeBase(record)).toEqual({
    name: '研发库',
    description: '内部资料',
    status: 'ACTIVE',
    embedding_model_id: 'emb-1',
  });
});

it('新建草稿为空，默认取首个嵌入模型；无模型时模型 id 为空串', () => {
  expect(createKnowledgeBaseInitialValues(models)).toEqual({
    name: '',
    description: '',
    status: 'ACTIVE',
    embedding_model_id: 'emb-1',
  });
  expect(createKnowledgeBaseInitialValues([])).toEqual(
    expect.objectContaining({ embedding_model_id: '' }),
  );
});

it('新建请求体裁剪空白并携带策略版本与确认标记，不下发状态', () => {
  const payload = buildCreateKnowledgeBasePayload(makeValues(), 'v1');
  expect(payload).toEqual({
    expected_policy_version: 'v1',
    confirm: true,
    name: '研发库',
    description: '内部资料',
    embedding_model_id: 'emb-1',
  });
});

it('更新请求体携带更新时间戳与确认标记', () => {
  const payload = buildUpdateKnowledgeBasePayload(
    makeValues(),
    makeRecord(),
    'v1',
  );
  expect(payload.expected_policy_version).toBe('v1');
  expect(payload.expected_updated_at).toBe('2026-11-28T00:00:00Z');
  expect(payload.confirm).toBe(true);
});

it('嵌入模型未变化时不下发该字段，变化时下发', () => {
  const unchanged = buildUpdateKnowledgeBasePayload(
    makeValues(),
    makeRecord(),
    'v1',
  );
  expect(unchanged).not.toHaveProperty('embedding_model_id');

  const changed = buildUpdateKnowledgeBasePayload(
    makeValues({ embedding_model_id: 'emb-2' }),
    makeRecord(),
    'v1',
  );
  expect(changed.embedding_model_id).toBe('emb-2');
});
