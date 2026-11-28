import { Result } from 'antd';

import { useSessionState } from '@admin/app/session';

import { KnowledgeDocumentPanel } from './KnowledgeDocumentPanel';

/** Lists persisted document versions and sends the original bytes to the upload API. */
export function KnowledgeDocuments({
  knowledgeBaseId,
  uploadsAllowed = true,
}: {
  readonly knowledgeBaseId: string;
  readonly uploadsAllowed?: boolean;
}) {
  const session = useSessionState();
  const permissionCodes =
    session.status === 'authenticated'
      ? session.authorization.permissionCodes
      : [];
  const canRead =
    permissionCodes.includes('document.read') &&
    permissionCodes.includes('kb.read');
  const canUpload =
    uploadsAllowed &&
    permissionCodes.includes('document.manage') &&
    permissionCodes.includes('kb.manage');

  if (!canRead) return <Result status="403" title="暂无文档查看权限" />;

  // Changing resource, identity or permissions discards the old list and aborts
  // uploads. A delayed result can never restore content from the previous scope.
  const scopeKey = JSON.stringify([
    knowledgeBaseId,
    session.status === 'authenticated' ? session.subjectId : null,
    session.status === 'authenticated'
      ? session.authorization.policyVersion
      : null,
    permissionCodes,
    canUpload,
  ]);

  return (
    <KnowledgeDocumentPanel
      key={scopeKey}
      knowledgeBaseId={knowledgeBaseId}
      uploadsAllowed={uploadsAllowed}
    />
  );
}
