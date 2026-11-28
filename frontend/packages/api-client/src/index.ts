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
  responseError,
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
export type UserDirectoryEntry = ApiComponents['schemas']['UserDirectoryEntry'];
export type UserDirectoryPage = ApiComponents['schemas']['UserDirectoryPage'];
export type CreateDirectoryUser =
  ApiComponents['schemas']['CreateDirectoryUser'];
export type CreatedDirectoryUser =
  ApiComponents['schemas']['CreatedDirectoryUser'];
export type UpdateDirectoryUser =
  ApiComponents['schemas']['UpdateDirectoryUser'];
export type UpdateApplications = ApiComponents['schemas']['UpdateApplications'];
export type DepartmentNode = ApiComponents['schemas']['DepartmentNode'];
export type DepartmentDirectory =
  ApiComponents['schemas']['DepartmentDirectory'];
export type CreateDirectoryDepartment =
  ApiComponents['schemas']['CreateDirectoryDepartment'];
export type UpdateDirectoryDepartment =
  ApiComponents['schemas']['UpdateDirectoryDepartment'];
export type PutGrant = ApiComponents['schemas']['PutGrant'];
export type BatchKnowledgeAccess =
  ApiComponents['schemas']['BatchKnowledgeAccess'];
export type RoleView = ApiComponents['schemas']['RoleView'];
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
export type KnowledgeBaseAdminView =
  ApiComponents['schemas']['KnowledgeBaseAdminView'];
export type KnowledgeBasePageResponse =
  ApiComponents['schemas']['KnowledgeBasePageResponse'];
export type EmbeddingModelOption =
  ApiComponents['schemas']['EmbeddingModelOption'];
export type CreateKnowledgeBase =
  ApiComponents['schemas']['CreateKnowledgeBase'];
export type UpdateKnowledgeBase =
  ApiComponents['schemas']['UpdateKnowledgeBase'];
export type DeleteKnowledgeBase =
  ApiComponents['schemas']['DeleteKnowledgeBase'];
export type DocumentAdminView = ApiComponents['schemas']['DocumentAdminView'];
export type DocumentPageResponse =
  ApiComponents['schemas']['DocumentPageResponse'];
export type DocumentUploadResponse =
  ApiComponents['schemas']['DocumentUploadResponse'];
export type DocumentUploadStartResponse =
  ApiComponents['schemas']['DocumentUploadStartResponse'];
export type DocumentUploadPartResponse =
  ApiComponents['schemas']['DocumentUploadPartResponse'];
export type DocumentUploadProgress = (percent: number) => void;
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
export type UserStatus = IamComponents['schemas']['UserStatus'];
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
export type IngestionJobStatus = IngestionJob['status'];
export type IngestionStage = IngestionJob['stage'];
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

function isKnowledgeBaseAdminView(
  value: unknown,
): value is KnowledgeBaseAdminView {
  if (!isRecord(value) || !isRecord(value.embedding)) return false;
  const allowedViewFields = [
    'schema_version',
    'id',
    'name',
    'description',
    'status',
    'embedding',
    'active_index_version_id',
    'created_by',
    'created_at',
    'updated_at',
    'deleted_at',
    'embedding_model_name',
  ];
  const allowedBindingFields = [
    'schema_version',
    'embedding_model_id',
    'config_version',
    'dimensions',
  ];
  if (
    Object.keys(value).some((key) => !allowedViewFields.includes(key)) ||
    Object.keys(value.embedding).some(
      (key) => !allowedBindingFields.includes(key),
    )
  )
    return false;
  return (
    value.schema_version === '1.0' &&
    typeof value.id === 'string' &&
    uuidPattern.test(value.id) &&
    typeof value.name === 'string' &&
    value.name.trim().length > 0 &&
    value.name.length <= 200 &&
    typeof value.description === 'string' &&
    value.description.length <= 4000 &&
    ['ACTIVE', 'DISABLED', 'DELETING', 'DELETED'].includes(
      String(value.status),
    ) &&
    typeof value.embedding_model_name === 'string' &&
    value.embedding_model_name.trim().length > 0 &&
    typeof value.embedding.embedding_model_id === 'string' &&
    uuidPattern.test(value.embedding.embedding_model_id) &&
    value.embedding.schema_version === '1.0' &&
    typeof value.embedding.config_version === 'string' &&
    value.embedding.config_version.length > 0 &&
    typeof value.embedding.dimensions === 'number' &&
    Number.isSafeInteger(value.embedding.dimensions) &&
    value.embedding.dimensions > 0 &&
    (value.active_index_version_id === null ||
      (typeof value.active_index_version_id === 'string' &&
        uuidPattern.test(value.active_index_version_id))) &&
    typeof value.created_by === 'string' &&
    uuidPattern.test(value.created_by) &&
    typeof value.created_at === 'string' &&
    Number.isFinite(Date.parse(value.created_at)) &&
    typeof value.updated_at === 'string' &&
    Number.isFinite(Date.parse(value.updated_at)) &&
    (value.deleted_at === undefined ||
      value.deleted_at === null ||
      (typeof value.deleted_at === 'string' &&
        Number.isFinite(Date.parse(value.deleted_at))))
  );
}

function knowledgeBasePage(
  payload: unknown,
  page: number,
  pageSize: number,
): KnowledgeBasePageResponse {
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
    !payload.items.every(isKnowledgeBaseAdminView)
  )
    throw new Error('Invalid Knowledge Base list response');
  return {
    items: payload.items,
    total: payload.total,
    page,
    page_size: pageSize,
  };
}

function isEmbeddingModelOption(value: unknown): value is EmbeddingModelOption {
  return (
    isRecord(value) &&
    Object.keys(value).every((key) =>
      ['id', 'display_name', 'dimensions'].includes(key),
    ) &&
    typeof value.id === 'string' &&
    uuidPattern.test(value.id) &&
    typeof value.display_name === 'string' &&
    value.display_name.trim().length > 0 &&
    typeof value.dimensions === 'number' &&
    Number.isSafeInteger(value.dimensions) &&
    value.dimensions > 0
  );
}

const ingestionStages: readonly IngestionJob['stage'][] = [
  'PARSING',
  'NORMALIZING',
  'CHUNKING',
  'EMBEDDING',
  'INDEXING',
  'VALIDATING',
  'PUBLISHING',
  'DELETING',
];

const ingestionStatuses: readonly IngestionJob['status'][] = [
  'QUEUED',
  'RUNNING',
  'SUCCEEDED',
  'FAILED',
  'CANCELLED',
  'TIMED_OUT',
];

function isIngestionJob(
  value: unknown,
  document?: Record<string, unknown>,
  version?: Record<string, unknown>,
): value is IngestionJob {
  // The job advances after upload, so validate the full contract instead of pinning
  // the list response to the initial QUEUED/PARSING state.
  if (!isRecord(value)) return false;
  const allowed = [
    'schema_version',
    'document_version_id',
    'document_id',
    'kb_id',
    'document_version',
    'id',
    'job_type',
    'pipeline_version',
    'terminal_stage',
    'status',
    'stage',
    'idempotency_key',
    'requester_subject_id',
    'trace_id',
    'retry_count',
    'max_retries',
    'progress',
    'failure',
    'created_at',
    'updated_at',
    'started_at',
    'finished_at',
  ];
  if (Object.keys(value).some((key) => !allowed.includes(key))) return false;

  const progress = value.progress;
  const failure = value.failure;
  const terminal =
    value.status === 'SUCCEEDED' ||
    value.status === 'FAILED' ||
    value.status === 'CANCELLED' ||
    value.status === 'TIMED_OUT';
  if (
    value.schema_version !== '1.0' ||
    typeof value.document_version_id !== 'string' ||
    !uuidPattern.test(value.document_version_id) ||
    typeof value.document_id !== 'string' ||
    !uuidPattern.test(value.document_id) ||
    typeof value.kb_id !== 'string' ||
    !uuidPattern.test(value.kb_id) ||
    typeof value.document_version !== 'number' ||
    !Number.isSafeInteger(value.document_version) ||
    (document !== undefined && value.document_id !== document.id) ||
    (document !== undefined && value.kb_id !== document.kb_id) ||
    (version !== undefined &&
      value.document_version_id !== version.document_version_id) ||
    (version !== undefined &&
      value.document_version !== version.document_version) ||
    typeof value.id !== 'string' ||
    !uuidPattern.test(value.id) ||
    !['INGEST', 'REPROCESS', 'REINDEX', 'DELETE'].includes(
      String(value.job_type),
    ) ||
    typeof value.pipeline_version !== 'string' ||
    !value.pipeline_version.trim() ||
    !ingestionStages.includes(value.terminal_stage as IngestionJob['stage']) ||
    !ingestionStatuses.includes(value.status as IngestionJob['status']) ||
    !ingestionStages.includes(value.stage as IngestionJob['stage']) ||
    typeof value.idempotency_key !== 'string' ||
    !/^[0-9a-f]{64}$/.test(value.idempotency_key) ||
    typeof value.requester_subject_id !== 'string' ||
    !uuidPattern.test(value.requester_subject_id) ||
    typeof value.trace_id !== 'string' ||
    !/^[0-9a-f]{32}$/.test(value.trace_id) ||
    typeof value.retry_count !== 'number' ||
    !Number.isSafeInteger(value.retry_count) ||
    value.retry_count < 0 ||
    typeof value.max_retries !== 'number' ||
    !Number.isSafeInteger(value.max_retries) ||
    value.max_retries < value.retry_count ||
    !isRecord(progress) ||
    Object.keys(progress).some(
      (key) =>
        !['schema_version', 'completed_units', 'total_units'].includes(key),
    ) ||
    progress.schema_version !== '1.0' ||
    typeof progress.completed_units !== 'number' ||
    !Number.isSafeInteger(progress.completed_units) ||
    progress.completed_units < 0 ||
    (progress.total_units !== null &&
      (typeof progress.total_units !== 'number' ||
        !Number.isSafeInteger(progress.total_units) ||
        progress.total_units < progress.completed_units)) ||
    typeof value.created_at !== 'string' ||
    !Number.isFinite(Date.parse(value.created_at)) ||
    typeof value.updated_at !== 'string' ||
    !Number.isFinite(Date.parse(value.updated_at)) ||
    (value.started_at !== null &&
      (typeof value.started_at !== 'string' ||
        !Number.isFinite(Date.parse(value.started_at)))) ||
    (value.finished_at !== null &&
      (typeof value.finished_at !== 'string' ||
        !Number.isFinite(Date.parse(value.finished_at)))) ||
    terminal !== (value.finished_at !== null)
  )
    return false;

  if (
    value.status === 'RUNNING' ||
    value.status === 'SUCCEEDED' ||
    value.status === 'FAILED' ||
    value.status === 'TIMED_OUT'
  ) {
    if (value.started_at === null) return false;
  }
  const stageIndex = ingestionStages.indexOf(
    value.stage as IngestionJob['stage'],
  );
  const terminalStageIndex = ingestionStages.indexOf(
    value.terminal_stage as IngestionJob['stage'],
  );
  if (
    (value.job_type === 'DELETE') !== (value.stage === 'DELETING') ||
    (value.job_type === 'DELETE') !== (value.terminal_stage === 'DELETING') ||
    stageIndex > terminalStageIndex ||
    (value.status === 'SUCCEEDED' &&
      (failure !== null || value.stage !== value.terminal_stage)) ||
    ((value.status === 'FAILED' || value.status === 'TIMED_OUT') &&
      failure === null)
  )
    return false;
  const createdAt = Date.parse(value.created_at);
  const updatedAt = Date.parse(value.updated_at);
  const startedAt =
    typeof value.started_at === 'string' ? Date.parse(value.started_at) : null;
  const finishedAt =
    typeof value.finished_at === 'string'
      ? Date.parse(value.finished_at)
      : null;
  if (
    updatedAt < createdAt ||
    (startedAt !== null && (startedAt < createdAt || startedAt > updatedAt)) ||
    (finishedAt !== null &&
      (finishedAt < createdAt || finishedAt > updatedAt)) ||
    (startedAt !== null && finishedAt !== null && finishedAt < startedAt)
  )
    return false;
  if (
    (value.status === 'QUEUED' ||
      value.status === 'RUNNING' ||
      value.status === 'SUCCEEDED') &&
    failure !== null
  )
    return false;
  if (
    (value.status === 'FAILED' || value.status === 'TIMED_OUT') &&
    !isRecord(failure)
  )
    return false;
  if (
    failure !== null &&
    (!isRecord(failure) ||
      Object.keys(failure).some(
        (key) =>
          ![
            'schema_version',
            'code',
            'message',
            'retryable',
            'outcome_unknown',
          ].includes(key),
      ) ||
      failure.schema_version !== '1.0' ||
      typeof failure.code !== 'string' ||
      !/^[A-Z][A-Z0-9_]{0,63}$/.test(failure.code) ||
      typeof failure.message !== 'string' ||
      !failure.message.trim() ||
      failure.message.length > 512 ||
      typeof failure.retryable !== 'boolean' ||
      typeof failure.outcome_unknown !== 'boolean' ||
      (failure.outcome_unknown && failure.retryable))
  )
    return false;

  return true;
}

function isDocumentView(value: unknown): value is DocumentAdminView {
  if (!isRecord(value)) return false;
  if (
    Object.keys(value).some(
      (key) =>
        ![
          'document',
          'version',
          'ingestion_job',
          'security_scan_status',
        ].includes(key),
    ) ||
    value.security_scan_status !== 'NOT_CONFIGURED'
  )
    return false;
  const document = value.document;
  const version = value.version;
  const job = value.ingestion_job;
  if (!isRecord(document) || !isRecord(version) || !isRecord(job)) return false;
  return (
    document.schema_version === '1.0' &&
    typeof document.id === 'string' &&
    uuidPattern.test(document.id) &&
    typeof document.kb_id === 'string' &&
    uuidPattern.test(document.kb_id) &&
    typeof document.title === 'string' &&
    document.title.trim().length > 0 &&
    (document.source_type === 'UPLOAD' ||
      document.source_type === 'CONNECTOR') &&
    typeof document.current_version === 'number' &&
    Number.isSafeInteger(document.current_version) &&
    document.current_version > 0 &&
    ['ACTIVE', 'DELETING', 'DELETED'].includes(String(document.status)) &&
    typeof document.created_by === 'string' &&
    uuidPattern.test(document.created_by) &&
    typeof document.created_at === 'string' &&
    Number.isFinite(Date.parse(document.created_at)) &&
    typeof document.updated_at === 'string' &&
    Number.isFinite(Date.parse(document.updated_at)) &&
    typeof version.document_version_id === 'string' &&
    uuidPattern.test(version.document_version_id) &&
    version.schema_version === '1.0' &&
    typeof version.created_at === 'string' &&
    Number.isFinite(Date.parse(version.created_at)) &&
    typeof version.updated_at === 'string' &&
    Number.isFinite(Date.parse(version.updated_at)) &&
    Date.parse(version.updated_at) >= Date.parse(version.created_at) &&
    (version.published_at === null ||
      (typeof version.published_at === 'string' &&
        Number.isFinite(Date.parse(version.published_at)) &&
        Date.parse(version.published_at) >= Date.parse(version.created_at) &&
        Date.parse(version.published_at) <= Date.parse(version.updated_at))) &&
    version.document_id === document.id &&
    version.kb_id === document.kb_id &&
    typeof version.document_version === 'number' &&
    Number.isSafeInteger(version.document_version) &&
    version.document_version > 0 &&
    (version.mime_type === 'text/markdown' ||
      version.mime_type === 'application/pdf' ||
      version.mime_type ===
        'application/vnd.openxmlformats-officedocument.wordprocessingml.document') &&
    typeof version.file_hash === 'string' &&
    /^[0-9a-f]{64}$/.test(version.file_hash) &&
    typeof version.file_size === 'number' &&
    Number.isSafeInteger(version.file_size) &&
    version.file_size > 0 &&
    [
      'UPLOADED',
      'PARSING',
      'PARSED',
      'CHUNKING',
      'EMBEDDING',
      'INDEXING',
      'INDEXED',
      'PUBLISHED',
      'FAILED',
      'DELETING',
      'DELETED',
    ].includes(String(version.status)) &&
    typeof job.id === 'string' &&
    uuidPattern.test(job.id) &&
    job.document_version_id === version.document_version_id &&
    job.document_id === document.id &&
    job.kb_id === document.kb_id &&
    isIngestionJob(job, document, version)
  );
}

function documentPage(
  payload: unknown,
  page: number,
  pageSize: number,
): DocumentPageResponse {
  if (
    !isRecord(payload) ||
    !Array.isArray(payload.items) ||
    typeof payload.total !== 'number' ||
    !Number.isSafeInteger(payload.total) ||
    payload.total < 0 ||
    payload.page !== page ||
    payload.page_size !== pageSize ||
    payload.items.length > pageSize ||
    !payload.items.every(isDocumentView)
  )
    throw new Error('Invalid document list response');
  return {
    items: payload.items,
    total: payload.total,
    page,
    page_size: pageSize,
  };
}

function documentUpload(payload: unknown): DocumentUploadResponse {
  if (
    !isRecord(payload) ||
    typeof payload.duplicate !== 'boolean' ||
    !isDocumentView(payload.item)
  )
    throw new Error('Invalid document upload response');
  return { item: payload.item, duplicate: payload.duplicate };
}

function embeddingModelOptions(
  payload: unknown,
): readonly EmbeddingModelOption[] {
  if (
    !isRecord(payload) ||
    !Array.isArray(payload.items) ||
    !payload.items.every(isEmbeddingModelOption)
  )
    throw new Error('Invalid Embedding model options');
  return payload.items;
}

function isRoleView(value: unknown): value is RoleView {
  return (
    isRecord(value) &&
    Object.keys(value).every((key) =>
      ['role', 'permission_codes'].includes(key),
    ) &&
    isRecord(value.role) &&
    Object.keys(value.role).every((key) =>
      [
        'schema_version',
        'id',
        'code',
        'name',
        'is_system',
        'protected',
      ].includes(key),
    ) &&
    value.role.schema_version === '1.0' &&
    typeof value.role.id === 'string' &&
    uuidPattern.test(value.role.id) &&
    typeof value.role.code === 'string' &&
    typeof value.role.name === 'string' &&
    typeof value.role.is_system === 'boolean' &&
    typeof value.role.protected === 'boolean' &&
    Array.isArray(value.permission_codes) &&
    value.permission_codes.every((code) => typeof code === 'string')
  );
}

function isUserDirectoryEntry(value: unknown): value is UserDirectoryEntry {
  const allowed = [
    'schema_version',
    'id',
    'username',
    'display_name',
    'gender',
    'status',
    'created_at',
    'departments',
    'applications',
    'role_ids',
    'role_names',
  ];
  return (
    isRecord(value) &&
    Object.keys(value).every((key) => allowed.includes(key)) &&
    value.schema_version === '1.0' &&
    typeof value.id === 'string' &&
    uuidPattern.test(value.id) &&
    typeof value.username === 'string' &&
    typeof value.display_name === 'string' &&
    (value.gender === null ||
      ['male', 'female', 'undisclosed'].includes(String(value.gender))) &&
    ['ACTIVE', 'DISABLED', 'LOCKED', 'PENDING_DEPARTURE', 'DEPARTED'].includes(
      String(value.status),
    ) &&
    typeof value.created_at === 'string' &&
    Number.isFinite(Date.parse(value.created_at)) &&
    Array.isArray(value.departments) &&
    value.departments.every(
      (item) =>
        isRecord(item) &&
        item.schema_version === '1.0' &&
        typeof item.id === 'string' &&
        uuidPattern.test(item.id) &&
        typeof item.name === 'string',
    ) &&
    Array.isArray(value.applications) &&
    value.applications.every((item) => item === 'chat' || item === 'admin') &&
    Array.isArray(value.role_ids) &&
    value.role_ids.every(
      (item) => typeof item === 'string' && uuidPattern.test(item),
    ) &&
    Array.isArray(value.role_names) &&
    value.role_names.every((item) => typeof item === 'string')
  );
}

function isDepartmentNode(value: unknown): value is DepartmentNode {
  const allowed = [
    'schema_version',
    'id',
    'name',
    'parent_id',
    'description',
    'status',
    'leader_ids',
    'deputy_ids',
    'leader_names',
    'deputy_names',
    'member_count',
    'created_at',
    'children',
  ];
  return (
    isRecord(value) &&
    Object.keys(value).every((key) => allowed.includes(key)) &&
    value.schema_version === '1.0' &&
    typeof value.id === 'string' &&
    uuidPattern.test(value.id) &&
    typeof value.name === 'string' &&
    (value.parent_id === null ||
      (typeof value.parent_id === 'string' &&
        uuidPattern.test(value.parent_id))) &&
    typeof value.description === 'string' &&
    (value.status === 'ACTIVE' || value.status === 'DISABLED') &&
    Number.isSafeInteger(value.member_count) &&
    Number(value.member_count) >= 0 &&
    typeof value.created_at === 'string' &&
    Number.isFinite(Date.parse(value.created_at)) &&
    Array.isArray(value.leader_ids) &&
    value.leader_ids.every(
      (id) => typeof id === 'string' && uuidPattern.test(id),
    ) &&
    Array.isArray(value.deputy_ids) &&
    value.deputy_ids.every(
      (id) => typeof id === 'string' && uuidPattern.test(id),
    ) &&
    Array.isArray(value.leader_names) &&
    value.leader_names.every((name) => typeof name === 'string') &&
    Array.isArray(value.deputy_names) &&
    value.deputy_names.every((name) => typeof name === 'string') &&
    Array.isArray(value.children) &&
    value.children.every(isDepartmentNode)
  );
}

function pageItems<T>(
  payload: unknown,
  isItem: (item: unknown) => item is T,
): readonly T[] {
  if (
    !isRecord(payload) ||
    !Array.isArray(payload.items) ||
    typeof payload.total !== 'number' ||
    !Number.isSafeInteger(payload.total) ||
    payload.total < 0 ||
    !payload.items.every(isItem)
  )
    throw new Error('Invalid paginated response');
  return payload.items;
}

function paginatedItems<T>(
  payload: unknown,
  page: number,
  pageSize: number,
  isItem: (item: unknown) => item is T,
): PageResponse<T> {
  if (
    !isRecord(payload) ||
    !Array.isArray(payload.items) ||
    typeof payload.total !== 'number' ||
    !Number.isSafeInteger(payload.total) ||
    payload.total < 0 ||
    payload.page !== page ||
    payload.page_size !== pageSize ||
    payload.items.length > pageSize ||
    !payload.items.every(isItem)
  )
    throw new Error('Invalid paginated response');
  return {
    items: payload.items.filter(isItem),
    total: payload.total,
    page,
    page_size: pageSize,
  };
}

function isGrantView(value: unknown): value is GrantView {
  return (
    isRecord(value) &&
    Object.keys(value).every((key) => ['application', 'grant'].includes(key)) &&
    (value.application === 'admin' || value.application === 'chat') &&
    isRecord(value.grant) &&
    Object.keys(value.grant).every((key) =>
      [
        'schema_version',
        'id',
        'kb_id',
        'principal_type',
        'principal_id',
        'permission',
      ].includes(key),
    ) &&
    value.grant.schema_version === '1.0' &&
    typeof value.grant.id === 'string' &&
    uuidPattern.test(value.grant.id) &&
    typeof value.grant.kb_id === 'string' &&
    uuidPattern.test(value.grant.kb_id) &&
    typeof value.grant.principal_id === 'string' &&
    uuidPattern.test(value.grant.principal_id) &&
    ['USER', 'ROLE', 'GROUP', 'ADMIN_USER', 'EMPLOYEE', 'DEPARTMENT'].includes(
      String(value.grant.principal_type),
    ) &&
    (value.grant.permission === 'READ' || value.grant.permission === 'MANAGE')
  );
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

  async function knowledgeBaseMutation(
    method: 'POST' | 'PATCH' | 'DELETE',
    path: string,
    payload: CreateKnowledgeBase | UpdateKnowledgeBase | DeleteKnowledgeBase,
    signal?: AbortSignal,
  ): Promise<Response> {
    const csrf = await adminCsrf(signal);
    return privateRequest(`admin/knowledge-bases${path}`, {
      method,
      ...(signal ? { signal } : {}),
      headers: {
        'Content-Type': 'application/json',
        'X-CSRF-Token': csrf,
      },
      body: JSON.stringify(payload),
    });
  }

  async function rbacMutation(
    method: 'PUT' | 'POST' | 'DELETE',
    path: string,
    payload: PutGrant | BatchKnowledgeAccess | ConfirmedMutation | AssignRoles,
    signal?: AbortSignal,
  ): Promise<Response> {
    const csrf = await adminCsrf(signal);
    return privateRequest(path, {
      method,
      ...(signal ? { signal } : {}),
      headers: {
        'Content-Type': 'application/json',
        'X-CSRF-Token': csrf,
      },
      body: JSON.stringify(payload),
    });
  }

  async function directoryMutation(
    method: 'POST' | 'PATCH' | 'PUT',
    path: string,
    payload:
      | CreateDirectoryUser
      | UpdateDirectoryUser
      | UpdateApplications
      | CreateDirectoryDepartment
      | UpdateDirectoryDepartment
      | AssignRoles,
    signal?: AbortSignal,
  ): Promise<Response> {
    const csrf = await adminCsrf(signal);
    return privateRequest(path, {
      method,
      ...(signal ? { signal } : {}),
      headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf },
      body: JSON.stringify(payload),
    });
  }

  function uploadOperationStorageKey(
    kbId: string,
    fileHash: string,
    version?: {
      readonly documentId: string;
      readonly expectedCurrentVersion: number;
    },
  ) {
    return `enterprise-rag:document-upload:${kbId}:${version?.documentId ?? 'new'}:${version?.expectedCurrentVersion ?? 0}:${fileHash}`;
  }

  function getUploadIdempotencyKey(storageKey: string): string {
    try {
      const existing = globalThis.sessionStorage?.getItem(storageKey);
      if (existing && uuidPattern.test(existing)) return existing;
    } catch {
      // Storage may be unavailable in a restricted browser context.
    }
    const key = crypto.randomUUID();
    try {
      globalThis.sessionStorage?.setItem(storageKey, key);
    } catch {
      // The current attempt still has a valid in-memory idempotency key.
    }
    return key;
  }

  function clearUploadIdempotencyKey(storageKey: string) {
    try {
      globalThis.sessionStorage?.removeItem(storageKey);
    } catch {
      // Storage cleanup is best-effort after the server confirms completion.
    }
  }

  function uploadMimeType(file: File): string {
    if (/\.(md|markdown)$/i.test(file.name)) return 'text/markdown';
    if (/\.pdf$/i.test(file.name)) return 'application/pdf';
    if (/\.docx$/i.test(file.name))
      return 'application/vnd.openxmlformats-officedocument.wordprocessingml.document';
    throw new Error('仅支持 Markdown、PDF 和 DOCX 文件');
  }

  async function uploadDocumentRequest(
    kbId: string,
    file: File,
    signal?: AbortSignal,
    onProgress?: DocumentUploadProgress,
    version?: {
      readonly documentId: string;
      readonly expectedCurrentVersion: number;
    },
  ): Promise<DocumentUploadResponse> {
    if (!uuidPattern.test(kbId)) throw new Error('Invalid Knowledge Base ID');
    if (
      version &&
      (!uuidPattern.test(version.documentId) ||
        !Number.isSafeInteger(version.expectedCurrentVersion) ||
        version.expectedCurrentVersion < 1)
    )
      throw new Error('Invalid document version reference');
    const root = `admin/knowledge-bases/${kbId}`;
    const path = version
      ? `${root}/documents/${version.documentId}/versions/upload-sessions`
      : `${root}/document-upload-sessions`;
    if (file.size <= 0) throw new Error('不能上传空文件');
    const mimeType = uploadMimeType(file);
    const deadline = AbortSignal.timeout(120_000);
    const uploadSignal = signal
      ? AbortSignal.any([signal, deadline])
      : deadline;
    const fileHash = Array.from(
      new Uint8Array(
        await crypto.subtle.digest('SHA-256', await file.arrayBuffer()),
      ),
    )
      .map((byte) => byte.toString(16).padStart(2, '0'))
      .join('');
    const storageKey = uploadOperationStorageKey(kbId, fileHash, version);
    const idempotencyKey = getUploadIdempotencyKey(storageKey);
    let sessionId: string | null = null;
    let completing = false;

    async function postJson<T>(
      requestPath: string,
      payload: unknown,
      headers: Record<string, string> = {},
      requestSignal?: AbortSignal,
    ): Promise<T> {
      const csrf = await adminCsrf(requestSignal);
      const response = await privateRequest(requestPath, {
        method: 'POST',
        ...(requestSignal ? { signal: requestSignal } : {}),
        headers: {
          'Content-Type': 'application/json',
          'X-CSRF-Token': csrf,
          ...headers,
        },
        body: JSON.stringify(payload),
      });
      return (await response.json()) as T;
    }

    async function abortSession(id: string) {
      const csrf = await adminCsrf();
      await privateRequest(`${root}/document-upload-sessions/${id}`, {
        method: 'DELETE',
        headers: { 'X-CSRF-Token': csrf },
      });
    }

    try {
      const started = await postJson<DocumentUploadStartResponse>(
        path,
        {
          title: file.name,
          mime_type: mimeType,
          file_size: file.size,
          file_hash: fileHash,
        },
        {
          'Idempotency-Key': idempotencyKey,
          ...(version
            ? {
                'X-Expected-Document-Version': String(
                  version.expectedCurrentVersion,
                ),
              }
            : {}),
        },
        uploadSignal,
      );
      if (started.duplicate && started.item) {
        clearUploadIdempotencyKey(storageKey);
        onProgress?.(100);
        return { item: started.item, duplicate: true };
      }
      const session = started.session;
      if (!session || started.item || started.duplicate)
        throw new Error('上传会话响应无效');
      sessionId = session.id;

      const parts = [...session.parts].sort(
        (left, right) => left.part_number - right.part_number,
      );
      const expectedPartCount = Math.ceil(file.size / session.part_size_bytes);
      if (
        !Number.isSafeInteger(session.part_size_bytes) ||
        session.part_size_bytes < 5_242_880 ||
        parts.length !== expectedPartCount ||
        parts.some(
          (part, index) =>
            part.part_number !== index + 1 ||
            typeof part.url !== 'string' ||
            part.url.length === 0,
        )
      )
        throw new Error('上传分片计划不完整');
      const uploadedParts: { part_number: number; etag: string }[] = parts
        .filter((part) => part.uploaded_etag)
        .map((part) => ({
          part_number: part.part_number,
          etag: part.uploaded_etag!.trim().replace(/^"|"$/g, ''),
        }));
      let completedBytes = uploadedParts.reduce((total, part) => {
        const partStart = (part.part_number - 1) * session.part_size_bytes;
        return total + Math.min(session.part_size_bytes, file.size - partStart);
      }, 0);
      if (completedBytes > 0)
        onProgress?.(
          Math.min(99, Math.floor((completedBytes / file.size) * 100)),
        );
      let nextIndex = 0;
      const worker = async () => {
        while (nextIndex < parts.length) {
          if (uploadSignal.aborted) throw uploadSignal.reason;
          const part = parts[nextIndex++];
          if (!part) continue;
          const start = (part.part_number - 1) * session.part_size_bytes;
          const end = Math.min(file.size, start + session.part_size_bytes);
          if (part.uploaded_etag) continue;
          const body = file.slice(start, end);
          let etag = '';
          let lastError: unknown;
          for (let attempt = 0; attempt < 3; attempt += 1) {
            try {
              let url = part.url;
              if (attempt > 0) {
                const refreshed = await postJson<DocumentUploadPartResponse>(
                  `${root}/document-upload-sessions/${session.id}/parts/${part.part_number}`,
                  {},
                  {},
                  uploadSignal,
                );
                if (refreshed.part_number !== part.part_number)
                  throw new Error('分片签名响应不匹配');
                url = refreshed.url;
              }
              const response = await fetcher(url, {
                method: 'PUT',
                credentials: 'omit',
                cache: 'no-store',
                mode: 'cors',
                signal: uploadSignal,
                headers: { 'Content-Type': 'application/octet-stream' },
                body,
              });
              if (!response.ok) throw await responseError(response);
              const responseEtag = response.headers.get('ETag');
              if (!responseEtag) throw new Error('对象存储未返回分片 ETag');
              etag = responseEtag.trim().replace(/^"|"$/g, '');
              break;
            } catch (error) {
              lastError = error;
              if (uploadSignal.aborted) throw error;
              if (attempt < 2)
                await new Promise((resolve) =>
                  setTimeout(resolve, 250 * 2 ** attempt),
                );
            }
          }
          if (!etag) throw lastError ?? new Error('分片上传失败');
          uploadedParts.push({ part_number: part.part_number, etag });
          completedBytes += body.size;
          onProgress?.(
            Math.min(99, Math.floor((completedBytes / file.size) * 100)),
          );
        }
      };
      await Promise.all(
        Array.from({ length: Math.min(3, parts.length) }, worker),
      );

      completing = true;
      const completePath = `${root}/document-upload-sessions/${session.id}/complete`;
      const result = await postJson<DocumentUploadResponse>(
        completePath,
        {
          parts: uploadedParts.sort(
            (left, right) => left.part_number - right.part_number,
          ),
        },
        {},
        uploadSignal,
      );
      const validated = documentUpload(result);
      clearUploadIdempotencyKey(storageKey);
      onProgress?.(100);
      return validated;
    } catch (error) {
      if (uploadSignal.aborted && sessionId && !completing) {
        try {
          await abortSession(sessionId);
          clearUploadIdempotencyKey(storageKey);
        } catch {
          // Keep the key so a later selection can reconcile an uncertain session.
        }
      }
      reportError(error, 'POST', path, signal);
      throw error;
    }
  }

  return {
    directory: {
      async users(
        query: {
          readonly page: number;
          readonly page_size: number;
          readonly search?: string;
          readonly status?: UserDirectoryEntry['status'];
        },
        signal?: AbortSignal,
      ): Promise<UserDirectoryPage> {
        const parameters = new URLSearchParams({
          page: String(query.page),
          page_size: String(query.page_size),
        });
        if (query.search) parameters.set('search', query.search);
        if (query.status) parameters.set('status', query.status);
        const payload: unknown = await (
          await privateRequest(
            `admin/users?${parameters.toString()}`,
            signal ? { signal } : {},
          )
        ).json();
        if (
          !isRecord(payload) ||
          !Array.isArray(payload.items) ||
          typeof payload.total !== 'number' ||
          payload.page !== query.page ||
          payload.page_size !== query.page_size ||
          !payload.items.every(isUserDirectoryEntry)
        )
          throw new Error('Invalid user directory response');
        return {
          items: payload.items.filter(isUserDirectoryEntry),
          total: payload.total,
          page: query.page,
          page_size: query.page_size,
        };
      },
      async createUser(
        payload: CreateDirectoryUser,
        signal?: AbortSignal,
      ): Promise<CreatedDirectoryUser> {
        const body: unknown = await (
          await directoryMutation('POST', 'admin/users', payload, signal)
        ).json();
        if (
          !isRecord(body) ||
          !isUserDirectoryEntry(body.user) ||
          typeof body.initial_password !== 'string' ||
          body.initial_password.length < 16
        )
          throw new Error('Invalid created user response');
        return { user: body.user, initial_password: body.initial_password };
      },
      async updateUser(
        userId: string,
        payload: UpdateDirectoryUser,
        signal?: AbortSignal,
      ): Promise<UserDirectoryEntry> {
        if (!uuidPattern.test(userId)) throw new Error('Invalid user ID');
        const body: unknown = await (
          await directoryMutation(
            'PATCH',
            `admin/users/${userId}`,
            payload,
            signal,
          )
        ).json();
        if (!isUserDirectoryEntry(body))
          throw new Error('Invalid updated user response');
        return body;
      },
      async updateApplications(
        userId: string,
        payload: UpdateApplications,
        signal?: AbortSignal,
      ): Promise<void> {
        if (!uuidPattern.test(userId)) throw new Error('Invalid user ID');
        await directoryMutation(
          'PUT',
          `admin/users/${userId}/applications`,
          payload,
          signal,
        );
      },
      async assignRoles(
        userId: string,
        payload: AssignRoles,
        signal?: AbortSignal,
      ): Promise<void> {
        if (!uuidPattern.test(userId)) throw new Error('Invalid user ID');
        await directoryMutation(
          'PUT',
          `admin/users/${userId}/roles`,
          payload,
          signal,
        );
      },
      async departments(signal?: AbortSignal): Promise<DepartmentDirectory> {
        const payload: unknown = await (
          await privateRequest('admin/departments', signal ? { signal } : {})
        ).json();
        if (
          !isRecord(payload) ||
          !Array.isArray(payload.items) ||
          typeof payload.total !== 'number' ||
          !payload.items.every(isDepartmentNode)
        )
          throw new Error('Invalid department directory response');
        return {
          items: payload.items.filter(isDepartmentNode),
          total: payload.total,
        };
      },
      async createDepartment(
        payload: CreateDirectoryDepartment,
        signal?: AbortSignal,
      ): Promise<DepartmentNode> {
        const body: unknown = await (
          await directoryMutation('POST', 'admin/departments', payload, signal)
        ).json();
        if (!isDepartmentNode(body))
          throw new Error('Invalid created department response');
        return body;
      },
      async updateDepartment(
        id: string,
        payload: UpdateDirectoryDepartment,
        signal?: AbortSignal,
      ): Promise<DepartmentNode> {
        if (!uuidPattern.test(id)) throw new Error('Invalid department ID');
        const body: unknown = await (
          await directoryMutation(
            'PATCH',
            `admin/departments/${id}`,
            payload,
            signal,
          )
        ).json();
        if (!isDepartmentNode(body))
          throw new Error('Invalid updated department response');
        return body;
      },
    },
    knowledgeBases: {
      async list(
        query: {
          readonly page: number;
          readonly page_size: number;
          readonly name?: string;
          readonly status?: KnowledgeBase['status'];
        },
        signal?: AbortSignal,
      ): Promise<KnowledgeBasePageResponse> {
        const parameters = new URLSearchParams({
          page: String(query.page),
          page_size: String(query.page_size),
        });
        if (query.name) parameters.set('name', query.name);
        if (query.status) parameters.set('status', query.status);
        const payload: unknown = await (
          await privateRequest(
            `admin/knowledge-bases?${parameters.toString()}`,
            signal ? { signal } : {},
          )
        ).json();
        return knowledgeBasePage(payload, query.page, query.page_size);
      },
      async get(
        kbId: string,
        signal?: AbortSignal,
      ): Promise<KnowledgeBaseAdminView> {
        if (!uuidPattern.test(kbId))
          throw new Error('Invalid Knowledge Base ID');
        const payload: unknown = await (
          await privateRequest(
            `admin/knowledge-bases/${kbId}`,
            signal ? { signal } : {},
          )
        ).json();
        if (!isKnowledgeBaseAdminView(payload))
          throw new Error('Invalid Knowledge Base response');
        return payload;
      },
      async embeddingModels(
        signal?: AbortSignal,
      ): Promise<readonly EmbeddingModelOption[]> {
        const payload: unknown = await (
          await privateRequest(
            'admin/knowledge-bases/embedding-models',
            signal ? { signal } : {},
          )
        ).json();
        return embeddingModelOptions(payload);
      },
      async create(
        payload: CreateKnowledgeBase,
        signal?: AbortSignal,
      ): Promise<KnowledgeBaseAdminView> {
        const body: unknown = await (
          await knowledgeBaseMutation('POST', '', payload, signal)
        ).json();
        if (!isKnowledgeBaseAdminView(body))
          throw new Error('Invalid Knowledge Base response');
        return body;
      },
      async update(
        kbId: string,
        payload: UpdateKnowledgeBase,
        signal?: AbortSignal,
      ): Promise<KnowledgeBaseAdminView> {
        if (!uuidPattern.test(kbId))
          throw new Error('Invalid Knowledge Base ID');
        const body: unknown = await (
          await knowledgeBaseMutation('PATCH', `/${kbId}`, payload, signal)
        ).json();
        if (!isKnowledgeBaseAdminView(body))
          throw new Error('Invalid Knowledge Base response');
        return body;
      },
      async delete(
        kbId: string,
        payload: DeleteKnowledgeBase,
        signal?: AbortSignal,
      ): Promise<void> {
        if (!uuidPattern.test(kbId))
          throw new Error('Invalid Knowledge Base ID');
        await knowledgeBaseMutation('DELETE', `/${kbId}`, payload, signal);
      },
    },
    documents: {
      async list(
        kbId: string,
        query: { readonly page: number; readonly page_size: number },
        signal?: AbortSignal,
      ): Promise<DocumentPageResponse> {
        if (!uuidPattern.test(kbId))
          throw new Error('Invalid Knowledge Base ID');
        const parameters = new URLSearchParams({
          page: String(query.page),
          page_size: String(query.page_size),
        });
        const payload: unknown = await (
          await privateRequest(
            `admin/knowledge-bases/${kbId}/documents?${parameters.toString()}`,
            signal ? { signal } : {},
          )
        ).json();
        return documentPage(payload, query.page, query.page_size);
      },
      async upload(
        kbId: string,
        file: File,
        signal?: AbortSignal,
        onProgress?: DocumentUploadProgress,
      ): Promise<DocumentUploadResponse> {
        return uploadDocumentRequest(kbId, file, signal, onProgress);
      },
      async uploadVersion(
        kbId: string,
        documentId: string,
        expectedCurrentVersion: number,
        file: File,
        signal?: AbortSignal,
        onProgress?: DocumentUploadProgress,
      ): Promise<DocumentUploadResponse> {
        return uploadDocumentRequest(kbId, file, signal, onProgress, {
          documentId,
          expectedCurrentVersion,
        });
      },
      async getJob(
        kbId: string,
        jobId: string,
        signal?: AbortSignal,
      ): Promise<IngestionJob> {
        if (!uuidPattern.test(kbId) || !uuidPattern.test(jobId))
          throw new Error('Invalid ingestion job reference');
        const payload: unknown = await (
          await privateRequest(
            `admin/knowledge-bases/${kbId}/ingestion-jobs/${jobId}`,
            signal ? { signal } : {},
          )
        ).json();
        if (
          !isIngestionJob(payload) ||
          payload.kb_id !== kbId ||
          payload.id !== jobId
        )
          throw new Error('Invalid ingestion job response');
        return payload;
      },
    },
    knowledgeAccess: {
      async grants(
        kbId: string,
        signal?: AbortSignal,
      ): Promise<readonly GrantView[]> {
        if (!uuidPattern.test(kbId))
          throw new Error('Invalid Knowledge Base ID');
        const pageSize = 100;
        const collectPage = async (page: number) => {
          const parameters = new URLSearchParams({
            page: String(page),
            page_size: String(pageSize),
          });
          const payload: unknown = await (
            await privateRequest(
              `admin/kb-access/${kbId}?${parameters.toString()}`,
              signal ? { signal } : {},
            )
          ).json();
          return paginatedItems(
            payload,
            page,
            pageSize,
            (item): item is GrantView =>
              isGrantView(item) && item.grant.kb_id === kbId,
          );
        };

        const firstPage = await collectPage(1);
        if (firstPage.total > 10_000)
          throw new Error(
            'Knowledge Base grant response exceeds the supported size',
          );
        const grants = [...firstPage.items];
        const pageCount = Math.ceil(firstPage.total / pageSize);
        for (let page = 2; page <= pageCount; page += 1) {
          const nextPage = await collectPage(page);
          if (nextPage.total !== firstPage.total || nextPage.items.length === 0)
            throw new Error(
              'Knowledge Base grants changed while they were being loaded',
            );
          grants.push(...nextPage.items);
        }
        if (grants.length !== firstPage.total)
          throw new Error('Incomplete Knowledge Base grant response');
        return grants;
      },
      async put(
        kbId: string,
        payload: PutGrant,
        signal?: AbortSignal,
      ): Promise<void> {
        if (!uuidPattern.test(kbId))
          throw new Error('Invalid Knowledge Base ID');
        await rbacMutation('PUT', `admin/kb-access/${kbId}`, payload, signal);
      },
      async batch(
        kbId: string,
        payload: BatchKnowledgeAccess,
        signal?: AbortSignal,
      ): Promise<void> {
        if (!uuidPattern.test(kbId))
          throw new Error('Invalid Knowledge Base ID');
        await rbacMutation(
          'POST',
          `admin/kb-access/${kbId}/batch`,
          payload,
          signal,
        );
      },
      async revoke(
        kbId: string,
        grantId: string,
        payload: ConfirmedMutation,
        signal?: AbortSignal,
      ): Promise<void> {
        if (!uuidPattern.test(kbId) || !uuidPattern.test(grantId))
          throw new Error('Invalid Knowledge Base grant ID');
        await rbacMutation(
          'DELETE',
          `admin/kb-access/${kbId}/${grantId}`,
          payload,
          signal,
        );
      },
    },
    roles: {
      async list(signal?: AbortSignal): Promise<readonly RoleView[]> {
        const payload: unknown = await (
          await privateRequest(
            'admin/roles?page=1&page_size=100',
            signal ? { signal } : {},
          )
        ).json();
        return pageItems(payload, isRoleView);
      },
    },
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
