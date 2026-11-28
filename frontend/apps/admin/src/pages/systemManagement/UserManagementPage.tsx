import { SystemManagementPage } from '@admin/modules/systemManagement';

export function UserManagementPage() {
  return (
    <SystemManagementPage
      title="用户管理"
      description="管理员工账号、登录入口、部门成员关系和账号状态。"
      sourceStatus="用户目录管理接口尚未接入"
      note="平台账号仍由受控运维命令创建；此页面目前不展示虚构用户或提供未接入的管理操作。"
    />
  );
}

export default UserManagementPage;
