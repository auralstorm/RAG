import type {
  ApiComponents,
  ChatComponents,
  CommonComponents,
  IamComponents,
  KnowledgeComponents,
  ModelComponents,
  ObservabilityComponents,
  RetrievalComponents,
} from '@enterprise-rag/api-contracts';
import {
  createHttpClient,
  HttpError,
  type HttpClient,
} from '@enterprise-rag/http';
export { HttpError } from '@enterprise-rag/http';

// Contract type passthroughs for the Providers admin surface and remaining
// business DTOs. Auth/authorization session types live in @enterprise-rag/auth.
export type KnowledgeScope = ApiComponents['schemas']['KnowledgeScope'];
export type GrantView = ApiComponents['schemas']['GrantView'];
export type ConfirmedMutation = ApiComponents['schemas']['ConfirmedMutation'];
export type CreateRole = ApiComponents['schemas']['CreateRole'];
export type UpdateRole = ApiComponents['schemas']['UpdateRole'];
export type AssignRoles = ApiComponents['schemas']['AssignRoles'];
export type PutGrant = ApiComponents['schemas']['PutGrant'];
export type AuditLogView = ApiComponents['schemas']['AuditLogView'];
export type ProviderAdminView = ApiComponents['schemas']['ProviderAdminView'];
export type CreateProvider = ApiComponents['schemas']['CreateProvider'];
export type UpdateProvider = ApiComponents['schemas']['UpdateProvider'];
export type ProviderMutation = Pick<
  CreateProvider,
  'expected_policy_version' | 'confirm'
>;
export type ProviderVersionMutation =
  ApiComponents['schemas']['ProviderVersionMutation'];
export type ProviderPageResponse =
  ApiComponents['schemas']['ProviderPageResponse'];
export type ModelAdminView = ModelConfig & {
  readonly vendor_model_key: string;
  readonly created_at: string;
  readonly updated_at: string;
};
export type ModelPageResponse = {
  readonly items: readonly ModelAdminView[];
  readonly total: number;
  readonly page: number;
  readonly page_size: number;
};
export type CreateModel = {
  readonly expected_policy_version: string;
  readonly confirm: true;
  readonly vendor_model_key: string;
  readonly display_name: string;
  readonly capabilities: readonly ModelConfig['capabilities'][number][];
  readonly tokenizer_version?: string | null;
  readonly max_input_tokens: number;
  readonly context_window?: number | null;
  readonly max_output_tokens?: number | null;
  readonly embedding_dimension?: number | null;
  readonly max_batch_size?: number | null;
  readonly rpm_limit?: number | null;
  readonly tpm_limit?: number | null;
  readonly max_concurrency?: number | null;
  readonly status?: ModelConfig['status'];
  readonly is_default?: boolean;
  readonly weight?: number;
};
export type UpdateModel = Partial<
  Omit<CreateModel, 'expected_policy_version' | 'confirm'>
> & {
  readonly expected_policy_version: string;
  readonly expected_config_version: string;
  readonly confirm: true;
  readonly status?: ModelConfig['status'];
};
export type ModelVersionMutation = {
  readonly expected_policy_version: string;
  readonly expected_config_version: string;
  readonly confirm: true;
};

export type { ApiPaths, ApiOperations } from '@enterprise-rag/api-contracts';
export type LivenessResponse = ApiComponents['schemas']['LivenessResponse'];
export type ApiError = ApiComponents['schemas']['ApiError'];
export type ApiErrorEnvelope = ApiComponents['schemas']['ApiErrorEnvelope'];
export type PaginationQuery = CommonComponents['schemas']['PaginationQuery'];
export type User = IamComponents['schemas']['User'];
export type Permission = IamComponents['schemas']['Permission'];
export type UserRole = IamComponents['schemas']['UserRole'];
export type RolePermission = IamComponents['schemas']['RolePermission'];
export type SystemRoleCode = IamComponents['schemas']['SystemRoleCode'];
export type ResourceGrant = IamComponents['schemas']['ResourceGrant'];
export type KnowledgeBase = KnowledgeComponents['schemas']['KnowledgeBase'];
export type EmbeddingBinding =
  KnowledgeComponents['schemas']['EmbeddingBinding'];
export type KnowledgeDocument = KnowledgeComponents['schemas']['Document'];
export type DocumentVersion = KnowledgeComponents['schemas']['DocumentVersion'];
export type DocumentVersionRef =
  KnowledgeComponents['schemas']['DocumentVersionRef'];
export type IngestionJob = KnowledgeComponents['schemas']['IngestionJob'];
export type IngestionEvent = KnowledgeComponents['schemas']['IngestionEvent'];
export type IngestionFailure =
  KnowledgeComponents['schemas']['IngestionFailure'];
export type IngestionProgress =
  KnowledgeComponents['schemas']['IngestionProgress'];
export type IndexVersion = KnowledgeComponents['schemas']['IndexVersion'];
export type IndexPublication =
  KnowledgeComponents['schemas']['IndexPublication'];
export type RetrievalSelection =
  RetrievalComponents['schemas']['RetrievalSelection'];
export type RetrievalFilters =
  RetrievalComponents['schemas']['RetrievalFilters'];
export type RetrievalResult = RetrievalComponents['schemas']['RetrievalResult'];
export type RetrievedChunk = RetrievalComponents['schemas']['RetrievedChunk'];
export type RetrievalDiagnostics =
  RetrievalComponents['schemas']['RetrievalDiagnostics'];
export type ChunkSource = RetrievalComponents['schemas']['ChunkSource'];
export type ChunkSourceSpan = RetrievalComponents['schemas']['ChunkSourceSpan'];
export type ChunkMetadata = RetrievalComponents['schemas']['ChunkMetadata'];
export type ScoreComponents = RetrievalComponents['schemas']['ScoreComponents'];
export type ModelProvider = ModelComponents['schemas']['Provider'];
export type ModelConfig = ModelComponents['schemas']['ModelConfig'];
export type ModelCapability = ModelConfig['capabilities'][number];
export type ModelUsage = ModelComponents['schemas']['ModelUsage'];
export type ModelCost = ModelComponents['schemas']['ModelCost'];
export type ModelFailure = ModelComponents['schemas']['ModelFailure'];
export type Conversation = ChatComponents['schemas']['Conversation'];
export type Message = ChatComponents['schemas']['Message'];
export type Citation = ChatComponents['schemas']['Citation'];
export type Trace = ObservabilityComponents['schemas']['Trace'];
export type TraceSpan = ObservabilityComponents['schemas']['TraceSpan'];
export type AuditEvent = ObservabilityComponents['schemas']['AuditEvent'];
export type PageResponse<Item> = Omit<
  CommonComponents['schemas']['PageResponse'],
  'items'
> & { readonly items: readonly Item[] };

const uuidPattern =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function isProviderAdminView(value: unknown): value is ProviderAdminView {
  if (!isRecord(value)) return false;
  const allowed = [
    'schema_version',
    'id',
    'name',
    'provider_type',
    'config_version',
    'status',
    'has_credential',
    'created_at',
    'updated_at',
    'base_url',
    'timeout_seconds',
    'proxy_configured',
    'remarks',
  ];
  if (Object.keys(value).some((key) => !allowed.includes(key))) return false;
  if (
    value.schema_version !== '1.0' ||
    typeof value.id !== 'string' ||
    !uuidPattern.test(value.id) ||
    typeof value.name !== 'string' ||
    !value.name.trim() ||
    value.name.length > 128 ||
    typeof value.provider_type !== 'string' ||
    !/^[a-z][a-z0-9_]{0,63}$/.test(value.provider_type) ||
    typeof value.config_version !== 'string' ||
    !value.config_version.trim() ||
    value.config_version.length > 128 ||
    (value.status !== 'ACTIVE' && value.status !== 'DISABLED') ||
    typeof value.has_credential !== 'boolean' ||
    typeof value.created_at !== 'string' ||
    !Number.isFinite(Date.parse(value.created_at)) ||
    typeof value.updated_at !== 'string' ||
    !Number.isFinite(Date.parse(value.updated_at)) ||
    typeof value.base_url !== 'string' ||
    typeof value.timeout_seconds !== 'number' ||
    !Number.isSafeInteger(value.timeout_seconds) ||
    value.timeout_seconds < 1 ||
    value.timeout_seconds > 300 ||
    typeof value.proxy_configured !== 'boolean' ||
    typeof value.remarks !== 'string' ||
    value.remarks.length > 1000
  )
    return false;
  try {
    const endpoint = new URL(value.base_url);
    return (
      ['http:', 'https:'].includes(endpoint.protocol) &&
      !endpoint.username &&
      !endpoint.password &&
      !endpoint.search &&
      !endpoint.hash
    );
  } catch {
    return false;
  }
}

function isModelAdminView(value: unknown): value is ModelAdminView {
  if (!isRecord(value)) return false;
  const allowed = [
    'schema_version',
    'id',
    'provider_id',
    'config_version',
    'display_name',
    'status',
    'capabilities',
    'tokenizer_version',
    'max_input_tokens',
    'context_window',
    'max_output_tokens',
    'embedding_dimension',
    'max_batch_size',
    'rpm_limit',
    'tpm_limit',
    'max_concurrency',
    'is_default',
    'weight',
    'vendor_model_key',
    'created_at',
    'updated_at',
  ];
  const optionalPositive = [
    'context_window',
    'max_output_tokens',
    'embedding_dimension',
    'max_batch_size',
    'rpm_limit',
    'tpm_limit',
    'max_concurrency',
  ];
  return (
    Object.keys(value).every((key) => allowed.includes(key)) &&
    value.schema_version === '1.0' &&
    typeof value.id === 'string' &&
    uuidPattern.test(value.id) &&
    typeof value.provider_id === 'string' &&
    uuidPattern.test(value.provider_id) &&
    typeof value.config_version === 'string' &&
    value.config_version.trim().length > 0 &&
    typeof value.display_name === 'string' &&
    value.display_name.trim().length > 0 &&
    (value.status === 'ACTIVE' || value.status === 'DISABLED') &&
    Array.isArray(value.capabilities) &&
    value.capabilities.length > 0 &&
    value.capabilities.every((capability) =>
      [
        'chat',
        'streaming',
        'embedding',
        'reranker',
        'tool_call',
        'json_mode',
      ].includes(String(capability)),
    ) &&
    (value.tokenizer_version === null ||
      value.tokenizer_version === undefined ||
      (typeof value.tokenizer_version === 'string' &&
        value.tokenizer_version.trim().length > 0)) &&
    typeof value.max_input_tokens === 'number' &&
    Number.isSafeInteger(value.max_input_tokens) &&
    value.max_input_tokens > 0 &&
    optionalPositive.every(
      (key) =>
        value[key] === null ||
        value[key] === undefined ||
        (typeof value[key] === 'number' &&
          Number.isSafeInteger(value[key]) &&
          value[key] > 0),
    ) &&
    typeof value.is_default === 'boolean' &&
    isPositiveWeight(value.weight) &&
    typeof value.vendor_model_key === 'string' &&
    value.vendor_model_key.trim().length > 0 &&
    typeof value.created_at === 'string' &&
    Number.isFinite(Date.parse(value.created_at)) &&
    typeof value.updated_at === 'string' &&
    Number.isFinite(Date.parse(value.updated_at))
  );
}

function isPositiveWeight(value: unknown): boolean {
  const weight =
    typeof value === 'number'
      ? value
      : typeof value === 'string' && value.trim().length > 0
        ? Number(value)
        : Number.NaN;
  return Number.isFinite(weight) && weight > 0;
}

function modelPage(
  payload: unknown,
  page: number,
  pageSize: number,
): ModelPageResponse {
  if (
    !isRecord(payload) ||
    !Array.isArray(payload.items) ||
    typeof payload.total !== 'number' ||
    !Number.isSafeInteger(payload.total) ||
    payload.total < 0 ||
    payload.page !== page ||
    payload.page_size !== pageSize ||
    payload.items.length > pageSize ||
    payload.items.length > payload.total ||
    !payload.items.every(isModelAdminView)
  )
    throw new Error('Invalid model list response');
  return {
    items: payload.items,
    total: payload.total,
    page,
    page_size: pageSize,
  };
}

function providerPage(
  payload: unknown,
  page: number,
  pageSize: number,
): ProviderPageResponse {
  if (
    !isRecord(payload) ||
    !Array.isArray(payload.items) ||
    typeof payload.total !== 'number' ||
    !Number.isSafeInteger(payload.total) ||
    payload.total < 0 ||
    payload.page !== page ||
    payload.page_size !== pageSize ||
    payload.items.length > pageSize ||
    payload.items.length > payload.total ||
    !payload.items.every(isProviderAdminView)
  )
    throw new Error('Invalid provider list response');
  return {
    items: payload.items,
    total: payload.total,
    page,
    page_size: pageSize,
  };
}

export interface ApiErrorContext {
  readonly method: string;
  readonly path: string;
}

export interface ApiClientOptions {
  /**
   * 非中止请求失败时的回调出口。客户端保持 UI 框架无关，由应用层注入
   * 通知/会话处理；回调不替代上层的错误抛出，原错误仍会继续上抛。
   */
  readonly onError?: (error: HttpError, context: ApiErrorContext) => void;
}

export function createApiClient(
  baseUrl: string,
  fetcher: typeof fetch = fetch,
  options?: ApiClientOptions,
) {
  const http: HttpClient = createHttpClient(baseUrl, fetcher);

  function reportError(
    error: unknown,
    method: string,
    path: string,
    signal?: AbortSignal | null,
  ) {
    // 主动取消/卸载中断不进入错误通知。
    if (signal?.aborted) return;
    const normalized = error instanceof HttpError ? error : new HttpError(0);
    try {
      options?.onError?.(normalized, { method, path });
    } catch {
      // Notification hooks are best-effort and must not replace the request error.
    }
  }

  async function privateRequest(
    path: string,
    init: RequestInit = {},
  ): Promise<Response> {
    try {
      return await http.request(path, init);
    } catch (error) {
      reportError(error, init.method ?? 'GET', path, init.signal);
      throw error;
    }
  }

  async function privateRoot(
    path: string,
    init: RequestInit = {},
  ): Promise<Response> {
    try {
      return await http.requestRoot(path, init);
    } catch (error) {
      reportError(error, init.method ?? 'GET', path, init.signal);
      throw error;
    }
  }

  async function adminCsrf(signal?: AbortSignal): Promise<string> {
    const payload: unknown = await (
      await privateRequest('auth/admin/csrf', signal ? { signal } : {})
    ).json();
    if (
      !isRecord(payload) ||
      typeof payload.csrf_token !== 'string' ||
      !/^[0-9a-f]{64}$/.test(payload.csrf_token)
    )
      throw new Error('Invalid CSRF response');
    return payload.csrf_token;
  }

  async function providerMutation(
    method: 'POST' | 'PATCH' | 'DELETE',
    path: string,
    payload: ProviderMutation | CreateProvider | UpdateProvider,
    signal?: AbortSignal,
  ): Promise<Response> {
    const csrf = await adminCsrf(signal);
    return privateRequest(`admin/providers${path}`, {
      method,
      ...(signal ? { signal } : {}),
      headers: {
        'Content-Type': 'application/json',
        'X-CSRF-Token': csrf,
      },
      body: JSON.stringify(payload),
    });
  }

  async function modelMutation(
    method: 'POST' | 'PATCH' | 'DELETE',
    path: string,
    payload: CreateModel | UpdateModel | ModelVersionMutation,
    signal?: AbortSignal,
  ): Promise<Response> {
    const csrf = await adminCsrf(signal);
    return privateRequest(`admin${path}`, {
      method,
      ...(signal ? { signal } : {}),
      headers: {
        'Content-Type': 'application/json',
        'X-CSRF-Token': csrf,
      },
      body: JSON.stringify(payload),
    });
  }

  return {
    providers: {
      async list(
        query: {
          readonly page: number;
          readonly page_size: number;
          readonly name?: string;
          readonly provider_type?: string;
          readonly status?: 'ACTIVE' | 'DISABLED';
        },
        signal?: AbortSignal,
      ): Promise<ProviderPageResponse> {
        const parameters = new URLSearchParams({
          page: String(query.page),
          page_size: String(query.page_size),
        });
        if (query.name) parameters.set('name', query.name);
        if (query.provider_type)
          parameters.set('provider_type', query.provider_type);
        if (query.status) parameters.set('status', query.status);
        const payload: unknown = await (
          await privateRequest(
            `admin/providers?${parameters.toString()}`,
            signal ? { signal } : {},
          )
        ).json();
        return providerPage(payload, query.page, query.page_size);
      },
      async get(id: string, signal?: AbortSignal): Promise<ProviderAdminView> {
        if (!uuidPattern.test(id)) throw new Error('Invalid provider ID');
        const payload: unknown = await (
          await privateRequest(
            `admin/providers/${id}`,
            signal ? { signal } : {},
          )
        ).json();
        if (!isProviderAdminView(payload))
          throw new Error('Invalid provider response');
        return payload;
      },
      async create(
        payload: CreateProvider,
        signal?: AbortSignal,
      ): Promise<ProviderAdminView> {
        const result = await providerMutation('POST', '', payload, signal);
        const body: unknown = await result.json();
        if (!isProviderAdminView(body))
          throw new Error('Invalid provider response');
        return body;
      },
      async update(
        id: string,
        payload: UpdateProvider,
        signal?: AbortSignal,
      ): Promise<ProviderAdminView> {
        if (!uuidPattern.test(id)) throw new Error('Invalid provider ID');
        const result = await providerMutation(
          'PATCH',
          `/${id}`,
          payload,
          signal,
        );
        const body: unknown = await result.json();
        if (!isProviderAdminView(body))
          throw new Error('Invalid provider response');
        return body;
      },
      async delete(
        id: string,
        payload: ProviderVersionMutation,
        signal?: AbortSignal,
      ): Promise<void> {
        if (!uuidPattern.test(id)) throw new Error('Invalid provider ID');
        await providerMutation('DELETE', `/${id}`, payload, signal);
      },
    },
    models: {
      async list(
        providerId: string,
        query: {
          readonly page: number;
          readonly page_size: number;
          readonly name?: string;
          readonly status?: 'ACTIVE' | 'DISABLED';
          readonly capability?: ModelConfig['capabilities'][number];
        },
        signal?: AbortSignal,
      ): Promise<ModelPageResponse> {
        if (!uuidPattern.test(providerId))
          throw new Error('Invalid provider ID');
        const parameters = new URLSearchParams({
          page: String(query.page),
          page_size: String(query.page_size),
        });
        if (query.name) parameters.set('name', query.name);
        if (query.status) parameters.set('status', query.status);
        if (query.capability) parameters.set('capability', query.capability);
        const payload: unknown = await (
          await privateRequest(
            `admin/providers/${providerId}/models?${parameters.toString()}`,
            signal ? { signal } : {},
          )
        ).json();
        return modelPage(payload, query.page, query.page_size);
      },
      async create(
        providerId: string,
        payload: CreateModel,
        signal?: AbortSignal,
      ): Promise<ModelAdminView> {
        if (!uuidPattern.test(providerId))
          throw new Error('Invalid provider ID');
        const body: unknown = await (
          await modelMutation(
            'POST',
            `/providers/${providerId}/models`,
            payload,
            signal,
          )
        ).json();
        if (!isModelAdminView(body)) throw new Error('Invalid model response');
        return body;
      },
      async update(
        modelId: string,
        payload: UpdateModel,
        signal?: AbortSignal,
      ): Promise<ModelAdminView> {
        if (!uuidPattern.test(modelId)) throw new Error('Invalid model ID');
        const body: unknown = await (
          await modelMutation('PATCH', `/models/${modelId}`, payload, signal)
        ).json();
        if (!isModelAdminView(body)) throw new Error('Invalid model response');
        return body;
      },
      async delete(
        modelId: string,
        payload: ModelVersionMutation,
        signal?: AbortSignal,
      ): Promise<void> {
        if (!uuidPattern.test(modelId)) throw new Error('Invalid model ID');
        await modelMutation('DELETE', `/models/${modelId}`, payload, signal);
      },
    },
    async getLiveness(signal?: AbortSignal): Promise<LivenessResponse> {
      const response = await privateRoot(
        'health/live',
        signal ? { signal } : {},
      );

      const payload: unknown = await response.json();
      if (
        typeof payload !== 'object' ||
        payload === null ||
        !('status' in payload) ||
        payload.status !== 'ok'
      ) {
        throw new Error('Invalid liveness response');
      }
      return { status: payload.status };
    },
  };
}
