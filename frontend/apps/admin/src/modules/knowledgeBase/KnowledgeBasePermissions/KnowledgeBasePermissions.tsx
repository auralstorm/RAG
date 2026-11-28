import {
  Alert,
  Button,
  Descriptions,
  Drawer,
  Empty,
  Form,
  Popconfirm,
  Result,
  Segmented,
  Select,
  Space,
  Table,
  Tag,
  Typography,
  type TableColumnsType,
} from 'antd';
import { useDeferredValue, useState } from 'react';

import type { GrantView } from '@enterprise-rag/api-client';

import type { GrantFormValues } from '../knowledgeBaseForms';
import { useKnowledgePermissions } from '../useKnowledgePermissions';

type Application = GrantView['application'];
type Grant = GrantView['grant'];
type PrincipalType = GrantFormValues['principalType'];

interface KnowledgeBasePermissionsProps {
  readonly knowledgeBaseId: string;
}

function principalTypeLabel(type: Grant['principal_type']) {
  const labels: Record<Grant['principal_type'], string> = {
    USER: '用户',
    ROLE: '角色',
    GROUP: '部门 / 用户组',
    ADMIN_USER: '管理员账号',
    EMPLOYEE: '员工身份',
  };
  return labels[type];
}

/** Presents Admin management and Chat retrieval ACLs as separate capabilities. */
export function KnowledgeBasePermissions({
  knowledgeBaseId,
}: KnowledgeBasePermissionsProps) {
  const [userSearchInput, setUserSearchInput] = useState('');
  const userSearch = useDeferredValue(userSearchInput.trim());
  const {
    grants,
    loadState,
    accessDenied,
    busy,
    setApplication,
    canManageAcl,
    users,
    assignableRoles,
    assignableUsers,
    rolesById,
    refresh,
    submitGrant,
    revokeGrant,
  } = useKnowledgePermissions(knowledgeBaseId, userSearch);
  const [form] = Form.useForm<GrantFormValues>();
  const [drawerApplication, setDrawerApplication] = useState<Application>();
  const principalType = Form.useWatch('principalType', form) as
    PrincipalType | undefined;
  const selectedApplication = drawerApplication;

  if (accessDenied)
    return (
      <Result
        status={accessDenied === 401 ? 'error' : '403'}
        title={accessDenied === 401 ? '登录已过期' : '暂无授权查看权限'}
        subTitle="请重新确认登录状态和知识库权限。"
      />
    );

  function openDrawer(application: Application) {
    setApplication(application);
    form.resetFields();
    form.setFieldsValue({ principalType: 'USER', permission: 'READ' });
    setDrawerApplication(application);
  }

  function closeDrawer() {
    if (busy) return;
    setDrawerApplication(undefined);
    form.resetFields();
  }

  async function saveGrant() {
    if (!selectedApplication) return;
    const values = await form.validateFields();
    if (await submitGrant(values)) closeDrawer();
  }

  function columns(): TableColumnsType<GrantView> {
    return [
      {
        title: '授权对象',
        key: 'principal',
        render: (_value, item) => {
          const grant = item.grant;
          const role =
            grant.principal_type === 'ROLE'
              ? rolesById.get(grant.principal_id)
              : undefined;
          const user =
            grant.principal_type === 'USER'
              ? users.find((candidate) => candidate.id === grant.principal_id)
              : undefined;
          return (
            <Space orientation="vertical" size={2}>
              <Typography.Text>
                {role?.name ??
                  user?.display_name ??
                  principalTypeLabel(grant.principal_type)}
              </Typography.Text>
              {role ? (
                <Typography.Text type="secondary">{role.code}</Typography.Text>
              ) : user ? (
                <Typography.Text type="secondary">
                  {user.username}
                </Typography.Text>
              ) : (
                <Typography.Text type="secondary" copyable>
                  {grant.principal_id}
                </Typography.Text>
              )}
            </Space>
          );
        },
      },
      {
        title: '权限',
        dataIndex: ['grant', 'permission'],
        width: 120,
        render: (_value, item) => (
          <Tag
            color={item.grant.permission === 'MANAGE' ? 'orange' : 'processing'}
          >
            {item.grant.permission === 'MANAGE' ? '管理' : '读取'}
          </Tag>
        ),
      },
      {
        title: '操作',
        key: 'action',
        width: 120,
        render: (_value, item) =>
          canManageAcl ? (
            <Popconfirm
              title="撤销这条知识库授权？"
              description="撤销后，该授权对象将失去对应范围的知识库访问权。"
              okText="撤销授权"
              cancelText="取消"
              okButtonProps={{ danger: true }}
              disabled={busy}
              onConfirm={() => revokeGrant(item.grant)}
            >
              <Button type="link" danger disabled={busy}>
                撤销
              </Button>
            </Popconfirm>
          ) : null,
      },
    ];
  }

  function grantTable(application: Application) {
    const items = grants.filter((item) => item.application === application);
    return (
      <Table<GrantView>
        rowKey={(item) => item.grant.id}
        columns={columns()}
        dataSource={items}
        loading={loadState === 'loading'}
        pagination={{
          pageSize: 10,
          showSizeChanger: true,
          pageSizeOptions: [10, 20, 50],
        }}
        locale={{
          emptyText: (
            <Empty
              image={Empty.PRESENTED_IMAGE_SIMPLE}
              description={
                loadState === 'error' ? '授权列表加载失败。' : '暂无授权记录。'
              }
            >
              {loadState === 'error' ? (
                <Button onClick={refresh}>重试</Button>
              ) : null}
            </Empty>
          ),
        }}
      />
    );
  }

  return (
    <Space orientation="vertical" size="large" style={{ display: 'flex' }}>
      <Descriptions bordered size="small" column={{ xs: 1, md: 2 }}>
        <Descriptions.Item label="授权范围">仅当前知识库</Descriptions.Item>
        <Descriptions.Item label="部门继承">默认不继承子部门</Descriptions.Item>
        <Descriptions.Item label="Chat 检索">
          READ 授权；用户还需有效 Chat 入口
        </Descriptions.Item>
        <Descriptions.Item label="Admin 管理">
          KB 权限与 Admin 操作权限必须同时满足
        </Descriptions.Item>
      </Descriptions>

      <section aria-labelledby="admin-access-heading">
        <Space
          align="center"
          style={{ display: 'flex', justifyContent: 'space-between' }}
        >
          <div>
            <Typography.Title id="admin-access-heading" level={5}>
              Admin 管理权限
            </Typography.Title>
            <Typography.Text type="secondary">
              控制谁可以在管理端读取或管理此知识库。
            </Typography.Text>
          </div>
          {canManageAcl ? (
            <Button type="primary" onClick={() => openDrawer('admin')}>
              添加授权
            </Button>
          ) : null}
        </Space>
        {grantTable('admin')}
      </section>

      <section aria-labelledby="chat-access-heading">
        <Space
          align="center"
          style={{ display: 'flex', justifyContent: 'space-between' }}
        >
          <div>
            <Typography.Title id="chat-access-heading" level={5}>
              Chat 检索权限
            </Typography.Title>
            <Typography.Text type="secondary">
              控制员工在 Chat 中可检索此知识库的范围。
            </Typography.Text>
          </div>
          {canManageAcl ? (
            <Button type="primary" onClick={() => openDrawer('chat')}>
              添加授权
            </Button>
          ) : null}
        </Space>
        {grantTable('chat')}
      </section>

      <Drawer
        title={
          selectedApplication === 'admin'
            ? '添加 Admin 管理授权'
            : '添加 Chat 检索授权'
        }
        open={selectedApplication !== undefined}
        onClose={closeDrawer}
        size="min(520px, 100vw)"
        destroyOnHidden
        footer={
          <Space style={{ display: 'flex', justifyContent: 'flex-end' }}>
            <Button onClick={closeDrawer} disabled={busy}>
              取消
            </Button>
            <Button
              type="primary"
              onClick={() => void saveGrant()}
              loading={busy}
            >
              确认授权
            </Button>
          </Space>
        }
      >
        {selectedApplication ? (
          <Space
            orientation="vertical"
            size="middle"
            style={{ display: 'flex' }}
          >
            <Alert
              type="info"
              showIcon
              title={
                selectedApplication === 'admin'
                  ? 'Admin 入口、操作角色和知识库授权分别校验。'
                  : 'Chat 用户需同时拥有有效 Chat 入口和本知识库 READ 授权。'
              }
              description="当前授权仅作用于本知识库；部门授权默认不包含子部门。"
            />
            <Form<GrantFormValues>
              form={form}
              layout="vertical"
              initialValues={{ principalType: 'USER', permission: 'READ' }}
              preserve={false}
            >
              <Form.Item
                label="授权对象类型"
                name="principalType"
                rules={[{ required: true }]}
              >
                <Segmented
                  block
                  options={[
                    { label: '用户', value: 'USER' },
                    { label: '角色', value: 'ROLE' },
                    { label: '部门', value: 'DEPARTMENT', disabled: true },
                    ...(selectedApplication === 'chat'
                      ? [{ label: '全公司', value: 'COMPANY', disabled: true }]
                      : []),
                  ]}
                  onChange={() => form.setFieldValue('principalId', undefined)}
                />
              </Form.Item>
              <Form.Item
                label={principalType === 'ROLE' ? '角色' : '用户'}
                name="principalId"
                rules={[{ required: true, message: '请选择授权对象。' }]}
              >
                <Select
                  aria-label={
                    principalType === 'ROLE' ? '授权角色' : '授权用户'
                  }
                  showSearch={
                    principalType === 'ROLE'
                      ? { optionFilterProp: 'label' }
                      : { filterOption: false, onSearch: setUserSearchInput }
                  }
                  loading={loadState === 'loading'}
                  disabled={loadState !== 'ready'}
                  placeholder={
                    principalType === 'ROLE' ? '选择角色' : '搜索并选择有效用户'
                  }
                  options={
                    principalType === 'ROLE'
                      ? assignableRoles.map(({ role }) => ({
                          value: role.id,
                          label: `${role.name}（${role.code}）`,
                        }))
                      : assignableUsers.map((user) => ({
                          value: user.id,
                          label: `${user.display_name}（${user.username}）`,
                        }))
                  }
                />
              </Form.Item>
              {selectedApplication === 'admin' ? (
                <Form.Item
                  label="知识库权限"
                  name="permission"
                  rules={[{ required: true }]}
                >
                  <Segmented
                    block
                    options={[
                      { label: '读取', value: 'READ' },
                      { label: '管理（含读取）', value: 'MANAGE' },
                    ]}
                  />
                </Form.Item>
              ) : null}
            </Form>
            <Alert
              type="warning"
              showIcon
              title="部门和全公司授权尚未接入服务端"
              description="当前后端只接受用户、角色及兼容来源身份授权，因此这些范围暂不可配置。全公司共享启用后应作为显式内部授权并记录审计。"
            />
          </Space>
        ) : null}
      </Drawer>
    </Space>
  );
}
