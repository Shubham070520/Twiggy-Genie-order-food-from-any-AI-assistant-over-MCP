"""save order times"""

import sqlalchemy as sa
from alembic import op

revision = "96c225c076f5"
down_revision = "37d1bdd749c3"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("orders", sa.Column("prep_minutes", sa.Integer(), nullable=False))
    op.add_column("orders", sa.Column("travel_minutes", sa.Integer(), nullable=False))
    op.create_check_constraint(op.f("ck_orders_prep_minutes"), "orders", "prep_minutes > 0")
    op.create_check_constraint(op.f("ck_orders_travel_minutes"), "orders", "travel_minutes >= 0")


def downgrade() -> None:
    op.drop_column("orders", "travel_minutes")
    op.drop_column("orders", "prep_minutes")
