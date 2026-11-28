import { Button, Result, Space, Spin, Tabs, Tag, Typography } from 'antd';
import { useNavigate, useSearchParams } from 'react-router';

import { useSessionState } from '@admin/app/session';

import {
  formatKnowledgeBaseStatus,
  isEditableStatus,
} from '../knowledgeBaseMeta';
import { KnowledgeBasePermissions } from '../KnowledgeBasePermissions';
import { KnowledgeDocuments } from '../KnowledgeDocuments';
import { useKnowledgeBaseDetail } from '../useKnowledgeBaseDetail';

import { KnowledgeBaseNotConnected } from './KnowledgeBaseNotConnected';
import { KnowledgeBaseOverview } from './KnowledgeBaseOverview';

const tabs = ['overview', 'documents', 'permissions', 'index'] as const;
type KnowledgeBaseTab = (typeof tabs)[number];

function isKnowledgeBaseTab(value: string | null): value is KnowledgeBaseTab {
  return value !== null && tabs.includes(value as KnowledgeBaseTab);
}

interface KnowledgeBaseDetailProps {
  readonly knowledgeBaseId: string;
}

/** Loads resource-scoped KB facts and renders only the supported detail tabs. */
export function KnowledgeBaseDetail({
  knowledgeBaseId,
}: KnowledgeBaseDetailProps) {
  const session = useSessionState();
  const permissionCodes =
    session.status === 'authenticated'
      ? session.authorization.permissionCodes
      : [];
  const canReadAcl = permissionCodes.includes('acl.read');
  const [searchParams, setSearchParams] = useSearchParams();
  const navigate = useNavigate();
  const detail = useKnowledgeBaseDetail(knowledgeBaseId);
  const selectedTab = searchParams.get('tab');
  const activeTab =
    isKnowledgeBaseTab(selectedTab) &&
    (selectedTab !== 'permissions' || canReadAcl)
      ? selectedTab
      : 'overview';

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
            children: <KnowledgeBaseOverview knowledgeBase={knowledgeBase} />,
          },
          {
            key: 'documents',
            label: '文档',
            children: (
              <KnowledgeDocuments
                knowledgeBaseId={knowledgeBase.id}
                uploadsAllowed={isEditableStatus(knowledgeBase.status)}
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
            children: <KnowledgeBaseNotConnected />,
          },
        ]}
      />
    </Space>
  );
}
