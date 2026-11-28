---
status: accepted
date: 2026-11-28
---

# ADR-0017：Admin 服务端状态采用 TanStack Query 管理

Admin 端取自后端、可失效重取的服务端状态（列表、详情、选项、任务状态及其缓存、去重、失效与轮询）统一由 TanStack Query v5 管理；现有手写 `useState + useEffect + AbortController` Hook 按模块分批全量迁移。请求传输层、认证会话层与错误归一化保持不变。

## 背景与依据

迁移前 Admin 业务 Hook 各自用 `useState` 快照、`useEffect` 触发加载、`AbortController` 自管竞态与卸载取消，并手动实现权限守卫、手动刷新、活跃任务轮询与上传编排。`@tanstack/react-query@5.104.5` 已随模板装入 admin 依赖，`QueryClientProvider` 已在 `app/App.tsx` 挂载，但业务代码零 `useQuery/useMutation` 使用，属预留骨架。选型对应[工程结构与请求层评审调整方案](../reviews/2026-11-26-工程结构与请求层评审调整方案.md)第 5 节开放项 4，已于 2026-11-28 拍板。

## 决策内容

- **服务端状态归 Query**：列表、详情、全局选项、入库任务状态等服务端事实数据以 Query 缓存为单一事实来源；查询用 `useQuery`，创建/更新/删除/上传/授权/撤权用 `useMutation`，写成功后按域失效相关查询。
- **zustand 保留用于布局 UI 态**：现有 `stores/initialState.ts` 及其消费方 `AppLayout`、`AvatarDropdown` 不变；业务服务端状态不进入 zustand。
- **本地草稿与会话不进缓存**：表单草稿、抽屉开关、本地筛选选中项留在组件 `useState`（必要时局部 store）；认证会话态由既有 session store 管理。
- **http 底座不变**：`queryFn` 内部仍调用 `businessClient` 端点；凭证 `include`、`cache: 'no-store'`、超时组合、调用方 signal 透传与 `HttpError` 归一化全部沿用 `http` 包，Query 不重写传输逻辑。
- **错误链路不变**：失败仍经 api-client `onError` → 事件总线 → 通知桥兜底；401 交会话边界分流，403 局部/路由级收窄，409 静默刷新，主动取消静默。迁移期补「已消费」标记，避免 Query 回调与通知桥双重提示。
- **迁移范围**：Admin 8 个业务 Hook 分批全量迁移（清单见[方案文档](../reviews/2026-11-28-服务端状态库选型与异常分层处理方案.md)第 1.4 节）；`auth/useLogin` 属认证提交与会话流程，不纳入；Chat 端无 Query 依赖，本次不迁移。

## QueryClient 基线口径

集中在 `App.tsx` 配置，不在各 Hook 分散设默认值：`staleTime` 默认 30s、全局选项类 60s；`gcTime` 5min；`retry` 1 次且 401/403/404/409/422 不重试，5xx 且 `retryable` 与网络错误（status 0）有限重试；`retryDelay` 指数退避；`refetchOnWindowFocus` false、`refetchOnReconnect` true；mutation 不自动重试；分页/筛选切换用 `keepPreviousData` 保留旧数据。完整参数与边界见方案文档第 4 节。

## 取舍与缓解

Query 带来缓存共享、声明式新鲜度与失效、并发去重、后台刷新与轮询，并消除各 Hook 重复的竞态/清理样板；代价是多一层缓存状态机与学习成本，配置不当可能产生陈旧数据、撤权后残留或双重通知。缓解：新鲜窗口从短起步、写后按域失效、403 不从缓存恢复；补「已消费」标记；轮询仅在存在活跃任务时启用；写操作不自动重试。

## 边界与不做

- 不改后端契约与 OpenAPI 生成产物；不引入 axios 或其他请求库。
- 本期默认不引入乐观更新，写操作先以服务端确认结果为准。
- 迁移按模块灰度，同一模块不并存两套服务端数据权威副本；任一批次验收不通过可单独回退，不影响其余模块与 http 底座。
- 本决策记录已确认的状态库选型与职责边界，不表示代码迁移已完成；实施批次、测试调整与残留样板清理以源码和验证证据为准。

关联 [ADR-0014](0014-monorepo-and-independent-frontend-apps.md) 的 Monorepo 与独立前端应用边界。
