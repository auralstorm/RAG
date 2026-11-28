"""Resolve current Provider secrets only after loading the live registry record."""

from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass, field
from uuid import UUID

from pydantic import SecretStr

from app.modules.model_gateway.domain.contracts import RegistryStatus
from app.modules.model_gateway.domain.registry import (
    ProviderRepository,
    ProviderSecretCipher,
    ProviderUnavailable,
    RegisteredProvider,
)
from app.modules.policy.application.enforcement import PolicyEnforcer
from app.modules.policy.domain.contracts import AccessContext, AccessPurpose


@dataclass(frozen=True)
class ResolvedProviderCall:
    provider: RegisteredProvider = field(repr=False)
    context: AccessContext = field(repr=False)
    credential: SecretStr = field(repr=False)
    proxy_url: SecretStr | None = field(default=None, repr=False)


class ProviderCallResolver:
    """Load current Admin/Chat authority, Provider state and exact encrypted Secret refs."""

    def __init__(
        self,
        transactions: Callable[[], AbstractAsyncContextManager[ProviderRepository]],
        enforcer: PolicyEnforcer,
        cipher: ProviderSecretCipher,
        environment: str,
    ) -> None:
        self.transactions = transactions
        self.enforcer = enforcer
        self.cipher = cipher
        self.environment = environment

    async def resolve_admin(
        self,
        token: str,
        provider_id: UUID,
        expected_config_version: str,
    ) -> ResolvedProviderCall:
        return await self.resolve(
            token,
            provider_id,
            expected_config_version,
            purpose=AccessPurpose.ADMIN,
            require_model_manage=True,
        )

    async def resolve_model_call(
        self,
        token: str,
        provider_id: UUID,
        expected_config_version: str,
        context: AccessContext,
    ) -> ResolvedProviderCall:
        """Resolve secrets for a call under its already selected Admin or Chat purpose."""
        purpose = context.purpose
        if purpose not in (AccessPurpose.ADMIN, AccessPurpose.CHAT):
            raise ProviderUnavailable()
        return await self.resolve(
            token,
            provider_id,
            expected_config_version,
            purpose=purpose,
            require_model_manage=purpose is AccessPurpose.ADMIN,
            expected_context=context,
        )

    async def resolve(
        self,
        token: str,
        provider_id: UUID,
        expected_config_version: str,
        *,
        purpose: AccessPurpose,
        require_model_manage: bool,
        expected_context: AccessContext | None = None,
    ) -> ResolvedProviderCall:
        async with self.transactions() as repository:
            policy_version = await repository.policy_version(write=False)
            authority = await self.enforcer.load(repository, purpose.value, token, policy_version)
            if require_model_manage:
                self.enforcer.require(authority, "model.manage")
            if expected_context is not None and (
                authority.context.subject_id != expected_context.subject_id
                or authority.context.identity_id != expected_context.identity_id
                or authority.context.environment != expected_context.environment
                or authority.context.purpose != expected_context.purpose
            ):
                raise ProviderUnavailable()
            provider = await repository.provider(provider_id)
            if (
                provider is None
                or provider.status is not RegistryStatus.ACTIVE
                or provider.config_version != expected_config_version
                or provider.credential_ref is None
                or provider.credential_ref.environment != self.environment
                or provider.credential_ref.environment != authority.context.environment
            ):
                raise ProviderUnavailable()
            encrypted_credential = await repository.provider_secret(provider.credential_ref)
            if encrypted_credential is None:
                raise ProviderUnavailable()
            credential = self.cipher.decrypt(provider.credential_ref, encrypted_credential)
            proxy_url: SecretStr | None = None
            if provider.proxy_ref is not None:
                proxy_reference = await repository.proxy_secret_reference(provider.proxy_ref)
                if (
                    proxy_reference is None
                    or proxy_reference.environment != self.environment
                    or proxy_reference.environment != authority.context.environment
                ):
                    raise ProviderUnavailable()
                encrypted_proxy = await repository.provider_secret(proxy_reference)
                if encrypted_proxy is None:
                    raise ProviderUnavailable()
                proxy_url = self.cipher.decrypt(proxy_reference, encrypted_proxy)
            if require_model_manage:
                self.enforcer.require(authority, "model.manage")
            return ResolvedProviderCall(
                provider=provider,
                context=authority.context,
                credential=credential,
                proxy_url=proxy_url,
            )
