import { SystemManagementPage } from '@admin/modules/systemManagement';

export function MenuManagementPage() {
  return (
    <SystemManagementPage
      title="菜单管理"
      description="查看系统管理菜单入口及其对应的操作权限。"
      sourceStatus="当前菜单由前端路由元数据和服务端权限快照生成"
      note="菜单显隐属于界面呈现；实际访问与操作仍由服务端权限校验。本页面暂不修改动态菜单或角色权限配置。"
    />
  );
}

export default MenuManagementPage;
