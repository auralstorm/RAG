
这次盘点要回答四个问题：
1. 现在有什么： 每个基础模块、关键文件、实际职责和依赖关系是什么？
2. 哪里有问题： 哪些文件职责混杂、重复实现、边界错误或已经没有必要存在？
3. 应该变成什么： 每个文件最终应该归属哪个模块，承担什么职责？
4. 怎么安全迁移： 按什么顺序修改，哪些文件合并、拆分、迁移、删除或重写，如何验收？
最终会形成一份可以直接交给 AI Coding Agent 执行的文件级重构清单，而不是只给一张理想目录图。

初步盘点已经发现一个需要特别处理的情况：当前分支除了正式的 Chat、Admin 和公共包之外，还存在一份 _backup/admin-2026-11-26 历史代码。

这份备份不能直接当成正式代码参与架构设计，也不能贸然删除。需要先确认它是否被构建、测试或其他脚本引用。否则很容易把历史实现误当成当前实现，或者清理掉仍然有用的迁移参考。

另外，我会把本次盘点范围明确限定为前端基础架构及其工程约束，包括 Chat、Admin、公共包、构建配置、测试和 CI；不把业务页面逐个重新设计，也不审查你明确排除的文档规范。
Foundation 架构盘点与逐文件迁移方案
已完成静态文件盘点
尚未修改仓库
目标分支：refactor/admin-pro-components

1. 总体结论
我检查了目标分支的前端目录树，并重点读取了 HTTP、Auth、Session、UI、Chat/Admin 启动入口、路由、错误处理、工程配置和测试相关文件。

当前前端并不是没有基础架构，而是处于一个比较典型的过渡阶段：
- Chat 已经开始采用平台统一的 HTTP、Session 和公共 UI。
- Admin 仍然保留较多 Ant Design Pro 模板架构。
- api-client 已经承担了过多职责。
- shared、ui 的职责还不够纯粹。
- 两个应用的认证入口、请求方式和工程配置尚未完全统一。
- 工程质量检查已经有基础，但还没有把架构边界完整固化为自动化规则。
我的判断：不需要推倒重来，但应该把现有公共能力重新分层，并完成 Admin 的架构迁移。

有一点需要特别说明：我检查了前端 Foundation 相关文件及其引用入口，不是对全部业务页面逐行做代码质量审计。业务页面中的具体组件和业务交互，不在本轮基础架构重构范围内。
2. 当前架构现状
2.1 当前结构
RAG/
├── package.json
├── pnpm-workspace.yaml
├── tsconfig.base.json
├── eslint.config.js
├── vitest.config.ts
│
├── frontend/
│   ├── apps/
│   │   ├── chat/
│   │   │   └── src/
│   │   │       ├── api/
│   │   │       ├── app/
│   │   │       ├── modules/
│   │   │       ├── pages/
│   │   │       └── routes/
│   │   │
│   │   └── admin/
│   │       └── src/
│   │           ├── app/
│   │           ├── components/
│   │           ├── layouts/
│   │           ├── pages/
│   │           ├── routes/
│   │           ├── services/
│   │           ├── stores/
│   │           └── utils/
│   │
│   ├── packages/
│   │   ├── api-client/
│   │   ├── api-codegen/
│   │   ├── shared/
│   │   └── ui/
│   │
│   ├── tests/
│   └── e2e/
│
└── .github/workflows/


目前 Workspace 的基础组织是合理的。两个应用独立构建，公共包通过 pnpm workspace 复用，这个方向保留。
2.2 基础架构健康度
模块	当前状态	评审结论
Monorepo	基本合理	保留
Chat/Admin 分离	基本合理	保留
HTTP Client	职责混杂	拆分
Auth / Session	已有实现	保留核心逻辑，调整归属
Permissions	能力不完整	独立边界
API Contracts	混在 API Client	独立
UI	认证职责混入	清理
Event Client	尚未形成独立层	后续建立
Admin API	模板遗留	替换
Chat API	方向正确	迁移适配
工程配置	部分不一致	统一
测试与 CI	已有基础	补充架构约束


3. 逐模块、逐文件盘点
这里是本轮最重要的内容。
3.1 packages/api-client：目前最需要治理的模块
涉及文件：
当前文件	现有职责	问题	处理建议
frontend/packages/api-client/src/index.ts	HTTP、错误解析、Auth API、权限 API、Provider API、DTO 类型	单文件承担多个模块职责	拆分
frontend/packages/api-client/src/session-store.ts	Session 状态、恢复、刷新、退出、并发协调	职责属于 Auth，却放在 api-client	迁移并保留核心实现
frontend/packages/api-client/src/generated/openapi.ts	OpenAPI 类型	契约类型不应归属 HTTP Client	迁移
frontend/packages/api-client/src/generated/chat.ts	Chat DTO	同上	迁移
frontend/packages/api-client/src/generated/common.ts	通用 DTO	同上	迁移
frontend/packages/api-client/src/generated/iam.ts	IAM DTO	同上	迁移
frontend/packages/api-client/src/generated/knowledge.ts	Knowledge DTO	同上	迁移
frontend/packages/api-client/src/generated/models.ts	Model DTO	同上	迁移
frontend/packages/api-client/src/generated/observability.ts	Observability DTO	同上	迁移
frontend/packages/api-client/src/generated/retrieval.ts	Retrieval DTO	同上	迁移
frontend/packages/api-client/src/client.test.ts	Client 测试	测试归属不明确	按 HTTP/Auth 拆分
frontend/packages/api-client/src/authorization.test.ts	权限接口测试	应属于 Permissions	迁移
frontend/packages/api-client/src/providers.test.ts	Provider API 测试	属于 Admin 业务	迁移
frontend/packages/api-client/src/session-store.test.ts	Session 状态机测试	属于 Auth	迁移

核心问题：api-client 现在实际上是 HTTP + Auth + Permissions + API Contracts + Admin Business API 的集合。

其中，index.ts 不只是一个导出文件，它还包含了 HTTP 错误处理、请求封装、认证接口、权限数据读取、Provider CRUD 和响应校验等实现。

这应该是本轮第一优先级。

不过，我不建议直接重写 session-store.ts。它目前已经有一些值得保留的实现：
- 登录状态恢复。
- Session 刷新。
- 请求并发协调。
- 浏览器锁协调。
- 页面切换时的状态处理。
- 防止不确定的 Cookie 写操作被重复执行。
- Session 过期和异常状态处理。
这些都是企业级认证系统中容易被忽略的细节。应该先迁移，再通过测试逐步重构。

参考文件：
- api-client/index.ts
- session-store.ts
3.2 packages/shared：内容太少，而且放错了一部分职责
涉及：
frontend/packages/shared/
├── package.json
└── src/
    ├── index.ts
    └── session.ts


当前 session.ts 定义了：
- SessionState
- SessionCredentials
- SessionActions
- UNCONNECTED_SESSION
这里存在一个概念问题。

这些类型并不是普通的 Shared 类型，而是认证域的类型。

建议重新划分：
当前类型	目标位置
SessionState	packages/auth
SessionCredentials	packages/auth
SessionActions	packages/auth 或 Auth React Adapter
UNCONNECTED_SESSION	packages/auth
ApplicationId	Auth / API Contracts 中的公共标识类型
applicationLabels	暂时放回对应应用，不必强行共享

我的建议是：不要为了保留 shared 这个包而保留它。

后续真正有跨应用复用的无业务工具时，再逐步沉淀到 Shared。
3.3 packages/ui：认证逻辑和展示组件混在一起
涉及：
frontend/packages/ui/src/
├── AccessScreen.tsx
├── AccessScreen.module.css
├── CredentialForm.tsx
├── SessionBoundary.tsx
├── SessionLogoutButton.tsx
└── index.ts


逐文件处理：
文件	当前职责	目标处理
AccessScreen.tsx	登录、无权限、异常等状态展示	保留 UI
AccessScreen.module.css	展示样式	保留
CredentialForm.tsx	账号密码表单	保留，进一步保持纯展示
SessionBoundary.tsx	Context、认证状态、权限判断、页面保护	移出 UI
SessionLogoutButton.tsx	读取 Session 并执行退出	改为接收回调的展示组件，或迁移到 Auth UI Adapter
index.ts	公共组件导出	更新

这里有一个很典型的职责混乱：

SessionBoundary 不仅展示 UI，还负责判断：
- 用户是否登录。
- 用户是否有应用访问权限。
- 用户是否拥有指定 Permission。
这些属于 Auth 和 Permissions 的职责。

建议：
- Auth 提供认证状态。
- Permissions 提供授权判断。
- Chat/Admin 各自的路由守卫负责路由行为。
- UI 只展示对应状态。
我不建议再额外创建一个庞大的 auth-ui 包。可以先把认证状态管理放在 Auth，把应用路由守卫放回各自 App。

3.4 Chat：已有比较好的基础，尽量少动业务代码
涉及：
文件	当前职责	处理建议
frontend/apps/chat/src/api/apiClient.ts	创建 API Client	改为使用新的 HTTP 实例
frontend/apps/chat/src/app/ConnectedApp.tsx	Session Store 生命周期与 React 订阅	改为使用新 Auth 包
frontend/apps/chat/src/app/App.tsx	应用组合、Session Provider	调整 Auth Provider
frontend/apps/chat/src/app/AppProviders.tsx	Ant Design X、主题、语言	保留
frontend/apps/chat/src/modules/auth/useLogin.ts	SSO 登录交互状态	保留应用专属逻辑
frontend/apps/chat/src/modules/auth/auth.types.ts	Chat 登录动作类型	保留 Chat 专属部分
frontend/apps/chat/src/pages/auth/LoginPage.tsx	登录页面	保留，适配新的 Auth
frontend/apps/chat/src/routes/RouteBoundary.tsx	路由认证守卫	改为使用 Auth/Permissions
frontend/apps/chat/src/routes/routes.tsx	Chat 路由定义	保留
frontend/apps/chat/tsconfig.app.json	TS 配置	清理跨包源码 include
frontend/apps/chat/vite.config.ts	Vite、代理、别名	保留并统一 API 环境配置

Chat 最大的问题不是业务架构，而是它当前直接依赖：
import { createApiClient } from '@enterprise-rag/api-client';
import { createSessionStore } from '@enterprise-rag/api-client';


迁移后应改为：
import { createHttpClient } from '@enterprise-rag/http';
import { createSessionManager } from '@enterprise-rag/auth';


这里只是目标接口示意，实际命名应在迁移时统一确定。

Chat 的业务页面、聊天组件和对话状态不应该因为这次基础架构重构而被大面积修改。

3.5 Admin：需要进行一次比较完整的基础架构迁移
这是当前风险最大的部分。

目前 Admin 仍然保留了一套独立的请求和认证体系。

涉及文件：
当前文件	现有职责	处理建议
frontend/apps/admin/src/main.tsx	启动前先执行 bootstrapInitialState	移除旧认证初始化
frontend/apps/admin/src/app/Root.tsx	全局 Provider、Router、QueryClient	接入统一 Auth Provider
frontend/apps/admin/src/layouts/AppLayout.tsx	布局、当前用户检查、菜单权限	保留布局，移出认证判断
frontend/apps/admin/src/utils/request.ts	独立 Axios 实例、请求、错误处理	迁移 HTTP，最终删除
frontend/apps/admin/src/requestErrorConfig.ts	错误解析、AntD 消息、重定向	拆分
frontend/apps/admin/src/stores/initialState.ts	页面设置、用户信息、用户加载、认证初始化	只保留 UI 设置状态
frontend/apps/admin/src/access.ts	根据 currentUser 判断权限	接入 Permissions
frontend/apps/admin/src/services/ant-design-pro/api.ts	Demo 登录、用户、通知、规则 API	删除或迁移实际业务接口
frontend/apps/admin/src/services/ant-design-pro/login.ts	Demo 验证码	删除，除非后续真实业务需要
frontend/apps/admin/src/pages/user/login/index.tsx	Ant Design Pro Demo 登录页面	替换为平台登录页面
frontend/apps/admin/src/routes/index.tsx	路由组装	保留，调整认证路由
frontend/apps/admin/src/routes/meta.ts	Demo 路由及菜单配置	清理模板路由，保留路由机制
frontend/apps/admin/src/components/RightContent/AvatarDropdown.tsx	用户菜单、退出登录	接入 Auth
frontend/apps/admin/vite.config.ts	Vite、Mock 插件、代理	统一代理，清理模板 Mock
frontend/apps/admin/tsconfig.app.json	TS 配置	统一 Workspace 类型解析

这里有几个明确的问题。

问题 A：Admin 的请求层不统一

目前 Admin 自己创建 Axios：
const instance = axios.create({
  baseURL,
  timeout: 30000,
});


而 Chat 使用的是公共 Fetch Client。

更严重的是 Admin 生产环境请求地址仍然指向：
https://pro-api.ant-design-demo.workers.dev


这不应该继续存在于企业平台的正式应用代码中。

问题 B：Admin 的认证体系和 Chat 不一致

Admin 当前启动时：
await bootstrapInitialState();
ReactDOM.createRoot(...).render(<Root />);


它会调用 currentUser，然后通过 currentUser 判断是否登录。

而 Chat 已经使用 Session Store。

应该统一为 Auth 管理会话，由 Admin 自己决定如何展示登录页面、菜单和用户信息。

问题 C：Admin 仍保留大量模板 API

例如：
- /api/currentUser
- /api/login/account
- /api/login/outLogin
- /api/notices
- /api/rule
- /api/login/captcha
这些并不是企业 RAG 平台的真实 API 契约。

其中，用户、登录、退出应该迁移到统一 Auth；真实业务 API 则迁移到 Admin 自己的 services/api；没有真实后端用途的 Demo API 应删除。

参考：
- Admin request.ts
- Admin initialState.ts
- Admin API

3.6 API Codegen：保留，但调整生成目标
涉及：
frontend/packages/api-codegen/
├── package.json
└── src/generate.mjs


这个包的方向是正确的。

目前它会生成：
frontend/packages/api-client/src/generated/


建议调整成：
frontend/packages/api-contracts/src/generated/


这样 API 类型生成不再依赖 HTTP Client 的目录结构。

注意：api-codegen 当前读取仓库中的 OpenAPI 和 Schema 文件，这种生成方式可以保留，不需要重新引入运行时 API 请求逻辑。

4. 最终建议的目标架构
我建议最终收敛为下面这套结构：
frontend/
├── apps/
│   ├── chat/
│   │   └── src/
│   │       ├── app/
│   │       ├── pages/
│   │       ├── modules/
│   │       ├── services/
│   │       │   ├── api/
│   │       │   ├── agent/
│   │       │   └── conversation/
│   │       ├── stores/
│   │       └── routes/
│   │
│   └── admin/
│       └── src/
│           ├── app/
│           ├── pages/
│           ├── components/
│           ├── services/
│           │   ├── api/
│           │   ├── knowledge/
│           │   ├── agent/
│           │   └── system/
│           ├── stores/
│           └── routes/
│
└── packages/
    ├── http/
    │   └── src/
    │       ├── client.ts
    │       ├── errors.ts
    │       ├── request-context.ts
    │       └── index.ts
    │
    ├── auth/
    │   └── src/
    │       ├── auth-client.ts
    │       ├── session-manager.ts
    │       ├── session-store.ts
    │       ├── session.types.ts
    │       ├── auth-provider.tsx
    │       └── index.ts
    │
    ├── permissions/
    │   └── src/
    │       ├── authorization-client.ts
    │       ├── permission-engine.ts
    │       ├── permission.types.ts
    │       └── index.ts
    │
    ├── api-contracts/
    │   └── src/
    │       ├── generated/
    │       └── index.ts
    │
    ├── api-codegen/
    │
    ├── event-client/
    │   └── src/
    │       ├── sse-client.ts
    │       ├── reconnect.ts
    │       ├── event.types.ts
    │       └── index.ts
    │
    ├── ui/
    │   └── src/
    │       ├── AccessScreen.tsx
    │       ├── CredentialForm.tsx
    │       └── index.ts
    │
    └── shared/
        └── src/
            └── index.ts


这里有两个取舍：
- event-client 是后续 Agent 流式输出、任务事件和通知需要的基础能力，可以作为独立模块规划，但不应该为了目录完整而提前实现一堆空接口。
- shared 不需要保留太多类型。如果迁移后没有稳定的公共内容，可以直接取消这个包。
还有一个认证设计细节：当前 createSessionStore(apiClient, 'chat') 和 createSessionStore(apiClient, 'admin') 是带应用标识的设计，后端接口也按应用区分。因此，我们应该统一 Auth 的实现机制，但不能在没有核对后端 Cookie 和 Session 语义之前，擅自把 Chat 与 Admin 的 Session 合并成同一个会话。统一认证机制和统一会话实例是两件事。
5. 逐文件迁移清单
我建议不要直接按目录搬文件，而是按照依赖关系分四个批次执行。

下面的路径均以仓库根目录为基准。
R0：迁移前整理与基线确认
P0 · 必须先完成
文件/目录	操作	具体要求
frontend/_backup/admin-2026-11-26/	待确认后删除	检查引用；确认无构建和运行依赖后，从源码目录清理，历史版本由 Git 保留
frontend/tests/applications.test.tsx	修复	当前引用的 @admin/app/App、@admin/routes/routes 在当前目录树中不存在
frontend/tests/login.test.tsx	修复	当前引用的 Admin AppProviders、pages/auth/LoginPage 与现有文件布局不一致
frontend/vitest.config.ts 对应根配置 vitest.config.ts	调整	确认测试别名与真实目录一致
frontend/e2e/playwright.config.ts	调整	统一测试产物目录和应用测试命名
.github/workflows/ci.yml	保留并补强	增加架构边界检查

这里发现了一个值得优先处理的问题：

当前 frontend/tests/applications.test.tsx 引用了：
import { App as AdminApp } from '@admin/app/App';
import { createAdminRoutes } from '@admin/routes/routes';


但当前 Admin 实际存在的是：
frontend/apps/admin/src/app/Root.tsx
frontend/apps/admin/src/routes/index.tsx


我也检查了上述两个引用对应的文件，当前分支中并不存在。

login.test.tsx 也存在类似的路径不匹配。

这意味着测试代码和当前 Admin 工程结构可能已经脱节。虽然我没有实际执行 Vitest，不能直接宣称测试必然失败，但这属于明确的静态一致性问题，应该在正式重构前先解决。
R1：统一 HTTP 和 API Contracts
P0 · 第一批开发
现有文件	目标文件	操作
packages/api-client/src/index.ts	packages/http/src/client.ts	拆出 HTTP 传输层
packages/api-client/src/index.ts	packages/http/src/errors.ts	拆出 HttpError 和错误解析
packages/api-client/src/index.ts	packages/auth/src/auth-client.ts	拆出认证 API
packages/api-client/src/index.ts	packages/permissions/src/authorization-client.ts	拆出授权数据 API
packages/api-client/src/index.ts	apps/admin/src/services/api/providers.ts	迁移 Provider CRUD
packages/api-client/src/index.ts	apps/admin/src/services/api/health.ts 或公共健康检查服务	迁移 Liveness API
packages/api-client/src/generated/*	packages/api-contracts/src/generated/*	整体迁移
packages/api-client/src/client.test.ts	packages/http/src/client.test.ts	拆分测试
packages/api-client/src/providers.test.ts	apps/admin/src/services/api/providers.test.ts	迁移测试
packages/api-client/src/authorization.test.ts	packages/permissions/src/authorization-client.test.ts	迁移测试
packages/api-codegen/src/generate.mjs	原位置保留	修改输出路径
apps/chat/src/api/apiClient.ts	原位置保留	改用公共 HTTP
apps/admin/src/utils/request.ts	删除	等所有业务 API 迁移后删除

这一阶段的目标：

Chat 和 Admin 的所有 HTTP 请求都必须通过统一 HTTP 层。

业务 API 不放到 HTTP 包。

最终应用中的调用形式类似：
// Chat
import { http } from '@enterprise-rag/http';

// Admin
import { http } from '@enterprise-rag/http';

// Admin 专属业务接口
import { providerApi } from '@/services/api/providers';


Admin 不再单独创建 Axios 实例。

我建议统一采用 Fetch，因为 Chat 已经使用 Fetch，而且现有 Session Store 也基于 Fetch 和 AbortSignal 设计。

没有必要为了 Admin 继续引入两套传输机制。
R2：统一 Auth、Session 和 Permissions
P0 · 第二批开发
现有文件	目标文件	操作
packages/api-client/src/session-store.ts	packages/auth/src/session-store.ts	迁移核心逻辑
packages/api-client/src/session-store.test.ts	packages/auth/src/session-store.test.ts	迁移并补充测试
packages/shared/src/session.ts	packages/auth/src/session.types.ts	拆分认证类型
packages/shared/src/index.ts	重新整理	移除 Auth 类型导出
packages/api-client/src/index.ts 中 Auth 实现	packages/auth/src/auth-client.ts	迁移
packages/api-client/src/index.ts 中 Authorization 实现	packages/permissions/src/authorization-client.ts	迁移
packages/ui/src/SessionBoundary.tsx	Chat/Admin 各自的路由守卫	移出 UI
packages/ui/src/SessionLogoutButton.tsx	UI 通用按钮或应用组件	改为回调驱动
apps/chat/src/app/ConnectedApp.tsx	原位置保留	改用新 Auth 包
apps/chat/src/routes/RouteBoundary.tsx	原位置保留	改用统一认证状态
apps/admin/src/main.tsx	原位置保留	移除 bootstrapInitialState
apps/admin/src/stores/initialState.ts	原位置保留	删除用户认证状态，只保留布局设置
apps/admin/src/layouts/AppLayout.tsx	原位置保留	使用统一认证状态
apps/admin/src/access.ts	原位置保留	使用 Permissions
apps/admin/src/components/RightContent/AvatarDropdown.tsx	原位置保留	使用 Auth Logout

这一步要特别注意：不要将 Session、User、Permission 全部塞进一个 Auth Store。

我建议最终状态：
Auth
├── 登录状态
├── Session 生命周期
├── Session 恢复
├── Session Refresh
├── Logout
└── 当前身份上下文

Permissions
├── 权限数据获取
├── Role
├── Permission
├── Resource
├── Action
└── 权限判断

App
├── 路由保护
├── 页面跳转
├── 菜单展示
└── 登录页面


R3：公共 UI 和工程边界治理
P1 · 第三批开发
现有文件	处理建议
packages/ui/src/AccessScreen.tsx	保留
packages/ui/src/AccessScreen.module.css	保留
packages/ui/src/CredentialForm.tsx	保留，保持展示和表单交互职责
packages/ui/src/SessionBoundary.tsx	移出
packages/ui/src/SessionLogoutButton.tsx	改为纯展示或迁移
packages/ui/src/index.ts	更新导出
packages/shared/src/session.ts	迁移后清理
packages/shared/src/index.ts	重新评估是否保留
packages/shared/package.json	更新依赖或删除包
packages/api-client/package.json	迁移完成后删除旧包
packages/ui/package.json	保留，调整依赖声明
apps/chat/tsconfig.app.json	删除跨 Workspace 源码 include
apps/admin/tsconfig.app.json	统一 Workspace 类型解析
eslint.config.js	强化依赖边界
package.json	清理根级业务包依赖
vitest.config.ts	统一测试路径与别名

这里特别强调一个问题：

目前 Chat 的 tsconfig.app.json 显式包含：
{
  "include": [
    "src",
    "../../packages/ui/src",
    "../../packages/shared/src",
    "../../packages/api-client/src"
  ]
}


这不应该长期存在。

Workspace 包应该通过 package.json 的 exports 进行引用，而不是由应用直接把其他包的源码纳入自己的 TypeScript 编译范围。

否则公共包实际上没有真正的独立边界。
R4：补齐 Event Client 和工程质量
P1 · 第四批开发
新增：
frontend/packages/event-client/
├── package.json
├── tsconfig.json
└── src/
    ├── client.ts
    ├── sse-client.ts
    ├── reconnect.ts
    ├── event.types.ts
    └── index.ts


未来负责：
- Agent 流式响应。
- Task 状态事件。
- Ingestion 进度事件。
- 审批通知。
- 连接中断后的恢复。
- 订阅取消。
- 事件顺序和重复事件处理。
不建议现在就为 WebSocket、SSE、消息总线做一个过度抽象的统一协议层。先把 SSE 的连接生命周期和事件模型设计好，后续确实需要 WebSocket 时再扩展。

6. 需要同步清理的 Admin 模板遗留
这部分不是公共包迁移，但它会影响 Admin 能否真正接入统一架构。

我建议单独设为 R2/R3 的 Admin 清理任务。
文件/目录	建议处理
apps/admin/src/services/ant-design-pro/api.ts	拆出实际需要的业务 API，删除 Demo API
apps/admin/src/services/ant-design-pro/login.ts	删除 Fake Captcha API
apps/admin/src/pages/user/login/index.tsx	替换为平台登录页面
apps/admin/src/mock/	清理 Pro Demo Mock
apps/admin/src/vite-plugins/mockPlugin.ts	删除旧 Mock 插件，前提是没有其他实际用途
apps/admin/src/pages/Welcome.tsx	后续替换成平台真实首页
apps/admin/src/pages/table-list/	评估是否只是模板示例，按实际业务迁移或删除
apps/admin/src/pages/Admin.tsx	评估模板示例用途
apps/admin/src/pages/exception/404/	可保留为通用异常页面
apps/admin/src/components/	保留通用组件，移除模板专属展示

这里不要把 Ant Design Pro Components 本身当成问题。

我们需要清理的是模板业务逻辑，不是为了清理模板而把已经选定的 UI 技术栈全部换掉。

7. 迁移过程中必须建立的架构约束
这次不能只靠开发者自觉。

建议在 eslint.config.js 和 CI 中固化这些规则：
编号	约束
ARC-001	Chat 不允许依赖 Admin
ARC-002	Admin 不允许依赖 Chat
ARC-003	公共包不允许依赖 App
ARC-004	App 不允许跨包引用其他包的 src
ARC-005	HTTP 不允许依赖 React、Ant Design、React Router
ARC-006	UI 不允许直接请求业务 API
ARC-007	Auth 不允许控制具体业务页面跳转
ARC-008	Permissions 不允许自行维护 Session 生命周期
ARC-009	业务 API 必须归属对应业务模块
ARC-010	所有请求必须通过统一 HTTP 入口
ARC-011	Workspace 包必须显式声明依赖
ARC-012	公共包不能出现循环依赖

工具上可以使用 ESLint 现有规则配合 dependency-cruiser，先不需要引入 Turborepo。

8. 最终执行顺序和验收标准
Foundation 治理路线
1. R0 · 基线修复
   P0
   测试路径修复、备份目录处理、基线检查。
   
   验收：当前目录结构与测试引用一致。
2. R1 · HTTP + Contracts
   P0
   拆解 api-client，统一 Chat/Admin 请求。
   
   验收：两端都不再有独立 HTTP 实现。
3. R2 · Auth + Permissions
   P0
   统一 Session 生命周期和授权接口。
   
   验收：登录、恢复、刷新、退出、401、403、并发刷新和多标签页场景通过测试。
4. R3 · UI + 工程边界
   P1
   清理公共 UI、共享类型和 Admin 模板遗留。
   
   验收：公共包只保留稳定公共能力。
5. R4 · Event + 工程质量
   P1
   建立事件通信层，补充架构检查和 E2E。
   
   验收：架构边界进入 CI，实时通信具备独立生命周期管理。

每个阶段至少执行：
pnpm install
pnpm lint
pnpm typecheck
pnpm test
pnpm build
pnpm exec playwright test


此外，R1/R2 必须补充以下专门测试：
- HTTP 超时和请求取消。
- 401 和 403 的不同处理。
- Session 过期后恢复。
- 多个请求同时触发 Session Refresh。
- Refresh 失败。
- Logout 与 Refresh 并发。
- 页面刷新后恢复登录。
- Chat/Admin 登录状态隔离或共享行为符合后端约定。
- 不同标签页之间的登录状态同步。
- 权限变化后的页面访问控制。

9. 本次盘点中我认为最值得优先解决的五个问题
按实际风险排序：
优先级	问题	原因
P0	Admin 仍使用 Pro Demo API 和 Axios	业务入口没有统一
P0	api-client 职责混杂	以后所有模块都会依赖这个大包
P0	Admin 与 Chat 的 Auth 不统一	两套登录状态容易产生冲突
P0	测试引用和当前 Admin 文件结构不一致	可能导致 CI 无法真实保护代码
P1	ui 和 shared 边界不清	容易持续积累公共层技术债

还有两个不应该做的事情：
- 不要为了这次治理，把 React、Vite、Ant Design、React Router 等现有技术栈全部更换。
- 不要把每个业务域都提前抽成一个公共 npm 包。Provider API 就应该先归 Admin，Chat 的 Conversation API 就应该先归 Chat。

10. 最终交付建议
我建议把这次治理正式命名为：

Foundation Architecture Refactoring v1.0

交付物分为四份：
文档	内容
01-Foundation-Architecture-Audit.md	当前文件盘点、职责问题、依赖问题
02-Target-Architecture.md	目标架构、模块边界、依赖规则
03-File-Migration-Matrix.md	逐文件保留、拆分、迁移、删除、重写清单
04-Execution-Plan-and-Acceptance.md	R0-R4 执行顺序、任务拆解、测试及验收

另外增加一份可供 AI Coding Agent 执行的：

05-AI-Coding-Agent-Tasks.md

里面把 R0-R4 拆成独立任务，每项包含：
- 目标文件。
- 修改文件。
- 新建文件。
- 删除文件。
- 依赖前置条件。
- 具体实现要求。
- 禁止修改的范围。
- 测试命令。
- 验收标准。

下一步应该先按 R0 → R1 → R2 的顺序实施，不要直接同时启动所有重构任务。

这份方案的核心原则是：先把 HTTP、Auth、Permissions、Contracts 这些底层能力的边界理顺，再让 Chat 和 Admin 在稳定的基础层上继续开发。这样后续知识库、Agent、任务中心和审批模块就不需要反复改造基础设施。