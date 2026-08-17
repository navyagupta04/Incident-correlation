"""Add processed_at column to icre.alerts.

Revision ID: 20260321_03
Revises: 20260321_02
Create Date: 2026-03-21 00:20:00
"""

from alembic import op


revision = "20260321_03"
down_revision = "20260321_02"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "mssql":
        return

    op.execute(
        """
        IF OBJECT_ID('icre.alerts', 'U') IS NOT NULL
           AND COL_LENGTH('icre.alerts', 'processed_at') IS NULL
        BEGIN
            ALTER TABLE icre.alerts
            ADD processed_at DATETIME2(0) NULL
        END
        """
    )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "mssql":
        return

    op.execute(
        """
        IF OBJECT_ID('icre.alerts', 'U') IS NOT NULL
           AND COL_LENGTH('icre.alerts', 'processed_at') IS NOT NULL
        BEGIN
            ALTER TABLE icre.alerts
            DROP COLUMN processed_at
        END
        """
    )
