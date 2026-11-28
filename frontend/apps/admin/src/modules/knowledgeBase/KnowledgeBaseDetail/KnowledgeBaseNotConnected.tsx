import { Empty } from 'antd';

/** 尚未接入的索引版本占位。 */
export function KnowledgeBaseNotConnected() {
  return (
    <Empty
      image={Empty.PRESENTED_IMAGE_SIMPLE}
      description="索引构建、校验与发布流程尚未接入。"
    />
  );
}
