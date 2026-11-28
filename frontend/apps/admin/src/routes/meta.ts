import type { ComponentType, LazyExoticComponent } from 'react';

export interface AppRouteMeta {
  path: string;
  name?: string;
  icon?: string;
  /** 服务端操作权限码；用于菜单和路由体验层过滤，后端仍是最终授权点。 */
  access?: string;
  /** false = 不套 ProLayout（对齐原 Umi 路由配置 layout: false） */
  layout?: boolean;
  /** 仍可直接访问，但不在 ProLayout 菜单中显示。 */
  hideInMenu?: boolean;
  redirect?: string;
  /** 懒加载页面组件 */
  lazy?: () => Promise<{ default: ComponentType }>;
  routes?: AppRouteMeta[];
}

/**
 * 后台路由表：登录页平铺；管理页按可读操作权限挂载。
 */
export const routes: AppRouteMeta[] = [
  {
    path: '/user',
    layout: false,
    routes: [
      {
        path: '/user/login',
        name: 'login',
        lazy: () => import('@admin/pages/auth/LoginPage'),
      },
    ],
  },
  {
    path: '/dashboard',
    name: '仪表盘',
    icon: 'dashboard',
    access: 'dashboard.read',
    lazy: () => import('@admin/pages/dashboard/DashboardPage'),
  },
  {
    path: '/knowledge-bases',
    name: '知识库',
    icon: 'read',
    access: 'kb.read',
    lazy: () => import('@admin/pages/knowledgeBase/KnowledgeBasePage'),
  },
  {
    path: '/knowledge-bases/:knowledgeBaseId',
    hideInMenu: true,
    access: 'kb.read',
    lazy: () => import('@admin/pages/knowledgeBase/KnowledgeBaseDetailPage'),
  },
  {
    path: '/model-gateway',
    name: '模型网关',
    icon: 'crown',
    routes: [
      {
        path: '',
        redirect: '/model-gateway/providers',
      },
      {
        path: '/model-gateway/providers',
        name: '模型供应商',
        access: 'provider.read',
        lazy: () => import('@admin/pages/providers/ProviderPage'),
      },
      {
        path: '/model-gateway/models',
        name: '模型管理',
        access: 'model.read',
        lazy: () => import('@admin/pages/models/ModelPage'),
      },
    ],
  },
  {
    path: '/system-management',
    name: '系统管理',
    icon: 'setting',
    routes: [
      {
        path: '',
        redirect: '/system-management/users',
      },
      {
        path: '/system-management/users',
        name: '用户管理',
        icon: 'user',
        access: 'user.read',
        lazy: () => import('@admin/pages/systemManagement/UserManagementPage'),
      },
      {
        path: '/system-management/roles',
        name: '角色管理',
        icon: 'idcard',
        access: 'role.read',
        lazy: () => import('@admin/pages/systemManagement/RoleManagementPage'),
      },
      {
        path: '/system-management/departments',
        name: '部门管理',
        icon: 'unorderedList',
        access: 'employee.read',
        lazy: () => import('@admin/pages/systemManagement/DepartmentManagementPage'),
      },
      {
        path: '/system-management/menus',
        name: '菜单管理',
        icon: 'appstore',
        access: 'role.read',
        lazy: () => import('@admin/pages/systemManagement/MenuManagementPage'),
      },
    ],
  },
  { path: '/', redirect: '/dashboard' },
  {
    path: '/*',
    layout: false,
    lazy: () => import('@admin/pages/exception/404'),
  },
];

export type { LazyExoticComponent };
