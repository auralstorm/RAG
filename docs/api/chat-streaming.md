# V1.0 Chat SSE 契约

日期：2026-11-27。范围为员工问答；Agent/Workflow 的持久事件恢复按其目标版本实现。可执行事件定义见 [streaming.py](../../backend/app/modules/conversations/domain/streaming.py)，[JSON Schema](schemas/chat/stream-event.json) 与 [TypeScript 类型](../../frontend/packages/api-contracts/src/generated/chat.ts) 由 `make contracts` 生成。

本契约确定协议和纯规则，不代表 Chat HTTP 路由、持久消息、取消执行或供应商流式链路已交付；实际接口加入应用后才进入 OpenAPI，不创建占位路由。

## 传输与鉴权

正式提问沿用设计路径 `POST /api/v1/chat/conversations/{id}/messages`，响应 `Content-Type: text/event-stream; charset=utf-8`、`Cache-Control: no-store`，部署代理关闭响应缓冲。请求采用 Fetch 流式读取，携带现有 Chat Cookie、Origin/CSRF 及业务输入；身份、会话归属、KB ACL 和模型选择由服务端确认。凭据不进入 URL 或事件。

开始发送 SSE 前的身份、参数或权限失败使用普通 HTTP 错误 Envelope；发送响应头后，已知可安全交付的失败使用 `error` 事件结束，无法交付时关闭连接。连接建立后不会变更 HTTP 状态，也不追加第二个 JSON 响应。401/403 不自动重连或无限刷新会话。

帧遵循 WHATWG SSE 格式，UTF-8 增量解码；网络 chunk 与事件边界无关。`event:` 与 JSON `event_type` 必须一致，`data:` 是完整的版本化事件 JSON；多行 data 按 SSE 规则合并。注释帧 `: heartbeat` 不进入业务事件序列，服务端建议每 15 秒发送，客户端缺省空闲阈值 45 秒，可按部署代理验证后调整。建立连接、空闲及可选业务总时限分别配置，不沿用普通 HTTP 的 10 秒请求超时。

V1.0 不发送可恢复的 SSE `id`/`retry`，客户端不将它们视为自动重发授权。`sequence_no` 是本次响应中的连续序号，不是数据库事件游标。未来增加持久回放时应先定义保存、授权、去重和补拉契约。

## 事件与顺序

所有事件包括 `schema_version=1.0`、`conversation_id`、助手 `message_id`、非零 `trace_id` 和从 1 开始的连续 `sequence_no`。该序号与 Message.sequence（会话内消息顺序）不同。所有事件绑定同一次消息生成，不能跨消息或跨 Trace 混合。

| event_type | 载荷 | 语义 |
|---|---|---|
| `message_start` | 公共关联字段 | 必须是首个事件且仅一次；消息已经创建，不代表回答完成 |
| `retrieval_status` | `stage` | 可选，固定为 retrieving/reranking/generating/validating；仅在正文发布之前发送 |
| `answer_delta` | `delta` | 经过发布检查的正文片段，允许纯空白，单段最多 65536 字符；累计 UTF-8 最多 1 MiB |
| `citation` | `citation` | 当前可访问的正式引用，按 citation_order 严格递增发布，最多 100 条；保留证据序号，允许未被引用的序号缺口 |
| `message_complete` | `message`、`usage` | 显式终态；完整助手 Message，状态只能是 COMPLETED/REFUSED/CANCELLED |
| `error` | `code`、`retryable` | 显式错误终态，不含供应商错误正文或任意 details |

正常顺序是 start → 可选状态 → 正文/引用 → complete；失败为 start → 可选中间事件 → error。恰有一个终态；终态之后任何事件、重复/跳号、其他消息事件均视为协议错误。缺失终态的 EOF 一律为连接中断，不能标记成功。

COMPLETED 的正文必须等于所有 delta 拼接，引用必须与 citation 事件完全一致；引用 ID 绑定本消息，继续执行原有 Message 引用规则。REFUSED/CANCELLED 沿用既有无正文状态，客户端丢弃此前暂存正文与引用；收到 error 或发生协议错误也清除本次未确认回答。缺失供应商 usage 保持 null/UNAVAILABLE，不推算、不补零。

客户端只在本次活动消息上应用事件；切换会话、注销、卸载或替换执行时解除旧订阅，迟到事件不得覆盖当前界面。Trace 仅供技术关联，不在普通错误通知中展示。

## 正文发布与即时撤权

沿用 [会话契约](chat-contracts.md)：生成阶段只发布无正文状态；供应商增量在服务端缓冲。证据引用校验、全部原文版本当前授权和持久完成确认通过后，才将已确认正文分段发布。SSE 的分段交付不等于承诺供应商首 Token 直通，不能绕过完成校验来降低表面延迟。

服务端在每次正文或引用交付前重新确认会话、当前身份和全部证据版本授权。撤权、删除、索引版本变更或会话失效后停止继续交付，安全结束并清理未发布缓冲。客户端收到失败时丢弃未确认回答；已经交付给浏览器的字节无法由服务器收回，不能宣称撤权可以追溯消除已披露内容。

纯 `ChatStreamValidator` 仅验证形状、关联、顺序及最终一致性，不证明授权或已经落库；路由/应用层仍负责交付检查、取消与资源释放。供应商内部 `ModelStreamEvent` 不能直接序列化为这个浏览器协议。

## 断线、回查与取消

MVP 不自动重发生成 POST；`retryable=true` 仅说明用户可在确认状态后重试，不是自动重放指令。断线后保留 conversation_id/message_id，回查已保存消息：COMPLETED 重新走当前授权读取，GENERATING 显示处理中，其余按服务端终态展示。若 message_start 尚未收到，用会话消息列表回查；无法唯一定位时明确结果未知，不猜测完成、不自动创建第二次生成。

“重新生成”必须由用户发起，使用新的消息/操作标识；网络恢复不得隐式重复生成或计费。未来具备服务端幂等/持久游标后再完善未知创建结果的自动核对。

本地 Abort/close 只表示停止接收。P4 取消用例规划为 `POST /api/v1/chat/messages/{id}/cancel`，沿用当前 Chat 身份、会话归属、CSRF 与当前授权；确认响应返回服务器 Message 状态。处理中使用 202，已确认的终态使用 200；重复取消不重复派发。完成与取消竞争时，以数据库已提交终态为准，已 COMPLETED 的消息不能改写为 CANCELLED。取消未确认时界面显示“停止中”；传输失败显示待回查，不直接认定已停止上游或停止计费。

断开连接时服务端尽力传播取消，但以实际 Worker/供应商确认及持久日志为准；用量可能已经产生或暂时未知，不自动重放、不伪造零用量。

## 后续接入与验收

`event-client` 负责 SSE 解析、连接生命周期、心跳空闲与取消读取，业务解码由调用方注入；Chat 模块负责终态、回查和服务端取消。Worker 通过现有队列执行并写入任务事实，浏览器经后端授权接口订阅进度，不直连 Worker。

P4 集成必须验证分段 UTF-8/CRLF/多行 data、错误 Content-Type、异常 EOF、终态后事件、慢网络、会话切换/迟到事件、401/403、当前撤权、取消竞争和供应商超时/429；测试分别证明客户端协议和服务端行为，不将受控流测试写成真实 RAG 已通过。
