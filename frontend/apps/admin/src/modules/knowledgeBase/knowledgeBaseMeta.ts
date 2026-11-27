import type { KnowledgeBaseAdminView } from '@enterprise-rag/api-client';

export type KnowledgeBaseStatus = KnowledgeBaseAdminView['status'];

export const KNOWLEDGE_BASE_STATUS = {
  ACTIVE: { label: '启用', color: 'success' },
  DISABLED: { label: '已停用', color: 'default' },
  DELETING: { label: '删除中', color: 'warning' },
  DELETED: { label: '已删除', color: 'error' },
} as const satisfies Record<
  KnowledgeBaseStatus,
  { readonly label: string; readonly color: string }
>;

export function formatKnowledgeBaseStatus(status: KnowledgeBaseStatus) {
  return KNOWLEDGE_BASE_STATUS[status];
}
