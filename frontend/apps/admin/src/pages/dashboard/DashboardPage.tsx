import { PageContainer } from '@ant-design/pro-components/layout';
import { Card, Col, Row, Statistic } from 'antd';

export function DashboardPage() {
  return (
    <PageContainer
      title="仪表盘"
      content="后台概览占位页，后续在此补充关键指标与常用快捷入口。"
    >
      <Row gutter={[16, 16]}>
        <Col xs={24} md={8}>
          <Card variant="borderless">
            <Statistic title="待补充指标" value={0} suffix="项" />
          </Card>
        </Col>
      </Row>
    </PageContainer>
  );
}

export default DashboardPage;
