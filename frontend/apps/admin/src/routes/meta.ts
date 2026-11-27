import type { ComponentType, LazyExoticComponent } from 'react';

export interface AppRouteMeta {
  path: string;
  name?: string;
  icon?: string;
  /** 服务端操作权限码；用于菜单和路由体验层过滤，后端仍是最终授权点。 */
  access?: string;
  /** false = 不套 ProLayout（对齐原 Umi 路由配置 layout: false） */
  layout?: boolean;
  redirect?: string;
  /** 懒加载页面组件 */
  lazy?: () => Promise<{ default: ComponentType }>;
  routes?: AppRouteMeta[];
}

/**
 * 后台路由表：登录页平铺；「模型网关」分组下挂供应商与模型管理页。
 * 业务页面随 Admin 业务重建逐步补充。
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
    path: '/admin',
    name: '模型网关',
    icon: 'crown',
    routes: [
      {
        path: '/admin/providers',
        name: '模型供应商',
        access: 'provider.read',
        lazy: () => import('@admin/pages/providers/ProviderPage'),
      },
      {
        path: '/admin/models',
        name: '模型管理',
        access: 'model.read',
        lazy: () => import('@admin/pages/models/ModelPage'),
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
