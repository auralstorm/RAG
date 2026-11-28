# POC-04 Model Gateway 预检与真实调用入口

日期：2026-11-27。托管调用已解除本地 Tokenizer 硬依赖，当前准入执行 RPM/并发，TPM 暂不生效。真实验证结果单独记录，不以工具单测关闭 POC-04、P2-02 或 M2。

## 入口与行为

在仓库根目录执行：

```bash
make db-upgrade
make poc-models
```

数据库需包含 `0009_optional_model_tokenizer` 的 nullable 元数据与调用日志字段。预检读取本地授权/加密配置、模型/Provider 注册信息、迁移状态、调用协议及精确出口白名单；数据库事务为只读快照，不解密 Provider 凭据、不建立会话、不写审计或调用日志、不请求供应商。仅在 `.poc-results/models/` 保存本地报告。

默认选择启用的默认 Chat 模型和唯一启用的 Embedding 模型。多个 Embedding 模型时必须指定，不能猜测。手动选择用模型 UUID，不能直接传供应商模型编码：

```bash
uv run --locked python -m scripts.poc.models --chat-model <Chat模型UUID> --embedding-model <Embedding模型UUID>
```

`READY` 表示静态前提满足，不保证会话权限、凭据解密、供应商可用性或模型能力已验证；`BLOCKED`/`FAIL` 返回退出码 1。预检不加载本地 Tokenizer，不产生 Tokenizer 缺失/版本/模板阻塞。仅用供应商响应确认输入 Token 上限，不做本地长度估算；保留平台 1 MiB 请求、最大输出、批次与向量绑定检查。

预检通过后，在交互终端执行：

```bash
make poc-models-call
```

也可在指定 UUID 的命令后加 `--invoke`。该入口以不回显的终端输入读取当前 Admin access token（`er_admin_access` 的值）；非交互终端拒绝调用，不接收命令行 Token，不把 Token 写入报告。不要将 Token、密码或密钥发到聊天或写入 shell 历史。

调用经 `ProductionModelGateway.bind(ModelCallScope("admin"), token)` 执行，要求当前 `model.manage`，核对模型/Provider 固定版本、Secret 环境和持久准入。工具不伪造身份、不修改权限、不绕过 Facade 访问供应商。

每次最多一次非流式 Chat 和一次两条合成短文本的 Embedding，Chat 输出最多 16 Token，每次 Deadline 为 30 秒。失败即停止，不重试、不切换模型。成功后回查相同请求的持久状态、Trace、模型配置和用量；两个操作均成功、供应商报告必要用量且日志一致才标为 `SMOKE_PASS`。缺失 usage 时生产调用可以返回有效结果，但 POC 不视为用量验收通过。

`make` 默认开发配置，可用 `PROFILE=test`；CLI 沿用 `ENTERPRISE_RAG_INFRA_PROFILE`。真实调用会消耗供应商额度并保留日志，不自动清理或重放。

## 预检问题与处理

| 问题码 | 处理 |
|---|---|
| `JOURNAL_MIGRATION_REQUIRED` | 运行 `make db-upgrade` 并核对 `make db-current`，确保新日志允许无 Token 预留 |
| `AUTHORIZATION_CONFIG_MISSING` | 配置已有平台会话/伪名密钥；沿用正常 IAM，不伪造 POC 身份 |
| `PROVIDER_SECRET_CONFIG_MISSING` | 配置私密 Provider 加密主密钥文件引用；该文件不是供应商 API Key |
| `SELECT_ONE_ACTIVE_MODEL` | 核对启用状态和默认 Chat，或显式选择启用模型 |
| `PROVIDER_NOT_ACTIVE` | 核对 Provider 是否存在、启用 |
| `PROVIDER_ADAPTER_UNSUPPORTED` | 当前执行器支持 `openai_compatible`；确认协议后通过管理用例调整，不凭注册项推断支持 |
| `PROVIDER_ENDPOINT_NOT_APPROVED` | 确认完整 HTTPS API 地址，再将精确主机加入 `ENTERPRISE_RAG_MODEL_PROVIDER_ALLOWED_HOSTS`；不用通配符 |
| `PROVIDER_CREDENTIAL_NOT_CONFIGURED` | 在 Admin 为 Provider 配置当前环境 Key；不在模型记录或 CLI 参数填密钥 |
| `EMBEDDING_BATCH_TOO_SMALL` | 本工具验证两条文本的批量行为，不会缩为单条 |
| `SUPPLIER_USAGE_NOT_REPORTED` | 检查供应商实际用量字段；缺失保持未知，不补零或本地估算 |

预检不修改模型、Provider、权限或部署配置。OpenAI 兼容地址作为 `base_url` 保留完整路径，例如已确认的 `/compatible-mode/v1`；不要再重复追加 `/v1` 或操作路径。运行中的后端需重启加载出口白名单。

## 用量与可选本地分词

非流式 Adapter 从每次原始 HTTP 响应提取 `usage`，保留供应商报告的各计数；缺失字段为 null，完全缺失为 `UNAVAILABLE`，报告值为 `REPORTED`，非法/矛盾值按响应错误处理。不采用 SDK 补零、合成或估算计数，不生成 `ESTIMATED` 用量。

新调用只占用请求/并发名额，`reserved_tokens` 为 null，`admission_limits` 仅记录实际 RPM/并发策略。既有 TPM 字段与历史预留保留，不执行当前 TPM 或费用预算扣减。未知结果保留并发租约至到期，不自动重放。

本地分词工具仍可独立校验安装制品的 SHA256、版本和完整 Chat 模板；默认网关不加载 `ENTERPRISE_RAG_MODEL_TOKENIZERS_CONFIG_REF`。不能将近似分词结果标为供应商真实用量，不能仅凭同属 Qwen 就假定词表一致。Ingestion/chunking 的 token 切分契约保持独立，本次不调整。

## 本地检查记录

前序预检曾因 Provider 类型、地址/精确出口及 Tokenizer 缺失而阻塞。用户确认百炼专属 OpenAI 兼容地址后，已通过正常开发账号和 Provider 管理用例改配，Key/代理/启用状态保留；成功审计与配置版本一致，专属主机仅写入被 Git 忽略的本机 `.env`。

2026-11-27 开发库升级至 `0009_optional_model_tokenizer`，不配置本地 Tokenizer 的只读预检报告 `456d452c-45e0-4e7a-982d-ddd4f6307227` 为 `READY`。

真实验证沿用正常开发账号认证和生产 Facade，不伪造身份或绕过持久准入。首次有限验证 `3443039e-85b7-4af6-83bb-fc8bab27d36d` 的 Chat 返回 `INVALID_RESPONSE`，随即停止；失败日志与未知用量原样保留，没有重放请求。原始响应未保存，不能从安全错误推断具体供应商原因。

随后以新请求 ID 执行的一次有限验证 `12e77263-9425-4dd9-b691-df0740d6583b` 为 `SMOKE_PASS`，默认 Chat `qwen4-max` 和 Embedding 均完成实际 HTTP 200 调用，两个操作的持久日志回查一致，无核对问题。供应商原始用量如下：

| 操作 | 输入 Token | 输出 Token | 合计 Token | 来源 |
|---|---:|---:|---:|---|
| Chat | 26 | 16 | 42 | `REPORTED` |
| Embedding | 42 | null（未报告） | 42 | `REPORTED` |

费用均未报告。三条开发调用日志（首次失败一条、本次成功两条）均没有 Token 预留；不将缺失的 Embedding 输出补零。运行报告保存在本机被忽略的 `.poc-results/models/`，不提交凭据、调用内容或部署配置。

本轮 `make check` 通过（后端 358 项、Vitest 115 项及类型/lint/格式/构建/契约/仓库检查）；最后用量保留调整后的 Adapter/生命周期测试 27 项通过，后端完整复跑 359 项通过、95 项按标记排除，Pyright 为 0 错误。隔离 PostgreSQL 三个相关文件共 18 个场景已有通过证据：首轮 17 项通过，旧迁移夹具修正后剩余一项单独通过。完整命令、历史结果和验收范围见 [P2-02 验证记录](P2-02.md#验证)。

## 证据和验收边界

每次报告保存为 `.poc-results/models/<run_id>.json`，同时原子更新 `report.json`，文件权限 `0600`。报告仅含问题码、关联 ID、模型/配置版本、状态、安全错误、用量及耗时；不含 Token、密钥、URL、供应商路由编码、正文或向量。实际调用事实由 PostgreSQL 保存。

测试覆盖无 Tokenizer 装配、真实 SDK 加受控 HTTP 的用量来源与错误映射，以及隔离 PostgreSQL 的 RPM/并发、防重放、取消/崩溃恢复、当前授权、nullable 迁移和用量持久化；这些测试不代表供应商成功。

完整验收仍按 [POC-04 标准](../04-poc-acceptance-and-adr.md#7-poc-04-model-gateway-facade--litellm) 和 [P2-02](P2-02.md)：真实 Chat/Embedding、选用 Reranker、流式撤权/取消、429/超时/供应商错误、适用限额、退避与安全 Fallback、日志/Trace 脱敏及业务入口联调继续取证。
