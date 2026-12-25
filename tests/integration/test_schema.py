from collections.abc import Callable
from uuid import UUID

import pytest
from sqlalchemy import Connection, delete, func, insert, inspect, select, update
from sqlalchemy.exc import IntegrityError

from twiggy.db import migrate
from twiggy.db.dataset import Catalogue, load_catalogue
from twiggy.db.models import (
    AccessToken,
    Base,
    Cart,
    CartItem,
    CityRow,
    Confirmation,
    Conversation,
    Dish,
    GroupItem,
    GroupMember,
    GroupOrder,
    Message,
    Order,
    OrderEvent,
    OrderItem,
    Profile,
    Restaurant,
    User,
)
from twiggy.db.seed import seed

OWNED = [
    Profile, AccessToken, Cart, CartItem, Confirmation, Order, OrderItem, OrderEvent,
    Conversation, Message, GroupOrder, GroupMember, GroupItem,
]  # fmt: skip


@pytest.fixture(scope="module")
def catalogue() -> Catalogue:
    return load_catalogue()


def count(connection: Connection, model: type[Base]) -> int:
    return connection.execute(select(func.count()).select_from(model)).scalar_one()


def add_customer(connection: Connection, email: str = "a@example.com") -> tuple[UUID, UUID, UUID]:
    """A user with one row in every table they can own."""
    soon = func.now() + func.make_interval(0, 0, 0, 1)
    user_id = connection.execute(
        insert(User).values(email=email, password_hash="x").returning(User.id)
    ).scalar_one()
    connection.execute(
        insert(Profile).values(
            user_id=user_id, city="Bengaluru", lat=12.9, lng=77.6, diet="veg", allergens=["fish"]
        )
    )
    connection.execute(
        insert(AccessToken).values(token_hash=email, user_id=user_id, kind="web", expires_at=soon)
    )
    cart_id = connection.execute(
        insert(Cart).values(user_id=user_id, restaurant_id="R001").returning(Cart.id)
    ).scalar_one()
    connection.execute(insert(CartItem).values(cart_id=cart_id, dish_id="D0001", quantity=2))
    group_id = connection.execute(
        insert(GroupOrder)
        .values(host_id=user_id, token=email, host_name="A", expires_at=soon)
        .returning(GroupOrder.id)
    ).scalar_one()
    member_id = connection.execute(
        insert(GroupMember)
        .values(group_id=group_id, key_hash="k", name="B", diet="veg", allergens=[])
        .returning(GroupMember.id)
    ).scalar_one()
    connection.execute(
        insert(GroupItem).values(cart_id=cart_id, dish_id="D0001", member_id=member_id, quantity=1)
    )
    connection.execute(
        insert(Confirmation).values(
            id=f"c-{email}", user_id=user_id, cart_hash="h", total=686, stage=1, expires_at=soon
        )
    )
    order_id = connection.execute(
        insert(Order)
        .values(
            user_id=user_id, restaurant_id="R001", confirmation_id=f"c-{email}", status="PLACED",
            total=686, address="1 MG Road",
            prep_minutes=10,
            travel_minutes=5, lat=12.9, lng=77.6,
        )
        .returning(Order.id)
    ).scalar_one()  # fmt: skip
    connection.execute(
        insert(OrderItem).values(
            order_id=order_id, dish_id="D0001", name="Dosa", unit_price=343, quantity=2
        )
    )
    connection.execute(insert(OrderEvent).values(order_id=order_id, status="PLACED"))
    conversation_id = connection.execute(
        insert(Conversation)
        .values(user_id=user_id, pending_confirmation_id=f"c-{email}")
        .returning(Conversation.id)
    ).scalar_one()
    connection.execute(
        insert(Message).values(conversation_id=conversation_id, role="user", content="hi")
    )
    return user_id, cart_id, order_id


# --- Migrations


def test_migrations_match_the_models(connection: Connection) -> None:
    migrate.check(connection)


def test_migrations_can_be_undone_and_repeated(connection: Connection) -> None:
    migrate.downgrade(connection)
    assert inspect(connection).get_table_names() == ["alembic_version"]
    migrate.upgrade(connection)
    migrate.upgrade(connection)
    assert len(inspect(connection).get_table_names()) == len(Base.metadata.tables) + 1


def test_planned_indexes_exist(connection: Connection) -> None:
    def indexed(table: str) -> set[str]:
        return {str(index["name"]) for index in inspect(connection).get_indexes(table)}

    assert "ix_restaurants_city" in indexed("restaurants")
    assert "ix_dishes_restaurant_id" in indexed("dishes")
    assert "ix_orders_next_transition_at" in indexed("orders")
    assert inspect(connection).get_pk_constraint("access_tokens")["constrained_columns"] == [
        "token_hash"
    ]


# --- Seeding


def test_the_database_matches_the_dataset(connection: Connection, catalogue: Catalogue) -> None:
    seed(connection, catalogue)
    restaurants = connection.execute(select(Restaurant.__table__).order_by(Restaurant.id))
    dishes = connection.execute(select(Dish.__table__).order_by(Dish.id))
    assert [dict(row) for row in restaurants.mappings()] == [
        row.model_dump() for row in sorted(catalogue.restaurants, key=lambda row: row.id)
    ]
    assert [dict(row) for row in dishes.mappings()] == [
        row.model_dump() for row in sorted(catalogue.dishes, key=lambda row: row.id)
    ]
    assert count(connection, CityRow) == 6


def test_dat_06_and_07_seeding_again_updates_only_the_catalogue(
    connection: Connection, catalogue: Catalogue
) -> None:
    seed(connection, catalogue)
    _, cart_id, order_id = add_customer(connection)
    connection.execute(update(Dish).where(Dish.id == "D0001").values(price=1, name="Changed"))
    before = {model: count(connection, model) for model in [*OWNED, User, Restaurant, Dish]}

    seed(connection, catalogue)

    after = {model: count(connection, model) for model in before}
    assert after == before
    assert all(after.values())
    price_in_cart = select(Dish.price).join(CartItem).where(CartItem.cart_id == cart_id)
    assert connection.execute(price_in_cart).scalar_one() == 343
    price_ordered = select(OrderItem.unit_price).where(OrderItem.order_id == order_id)
    assert connection.execute(price_ordered).scalar_one() == 343


def test_dat_05_a_failed_seed_leaves_nothing_behind(
    connection: Connection, catalogue: Catalogue
) -> None:
    bad_dish = catalogue.dishes[-1].model_copy(update={"price": 0})
    broken = Catalogue(catalogue.restaurants, [*catalogue.dishes[:-1], bad_dish])
    with pytest.raises(IntegrityError), connection.begin_nested():
        seed(connection, broken)
    assert count(connection, Restaurant) == 0
    assert count(connection, Dish) == 0


# --- Rules the database enforces by itself


def test_deleting_a_user_removes_only_what_they_own(
    connection: Connection, catalogue: Catalogue
) -> None:
    seed(connection, catalogue)
    user_id, *_ = add_customer(connection)
    add_customer(connection, "b@example.com")
    connection.execute(delete(User).where(User.id == user_id))
    assert {model: count(connection, model) for model in OWNED} == dict.fromkeys(OWNED, 1)
    assert count(connection, Dish) == 3000


Break = Callable[[Connection, UUID, UUID, UUID], object]


@pytest.mark.parametrize(
    ("constraint", "action"),
    [
        ("uq_carts_user_id", lambda c, user, _cart, _order: c.execute(
            insert(Cart).values(user_id=user))),
        ("pk_cart_items", lambda c, _user, cart, _order: c.execute(
            insert(CartItem).values(cart_id=cart, dish_id="D0001", quantity=1))),
        ("ck_cart_items_quantity", lambda c, _user, _cart, _order: c.execute(
            update(CartItem).values(quantity=0))),
        ("ck_cart_items_quantity", lambda c, _user, _cart, _order: c.execute(
            update(CartItem).values(quantity=51))),
        ("uq_orders_confirmation_id", lambda c, user, _cart, _order: c.execute(
            insert(Order).values(
                user_id=user, restaurant_id="R001", confirmation_id="c-a@example.com",
                status="PLACED", total=1, address="x",
                    prep_minutes=1,
                    travel_minutes=1, lat=1, lng=1))),
        ("uq_order_events_order_id_status", lambda c, _user, _cart, order: c.execute(
            insert(OrderEvent).values(order_id=order, status="PLACED"))),
        ("uq_users_email", lambda c, _user, _cart, _order: c.execute(
            insert(User).values(email="a@example.com", password_hash="x"))),
        ("ck_users_email_lowercase", lambda c, _user, _cart, _order: c.execute(
            insert(User).values(email="A@example.com", password_hash="x"))),
        ("ck_users_can_log_in", lambda c, _user, _cart, _order: c.execute(
            insert(User).values(email="c@example.com"))),
        ("ck_profiles_default_budget", lambda c, _user, _cart, _order: c.execute(
            update(Profile).values(default_budget=0))),
        ("ix_group_orders_open_host_id", lambda c, user, _cart, _order: c.execute(
            insert(GroupOrder).values(
                host_id=user, token="t", host_name="A", expires_at=func.now()))),
        ("ck_dishes_allergens", lambda c, _user, _cart, _order: c.execute(
            update(Dish).where(Dish.id == "D0001").values(allergens=["fish"]))),
    ],
)  # fmt: skip
def test_bad_rows_are_refused(
    connection: Connection, catalogue: Catalogue, constraint: str, action: Break
) -> None:
    seed(connection, catalogue)
    customer = add_customer(connection)
    with pytest.raises(IntegrityError, match=constraint):
        action(connection, *customer)


def test_unknown_values_are_refused_by_postgres_too(
    connection: Connection, catalogue: Catalogue
) -> None:
    seed(connection, catalogue)
    add_customer(connection)
    for statement, constraint in [
        ("update profiles set diet = 'vegan'", "ck_profiles_diet"),
        ("update orders set status = 'LOST'", "ck_orders_status"),
        ("update dishes set veg_type = 'fish'", "ck_dishes_veg_type"),
    ]:
        with pytest.raises(IntegrityError, match=constraint), connection.begin_nested():
            connection.exec_driver_sql(statement)
