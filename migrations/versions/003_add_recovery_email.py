"""Add recovery_email column to users

Revision ID: 003_add_recovery_email
Revises: 002_add_otp_codes
Create Date: 2026-12-06
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "003_add_recovery_email"
down_revision: Union[str, None] = "002_add_otp_codes"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("users", sa.Column("recovery_email", sa.String(191), nullable=True))
    op.create_index("ix_users_recovery_email", "users", ["recovery_email"])


def downgrade() -> None:
    op.drop_index("ix_users_recovery_email", table_name="users")
    op.drop_column("users", "recovery_email")
