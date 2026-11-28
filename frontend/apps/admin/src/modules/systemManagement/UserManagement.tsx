import {
  PlusOutlined,
  ReloadOutlined,
  SearchOutlined,
  UserOutlined,
} from '@ant-design/icons';
import { PageContainer } from '@ant-design/pro-components/layout';
import {
  Alert,
  Button,
  Drawer,
  Empty,
  Form,
  Input,
  Select,
  Space,
  Switch,
  Table,
  Tag,
  Tooltip,
  Typography,
  type TableColumnsType,
} from 'antd';
import dayjs from 'dayjs';
import { useState } from 'react';

interface UserRow {
  readonly id: string;
  readonly username: string;
  readonly displayName: string;
  readonly gender: 'male' | 'female' | 'undisclosed' | null;
  readonly departments: readonly string[];
  readonly hasChatAccess: boolean;
  readonly hasAdminAccess: boolean;
  readonly roles: readonly string[];
  readonly status: 'active' | 'disabled';
  readonly createdAt: string;
}

const USER_COLUMNS: TableColumnsType<UserRow> = [
  {
    title: '用户',
    dataIndex: 'displayName',
    width: 200,
    render: (displayName: string, user) => (
      <div>
        <Typography.Text strong style={{ display: 'block' }}>
          {displayName}
        </Typography.Text>
        <Typography.Text type="secondary">{user.username}</Typography.Text>
      </div>
    ),
  },
  {
    title: '性别',
    dataIndex: 'gender',
    width: 100,
    render: (gender: UserRow['gender']) => {
      const labels: Record<Exclude<UserRow['gender'], null>, string> = {
        male: '男',
        female: '女',
        undisclosed: '不便透露',
      };
      return gender ? (
        labels[gender]
      ) : (
        <Typography.Text type="secondary">未填写</Typography.Text>
      );
    },
  },
  {
    title: '所属部门',
    dataIndex: 'departments',
    width: 220,
    render: (departments: readonly string[]) =>
      departments.length ? (
        <Space size={[0, 4]} wrap>
          {departments.map((department) => (
            <Tag key={department}>{department}</Tag>
          ))}
        </Space>
      ) : (
        <Typography.Text type="secondary">未加入部门</Typography.Text>
      ),
  },
  {
    title: 'Chat 入口',
    dataIndex: 'hasChatAccess',
    width: 120,
    render: (allowed: boolean) =>
      allowed ? <Tag color="success">已开通</Tag> : <Tag>未开通</Tag>,
  },
  {
    title: 'Admin 入口',
    dataIndex: 'hasAdminAccess',
    width: 130,
    render: (allowed: boolean) =>
      allowed ? <Tag color="processing">已授权</Tag> : <Tag>未授权</Tag>,
  },
  {
    title: '后台角色',
    dataIndex: 'roles',
    width: 200,
    render: (roles: readonly string[]) =>
      roles.length ? (
        roles.join('、')
      ) : (
        <Typography.Text type="secondary">无</Typography.Text>
      ),
  },
  {
    title: '账号状态',
    dataIndex: 'status',
    width: 110,
    render: (status: UserRow['status']) =>
      status === 'active' ? <Tag color="success">正常</Tag> : <Tag>已停用</Tag>,
  },
  {
    title: '创建时间',
    dataIndex: 'createdAt',
    width: 180,
    render: (createdAt: string) => dayjs(createdAt).format('YYYY-MM-DD HH:mm'),
  },
  {
    title: '操作',
    key: 'actions',
    width: 140,
    render: () => (
      <Space size={0}>
        <Button type="link" disabled>
          编辑
        </Button>
        <Button type="link" disabled>
          授权
        </Button>
      </Space>
    ),
  },
];

/** User directory UI. Directory and account mutations await the corresponding APIs. */
export function UserManagement() {
  const [isCreateOpen, setCreateOpen] = useState(false);

  return (
    <PageContainer
      title="用户管理"
      content="管理平台账号、部门成员关系和账号状态。"
    >
      <Alert
        showIcon
        type="info"
        title="用户目录接口尚未接入"
        description="新员工默认开通 Chat。Admin 入口授权与后台角色分开管理；部门负责人职责在部门管理中设置。"
        style={{ marginBottom: 16 }}
      />
      <Space wrap style={{ marginBottom: 16 }}>
        <Input
          aria-label="搜索用户"
          placeholder="搜索姓名或登录名"
          prefix={<SearchOutlined aria-hidden="true" />}
          style={{ width: 280 }}
          disabled
        />
        <Select
          aria-label="账号状态筛选"
          placeholder="全部状态"
          style={{ width: 140 }}
          options={[
            { label: '正常', value: 'active' },
            { label: '已停用', value: 'disabled' },
          ]}
          disabled
        />
        <Tooltip title="用户目录 API 接入后开放">
          <Button icon={<ReloadOutlined aria-hidden="true" />} disabled>
            刷新
          </Button>
        </Tooltip>
        <Button
          type="primary"
          icon={<PlusOutlined aria-hidden="true" />}
          onClick={() => setCreateOpen(true)}
        >
          新建用户
        </Button>
      </Space>
      <Table<UserRow>
        rowKey="id"
        columns={USER_COLUMNS}
        dataSource={[]}
        pagination={false}
        locale={{
          emptyText: (
            <Empty
              image={Empty.PRESENTED_IMAGE_SIMPLE}
              description="用户目录服务接入后将在此展示"
            />
          ),
        }}
        scroll={{ x: 1400 }}
      />
      <Drawer
        title="新建用户"
        open={isCreateOpen}
        onClose={() => setCreateOpen(false)}
        destroyOnHidden
        size={560}
        footer={
          <Space style={{ display: 'flex', justifyContent: 'flex-end' }}>
            <Button onClick={() => setCreateOpen(false)}>取消</Button>
            <Button type="primary" disabled title="用户目录 API 接入后开放保存">
              创建用户
            </Button>
          </Space>
        }
      >
        <Alert
          showIcon
          type="info"
          title="默认开通 Chat 入口"
          description="Admin 入口和后台角色需通过独立授权操作配置，部门负责人身份也不会自动获得 Admin 权限。"
          style={{ marginBottom: 24 }}
        />
        <Alert
          showIcon
          type="warning"
          title="初始密码由系统生成"
          description="正式接口接入后，服务端将生成随机临时密码，创建成功后仅展示一次；首次登录修改密码需要后端支持，当前尚未接入。"
          style={{ marginBottom: 24 }}
        />
        <Form layout="vertical" initialValues={{ status: true }}>
          <div
            data-testid="user-create-fields"
            style={{
              display: 'grid',
              gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))',
              columnGap: 16,
            }}
          >
            <Form.Item
              label="登录名"
              name="username"
              rules={[{ required: true, message: '请输入登录名' }]}
              extra="登录名创建后应保持稳定。"
            >
              <Input
                autoComplete="off"
                maxLength={128}
                prefix={<UserOutlined aria-hidden="true" />}
                placeholder="输入平台登录名"
              />
            </Form.Item>
            <Form.Item
              label="显示名称"
              name="displayName"
              rules={[{ required: true, message: '请输入显示名称' }]}
            >
              <Input maxLength={128} placeholder="输入员工姓名" />
            </Form.Item>
            <Form.Item label="性别（选填）" name="gender">
              <Select
                allowClear
                placeholder="请选择"
                options={[
                  { label: '男', value: 'male' },
                  { label: '女', value: 'female' },
                  { label: '不便透露', value: 'undisclosed' },
                ]}
              />
            </Form.Item>
            <Form.Item label="账号状态" name="status" valuePropName="checked">
              <Switch checkedChildren="正常" unCheckedChildren="停用" />
            </Form.Item>
            <Form.Item
              label="所属部门"
              name="departmentIds"
              extra="用户可加入多个部门；负责人职责在部门管理中配置。"
              style={{ gridColumn: '1 / -1' }}
            >
              <Select
                mode="multiple"
                disabled
                placeholder="部门目录 API 接入后选择"
                options={[]}
              />
            </Form.Item>
          </div>
        </Form>
      </Drawer>
    </PageContainer>
  );
}
