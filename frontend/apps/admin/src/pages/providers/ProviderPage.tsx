import { PageContainer } from '@ant-design/pro-components/layout';

import { PROVIDER_PAGE, ProviderManagement } from '@admin/modules/modelGateway';

export function ProviderPage() {
  return (
    <PageContainer
      title={PROVIDER_PAGE.title}
      content={PROVIDER_PAGE.description}
    >
      <ProviderManagement />
    </PageContainer>
  );
}

export default ProviderPage;
