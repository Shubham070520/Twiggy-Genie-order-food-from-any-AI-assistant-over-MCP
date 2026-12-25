"""create group orders"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "8d4f6a1b3c52"
down_revision = "5b1e8c2f9a47"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "group_orders",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("host_id", sa.Uuid(), nullable=False),
        sa.Column(
            "token",
            sa.Text(),
            nullable=False,
            comment="Kept readable so the host can copy the link again. It expires, and it cannot order.",
        ),
        sa.Column("host_name", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ordered", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.ForeignKeyConstraint(
            ["host_id"], ["users.id"], name=op.f("fk_group_orders_host_id"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_group_orders")),
        sa.UniqueConstraint("token", name=op.f("uq_group_orders_token")),
    )
    op.create_index(
        "ix_group_orders_open_host_id",
        "group_orders",
        ["host_id"],
        unique=True,
        postgresql_where=sa.text("ended_at is null"),
    )
    op.create_table(
        "group_members",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("group_id", sa.Uuid(), nullable=False),
        sa.Column("key_hash", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column(
            "diet",
            sa.Enum(
                "veg",
                "jain",
                "eggetarian",
                "nonveg",
                name="diet",
                native_enum=False,
                create_constraint=True,
                length=32,
            ),
            nullable=False,
        ),
        sa.Column("allergens", postgresql.ARRAY(sa.Text()), nullable=False),
        sa.Column(
            "joined_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.ForeignKeyConstraint(
            ["group_id"],
            ["group_orders.id"],
            name=op.f("fk_group_members_group_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_group_members")),
        sa.UniqueConstraint(
            "group_id", "key_hash", name=op.f("uq_group_members_group_id_key_hash")
        ),
    )
    op.create_table(
        "group_items",
        sa.Column("cart_id", sa.Uuid(), nullable=False),
        sa.Column("dish_id", sa.Text(), nullable=False),
        sa.Column("member_id", sa.Uuid(), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.CheckConstraint("quantity between 1 and 50", name=op.f("ck_group_items_quantity")),
        sa.ForeignKeyConstraint(
            ["cart_id", "dish_id"],
            ["cart_items.cart_id", "cart_items.dish_id"],
            name=op.f("fk_group_items_cart_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["member_id"],
            ["group_members.id"],
            name=op.f("fk_group_items_member_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("cart_id", "dish_id", "member_id", name=op.f("pk_group_items")),
    )


def downgrade() -> None:
    op.drop_table("group_items")
    op.drop_table("group_members")
    op.drop_index("ix_group_orders_open_host_id", table_name="group_orders")
    op.drop_table("group_orders")
