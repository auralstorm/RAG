# Foundation 架构重构方案评审纪要

评审对象：[Foundation Architecture Refactoring v1.0](../refactor/Foundation%20Architecture%20Refactoring%20v1.0.md)
评审日期：2026-11-26；目标分支：`refactor/admin-pro-components`；状态：**评审结论，尚未落地为代码**。

评审口径：对照真实源码、测试、工程配置与后端鉴权实现逐条核验，不逐行审计业务页面。本文记录方案中已核实成立的结论、失实与遗漏项、组件去留判断、风险与待拍板事项；实际实现以源码、锁文件和验证证据为准。

## 1. 总体判断

方案方向成立：不推倒重来，先理顺 HTTP、Auth、Permissions、Contracts 底层边界，再让 Chat/Admin 在稳定基础层上继续开发。文档对 api-client 职责混杂、Admin 模板遗留、Chat 跨包源码 include 等核心问题的定位基本准确。

需要修正的主要问题：R0 的"测试脱节"范围被低估；部分配置路径与组件清单失实；个别拆分粒度超前于现存消费面。下文按"已核实成立 / 失实遗漏 / 组件去留 / 风险待拍板 / 执行顺序"分列。

## 2. 已核实成立的结论

| 编号 | 方案断言 | 核验证据 |
|---|---|---|
| V1 | api-client 单文件承载 HTTP + Auth + Permissions + Provider CRUD + DTO | `packages/api-client/src/index.ts` 内 HTTP 传输、错误解析、auth、authorization、providers 方法与响应校验交织；`generated/` 8 个类型文件、4 个测试文件归属混杂 |
| V2 | shared 内全部是认证域类型，无通用工具 | `packages/shared/src/session.ts`：SessionState / SessionCredentials / SessionActions / UNCONNECTED_SESSION；`index.ts` 另导出 ApplicationId / applicationLabels |
| V3 | ui 混入认证状态与权限判断 | `packages/ui/src/SessionBoundary.tsx` 同时承担 Provider、Context、hooks、`requiredPermission` 权限判断与状态展示 |
| V4 | Admin 独立 axios + 模板 Demo API + 启动拉取用户 | `apps/admin/src/utils/request.ts` 自建 axios 实例；`stores/initialState.ts` 的 `bootstrapInitialState`；`services/ant-design-pro/` 下 `/api/currentUser`、`/api/login/account`、`/api/login/outLogin`、`/api/notices`、`/api/rule`、`/api/login/captcha`；`access.ts` 基于 `currentUser.access` |
| V5 | Chat 直接依赖 api-client 的 `createApiClient` / `createSessionStore` | 现存 apps 对 api-client 仅两处导入：`chat/src/api/apiClient.ts`、`chat/src/app/ConnectedApp.tsx` |
| V6 | codegen 输出绑定在 api-client/generated，应独立到 contracts | `packages/api-codegen/src/generate.mjs` 写死输出 `frontend/packages/api-client/src/generated/` |
| V7 | Chat tsconfig 跨包纳入其他包源码编译 | `apps/chat/tsconfig.app.json` 的 `include` 含 `../../packages/ui/src`、`../../packages/shared/src`、`../../packages/api-client/src` |
| V8 | 两端会话不可擅自合并 | 后端 cookie 名 `er_{application}_{access|refresh}`，按 chat/admin 分端签发、校验与清除（`backend/app/modules/iam/api/routes.py`） |

## 3. 失实与遗漏（需修正方案）

| 编号 | 问题 | 核验结果与修正 |
|---|---|---|
| F1 | 测试脱节范围被低估 | 除方案点名的 `tests/applications.test.tsx`、`tests/login.test.tsx` 外，`tests/routing.test.tsx:5-7` 同样引用不存在的 `@admin/api/apiClient`、`@admin/app/App`、`@admin/routes/routes`。R0 必须纳入。 |
| F2 | e2e 用例已与新 Admin 脱节 | `e2e/admin.spec.ts`、`e2e/providers.spec.ts` 面向旧 Admin DOM 选择器（"检查连接""可连接""打开开发预览""管理员账号"等），新模板页面已无对应元素。R0 不能只调 `playwright.config.ts` 配置，用例本身需改造或先跳过。 |
| F3 | vitest 配置路径写错 | 方案 R0 表写 `frontend/vitest.config.ts`，实际配置在仓库根 `./vitest.config.ts`，`@admin`/`@chat` 别名也在根配置内。 |
| F4 | ui 边界组件清单不全 | `SessionBoundary.tsx` 内还导出 `SessionProvider`、`useSessionState`、`useSessionActions`、`SessionStatusProps`。R2 迁移 Auth React 适配层时这些需一并归位，方案只列了 SessionBoundary / SessionLogoutButton。 |
| F5 | ESLint 边界规则已有雏形，非从零建立 | 现有 `eslint.config.js` 已落地：Chat 禁依赖 Admin、Admin 禁依赖 Chat、公共包禁依赖 App（对应 ARC-001/002/003）；应用禁引 `**/packages/*/src/**`（部分 ARC-004）。剩余需补的是包内分层、循环依赖、统一 HTTP 入口等条目。 |
| F6 | 跨包源码 include 漏了根 tools 配置一层 | R3 只点了 Chat `tsconfig.app.json`；`tsconfig.tools.json` 的 `include` 同样把 `frontend/packages/*/src`、`frontend/apps/*/src` 全量纳入根 typecheck，属同类问题，需一并处理。 |
| F7 | "清理根级业务包依赖"表述笼统 | 根 `package.json` devDependencies 挂了 `@enterprise-rag/shared`、`@enterprise-rag/ui`，但根工具源码（vitest/eslint/tools tsconfig）未直接 import，疑似历史遗留。移除前需先跑 typecheck 确认不依赖 pnpm 提升，不可直接删。 |

## 4. 公共 UI 组件去留清单

| 现有组件 | 处理 | 依据与前置条件 |
|---|---|---|
| `CredentialForm` | **删除**，登录表单由各 App 自行实现 | 现存唯一活消费方是 `chat/src/pages/auth/LoginPage.tsx` 密码登录分支；`tests/login.test.tsx` 的字段断言也绑在其渲染结果上。删除属"先迁后删"，见 4.1。 |
| `SessionBoundary` | 移出 ui，归入 Auth React 适配层 | 涉及认证状态、权限判断与路由保护，不属于纯展示。 |
| `SessionLogoutButton` | 改造为接收 `onLogout` 的纯展示按钮后可留 ui；否则迁 Auth 适配层 | 当前还读 `useSessionState` 判断匿名/checking 隐藏；改造后显隐判断上移到调用方（App 守卫/菜单）。 |
| `AccessScreen` | 保留在 ui | 纯展示组件，props 仅 title/description/children/footer，只读 antd theme token，不碰 session、不发请求。 |
| 其他基础 UI | 保留，前提是不依赖认证状态与业务 API | 后续在 ui 内新增组件需遵守 ARC-006。 |

### 4.1 删除 CredentialForm 的前置顺序

1. 在 Chat 内新建 `pages/auth/components/ChatLoginForm.tsx`，一并迁移表单行为：AbortController 卸载中止、防重复提交、密码字段重置、错误态、提交中 loading；只搬 JSX 会丢失这些交互。
2. `chat/LoginPage.tsx` 改引用本地表单；`ui/src/index.ts` 移除 CredentialForm 导出。
3. `login.test.tsx` 断言绑定的可访问性标识（`平台账号` / `密码` / 按钮 `aria-label="登录"`）在表单内迁后需保留，测试再按本地表单微调。
4. `SessionCredentials` 类型随认证类型迁到 auth 包，ChatLoginForm 从 auth 引类型，不再经 shared/ui。
5. Admin 重做登录页时直接写 `pages/auth/components/AdminLoginForm.tsx`，不回填 ui。

### 4.2 登录页与认证能力的归属边界

- **归 App**：登录页面、登录表单、登录交互、页面跳转、菜单展示；Chat 简洁业务登录，Admin 可扩展 MFA / SSO / 验证码等差异化交互。
- **归公共 auth**：登录/登出 API 调用、Session 恢复与刷新、401 过期处理、并发 Session 刷新协调、跨标签页同步、当前认证状态管理。
- 不要因为登录页独立，就把认证机制复制到两个 App。

## 5. 风险与待拍板事项

| 编号 | 事项 | 说明与建议 |
|---|---|---|
| R1 | 拆分粒度超前于现存消费面 | 现存线上代码对 api-client 仅用到 `createApiClient` + `createSessionStore`；Provider CRUD 与大部分 generated DTO 当前无调用方（仅 `_backup` 旧代码出现过）。providers 迁移方向成立，但属无消费方半成品，建议降级优先级，不为其提前建目录或补方法。 |
| R2 | 新包命名与导出契约需先定死 | 方案 R1 示意 `@enterprise-rag/http`、`@enterprise-rag/auth`，并注明命名迁移时再定。建议在 R1 前锁定包名、`exports` 出口与类型归属，避免 R1/R2 反复改导入路径。 |
| R3 | http 与 auth 强耦合，不宜并行 | `index.ts` 内 HTTP 传输与 Auth/Authorization 实现交织，session-store 又依赖 auth 客户端。R1、R2 应连续提交，避免中间态出现 Chat 双请求路径。 |
| R4 | 旧 api-client 包删除时机 | 必须等 Chat 单一消费路径切到新 http/auth 后再删；拆分期新旧并存，不双写。 |
| R5 | 会话隔离需固化为约束 | 已核实后端按 application 分端签 cookie，建议把"auth 包保留 application 维度、禁止合并两端会话实例"写进 ARC 规则；共用 auth 包不等于共用会话实例。 |

## 6. 冗余与克制提醒

- shared 包迁空后即取消，不为保留而保留；剩余无业务工具再逐步沉淀。
- 业务 API 不提前抽公共包：Provider API 先归 Admin，Conversation API 先归 Chat。
- event-client（R4）只做设计预留，不建空接口、不做 WebSocket/SSE 统一抽象层；确有需要时再扩展。
- 不借本次治理更换 React / Vite / Ant Design / React Router 等已选技术栈。
- `_backup/admin-2026-11-26` 确认无构建与运行引用后，连同 git 跟踪一并 `git rm` 清理；历史版本由 Git 提交保留。

## 7. 后端会话隔离依据

- 鉴权路由按 `/{application}/...` 组织：`config`、`login`、`me`、`csrf`、`refresh`、`logout`。
- 访问/刷新 cookie 按应用分端命名：`er_{application}_access`、`er_{application}_refresh`，`HttpOnly`、`SameSite=Strict`，登出时按端清除。
- 因此 Chat 与 Admin 的会话在后端天然隔离；auth 封装必须透传 application 标识，不提供"合并两端会话"的接口。

## 8. 建议执行顺序调整

1. **R0 基线修复（P0）**：补进 `routing.test.tsx` 与两个 e2e 用例的处理，先把测试修绿；核对备份目录无引用后清理。CI 绿后再动包拆分。
2. **R1 HTTP + Contracts（P0）**：拆出 HTTP 传输层与错误模型，迁移契约类型；Chat/Admin 所有请求走统一 HTTP 入口，业务 API 不进 HTTP 包。
3. **R2 Auth + Permissions（P0，紧接 R1）**：迁移 session-store 核心实现、认证类型、授权客户端；Chat 切到新 auth，Admin 接入统一认证状态与权限判断。
4. **R3 UI + 工程边界（P1）**：清理 ui 认证职责、shared 迁空后处置、跨包 include 收敛、根冗余依赖核实后清理、ESLint 补强边界规则。
5. **R4 Event + 工程质量（P1）**：仅做事件层设计预留与 CI 边界检查，不落地空包。

每阶段至少执行：`pnpm install`、`pnpm lint`、`pnpm typecheck`、`pnpm test`、`pnpm build`、`pnpm exec playwright test`。R1/R2 需补充：HTTP 超时与取消、401/403 分流、Session 过期恢复、并发刷新、Refresh 失败、Logout 与 Refresh 并发、刷新后恢复登录、跨标签页同步、权限变化后的访问控制。

## 9. 待确认事项

- 新包最终命名（http / auth / permissions / api-contracts）与 `exports` 出口。
- Admin 登录页迁移到 `pages/auth/` 后，`routes/meta.ts`、`AppLayout` 的 `loginPath` 与守卫 redirect 的同步调整方案。
- 根 `package.json` 对 shared/ui 的 workspace 依赖是否可移除（以 typecheck 解析结果为准）。
- 无现存消费方的 Provider CRUD 与 generated DTO，是随 R1 迁移还是延后到 Admin 业务接口落地时再处理。

## 10. 落地进展记录

### R0 基线修复（已完成，`c7c1bef`）

- vitest 排除 `**/_backup/**`；正式测试移除指向不存在文件的 `@admin/...` 导入，脱节 Admin 用例以 `it.skip` 占位；两份 e2e spec 文件级 `test.skip`，待 R2/R3 按新实现重写。
- `tsconfig.tools.json` 不再重复 include `apps/*/src`、`packages/*/src`，包类型由各自 tsconfig 负责。
- 验证：vitest 131 passed / 3 skipped，typecheck、lint、build 通过。

### R1 HTTP + Contracts（已完成，`a129e6c`、`156c876`）

- 新建 `@enterprise-rag/api-contracts`：迁移 `generated/*` 8 个类型文件并统一 re-export；codegen 输出路径切换到 `api-contracts/src/generated`，`--check` 通过。
- 新建 `@enterprise-rag/http`：`createHttpClient` 封装 cookie 凭证、`no-store`、10s 超时/调用方取消与错误归一化；`HttpError`、`responseError` 独立成层，不含认证/授权/供应商业务。
- api-client 传输层改用 http 包；auth、authorization、providers 业务方法与响应校验仍留在 api-client，待 R2 迁移。
- 命名已锁定：`@enterprise-rag/http`、`@enterprise-rag/api-contracts`；auth / permissions 包名 R2 确定。
- 决策：Provider CRUD 方法与无消费方 DTO 延后到 Admin 业务接口落地时再处理，R1 不提前建目录或补方法。
- 验证：全量 typecheck、131 passed / 3 skipped、lint、build、codegen `--check` 通过。

### R2 Auth + Permissions（已完成，`184f1ec`）

- 新建 `@enterprise-rag/auth`：`createAuthApi` 统一认证（配置/登录/会话/CSRF/刷新/登出）与授权能力查询；`createSessionStore` 会话生命周期、401/403 分流、过期恢复、并发刷新与跨标签页协调迁入。
- 决策：认证与授权合进单一 auth 包，权限视图作为其内部分层，不提前拆 permissions 包；auth 全程透传 `application` 维度，不合并 Chat/Admin 会话。
- Chat 接入切换到 auth 包；api-client 退役 auth/authorization/session-store 实现，仅保留 Providers CRUD 与 Liveness 过渡壳。
- session-store、authorization 测试随包迁移；api-client 移除已迁出的认证用例。
- 边界：R2 先跑通 Chat 统一会话与 401 恢复；Admin 登录页与统一认证状态接入留 R3，不在模板未接后端时提前实现。
- 验证：全量 typecheck、116 passed / 3 skipped、lint、build 通过。

### R3 UI + 工程边界（已完成，`f2910a0`）

- 跨包 include 收敛：chat `tsconfig.app.json` include 收敛为 `src`，移除 `packages/*/src` 直引；`tsconfig.tools.json` 与 `vitest.config.ts` 补 `@enterprise-rag/*` 解析映射，移除根依赖后保证包可被测试与编译解析。
- 根 `package.json` 移除未被根源码引用的 `@enterprise-rag/shared`、`@enterprise-rag/ui` devDeps；shared 删除无消费方的 `ApplicationId`/`applicationLabels`。
- 会话层迁入 chat `app/session/`：拆出 `session-context.ts`（context 与 hooks，纯 TS）与 `SessionProvider.tsx`（仅组件），规避 react-refresh 混合导出；`SessionBoundary`、`SessionLogoutButton` 归位；新增 `ChatLoginForm` 替代 ui `CredentialForm`。
- ui 仅保留 `AccessScreen`，删除 CredentialForm/SessionBoundary/SessionLogoutButton，并移除 shared 依赖。
- ESLint 补包间分层规则：ui 禁引 auth/http/api-client/contracts/shared；http/contracts/shared 禁引 auth/ui/api-client，防止循环依赖。
- 验证：全量 typecheck、116 passed / 3 skipped、lint、chat/admin build 通过。

### R4 Event + 工程质量（工程约束部分完成，`21b0ac9`）

- 架构约束固化到 ESLint：ARC-001/002 chat 与 admin 互禁、ARC-003 公共包禁引 apps、ARC-004 app 禁跨包引用 `packages/*/src`；本轮补 ARC-005（http 传输层禁 React/router/antd/axios）与 ARC-007（auth 层禁 UI、路由、axios 及上层包间）。
- 修复两类既有规则失效：`no-restricted-imports` 原正则/brace 写法不被 minimatch 识别，改为 `paths` 精确匹配 + `patterns` glob 子路径；flat config 同名规则后者覆盖前者，合并同文件禁止项，避免 http 包间禁止项被框架隔离规则覆盖。探针验证 react、axios、上层包间导入均被实际拦截。
- ARC-011 核对：包间与外部依赖声明与 `package.json` 一致；vitest 作为测试工具由根统一提供。ARC-012 核对：包间 DAG 无环（contracts/shared → http → auth/api-client，ui 独立），ESLint 分层规则兜底。
- **Event client 暂缓建设**：后端当前无 SSE/流式推送端点，前端无 EventSource 消费，chat 流式为本地 mock async generator；按克制原则不提前建空包。待 Agent 流式响应、任务/ ingestion 进度、审批通知等真实消费面出现后，再建 SSE 连接生命周期、重连、订阅取消、事件顺序与去重能力。
- 验证：全量 typecheck、lint、chat/admin build 通过；测试用例口径见下方收尾说明。

### 收尾清理（`caf9c60`、`e6d902d`）

- 补 http 包独立单测：`client.test.ts` 覆盖 `request/requestRoot` 前缀、凭证与 no-store 选项、baseUrl 规整、不安全 URL 拒绝、调用方取消与非 ok 归一化；`errors.test.ts` 覆盖公开 envelope 解析、畸形 envelope 回退、非 JSON 错误与关联头回退及默认值。
- 修复测试重复采集：同一测试经 pnpm 软链在多份 `node_modules/@enterprise-rag/...` 路径被 vitest 重复 include，导致用例翻倍与偶发污染；`vitest.config.ts` exclude 增加 `**/node_modules/**`，只采集真实源码路径。
- 移除 `frontend/_backup/admin-2026-11-26/` 旧 admin 快照（44 个跟踪文件），现存代码/配置/脚本零引用；内容由归档提交 `e055e5b` 保留可恢复。
- 验证：94 passed / 3 skipped，typecheck、lint、chat/admin build 通过。

### Admin 认证接线骨架（已完成，`41a5092`）

- 范围：按 A 方案只接统一认证骨架，模板 axios/services mock 与示例页引用暂保留隔离，不连带摘除。
- 新增 admin `api/apiClient.ts`（`createAuthApi`，application=admin）与私有会话容器 `app/session/`（context、Provider、Boundary、LogoutButton），平行 Chat 结构、不进 ui 包；`ConnectedApp` 接 `createSessionStore(apiClient, 'admin')`，订阅启动、恢复与窗口焦点复查。
- `RequireSession` 路由守卫替换模板 currentUser 守卫；新登录页 `pages/auth/LoginPage` 接 `actions.login`，按 local/platform/unavailable 渲染账号密码表单或提示；AppLayout 与头像下拉接入会话登出，移除模板 outLogin/currentUser 判空。
- 移除被替代的 Root 聚合与模板旧登录页（手机验证码、第三方图标、fake captcha、模板 i18n 登录流）；admin package 声明 auth/shared/ui workspace 依赖，补 `.env.example`。
- 限制：Admin 业务页（仪表盘/Provider/KB/审计/角色）尚未重建，守卫暂包裹模板示例页；菜单权限码过滤待真实权限码落地后接入；过期撤权与 403 分流尚无受限角色样本验证。
- 验证：全量 typecheck、lint、chat/admin build 通过；vitest 94 passed / 3 skipped，Admin 认证/权限用例仍 skip，待联调与业务重建后重写。

### Admin 真实后端联调（已完成，2026-11-26）

- 环境：仅起 Postgres 容器（127.0.0.1:15432）、FastAPI uvicorn（127.0.0.1:8000）与 Admin dev（127.0.0.1:5174）；redis/rabbitmq/elasticsearch/rustfs/phoenix 未起，依赖探针 available=false 属预期，不影响认证与授权链路。
- 后端 API（脚本直连）：`config` 200 返回 `mode=local`；`login` 200 下发 `er_admin_access`/`er_admin_refresh` HttpOnly Cookie；`me` 200；`authorization/me` 200 返回 SUPER_ADMIN 角色与权限码；`logout` 204 清除 Cookie；登出后 `me` 401；错误密码 401；登录/刷新/登出等 mutation 端点校验白名单 Origin。
- 浏览器真实链路：登录页按 local 身份源渲染提示与账号密码表单；提交真实凭据后 `login` 200 → `capabilities` 200，守卫放行进入 `/welcome` 布局；刷新页面经 `config/me/capabilities` 200 由 Cookie 恢复会话并停留 `/welcome`；头像下拉退出登录 → `logout` 204 → 跳转 `/user/login`；登出后匿名访问 `/welcome` 被守卫重定向回登录页。
- 未覆盖：access token 临期后后台自动 refresh 续期的完整浏览器长链路（日志观测到一轮 csrf→refresh 200 续期）；403 forbidden 分流（现有测试账号为 SUPER_ADMIN，无受限角色样本）；受保护真实业务页与菜单权限码过滤。
- 环境事项：`uv.lock` 过期，本轮以 `uv run` 绕过 `--locked` 启动后端，未同步锁文件，待后端环境事项统一 `uv lock`。

### 遗留

- Admin 认证接线骨架已落地（`41a5092`）；登录、登出、会话恢复、匿名拦截已接本地后端联调通过；过期撤权自动续期长链路、403 受限分流、受保护真实业务页与菜单权限码过滤待后续补。
- 模板遗留认证残留待清理：`access.ts` 模板权限函数已无引用；`stores/initialState.ts` 的 currentUser/fetchUserInfo/queryCurrentUser 认证字段不再随启动流程消费；`services/ant-design-pro/*`、`utils/request.ts` axios mock 链路仍被 table-list/Welcome 示例页引用，随示例页重建一并摘除。
- 被 skip 的 Admin 单测与 e2e 覆盖，需在新实现落地后重写，不是恢复旧导入。
- api-client 过渡壳内的 Providers CRUD 与无消费方 DTO，待 Admin 业务接口落地后归入对应服务层，再决定是否退役旧包。
- `format:check` 仍有 17 个 admin 模板文件格式告警（mock、样式、i18n、Demo 页面与 mock 插件）；重构自有包与会话层源码已格式化，模板告警随模板遗留清理一并处理。
- 测试采集口径：vitest 已排除 `**/node_modules/**`，避免同一测试经 pnpm 软链在多份链接路径重复采集；用例数以真实源码文件为准，当前 94 passed / 3 skipped。
- 包间循环依赖目前由人工 DAG 核对 + ESLint 分层兜底，未引入 dependency-cruiser；如包间数量增长可再评估 CI 架构检查。
- event-client 待真实事件消费面（Agent 流式、任务/ingestion 进度、审批通知）出现后再建，不在本轮提前落空接口。

### 正式文档回填（2026-11-26）

- 背景：R1/R2/R3 落地后的分包、分层与交互约定此前仅在本纪要与工程结构纪要留痕，正式基线文档仍沿用旧三件套与旧请求层描述。本轮将以下结论回填正式文档：
  - `05-code-structure-and-backlog.md`：packages 目录树更新为 `shared / api-contracts / http / auth / api-client / api-codegen / ui`，标注各包职责与包间无环依赖方向（`shared`/`api-contracts` 底层，`http` 依赖 `api-contracts`，`auth` 依赖 `api-contracts`/`http`/`shared`，`api-client` 依赖 `api-contracts`/`http`，`ui` 独立，`api-codegen` 构建期），并记录 ESLint 分层兜底。
  - `前端代码规范.md`：第 2 节目录树与包间方向同步；第 5 节按 `http`（传输底座/错误归一）、`auth`（认证授权/会话 store/401-403 分流）、`api-client`（过渡壳）重写；补业务错误走应用级通知桥、页面不内嵌常驻 Alert、通知与错误页不展示请求编号、Chat 通知桥暂缓待自有业务客户端；固化 V1.0 文案中文硬编码、不引入自研 i18n/intl 体系。
  - `03-database-and-api-design.md` 5.1 与 `统一契约与跨版本演进规则.md` 2.1：补 401 两类细分——登录凭据不匹配 `INVALID_CREDENTIALS`（不回显密码）、无有效会话/未认证 `AUTHENTICATION_REQUIRED`，已认证缺权限 403 `ACCESS_DENIED`。
- 未回填：技术架构文档前端包粒度与 ADR-0014 不补包名清单（ADR 记决策不记枚举）；03 6.1 认证端点旧路径表为既有遗留，本轮不在文档回填范围内改动。
