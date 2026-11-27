import { PageContainer } from '@ant-design/pro-components/layout';

import { KnowledgeBaseManagement } from '@admin/modules/knowledgeBase';

/** Route shell for the knowledge base management list. */
export function KnowledgeBasePage() {
  return (
    <PageContainer
      title="知识库"
      content="管理知识库基础信息、向量模型绑定与授权关系。文档入库和索引流程将分阶段接入。"
    >
      <KnowledgeBaseManagement />
    </PageContainer>
  );
}

export default KnowledgeBasePage;
