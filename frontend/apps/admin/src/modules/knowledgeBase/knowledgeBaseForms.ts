import type { GrantView } from '@enterprise-rag/api-client';

import type { KnowledgeBaseStatus } from './knowledgeBaseMeta';

/** 知识库抽屉表单草稿值，与后台 DTO 分离。 */
export interface KnowledgeBaseFormValues {
  readonly name: string;
  readonly description: string;
  readonly status: KnowledgeBaseStatus;
  readonly embedding_model_id: string;
}

/** 知识库授权抽屉的草稿值，与实际 Grant DTO 分离。 */
export interface GrantFormValues {
  readonly scope: 'admin' | 'chat' | 'both';
  readonly principalType: 'USER' | 'ROLE';
  readonly principalId: string;
  readonly permission: GrantView['grant']['permission'];
}
