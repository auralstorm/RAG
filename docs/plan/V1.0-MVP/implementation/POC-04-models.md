# POC-04 Model Gateway 预检与真实调用入口

日期：2026-11-27。当前状态：预检与受控执行的工具验证完成；本地预检为 `BLOCKED`，尚未发送真实供应商请求。本文不关闭 POC-04、P2-02 或 M2。

## 入口与行为

在仓库根目录运行：

```bash
make poc-models
```

该命令读取本地配置、模型/Provider 注册信息和迁移状态，校验已安装 Tokenizer 的校验和、版本、Chat 模板与最小请求限制。数据库事务为只读快照；不解密 Provider 凭据，不建立会话，不写模型、权限、审计或调用记录，也不请求供应商。仅在 `.poc-results/models/` 保存本地报告。

默认选择当前启用的默认 Chat 模型，以及唯一启用的 Embedding 模型；多个 Embedding 模型时必须指定，避免替管理员猜测。手动选择使用模型 UUID，不能直接输入供应商模型编码：

```bash
uv run --locked python -m scripts.poc.models --chat-model <Chat模型UUID> --embedding-model <Embedding模型UUID>
```

`READY` 只表示部署与最小请求的静态前提满足，不保证当前会话有调用权限、凭据可解密、供应商可用或模型能力真实有效。`BLOCKED` 或 `FAIL` 返回退出码 1；部署字段仅以安全问题码展示，不输出原始数据库、配置解析或供应商异常。

确认配置已满足后，在交互式终端执行：

```bash
make poc-models-call
```

也可在上述指定 UUID 的命令后加 `--invoke`。预检通过才会以不回显的终端输入读取当前 Admin access token（`er_admin_access` 的值）；不接收命令行 Token，不把 Token 写入报告。不提供密码、Cookie 串或签名密钥；不要把 Token 发到聊天或写入 shell 历史。无交互终端时拒绝调用。

每次调用均通过 `ProductionModelGateway.bind(ModelCallScope("admin"), token)`，按当前 `model.manage` 权限、模型/Provider 固定版本、Secret 解析和持久准入执行。工具不建立测试身份、不伪造会话、不修改角色，不绕过 Facade 直接访问 LiteLLM。

一次运行最多发出两个调用，顺序为非流式 Chat、批量 Embedding；Chat 的最大输出不超过 16 Token，Embedding 只有两条合成短文本，每个请求 Deadline 为 30 秒。单次失败即停止，不重试、不切换模型。成功返回后从 `model_call_logs` 读取相同请求的状态、Trace、模型配置和用量；两个操作成功、供应商报告用量且落库事实一致，才标为 `SMOKE_PASS`。它仍不是完整 POC-04 通过。

`make` 入口默认开发配置，可用 `PROFILE=test` 切换既有测试配置；CLI 沿用 `ENTERPRISE_RAG_INFRA_PROFILE`。真实调用会消耗供应商额度并保留调用日志，不自动清理或重放。

## 预检问题与处理顺序

| 问题码 | 处理 |
|---|---|
| `JOURNAL_MIGRATION_REQUIRED` | 运行 `make db-upgrade`，核对 `make db-current`；不能在缺少持久用量表时执行调用 |
| `AUTHORIZATION_CONFIG_MISSING` | 配置已有平台会话/伪名密钥；沿用 IAM 配置规则，不新建绕过授权的 POC 账号 |
| `PROVIDER_SECRET_CONFIG_MISSING` | 配置私密 Provider 加密密钥文件引用；它是加密主密钥配置，不是供应商 API Key |
| `SELECT_ONE_ACTIVE_MODEL` | 在 Admin 核对启用状态、默认 Chat 模型，或用参数显式选择启用模型 |
| `PROVIDER_NOT_ACTIVE` | 在 Admin 核对 Provider 是否存在、启用 |
| `PROVIDER_ADAPTER_UNSUPPORTED` | 当前执行适配器只支持 `openai_compatible`；`custom`/`no_list` 注册项不能据此推断为已支持的调用协议。先确认实际协议再通过管理接口改配或开发独立适配器 |
| `PROVIDER_ENDPOINT_NOT_APPROVED` | 先核对供应商实际 HTTPS API 地址和路径，再将确认过的精确主机加入 `ENTERPRISE_RAG_MODEL_PROVIDER_ALLOWED_HOSTS`；不用通配符，不自动信任注册表地址 |
| `PROVIDER_CREDENTIAL_NOT_CONFIGURED` | 在 Admin 为 Provider 配置当前环境 API Key；不在模型记录或 CLI 参数填密钥 |
| `TOKENIZER_CONFIG_MISSING` / `TOKENIZER_CONFIG_INVALID` | 安装可信 Tokenizer 制品并配置私有文件引用，校验文件内容和 SHA256 |
| `MODEL_TOKENIZER_NOT_READY` | 模型的 `tokenizer_version` 必须匹配已安装 profile；Chat 还须具备该模型完整序列化模板 |
| `INPUT_TOKEN_LIMIT` / `CONTEXT_TOKEN_LIMIT` / `EMBEDDING_BATCH_TOO_SMALL` | 核对真实模型限制；本工具验证两条 Embedding 文本的批量行为，不会悄悄缩为单条 |
| `SUPPLIER_USAGE_NOT_REPORTED` | 检查实际响应的用量能力；缺失数据保留未知，不填零或冒充供应商报告值 |

预检不会替管理员修改 Provider 类型、地址、域名准入、模型限制或 Tokenizer 版本。已有模型保留，即使它们还不能调用。

## Tokenizer 部署

通过 `ENTERPRISE_RAG_MODEL_TOKENIZERS_CONFIG_REF` 指向 JSON 配置。配置格式如下，尖括号中的内容需要以已核对的部署制品替换：

```json
{
  "profiles": {
    "<模型记录中的tokenizer_version>": {
      "path": "./tokenizer.json",
      "sha256": "<制品的64位小写十六进制SHA256>",
      "chat_template": "<与该Chat模型匹配的完整Jinja模板>"
    }
  }
}
```

相对路径以配置文件目录解析。Embedding 可以没有 `chat_template`；Chat 模板需包含角色、特殊 Token、生成前缀等完整序列化开销。运行时不会下载制品，不使用文本长度或通用词表估算代替该计量。

制品和模板的来源、发布版本与对应模型关系须先确认，再计算 SHA256 和注册版本。仅校验和相同不等于语义已确认；也不能仅因模型名称都含 `qwen` 就把它们绑定到任意开源 Qwen 词表。多个模型可以共用 profile 的前提是其对应关系已有证据；计量语义变更时更新版本并通过管理接口保存模型配置。

## 本地检查记录

2026-11-27 读取开发注册表：当前默认 Chat 为 `qwen4-max`，Embedding 为 `qwen3.7-text-embedding-flash`，另有启用的 Reranker。此次已将开发库从 `0007_model_registry` 升级至 `0008_model_call_journal`；迁移后的首次预检报告：

- 未配置 Tokenizer profile；两个模型当前共享的 `qwen` 标签没有绑定到本机已安装、已核对的制品。
- 首次预检时 Provider 为 `custom`，与现有 `openai_compatible` 执行适配器不匹配。
- 首次预检时服务主机不在精确出口 allowlist 中；实际调用协议和 API 路径尚未据此确认。

首次预检未触发供应商请求，未宣称模型可用或真实 Token 计量通过。

同日用户确认百炼专属接入点的 OpenAI 兼容地址后，使用已配置开发账号正常登录，经 `ProviderRegistryService.update_provider` 的权限、CSRF、Policy 版本与配置版本检查，将该 Provider 改为 `openai_compatible`，保存完整 `/compatible-mode/v1` 路径，并生成新配置版本和同事务成功审计。API Key 引用、代理和启用状态保留。仅在被 Git 忽略的本机 `.env` 中追加该专属精确主机，保留原有白名单；已运行的后端需重启才能加载该配置。

兼容地址作为 `base_url` 原样传入调用适配器，保留 `/compatible-mode/v1`，不要再追加 `/v1` 或具体操作路径。地址来自用户确认，本次没有通过供应商响应验证模型或路径可用性。

重新运行 `make poc-models`，报告 `309a45df-e2fd-4141-9c46-baaf10639b35` 仅剩 `TOKENIZER_CONFIG_MISSING`；适配器类型和精确主机检查已通过。该命令按预期以退出码 1 报告 `BLOCKED`，`calls` 为空，开发库 `model_call_logs` 仍为 0 行。另已回查配置版本与对应 `provider.change` 的 `SUCCEEDED` 审计一致。后续需安装与所选模型确切匹配的 Tokenizer 和 Chat 模板，再重新预检并执行真实调用；POC-04、P2-02 和 M2 保持开放。

## 证据和验收边界

工具将每次报告保存为 `.poc-results/models/<run_id>.json`，同时原子更新 `report.json`；文件权限为 `0600`。报告只含问题码、关联 ID、模型/配置版本、状态、安全错误、用量及耗时，不含 Token、密钥、服务 URL、模型路由编码、提示词、回答或向量。真实请求与用量事实仍由 PostgreSQL 保存。

工具测试验证阻塞不发调用、Tokenizer 配置校验、歧义模型选择、批量绑定、一次尝试、取消的结果未知及报告脱敏；隔离 PostgreSQL 测试验证只读预检、真实 Facade/Secret/准入/用量组合和落库对应关系，外部执行使用受控 Adapter，不计作供应商成功证据。

完整验收仍按 [POC-04 标准](../04-poc-acceptance-and-adr.md#7-poc-04-model-gateway-facade--litellm) 和 [P2-02](P2-02.md)：真实 Chat/Embedding、选用 Reranker、流式撤权/取消、429/超时/供应商错误、适用用户/系统限额、退避与安全 Fallback、日志/Trace 脱敏及业务入口联调继续取证。
