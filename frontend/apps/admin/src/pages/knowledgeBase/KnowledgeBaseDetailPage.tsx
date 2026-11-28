import { PageContainer } from '@ant-design/pro-components/layout';
import { useParams } from 'react-router';

import { KnowledgeBaseDetail } from '@admin/modules/knowledgeBase';

/** Route shell for a KB detail, with current access rechecked by the API. */
export function KnowledgeBaseDetailPage() {
  const { knowledgeBaseId } = useParams();
  if (!knowledgeBaseId) return null;
  return (
    <PageContainer title="">
      <KnowledgeBaseDetail knowledgeBaseId={knowledgeBaseId} />
    </PageContainer>
  );
}

export default KnowledgeBaseDetailPage;
