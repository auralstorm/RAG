import {
  ApartmentOutlined,
  PlusOutlined,
  ReloadOutlined,
  SearchOutlined,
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
import { useState } from 'react';

interface DepartmentRow {
  readonly id: string;
  readonly name: string;
  readonly parentName: string | null;
  readonly leaders: readonly string[];
  readonly memberCount: number;
  readonly status: 'active' | 'disabled';
  readonly children?: readonly DepartmentRow[];
}

const DEPARTMENT_COLUMNS: TableColumnsType<DepartmentRow> = [
  {
    title: '部门名称',
    dataIndex: 'name',
    width: 200,
    render: (name: string) => (
      <Space>
        <ApartmentOutlined aria-hidden="true" />
        <Typography.Text strong>{name}</Typography.Text>
      </Space>
    ),
  },
  {
    title: '上级部门',
    dataIndex: 'parentName',
    width: 180,
    render: (name: string | null) =>
      name ?? <Typography.Text type="secondary">-</Typography.Text>,
  },
  {
    title: '部门负责人',
    dataIndex: 'leaders',
    width: 220,
    render: (leaders: readonly string[]) =>
      leaders.length ? (
        leaders.join('、')
      ) : (
        <Typography.Text type="secondary">未指定</Typography.Text>
      ),
  },
  {
    title: '成员数',
    dataIndex: 'memberCount',
    width: 100,
    align: 'right',
  },
  {
    title: '状态',
    dataIndex: 'status',
    width: 100,
    render: (status: DepartmentRow['status']) =>
      status === 'active' ? <Tag color="success">启用</Tag> : <Tag>停用</Tag>,
  },
  {
    title: '操作',
    key: 'actions',
    width: 120,
    render: () => (
      <Button type="link" disabled>
        编辑
      </Button>
    ),
  },
];

/** Department directory UI. Write and query actions remain unavailable until the API exists. */
export function DepartmentManagement() {
  const [isCreateOpen, setCreateOpen] = useState(false);

  return (
    <PageContainer
      title="部门管理"
      content="维护部门层级、成员归属和部门负责人。"
    >
      <Alert
        showIcon
        type="info"
        title="部门目录接口尚未接入"
        description="目前不能读取或保存部门数据。负责人在部门内设置，支持一人负责多个部门及一个部门设置多位负责人。"
        style={{ marginBottom: 16 }}
      />
      <Space wrap style={{ marginBottom: 16 }}>
        <Input
          aria-label="搜索部门"
          placeholder="搜索部门名称"
          prefix={<SearchOutlined aria-hidden="true" />}
          style={{ width: 280 }}
          disabled
        />
        <Select
          aria-label="部门状态"
          placeholder="全部状态"
          style={{ width: 140 }}
          options={[
            { label: '启用', value: 'active' },
            { label: '停用', value: 'disabled' },
          ]}
          disabled
        />
        <Tooltip title="部门目录 API 接入后开放">
          <Button icon={<ReloadOutlined aria-hidden="true" />} disabled>
            刷新
          </Button>
        </Tooltip>
        <Button
          type="primary"
          icon={<PlusOutlined aria-hidden="true" />}
          onClick={() => setCreateOpen(true)}
        >
          新建部门
        </Button>
      </Space>
      <Table<DepartmentRow>
        rowKey="id"
        columns={DEPARTMENT_COLUMNS}
        dataSource={[]}
        expandable={{ childrenColumnName: 'children', indentSize: 24 }}
        pagination={false}
        locale={{
          emptyText: (
            <Empty
              image={Empty.PRESENTED_IMAGE_SIMPLE}
              description="部门数据服务接入后将在此展示"
            />
          ),
        }}
        scroll={{ x: 920 }}
      />
      <Drawer
        title="新建部门"
        open={isCreateOpen}
        onClose={() => setCreateOpen(false)}
        destroyOnHidden
        size={520}
        footer={
          <Space style={{ display: 'flex', justifyContent: 'flex-end' }}>
            <Button onClick={() => setCreateOpen(false)}>取消</Button>
            <Button type="primary" disabled title="部门目录 API 接入后开放保存">
              保存
            </Button>
          </Space>
        }
      >
        <Alert
          showIcon
          type="warning"
          title="暂不可保存"
          description="部门目录与用户目录接口接入后，才能创建部门并选择现有用户担任负责人。"
          style={{ marginBottom: 24 }}
        />
        <Form layout="vertical" initialValues={{ status: true }}>
          <div
            data-testid="department-create-fields"
            style={{
              display: 'grid',
              gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))',
              columnGap: 16,
            }}
          >
            <Form.Item
              label="部门名称"
              name="name"
              rules={[{ required: true, message: '请输入部门名称' }]}
            >
              <Input maxLength={128} placeholder="例如：人力资源部" />
            </Form.Item>
            <Form.Item label="上级部门" name="parentId">
              <Select
                disabled
                allowClear
                placeholder="可选，接口接入后选择"
                options={[]}
              />
            </Form.Item>
            <Form.Item
              label="部门负责人"
              name="leaders"
              extra="可指定多位负责人；同一用户也可以负责多个部门。"
            >
              <Select
                mode="multiple"
                disabled
                placeholder="用户目录接口接入后选择"
                options={[]}
              />
            </Form.Item>
            <Form.Item
              label="部门副负责人"
              name="deputyLeaders"
              extra="副负责人职责限定在当前部门。"
            >
              <Select
                mode="multiple"
                disabled
                placeholder="用户目录接口接入后选择"
                options={[]}
              />
            </Form.Item>
            <Form.Item label="状态" name="status" valuePropName="checked">
              <Switch checkedChildren="启用" unCheckedChildren="停用" />
            </Form.Item>
            <Form.Item
              label="备注"
              name="description"
              style={{ gridColumn: '1 / -1' }}
            >
              <Input.TextArea
                maxLength={500}
                showCount
                autoSize={{ minRows: 3, maxRows: 6 }}
                placeholder="可填写部门职责说明"
              />
            </Form.Item>
          </div>
        </Form>
      </Drawer>
    </PageContainer>
  );
}
