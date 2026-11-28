import { Alert, Descriptions, Space, Tag, Typography } from 'antd';

import type { KnowledgeBaseAdminView } from '@enterprise-rag/api-client';

import { formatKnowledgeBaseStatus } from '../knowledgeBaseMeta';

function formatUtcTimestamp(value: string) {
  return `${new Date(value).toISOString().replace('T', ' ').replace('Z', ' UTC')}`;
}

interface KnowledgeBaseOverviewProps {
  readonly knowledgeBase: KnowledgeBaseAdminView;
}

export function KnowledgeBaseOverview({
  knowledgeBase,
}: KnowledgeBaseOverviewProps) {
  const status = formatKnowledgeBaseStatus(knowledgeBase.status);
  return (
    <Space orientation="vertical" size="large" style={{ display: 'flex' }}>
      <Descriptions title="基础信息" bordered column={{ xs: 1, sm: 2 }}>
        <Descriptions.Item label="名称">{knowledgeBase.name}</Descriptions.Item>
        <Descriptions.Item label="状态">
          <Tag color={status.color}>{status.label}</Tag>
        </Descriptions.Item>
        <Descriptions.Item label="描述" span={{ xs: 1, sm: 2 }}>
          {knowledgeBase.description || '暂无描述'}
        </Descriptions.Item>
        <Descriptions.Item label="嵌入模型">
          {knowledgeBase.embedding_model_name}
        </Descriptions.Item>
        <Descriptions.Item label="向量维度">
          {knowledgeBase.embedding.dimensions.toLocaleString()} 维
        </Descriptions.Item>
        <Descriptions.Item label="创建时间">
          {formatUtcTimestamp(knowledgeBase.created_at)}
        </Descriptions.Item>
        <Descriptions.Item label="更新时间">
          {formatUtcTimestamp(knowledgeBase.updated_at)}
        </Descriptions.Item>
        <Descriptions.Item label="创建人 ID" span={{ xs: 1, sm: 2 }}>
          <Typography.Text copyable>{knowledgeBase.created_by}</Typography.Text>
        </Descriptions.Item>
      </Descriptions>
      <Alert
        type="info"
        showIcon
        title="向量绑定"
        description={`当前绑定由服务端固定为模型 ${knowledgeBase.embedding_model_name}、配置版本 ${knowledgeBase.embedding.config_version} 和 ${knowledgeBase.embedding.dimensions} 维向量空间。`}
      />
    </Space>
  );
}
