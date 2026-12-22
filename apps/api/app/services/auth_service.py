from __future__ import annotations

import hashlib
import logging
from datetime import UTC, datetime

from fastapi import HTTPException, status
from redis.exceptions import RedisError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.logging import correlation_id_ctx
from app.core.security import create_access_token, hash_password, verify_password
from app.database.models.user import User
from app.database.session import get_redis_client
from app.repositories.audit_repository import AuditRepository
from app.repositories.user_repository import UserRepository
from app.schemas.auth import LoginResponse, UserProfile

logger = logging.getLogger(__name__)

LOGIN_MAX_FAILED_ATTEMPTS = 10
LOGIN_RATE_LIMIT_WINDOW_SECONDS = 300
_DUMMY_PASSWORD_HASH: str | None = None


def _get_dummy_password_hash() -> str:
    global _DUMMY_PASSWORD_HASH
    if _DUMMY_PASSWORD_HASH is None:
        _DUMMY_PASSWORD_HASH = hash_password("nexora-dummy-timing-guard-2026!")
    return _DUMMY_PASSWORD_HASH


def _login_rate_limit_key(ip_address: str | None, normalized_email: str) -> str:
    ip_part = (ip_address or "unknown").strip()[:64]
    email_digest = hashlib.sha256(normalized_email.encode("utf-8")).hexdigest()[:24]
    return f"auth:login_fail:{ip_part}:{email_digest}"


class AuthService:
    """Authentication and session revocation service."""

    def __init__(self, session: AsyncSession, settings: Settings) -> None:
        self.session = session
        self.settings = settings
        self.users = UserRepository(session)
        self.audit = AuditRepository(session)

    async def authenticate_ceo(
        self,
        *,
        email: str,
        password: str,
        ip_address: str | None = None,
    ) -> LoginResponse:
        normalized_email = email.strip().lower()
        corr_id = correlation_id_ctx.get()
        rate_key = _login_rate_limit_key(ip_address, normalized_email)
        redis_client = get_redis_client(self.settings)

        try:
            raw_attempts = await redis_client.get(rate_key)
        except RedisError as exc:
            logger.error(
                "Redis unavailable during login rate-limit check",
                extra={"extra_data": {"error": type(exc).__name__}},
            )
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Authentication rate-limit service unavailable.",
            ) from exc

        if raw_attempts is not None and int(raw_attempts) >= LOGIN_MAX_FAILED_ATTEMPTS:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many failed login attempts. Please retry later.",
                headers={"Retry-After": str(LOGIN_RATE_LIMIT_WINDOW_SECONDS)},
            )

        user = await self.users.get_by_email(normalized_email)
        if user is None or not user.is_active:
            verify_password(password, _get_dummy_password_hash())
            authenticated = False
        else:
            authenticated = verify_password(password, user.password_hash)

        if not authenticated:
            try:
                pipe = redis_client.pipeline()
                pipe.incr(rate_key)
                pipe.expire(rate_key, LOGIN_RATE_LIMIT_WINDOW_SECONDS)
                await pipe.execute()
            except RedisError as exc:
                logger.warning(
                    "Failed to record login failure counter in Redis",
                    extra={"extra_data": {"error": type(exc).__name__}},
                )
            await self.audit.record(
                actor_user_id=user.id if user else None,
                actor_type="user",
                action="auth.login.failed",
                target_type="user",
                target_id=normalized_email,
                status="denied",
                correlation_id=corr_id,
                ip_address=ip_address,
                details={"reason": "invalid_credentials_or_inactive"},
            )
            await self.session.commit()
            logger.warning(
                "Authentication failed",
                extra={"extra_data": {"email": normalized_email}},
            )
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid email or password.",
            )

        try:
            await redis_client.delete(rate_key)
        except RedisError as exc:
            logger.warning(
                "Failed to reset login failure counter in Redis",
                extra={"extra_data": {"error": type(exc).__name__}},
            )

        assert user is not None
        token, jti, _expires_at = create_access_token(
            subject=str(user.id),
            email=user.email,
            role=user.role,
            settings=self.settings,
        )
        await self.users.touch_last_login(user)
        await self.audit.record(
            actor_user_id=user.id,
            actor_type="user",
            action="auth.login.success",
            target_type="user",
            target_id=str(user.id),
            status="success",
            correlation_id=corr_id,
            ip_address=ip_address,
            details={"jti": jti, "role": user.role},
        )
        await self.session.commit()
        await self.session.refresh(user)

        logger.info(
            "User authenticated",
            extra={"extra_data": {"user_id": str(user.id), "role": user.role}},
        )

        return LoginResponse(
            access_token=token,
            token_type="bearer",
            expires_in=self.settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
            user=UserProfile.model_validate(user),
        )

    async def revoke_session(
        self,
        *,
        user: User,
        jti: str,
        expires_at: datetime,
        ip_address: str | None = None,
    ) -> None:
        now = datetime.now(UTC)
        ttl_seconds = max(1, int((expires_at - now).total_seconds()))
        redis_client = get_redis_client(self.settings)
        try:
            await redis_client.set(f"revoked_jti:{jti}", "1", ex=ttl_seconds)
        except RedisError as exc:
            logger.error(
                "Redis unavailable during session revocation",
                extra={"extra_data": {"error": type(exc).__name__}},
            )
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Session revocation service unavailable.",
            ) from exc

        await self.audit.record(
            actor_user_id=user.id,
            actor_type="user",
            action="auth.logout",
            target_type="session",
            target_id=jti,
            status="success",
            correlation_id=correlation_id_ctx.get(),
            ip_address=ip_address,
            details={"ttl_seconds": ttl_seconds},
        )
        await self.session.commit()
        logger.info(
            "Session revoked",
            extra={"extra_data": {"user_id": str(user.id), "jti": jti}},
        )
