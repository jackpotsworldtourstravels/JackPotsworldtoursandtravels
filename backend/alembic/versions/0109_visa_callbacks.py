"""visa_callbacks — "Talk to a visa expert" call-back requests.

The Visa page's "Talk to an expert" popup collects a country, a full name and
a mobile number. Staff see the requests in Admin → Visa Management → Visa
Support, call the customer back and record the outcome.

Creates:
  * visa_callbacks        one row per request (reference JPW-VSUP-YYMMDD-NNNN)
  * visa_callback_events  its history: received, status changes, call notes, assignment

Purely additive. The downgrade drops both tables (and every request with them).
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0109_visa_callbacks"
down_revision: Union[str, None] = "0108_insurance_plans"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_TS = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.create_table(
        "visa_callbacks",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("reference", sa.String(24), nullable=False, unique=True),
        sa.Column("destination_slug", sa.String(40),
                  sa.ForeignKey("visa_destinations.slug", ondelete="SET NULL")),
        sa.Column("country_name", sa.String(80), nullable=False),
        sa.Column("full_name", sa.String(100), nullable=False),
        sa.Column("mobile", sa.String(20), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default=sa.text("'new'")),
        sa.Column("source", sa.String(30), nullable=False, server_default=sa.text("'talk_to_expert'")),
        sa.Column("assigned_admin_id", sa.BigInteger(),
                  sa.ForeignKey("users.user_id", ondelete="SET NULL")),
        sa.Column("created_at", _TS, nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", _TS, nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("status IN ('new','contacted','not_reachable','resolved')",
                           name="ck_visa_callbacks_status"),
    )
    op.create_index("ix_visa_callbacks_status_created", "visa_callbacks", ["status", "created_at"])

    op.create_table(
        "visa_callback_events",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("callback_id", sa.BigInteger(),
                  sa.ForeignKey("visa_callbacks.id", ondelete="CASCADE"), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("note", sa.Text(), nullable=False, server_default=sa.text("''")),
        sa.Column("actor_user_id", sa.BigInteger(),
                  sa.ForeignKey("users.user_id", ondelete="SET NULL")),
        sa.Column("actor_label", sa.String(100), nullable=False),
        sa.Column("created_at", _TS, nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("kind IN ('created','status','note','assign')",
                           name="ck_visa_callback_events_kind"),
    )
    op.create_index("ix_visa_callback_events_callback", "visa_callback_events", ["callback_id"])


def downgrade() -> None:
    op.drop_table("visa_callback_events")
    op.drop_table("visa_callbacks")
