"""Add permanent numeric_alert_id to icre.alerts.

Revision ID: 20260323_01
Revises: 20260321_03
Create Date: 2026-03-23 00:00:00
"""

from alembic import op


revision = "20260323_01"
down_revision = "20260321_03"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "mssql":
        return

    op.execute(
        """
        IF OBJECT_ID('icre.alerts', 'U') IS NOT NULL
           AND COL_LENGTH('icre.alerts', 'numeric_alert_id') IS NULL
        BEGIN
            ALTER TABLE icre.alerts
            ADD numeric_alert_id BIGINT IDENTITY(1,1) NOT NULL
        END
        """
    )

    op.execute(
        """
        IF OBJECT_ID('icre.alerts', 'U') IS NOT NULL
           AND NOT EXISTS (
               SELECT 1
               FROM sys.key_constraints
               WHERE [name] = 'uq_icre_alerts_numeric_alert_id'
                 AND parent_object_id = OBJECT_ID('icre.alerts')
                 AND [type] = 'UQ'
           )
        BEGIN
            ALTER TABLE icre.alerts
            ADD CONSTRAINT uq_icre_alerts_numeric_alert_id UNIQUE (numeric_alert_id)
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
           AND EXISTS (
               SELECT 1
               FROM sys.key_constraints
               WHERE [name] = 'uq_icre_alerts_numeric_alert_id'
                 AND parent_object_id = OBJECT_ID('icre.alerts')
                 AND [type] = 'UQ'
           )
        BEGIN
            ALTER TABLE icre.alerts
            DROP CONSTRAINT uq_icre_alerts_numeric_alert_id
        END
        """
    )

    op.execute(
        """
        IF OBJECT_ID('icre.alerts', 'U') IS NOT NULL
           AND COL_LENGTH('icre.alerts', 'numeric_alert_id') IS NOT NULL
        BEGIN
            ALTER TABLE icre.alerts
            DROP COLUMN numeric_alert_id
        END
        """
    )
