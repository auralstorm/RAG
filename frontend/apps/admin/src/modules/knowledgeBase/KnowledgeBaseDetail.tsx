import {
  Alert,
  Button,
  Descriptions,
  Empty,
  Result,
  Space,
  Spin,
  Tabs,
  Tag,
  Typography,
} from 'antd';
import { useEffect, useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router';

import { businessClient } from '@admin/api/businessClient';
import { useSessionState } from '@admin/app/session';
import {
  HttpError,
  type KnowledgeBaseAdminView,
} from '@enterprise-rag/api-client';

import { formatKnowledgeBaseStatus } from './knowledgeBaseMeta';
import { KnowledgeBasePermissions } from './KnowledgeBasePermissions';
import { KnowledgeDocuments } from './KnowledgeDocuments';

type DetailState =
  | {
      readonly knowledgeBaseId: string;
      readonly status: 'ready';
      readonly knowledgeBase: KnowledgeBaseAdminView;
    }
  | {
      readonly knowledgeBaseId: string;
      readonly status: 'error';
      readonly httpStatus?: number;
    };

const tabs = ['overview', 'documents', 'permissions', 'index'] as const;
type KnowledgeBaseTab = (typeof tabs)[number];

function isKnowledgeBaseTab(value: string | null): value is KnowledgeBaseTab {
  return value !== null && tabs.includes(value as KnowledgeBaseTab);
}

function formatUtcTimestamp(value: string) {
  return `${new Date(value).toISOString().replace('T', ' ').replace('Z', ' UTC')}`;
}

function Overview({
  knowledgeBase,
}: {
  readonly knowledgeBase: KnowledgeBaseAdminView;
}) {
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

function NotConnected({ area }: { readonly area: '文档管理' | '索引版本' }) {
  return (
    <Empty
      image={Empty.PRESENTED_IMAGE_SIMPLE}
      description={
        area === '文档管理'
          ? '文档上传与处理流程将在 P2-04 接入。'
          : '索引构建、校验与发布流程尚未接入。'
      }
    />
  );
}

/** Loads resource-scoped KB facts and renders only the supported detail tabs. */
export function KnowledgeBaseDetail({
  knowledgeBaseId,
}: {
  readonly knowledgeBaseId: string;
}) {
  const session = useSessionState();
  const permissionCodes =
    session.status === 'authenticated'
      ? session.authorization.permissionCodes
      : [];
  const canReadAcl = permissionCodes.includes('acl.read');
  const [searchParams, setSearchParams] = useSearchParams();
  const navigate = useNavigate();
  const [detail, setDetail] = useState<DetailState>();
  const selectedTab = searchParams.get('tab');
  const activeTab =
    isKnowledgeBaseTab(selectedTab) &&
    (selectedTab !== 'permissions' || canReadAcl)
      ? selectedTab
      : 'overview';

  useEffect(() => {
    const controller = new AbortController();
    void businessClient.knowledgeBases
      .get(knowledgeBaseId, controller.signal)
      .then((knowledgeBase) => {
        if (!controller.signal.aborted)
          setDetail({
            knowledgeBaseId,
            status: 'ready',
            knowledgeBase,
          });
      })
      .catch((error: unknown) => {
        if (controller.signal.aborted) return;
        setDetail({
          knowledgeBaseId,
          status: 'error',
          ...(error instanceof HttpError ? { httpStatus: error.status } : {}),
        });
      });
    return () => controller.abort();
  }, [knowledgeBaseId]);

  function changeTab(key: string) {
    setSearchParams((current) => {
      const next = new URLSearchParams(current);
      if (key === 'overview') next.delete('tab');
      else next.set('tab', key);
      return next;
    });
  }

  if (!detail || detail.knowledgeBaseId !== knowledgeBaseId)
    return (
      <div style={{ display: 'grid', minHeight: 240, placeItems: 'center' }}>
        <Spin size="large" description="正在加载知识库…" />
      </div>
    );

  if (detail.status === 'error') {
    if (detail.httpStatus === 401 || detail.httpStatus === 403)
      return (
        <Result
          status={detail.httpStatus === 401 ? 'error' : '403'}
          title={detail.httpStatus === 401 ? '登录已过期' : '暂无访问权限'}
          subTitle="知识库可能不存在，或当前账号没有读取权限。"
          extra={
            <Button onClick={() => navigate('/admin/knowledge-bases')}>
              返回列表
            </Button>
          }
        />
      );
    return (
      <Result
        status={detail.httpStatus === 404 ? '404' : 'error'}
        title={detail.httpStatus === 404 ? '知识库不存在' : '知识库读取失败'}
        subTitle="请检查错误通知，或返回列表重新选择知识库。"
        extra={
          <Button onClick={() => navigate('/admin/knowledge-bases')}>
            返回列表
          </Button>
        }
      />
    );
  }

  const knowledgeBase = detail.knowledgeBase;
  const status = formatKnowledgeBaseStatus(knowledgeBase.status);
  return (
    <Space orientation="vertical" size="large" style={{ display: 'flex' }}>
      <Button type="link" onClick={() => navigate('/admin/knowledge-bases')}>
        ← 返回知识库列表
      </Button>
      <Space align="center" wrap>
        <Typography.Title level={3} style={{ margin: 0 }}>
          {knowledgeBase.name}
        </Typography.Title>
        <Tag color={status.color}>{status.label}</Tag>
      </Space>
      <Typography.Paragraph type="secondary" style={{ margin: 0 }}>
        {knowledgeBase.description || '暂无描述'}
      </Typography.Paragraph>
      <Tabs
        activeKey={activeTab}
        onChange={changeTab}
        items={[
          {
            key: 'overview',
            label: '概览',
            children: <Overview knowledgeBase={knowledgeBase} />,
          },
          {
            key: 'documents',
            label: '文档',
            children: (
              <KnowledgeDocuments
                knowledgeBaseId={knowledgeBase.id}
                uploadsAllowed={
                  knowledgeBase.status === 'ACTIVE' ||
                  knowledgeBase.status === 'DISABLED'
                }
              />
            ),
          },
          ...(canReadAcl
            ? [
                {
                  key: 'permissions',
                  label: '权限',
                  children: (
                    <KnowledgeBasePermissions
                      knowledgeBaseId={knowledgeBase.id}
                    />
                  ),
                },
              ]
            : []),
          {
            key: 'index',
            label: '索引版本',
            children: <NotConnected area="索引版本" />,
          },
        ]}
      />
    </Space>
  );
}
