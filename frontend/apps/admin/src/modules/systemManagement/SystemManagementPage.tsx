import { PageContainer } from '@ant-design/pro-components/layout';
import { Alert, Card, Empty } from 'antd';

export interface SystemManagementPageProps {
  readonly title: string;
  readonly description: string;
  readonly sourceStatus: string;
  readonly note?: string;
}

/** Shared page shell for system administration areas whose management APIs are pending. */
export function SystemManagementPage({
  title,
  description,
  sourceStatus,
  note,
}: SystemManagementPageProps) {
  return (
    <PageContainer title={title} content={description}>
      <Card>
        <Alert
          showIcon
          type="info"
          title={sourceStatus}
          description={note}
          style={{ marginBottom: 24 }}
        />
        <Empty description="暂无可展示的数据" />
      </Card>
    </PageContainer>
  );
}
