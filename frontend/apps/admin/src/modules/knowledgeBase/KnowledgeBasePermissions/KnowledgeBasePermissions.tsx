import {
  App as AntdApp,
  Alert,
  Button,
  Empty,
  Form,
  Popconfirm,
  Result,
  Select,
  Space,
  Table,
  Tag,
  Typography,
} from 'antd';
import { useEffect, useRef, useState } from 'react';

import { businessClient } from '@admin/api/businessClient';
import { useSessionState } from '@admin/app/session';
import {
  HttpError,
  type GrantView,
  type RoleView,
} from '@enterprise-rag/api-client';

import type { GrantFormValues } from '../knowledgeBaseForms';

type DeniedStatus = 401 | 403;
type Application = GrantView['application'];

interface KnowledgeBasePermissionsProps {
  readonly knowledgeBaseId: string;
}

type PermissionSnapshot =
  | {
      readonly key: string;
      readonly status: 'ready';
      readonly roles: readonly RoleView[];
      readonly grants: readonly GrantView[];
    }
  | {
      readonly key: string;
      readonly status: 'error';
      readonly accessDenied?: DeniedStatus;
    };

function deniedStatus(error: unknown): DeniedStatus | undefined {
  return error instanceof HttpError &&
    (error.status === 401 || error.status === 403)
    ? error.status
    : undefined;
}

function principalTypeLabel(type: GrantView['grant']['principal_type']) {
  const labels: Record<GrantView['grant']['principal_type'], string> = {
    USER: '用户',
    ROLE: '角色',
    GROUP: '用户组',
    ADMIN_USER: '管理员账号',
    EMPLOYEE: '员工身份',
  };
  return labels[type];
}

/** Manages role-based READ grants while keeping ACL authorization server-owned. */
export function KnowledgeBasePermissions({
  knowledgeBaseId,
}: KnowledgeBasePermissionsProps) {
  const session = useSessionState();
  const policyVersion =
    session.status === 'authenticated'
      ? session.authorization.policyVersion
      : undefined;
  const permissionCodes =
    session.status === 'authenticated'
      ? session.authorization.permissionCodes
      : [];
  const canManageAcl = permissionCodes.includes('acl.manage');
  const [revision, setRevision] = useState(0);
  const [snapshot, setSnapshot] = useState<PermissionSnapshot>();
  const [denied, setDenied] = useState<DeniedStatus>();
  const [busy, setBusy] = useState(false);
  const [application, setApplication] = useState<Application>('chat');
  const pending = useRef(false);
  const active = useRef(false);
  const mutation = useRef<AbortController | null>(null);
  const [form] = Form.useForm<GrantFormValues>();
  const { message } = AntdApp.useApp();
  const requestKey = JSON.stringify([knowledgeBaseId, revision]);
  const current = snapshot?.key === requestKey ? snapshot : undefined;
  const loadState = current?.status ?? 'loading';
  const accessDenied =
    denied ?? (current?.status === 'error' ? current.accessDenied : undefined);

  useEffect(() => {
    active.current = true;
    return () => {
      active.current = false;
      mutation.current?.abort();
    };
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    void Promise.all([
      businessClient.knowledgeAccess.grants(knowledgeBaseId, controller.signal),
      businessClient.roles.list(controller.signal),
    ])
      .then(([grants, roles]) => {
        if (controller.signal.aborted) return;
        setSnapshot({ key: requestKey, status: 'ready', grants, roles });
      })
      .catch((error: unknown) => {
        if (controller.signal.aborted) return;
        const denied = deniedStatus(error);
        setSnapshot({
          key: requestKey,
          status: 'error',
          ...(denied ? { accessDenied: denied } : {}),
        });
      });
    return () => controller.abort();
  }, [knowledgeBaseId, requestKey, revision]);

  const grants = current?.status === 'ready' ? current.grants : [];
  const roles = current?.status === 'ready' ? current.roles : [];

  const rolesById = new Map(roles.map((item) => [item.role.id, item.role]));
  const grantedRoleIds = new Set(
    grants
      .filter((item) => item.application === application)
      .map((item) => item.grant)
      .filter((grant) => grant.principal_type === 'ROLE')
      .map((grant) => grant.principal_id),
  );
  const assignableRoles = roles.filter(
    (item) =>
      (application === 'chat' || item.permission_codes.includes('kb.read')) &&
      !grantedRoleIds.has(item.role.id),
  );

  async function submitGrant(values: GrantFormValues) {
    if (pending.current || !canManageAcl || !policyVersion) return;
    pending.current = true;
    const controller = new AbortController();
    mutation.current = controller;
    setBusy(true);
    try {
      await businessClient.knowledgeAccess.put(
        knowledgeBaseId,
        {
          expected_policy_version: policyVersion,
          confirm: true,
          application: values.application,
          principal_type: 'ROLE',
          principal_id: values.roleId,
          permission: 'READ',
        },
        controller.signal,
      );
      if (!active.current) return;
      form.resetFields(['roleId']);
      setRevision((value) => value + 1);
      message.success('已添加知识库读取授权');
    } catch (error) {
      if (!active.current) return;
      const denied = deniedStatus(error);
      if (denied) setDenied(denied);
      if (error instanceof HttpError && error.status === 409)
        setRevision((value) => value + 1);
    } finally {
      pending.current = false;
      mutation.current = null;
      if (active.current) setBusy(false);
    }
  }

  async function revokeGrant(grant: GrantView['grant']) {
    if (pending.current || !canManageAcl || !policyVersion) return;
    pending.current = true;
    const controller = new AbortController();
    mutation.current = controller;
    setBusy(true);
    try {
      await businessClient.knowledgeAccess.revoke(
        knowledgeBaseId,
        grant.id,
        { expected_policy_version: policyVersion, confirm: true },
        controller.signal,
      );
      if (!active.current) return;
      setRevision((value) => value + 1);
      message.success('已撤销知识库授权');
    } catch (error) {
      if (!active.current) return;
      const denied = deniedStatus(error);
      if (denied) setDenied(denied);
      if (error instanceof HttpError && error.status === 409)
        setRevision((value) => value + 1);
    } finally {
      pending.current = false;
      mutation.current = null;
      if (active.current) setBusy(false);
    }
  }

  if (accessDenied)
    return (
      <Result
        status={accessDenied === 401 ? 'error' : '403'}
        title={accessDenied === 401 ? '登录已过期' : '暂无授权查看权限'}
        subTitle="请重新确认登录状态和知识库权限。"
      />
    );

  const columns = [
    {
      title: '授权主体',
      key: 'principal',
      render: (_: unknown, item: GrantView) => {
        const grant = item.grant;
        const role =
          grant.principal_type === 'ROLE'
            ? rolesById.get(grant.principal_id)
            : undefined;
        return (
          <Space orientation="vertical" size={2}>
            <Typography.Text>
              {role?.name ?? principalTypeLabel(grant.principal_type)}
            </Typography.Text>
            {role ? (
              <Typography.Text type="secondary">{role.code}</Typography.Text>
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
      title: '应用',
      dataIndex: 'application',
      width: 120,
      render: (_: unknown, item: GrantView) => (
        <Tag color={item.application === 'admin' ? 'blue' : 'purple'}>
          {item.application === 'admin' ? 'Admin' : 'Chat'}
        </Tag>
      ),
    },
    {
      title: '权限',
      dataIndex: ['grant', 'permission'],
      width: 120,
      render: (_: unknown, item: GrantView) => (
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
      render: (_: unknown, item: GrantView) =>
        canManageAcl ? (
          <Popconfirm
            title="撤销这条知识库授权？"
            description="撤销后，主体将不再通过此授权访问对应应用中的知识库。"
            okText="撤销授权"
            cancelText="取消"
            okButtonProps={{ danger: true }}
            disabled={busy}
            onConfirm={() => revokeGrant(item.grant)}
          >
            <Button type="link" danger disabled={busy}>
              撤权
            </Button>
          </Popconfirm>
        ) : null,
    },
  ];

  return (
    <Space orientation="vertical" size="large" style={{ display: 'flex' }}>
      <Alert
        type="info"
        showIcon
        title="授权范围"
        description="当前页面支持按角色授予 READ 权限。Chat 授权由当前 Chat 身份与 KB Grant 共同判断；Admin 还要求角色拥有 kb.read。用户和用户组授权入口尚未接入。"
      />
      {canManageAcl ? (
        <Form<GrantFormValues>
          form={form}
          layout="inline"
          initialValues={{ application: 'chat' }}
          onFinish={(values) => void submitGrant(values)}
        >
          <Form.Item
            label="应用"
            name="application"
            rules={[{ required: true }]}
          >
            <Select
              aria-label="授权应用"
              style={{ width: 140 }}
              options={[
                { value: 'chat', label: 'Chat' },
                { value: 'admin', label: 'Admin' },
              ]}
              onChange={(value: Application) => {
                setApplication(value);
                form.setFieldValue('roleId', undefined);
              }}
            />
          </Form.Item>
          <Form.Item
            label="角色"
            name="roleId"
            rules={[{ required: true, message: '请选择需要授权的角色。' }]}
          >
            <Select
              aria-label="授权角色"
              showSearch={{ optionFilterProp: 'label' }}
              loading={loadState === 'loading'}
              disabled={loadState !== 'ready' || assignableRoles.length === 0}
              placeholder="选择具有知识库读取权限的角色"
              style={{ width: 280 }}
              options={assignableRoles.map(({ role }) => ({
                value: role.id,
                label: `${role.name}（${role.code}）`,
              }))}
            />
          </Form.Item>
          <Form.Item>
            <Button
              type="primary"
              htmlType="submit"
              loading={busy}
              disabled={loadState !== 'ready' || assignableRoles.length === 0}
            >
              授予读取权限
            </Button>
          </Form.Item>
        </Form>
      ) : null}
      {canManageAcl && loadState === 'ready' && assignableRoles.length === 0 ? (
        <Typography.Text type="secondary">
          当前应用没有可新增授权的角色，或符合条件的角色都已获得授权。
        </Typography.Text>
      ) : null}
      <Table<GrantView>
        rowKey={(item) => item.grant.id}
        columns={columns}
        dataSource={grants}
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
                loadState === 'error'
                  ? '授权列表加载失败。'
                  : '暂无知识库授权记录。'
              }
            >
              {loadState === 'error' ? (
                <Button onClick={() => setRevision((value) => value + 1)}>
                  重试
                </Button>
              ) : null}
            </Empty>
          ),
        }}
      />
    </Space>
  );
}
