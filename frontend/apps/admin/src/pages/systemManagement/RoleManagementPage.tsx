import { SystemManagementPage } from '@admin/modules/systemManagement';

export function RoleManagementPage() {
  return (
    <SystemManagementPage
      title="角色管理"
      description="管理 Admin 操作权限；角色不决定 Chat/Admin 应用入口，也不直接授予知识库访问权。"
      sourceStatus="角色页面尚未接入管理 API"
      note="角色读取与变更 API 已存在，当前页面只建立路由与布局骨架，不展示模拟角色或开放未接入操作。"
    />
  );
}

export default RoleManagementPage;
