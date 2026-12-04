import secrets
from hashlib import sha256
from uuid import UUID, uuid4

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

hasher = PasswordHasher()


async def auth_token(connection: AsyncConnection, token: str) -> UUID | None:
    if not 24 <= len(token) <= 100:
        return None
    return (await connection.execute(text("""
        SELECT user_id FROM auth_tokens WHERE token_sha256=:token AND expires_at>now()
    """), {"token": sha256(token.encode()).hexdigest()})).scalar_one_or_none()


async def login(connection: AsyncConnection, email: str, password: str) -> tuple[UUID, str] | None:
    row = (await connection.execute(text(
        "SELECT id, password_hash FROM users WHERE email=:email"
    ), {"email": email.strip().lower()})).one_or_none()
    if row is None:
        return None
    try:
        if not hasher.verify(row.password_hash, password):
            return None
    except (InvalidHashError, VerificationError):
        return None
    token = secrets.token_urlsafe(36)
    token_id = uuid4()
    await connection.execute(text("""
        INSERT INTO auth_tokens (id,user_id,token_sha256,expires_at)
        VALUES (:id,:user,:token,now()+interval '12 hours')
    """), {"id": token_id, "user": row.id, "token": sha256(token.encode()).hexdigest()})
    return token_id, token


async def project_role(connection: AsyncConnection, user: UUID, project: UUID) -> str | None:
    return (await connection.execute(text("""
        SELECT role FROM project_members WHERE project_id=:project AND user_id=:user
    """), {"project": project, "user": user})).scalar_one_or_none()
