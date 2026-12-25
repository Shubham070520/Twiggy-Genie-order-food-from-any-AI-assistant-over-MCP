"""The user's saved profile, combined with what they said in chat and any group order guests."""

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import case, func, select, text
from sqlalchemy.ext.asyncio import AsyncConnection

from twiggy.db.models import Cart, GroupMember, GroupOrder, Profile
from twiggy.domain.errors import DomainError, profile_required
from twiggy.domain.eta import Point
from twiggy.domain.guardrails import Constraints, StatedConstraints
from twiggy.domain.types import City, Diet

# Other MCP clients never tell us when a conversation ends, so stated constraints lapse.
_LAPSE_AFTER = text("interval '24 hours'")


@dataclass(frozen=True)
class Shopper:
    city: City
    location: Point
    address: str
    diet: Diet
    allergens: tuple[str, ...]
    budget: int | None
    stated: StatedConstraints
    # Kept apart from `stated`, which is saved on the cart and would outlive the group.
    guests: tuple[StatedConstraints, ...] = ()

    @property
    def constraints(self) -> Constraints:
        return self.constraints_with(self.stated)

    def constraints_with(self, stated: StatedConstraints) -> Constraints:
        return Constraints.combine(self.diet, self.allergens, self.budget, stated, self.guests)


async def load_shopper(connection: AsyncConnection, user_id: UUID) -> Shopper:
    lapsed = Cart.updated_at <= func.clock_timestamp() - _LAPSE_AFTER
    # In the same query, because this runs before almost everything and a round trip is slow.
    guests = (
        select(
            func.jsonb_agg(
                func.jsonb_build_object(
                    "diet", GroupMember.diet, "allergens", func.to_jsonb(GroupMember.allergens)
                )
            )
        )
        .join(GroupOrder, GroupOrder.id == GroupMember.group_id)
        .where(GroupOrder.host_id == user_id, GroupOrder.ended_at.is_(None))
        .scalar_subquery()
    )
    row = (
        await connection.execute(
            select(
                Profile.address,
                Profile.city,
                Profile.lat,
                Profile.lng,
                Profile.diet,
                Profile.allergens,
                Profile.default_budget,
                case((lapsed, None), else_=Cart.constraints).label("stated"),
                guests.label("guests"),
            )
            .outerjoin(Cart, Cart.user_id == Profile.user_id)
            .where(Profile.user_id == user_id)
        )
    ).one_or_none()
    if row is None:
        raise DomainError(profile_required())
    return Shopper(
        city=row.city,
        location=(row.lat, row.lng),
        # Shown in every preview, so nobody is surprised by where the food goes.
        address=row.address or f"{row.city} city centre (no street address saved)",
        diet=row.diet,
        allergens=tuple(row.allergens),
        budget=row.default_budget,
        stated=StatedConstraints.model_validate(row.stated or {}),
        guests=tuple(StatedConstraints.model_validate(guest) for guest in row.guests or ()),
    )
