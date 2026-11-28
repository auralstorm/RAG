import { SystemManagementPage } from '@admin/modules/systemManagement';

export function DepartmentManagementPage() {
  return (
    <SystemManagementPage
      title="部门管理"
      description="维护部门、成员和部门负责人关系；同一用户可以属于多个部门并负责多个部门。"
      sourceStatus="部门目录与成员授权接口尚未接入"
      note="部门范围、负责人委派和部门知识库授权需由服务端事实支持后再开放。"
    />
  );
}

export default DepartmentManagementPage;
