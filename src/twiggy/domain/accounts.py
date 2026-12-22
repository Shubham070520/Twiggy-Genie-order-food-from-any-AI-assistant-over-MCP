"""Accounts, profiles and access tokens.

Passwords are hashed with Argon2id. Tokens are 256 random bits; only their SHA-256 hash is
stored, so a copy of the database cannot be used to log in.
"""

import asyncio
import hashlib
import re
import secrets
from datetime import datetime, timedelta
from enum import StrEnum
from functools import cache
from typing import Annotated, Any, Self
from uuid import UUID

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from pydantic import BaseModel, BeforeValidator, Field, model_validator
from sqlalchemy import func, insert, select, update
from sqlalchemy.dialects.postgresql import insert as upsert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from twiggy.db import reading
from twiggy.db.models import AccessToken, CityRow, Profile, User
from twiggy.domain.errors import DomainError, ErrorCode, Problem
from twiggy.domain.eta import distance_km
from twiggy.domain.guardrails import AllergenNames
from twiggy.domain.types import City, Diet, TokenKind

TOKEN_LIFETIME = {
    TokenKind.WEB: timedelta(days=30),
    TokenKind.MCP: timedelta(days=90),
    # Eval users exist only for automated tests.
    TokenKind.EVAL: timedelta(hours=24),
}
MAX_KM_FROM_CITY_CENTRE = 25
_TOKEN_PREFIX = "twg_"  # noqa: S105 - marks a Twiggy token; not a secret

_hasher = PasswordHasher()

# --- Reading what people type


def _letters(value: str) -> str:
    return re.sub(r"[^a-z]", "", value.casefold())


_CITY_NAMES = {_letters(city): city for city in City} | {
    "bangalore": City.BENGALURU,
    "bengaluru": City.BENGALURU,
    "bombay": City.MUMBAI,
    "madras": City.CHENNAI,
    "newdelhi": City.DELHI,
    "poona": City.PUNE,
}
_DIET_NAMES = {_letters(diet): diet for diet in Diet} | {
    "vegetarian": Diet.VEG,
    "nonvegetarian": Diet.NONVEG,
    "eggitarian": Diet.EGGETARIAN,
}


def _known(names: dict[str, Any], kind: type[StrEnum]) -> Any:
    def read(value: object) -> object:
        if not isinstance(value, str):
            return value
        if found := names.get(_letters(value)):
            return found
        # The message lists the valid values but never repeats the input.
        raise ValueError(f"must be one of: {', '.join(str(k) for k in kind)}")

    return BeforeValidator(read)


CityName = Annotated[City, _known(_CITY_NAMES, City)]
DietName = Annotated[Diet, _known(_DIET_NAMES, Diet)]
Allergens = Annotated[AllergenNames, BeforeValidator(lambda v: () if v is None else v)]
Budget = Annotated[int | None, Field(gt=0, strict=True, description="Whole rupees.")]


def _email(value: object) -> object:
    if not isinstance(value, str):
        return value
    email = value.strip().lower()
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise ValueError("is not an email address")
    return email


class Credentials(BaseModel):
    email: Annotated[str, BeforeValidator(_email), Field(max_length=254)]
    # Capped before hashing, so a huge password cannot tie up the server.
    password: str = Field(min_length=8, max_length=128)


class EvalProfile(BaseModel):
    """The contract for POST /api/eval/token. Unknown fields are ignored."""

    diet: DietName
    allergens: Allergens = ()
    city: CityName
    budget: Budget = None


class ProfileInput(BaseModel):
    address: str | None = Field(None, max_length=200)
    city: CityName
    diet: DietName
    allergens: Allergens = ()
    default_budget: Budget = None
    lat: float | None = Field(None, ge=-90, le=90, description="A map pin. Optional.")
    lng: float | None = Field(None, ge=-180, le=180)

    @model_validator(mode="after")
    def _both_coordinates(self) -> Self:
        if (self.lat is None) != (self.lng is None):
            raise ValueError("lat and lng must be given together")
        return self


class ProfileView(BaseModel):
    address: str | None
    city: City
    lat: float
    lng: float
    diet: Diet
    allergens: list[str]
    default_budget: int | None


class AccountView(BaseModel):
    email: str | None
    is_eval: bool
    profile: ProfileView | None = Field(description="Null until the user saves one.")


class TokenStatus(BaseModel):
    active: bool
    created_at: datetime | None
    expires_at: datetime | None


# --- Passwords and tokens


@cache
def _decoy_hash() -> str:
    return _hasher.hash(secrets.token_urlsafe(16))


def _verify(password_hash: str, password: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except (VerificationError, InvalidHashError):
        return False


def hash_token(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


def _problem(code: ErrorCode, message: str, next_step: str) -> DomainError:
    return DomainError(Problem(code=code, message=message, next_step=next_step))


async def issue_token(engine: AsyncEngine, user_id: UUID, kind: TokenKind) -> str:
    """The raw token is returned once and never stored."""
    raw = _TOKEN_PREFIX + secrets.token_urlsafe(32)
    async with engine.begin() as connection:
        await _store_token(connection, user_id, kind, raw)
    return raw


async def _store_token(
    connection: AsyncConnection, user_id: UUID, kind: TokenKind, raw: str
) -> None:
    await connection.execute(
        insert(AccessToken).values(
            token_hash=hash_token(raw),
            user_id=user_id,
            kind=kind,
            expires_at=func.now() + TOKEN_LIFETIME[kind],
        )
    )


async def authenticate(engine: AsyncEngine, raw: str) -> tuple[UUID, TokenKind] | None:
    """The token's user and kind, or None if it is unknown, expired or revoked."""
    if not raw.isascii() or len(raw) > 200:
        return None
    async with reading(engine) as connection:
        row = (
            await connection.execute(
                select(AccessToken.user_id, AccessToken.kind).where(
                    AccessToken.token_hash == hash_token(raw),
                    AccessToken.revoked_at.is_(None),
                    AccessToken.expires_at > func.now(),
                )
            )
        ).one_or_none()
    return (row.user_id, row.kind) if row else None


async def revoke_token(engine: AsyncEngine, raw: str) -> None:
    async with engine.begin() as connection:
        await connection.execute(
            update(AccessToken)
            .where(AccessToken.token_hash == hash_token(raw), AccessToken.revoked_at.is_(None))
            .values(revoked_at=func.now())
        )


async def _revoke_all(connection: AsyncConnection, user_id: UUID, kind: TokenKind) -> None:
    await connection.execute(
        update(AccessToken)
        .where(
            AccessToken.user_id == user_id,
            AccessToken.kind == kind,
            AccessToken.revoked_at.is_(None),
        )
        .values(revoked_at=func.now())
    )


async def replace_mcp_token(engine: AsyncEngine, user_id: UUID) -> str:
    """Each user has one MCP token. A new one makes the old one stop working."""
    raw = _TOKEN_PREFIX + secrets.token_urlsafe(32)
    async with engine.begin() as connection:
        await _revoke_all(connection, user_id, TokenKind.MCP)
        await _store_token(connection, user_id, TokenKind.MCP, raw)
    return raw


async def revoke_mcp_tokens(engine: AsyncEngine, user_id: UUID) -> None:
    async with engine.begin() as connection:
        await _revoke_all(connection, user_id, TokenKind.MCP)


async def mcp_token_status(engine: AsyncEngine, user_id: UUID) -> TokenStatus:
    async with reading(engine) as connection:
        row = (
            await connection.execute(
                select(AccessToken.created_at, AccessToken.expires_at)
                .where(
                    AccessToken.user_id == user_id,
                    AccessToken.kind == TokenKind.MCP,
                    AccessToken.revoked_at.is_(None),
                    AccessToken.expires_at > func.now(),
                )
                .order_by(AccessToken.created_at.desc())
                .limit(1)
            )
        ).one_or_none()
    if row is None:
        return TokenStatus(active=False, created_at=None, expires_at=None)
    return TokenStatus(active=True, created_at=row.created_at, expires_at=row.expires_at)


# --- Accounts


async def sign_up(engine: AsyncEngine, credentials: Credentials) -> UUID:
    password_hash = await asyncio.to_thread(_hasher.hash, credentials.password)
    try:
        async with engine.begin() as connection:
            user_id: UUID = (
                await connection.execute(
                    insert(User)
                    .values(email=credentials.email, password_hash=password_hash)
                    .returning(User.id)
                )
            ).scalar_one()
    except IntegrityError:
        # The unique index decides, so two sign-ups at once still make one account.
        raise _problem(
            ErrorCode.EMAIL_TAKEN,
            "An account with this email already exists.",
            "Log in instead.",
        ) from None
    return user_id


async def log_in(engine: AsyncEngine, credentials: Credentials) -> UUID:
    async with reading(engine) as connection:
        row = (
            await connection.execute(
                select(User.id, User.password_hash).where(User.email == credentials.email)
            )
        ).one_or_none()
    # An unknown email still costs one hash, so timing does not reveal which emails exist.
    stored = row.password_hash if row and row.password_hash else _decoy_hash()
    valid = await asyncio.to_thread(_verify, stored, credentials.password)
    if row is None or not valid:
        raise _problem(
            ErrorCode.INVALID_LOGIN,
            "The email or password is wrong.",
            "Check both and try again.",
        )
    return UUID(str(row.id))


async def _city_centre(connection: AsyncConnection, city: City) -> tuple[float, float]:
    row = (
        await connection.execute(select(CityRow.lat, CityRow.lng).where(CityRow.name == city))
    ).one()
    return row.lat, row.lng


async def create_eval_user(engine: AsyncEngine, profile: EvalProfile) -> str:
    """A fresh user every time, located at the centre of their city."""
    raw = _TOKEN_PREFIX + secrets.token_urlsafe(32)
    async with engine.begin() as connection:
        lat, lng = await _city_centre(connection, profile.city)
        user_id = (
            await connection.execute(insert(User).values(is_eval=True).returning(User.id))
        ).scalar_one()
        await connection.execute(
            insert(Profile).values(
                user_id=user_id,
                address=None,
                city=profile.city,
                lat=lat,
                lng=lng,
                diet=profile.diet,
                allergens=list(profile.allergens),
                default_budget=profile.budget,
            )
        )
        await _store_token(connection, user_id, TokenKind.EVAL, raw)
    return raw


def _profile_view(row: Any) -> ProfileView:
    return ProfileView(
        address=row.address,
        city=row.city,
        lat=row.lat,
        lng=row.lng,
        diet=row.diet,
        allergens=list(row.allergens),
        default_budget=row.default_budget,
    )


async def get_account(engine: AsyncEngine, user_id: UUID) -> AccountView:
    async with reading(engine) as connection:
        row = (
            await connection.execute(
                select(
                    User.email,
                    User.is_eval,
                    Profile.user_id.label("has_profile"),
                    Profile.address,
                    Profile.city,
                    Profile.lat,
                    Profile.lng,
                    Profile.diet,
                    Profile.allergens,
                    Profile.default_budget,
                )
                .outerjoin(Profile, Profile.user_id == User.id)
                .where(User.id == user_id)
            )
        ).one()
    profile = _profile_view(row) if row.has_profile else None
    return AccountView(email=row.email, is_eval=row.is_eval, profile=profile)


async def save_profile(engine: AsyncEngine, user_id: UUID, profile: ProfileInput) -> ProfileView:
    async with engine.begin() as connection:
        centre = await _city_centre(connection, profile.city)
        location = centre
        if profile.lat is not None and profile.lng is not None:
            location = (profile.lat, profile.lng)
            if distance_km(centre, location) > MAX_KM_FROM_CITY_CENTRE:
                raise _problem(
                    ErrorCode.OUT_OF_AREA,
                    f"That location is more than {MAX_KM_FROM_CITY_CENTRE} km from the centre "
                    f"of {profile.city}.",
                    "Choose a location in the city, or leave it out to use the city centre.",
                )
        values = {
            "address": profile.address.strip() if profile.address else None,
            "city": profile.city,
            "lat": location[0],
            "lng": location[1],
            "diet": profile.diet,
            "allergens": list(profile.allergens),
            "default_budget": profile.default_budget,
        }
        row = (
            await connection.execute(
                upsert(Profile)
                .values(user_id=user_id, **values)
                .on_conflict_do_update(index_elements=[Profile.user_id], set_=values)
                .returning(*Profile.__table__.columns)
            )
        ).one()
    return _profile_view(row)
