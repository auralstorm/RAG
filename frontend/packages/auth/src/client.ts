import { createHttpClient, type HttpClient } from '@enterprise-rag/http';

import type {
  AuthConfiguration,
  AuthSessionResponse,
  CapabilityView,
  LoginCredentials,
  Role,
} from './types';

type Application = 'chat' | 'admin';

const uuidPattern =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function sessionResponse(
  payload: unknown,
  application: Application,
): AuthSessionResponse {
  if (!isRecord(payload) || !isRecord(payload.user))
    throw new Error('Invalid session response');
  const user = payload.user;
  if (
    payload.application !== application ||
    typeof payload.csrf_token !== 'string' ||
    !/^[0-9a-f]{64}$/.test(payload.csrf_token) ||
    typeof payload.expires_at !== 'string' ||
    !Number.isFinite(Date.parse(payload.expires_at)) ||
    typeof user.id !== 'string' ||
    !uuidPattern.test(user.id) ||
    user.schema_version !== '1.0' ||
    typeof user.display_name !== 'string' ||
    !user.display_name.trim() ||
    user.display_name.length > 128 ||
    user.status !== 'ACTIVE' ||
    typeof user.created_at !== 'string' ||
    !Number.isFinite(Date.parse(user.created_at)) ||
    typeof user.updated_at !== 'string' ||
    !Number.isFinite(Date.parse(user.updated_at))
  ) {
    throw new Error('Invalid session response');
  }
  return {
    application,
    csrf_token: payload.csrf_token,
    expires_at: payload.expires_at,
    user: {
      id: user.id,
      schema_version: '1.0',
      display_name: user.display_name,
      status: user.status,
      created_at: user.created_at,
      updated_at: user.updated_at,
    },
  };
}

function readCapabilities(
  payload: unknown,
  application: Application,
  subjectId: string,
): CapabilityView {
  const codes = (value: unknown): value is string[] =>
    Array.isArray(value) &&
    value.length <= 1000 &&
    value.every(
      (code: unknown) =>
        typeof code === 'string' &&
        code.length <= 128 &&
        /^[a-z][a-z0-9_]*\.[a-z][a-z0-9_]*$/.test(code),
    ) &&
    new Set(value).size === value.length;
  if (
    !isRecord(payload) ||
    Object.keys(payload).some(
      (key) =>
        ![
          'subject_id',
          'application',
          'policy_version',
          'permission_codes',
          'roles',
        ].includes(key),
    ) ||
    payload.application !== application ||
    typeof payload.subject_id !== 'string' ||
    !uuidPattern.test(payload.subject_id) ||
    payload.subject_id.toLowerCase() !== subjectId.toLowerCase() ||
    typeof payload.policy_version !== 'string' ||
    !/^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$/.test(payload.policy_version) ||
    !codes(payload.permission_codes) ||
    !Array.isArray(payload.roles) ||
    payload.roles.length > 1000
  ) {
    throw new Error('Invalid capability response');
  }
  const roles = payload.roles.map((role: unknown): Role => {
    if (
      !isRecord(role) ||
      Object.keys(role).some(
        (key) =>
          ![
            'id',
            'schema_version',
            'code',
            'name',
            'is_system',
            'protected',
          ].includes(key),
      ) ||
      role.schema_version !== '1.0' ||
      typeof role.id !== 'string' ||
      !uuidPattern.test(role.id) ||
      typeof role.code !== 'string' ||
      !/^[A-Z][A-Z0-9_]{0,63}$/.test(role.code) ||
      typeof role.name !== 'string' ||
      !role.name.trim() ||
      role.name.length > 128 ||
      typeof role.is_system !== 'boolean' ||
      typeof role.protected !== 'boolean'
    ) {
      throw new Error('Invalid capability response');
    }
    const system = ['SUPER_ADMIN', 'KB_ADMIN', 'AUDIT_READONLY'].includes(
      role.code,
    );
    if (system ? !role.is_system || !role.protected : role.is_system)
      throw new Error('Invalid capability response');
    return {
      id: role.id,
      schema_version: '1.0',
      code: role.code,
      name: role.name,
      is_system: role.is_system,
      protected: role.protected,
    };
  });
  return {
    subject_id: payload.subject_id,
    application,
    policy_version: payload.policy_version,
    permission_codes: payload.permission_codes,
    roles,
  };
}

export interface AuthApi {
  readonly auth: {
    configuration(
      application: Application,
      signal: AbortSignal,
    ): Promise<AuthConfiguration>;
    login(
      application: Application,
      credentials: LoginCredentials,
      signal: AbortSignal,
    ): Promise<AuthSessionResponse>;
    me(
      application: Application,
      signal: AbortSignal,
    ): Promise<AuthSessionResponse>;
    csrf(application: Application, signal: AbortSignal): Promise<string>;
    refresh(
      application: Application,
      csrf: string,
      signal: AbortSignal,
    ): Promise<AuthSessionResponse>;
    logout(
      application: Application,
      csrf: string,
      signal: AbortSignal,
    ): Promise<void>;
  };
  readonly authorization: {
    capabilities(
      application: Application,
      subjectId: string,
      signal: AbortSignal,
    ): Promise<CapabilityView>;
  };
}

/**
 * Unified authentication and permission client for both Chat and Admin.
 * Session cookies are application-scoped on the backend; pass the owning
 * application on every call, do not merge sessions across entries.
 */
export function createAuthApi(
  baseUrl: string,
  fetcher: typeof fetch = fetch,
): AuthApi {
  const http: HttpClient = createHttpClient(baseUrl, fetcher);

  async function readCsrf(
    application: Application,
    signal: AbortSignal,
  ): Promise<string> {
    const payload: unknown = await (
      await http.request(`auth/${application}/csrf`, { signal })
    ).json();
    if (
      !isRecord(payload) ||
      typeof payload.csrf_token !== 'string' ||
      !/^[0-9a-f]{64}$/.test(payload.csrf_token)
    ) {
      throw new Error('Invalid CSRF response');
    }
    return payload.csrf_token;
  }

  return {
    auth: {
      async configuration(application, signal) {
        const payload: unknown = await (
          await http.request(`auth/${application}/config`, { signal })
        ).json();
        if (
          !isRecord(payload) ||
          (payload.mode !== 'local' &&
            payload.mode !== 'platform' &&
            payload.mode !== 'unavailable')
        ) {
          throw new Error('Invalid auth configuration');
        }
        return { mode: payload.mode };
      },
      async login(application, credentials, signal) {
        const response = await http.request(`auth/${application}/login`, {
          method: 'POST',
          signal,
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(credentials),
        });
        return sessionResponse(await response.json(), application);
      },
      async me(application, signal) {
        return sessionResponse(
          await (
            await http.request(`auth/${application}/me`, { signal })
          ).json(),
          application,
        );
      },
      csrf: readCsrf,
      async refresh(application, csrf, signal) {
        const response = await http.request(`auth/${application}/refresh`, {
          method: 'POST',
          signal,
          headers: { 'X-CSRF-Token': csrf },
        });
        return sessionResponse(await response.json(), application);
      },
      async logout(application, csrf, signal) {
        await http.request(`auth/${application}/logout`, {
          method: 'POST',
          signal,
          headers: { 'X-CSRF-Token': csrf },
        });
      },
    },
    authorization: {
      async capabilities(application, subjectId, signal) {
        const payload: unknown = await (
          await http.request(`authorization/${application}/me`, { signal })
        ).json();
        return readCapabilities(payload, application, subjectId);
      },
    },
  };
}
