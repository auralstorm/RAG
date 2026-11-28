import { useQuery } from '@tanstack/react-query';
import { App as AntdApp } from 'antd';
import { useEffect, useRef, useState } from 'react';

import { businessClient } from '@admin/api/businessClient';
import { useSessionState } from '@admin/app/session';
import { HttpError, type GrantView } from '@enterprise-rag/api-client';

import type { GrantFormValues } from './knowledgeBaseForms';

type DeniedStatus = 401 | 403;
type Application = GrantView['application'];

function deniedStatus(error: unknown): DeniedStatus | undefined {
  return error instanceof HttpError &&
    (error.status === 401 || error.status === 403)
    ? error.status
    : undefined;
}

/** 知识库 READ 授权的加载、守卫与授权/撤权编排；ACL 授权仍由服务端判定。 */
export function useKnowledgePermissions(
  knowledgeBaseId: string,
  userSearch: string,
) {
  const session = useSessionState();
  const policyVersion =
    session.status === 'authenticated'
      ? session.authorization.policyVersion
      : undefined;
  const permissionCodes =
    session.status === 'authenticated'
      ? session.authorization.permissionCodes
      : [];
  const canManageAcl = permissionCodes.includes('acl.manage');

  const [revision, setRevision] = useState(0);
  const [denied, setDenied] = useState<DeniedStatus>();
  const [busy, setBusy] = useState(false);
  const [application, setApplication] = useState<Application>('admin');
  const pending = useRef(false);
  const active = useRef(false);
  const mutation = useRef<AbortController | null>(null);
  const { message } = AntdApp.useApp();

  const { data, isError, error } = useQuery({
    queryKey: ['kb', 'grants', knowledgeBaseId, revision, userSearch],
    queryFn: ({ signal }) =>
      Promise.all([
        businessClient.knowledgeAccess.grants(knowledgeBaseId, signal),
        businessClient.roles.list(signal),
        businessClient.directory.users(
          {
            page: 1,
            page_size: 100,
            ...(userSearch ? { search: userSearch } : {}),
          },
          signal,
        ),
      ]),
    placeholderData: (previous) => previous,
  });

  const grants = data?.[0] ?? [];
  const roles = data?.[1] ?? [];
  const users =
    data?.[2]?.items.filter((user) => user.status === 'ACTIVE') ?? [];
  const loadState = data ? 'ready' : isError ? 'error' : 'loading';
  const accessDenied = denied ?? (isError ? deniedStatus(error) : undefined);

  useEffect(() => {
    active.current = true;
    return () => {
      active.current = false;
      mutation.current?.abort();
    };
  }, []);

  const rolesById = new Map(roles.map((item) => [item.role.id, item.role]));
  const grantedPrincipals = new Set(
    grants
      .filter((item) => item.application === application)
      .map((item) => item.grant)
      .map((grant) => `${grant.principal_type}:${grant.principal_id}`),
  );
  const assignableRoles = roles.filter(
    (item) => !grantedPrincipals.has(`ROLE:${item.role.id}`),
  );
  const assignableUsers = users.filter(
    (user) => !grantedPrincipals.has(`USER:${user.id}`),
  );

  function refresh() {
    setRevision((value) => value + 1);
  }

  async function submitGrant(values: GrantFormValues): Promise<boolean> {
    if (pending.current || !canManageAcl || !policyVersion) return false;
    pending.current = true;
    const controller = new AbortController();
    mutation.current = controller;
    setBusy(true);
    try {
      await businessClient.knowledgeAccess.put(
        knowledgeBaseId,
        {
          expected_policy_version: policyVersion,
          confirm: true,
          application,
          principal_type: values.principalType,
          principal_id: values.principalId,
          permission: application === 'chat' ? 'READ' : values.permission,
        },
        controller.signal,
      );
      if (!active.current) return false;
      refresh();
      message.success('知识库授权已添加');
      return true;
    } catch (error) {
      if (!active.current) return false;
      const deniedResult = deniedStatus(error);
      if (deniedResult) setDenied(deniedResult);
      if (error instanceof HttpError && error.status === 409) refresh();
      return false;
    } finally {
      pending.current = false;
      mutation.current = null;
      if (active.current) setBusy(false);
    }
  }

  async function revokeGrant(grant: GrantView['grant']) {
    if (pending.current || !canManageAcl || !policyVersion) return;
    pending.current = true;
    const controller = new AbortController();
    mutation.current = controller;
    setBusy(true);
    try {
      await businessClient.knowledgeAccess.revoke(
        knowledgeBaseId,
        grant.id,
        { expected_policy_version: policyVersion, confirm: true },
        controller.signal,
      );
      if (!active.current) return;
      refresh();
      message.success('已撤销知识库授权');
    } catch (error) {
      if (!active.current) return;
      const deniedResult = deniedStatus(error);
      if (deniedResult) setDenied(deniedResult);
      if (error instanceof HttpError && error.status === 409) refresh();
    } finally {
      pending.current = false;
      mutation.current = null;
      if (active.current) setBusy(false);
    }
  }

  return {
    grants,
    roles,
    users,
    loadState,
    accessDenied,
    busy,
    application,
    setApplication,
    canManageAcl,
    assignableRoles,
    assignableUsers,
    rolesById,
    refresh,
    submitGrant,
    revokeGrant,
  };
}
