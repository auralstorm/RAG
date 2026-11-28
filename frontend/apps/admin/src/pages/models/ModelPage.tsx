import { PageContainer } from '@ant-design/pro-components/layout';

import { ModelManagement } from '@admin/modules/modelGateway';

export function ModelPage() {
  return (
    <PageContainer
      title="模型管理"
      content="注册模型并配置能力、上下文与调用限制。"
    >
      <ModelManagement />
    </PageContainer>
  );
}

export default ModelPage;
