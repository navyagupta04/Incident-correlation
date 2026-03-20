"""Add incident integrity constraints.

Revision ID: 20260305_01
Revises:
Create Date: 2026-03-05 00:00:00
"""

from alembic import op


# revision identifiers, used by Alembic.
revision = "20260305_01"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "mssql":
        return

    op.execute(
        """
        IF NOT EXISTS (
            SELECT 1
            FROM sys.key_constraints
            WHERE [name] = 'pk_incident'
              AND parent_object_id = OBJECT_ID('icre.incident')
              AND [type] = 'PK'
        )
        AND NOT EXISTS (SELECT 1 FROM icre.incident WHERE id IS NULL)
        AND NOT EXISTS (
            SELECT id
            FROM icre.incident
            GROUP BY id
            HAVING COUNT(*) > 1
        )
        BEGIN
            ALTER TABLE icre.incident
            ADD CONSTRAINT pk_incident PRIMARY KEY (id)
        END
        """
    )

    op.execute(
        """
        IF NOT EXISTS (
            SELECT 1
            FROM sys.key_constraints
            WHERE [name] = 'uq_incident_alert_map_incident_alert'
              AND parent_object_id = OBJECT_ID('icre.incident_alert_map')
              AND [type] = 'UQ'
        )
        AND NOT EXISTS (
            SELECT incident_id, alert_id
            FROM icre.incident_alert_map
            GROUP BY incident_id, alert_id
            HAVING COUNT(*) > 1
        )
        BEGIN
            ALTER TABLE icre.incident_alert_map
            ADD CONSTRAINT uq_incident_alert_map_incident_alert UNIQUE (incident_id, alert_id)
        END
        """
    )

    op.execute(
        """
        IF NOT EXISTS (
            SELECT 1
            FROM sys.key_constraints
            WHERE [name] = 'uq_incident_alert_map_alert_id'
              AND parent_object_id = OBJECT_ID('icre.incident_alert_map')
              AND [type] = 'UQ'
        )
        AND NOT EXISTS (
            SELECT alert_id
            FROM icre.incident_alert_map
            GROUP BY alert_id
            HAVING COUNT(*) > 1
        )
        BEGIN
            ALTER TABLE icre.incident_alert_map
            ADD CONSTRAINT uq_incident_alert_map_alert_id UNIQUE (alert_id)
        END
        """
    )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "mssql":
        return

    op.execute(
        """
        IF EXISTS (
            SELECT 1
            FROM sys.key_constraints
            WHERE [name] = 'uq_incident_alert_map_alert_id'
              AND parent_object_id = OBJECT_ID('icre.incident_alert_map')
              AND [type] = 'UQ'
        )
        BEGIN
            ALTER TABLE icre.incident_alert_map
            DROP CONSTRAINT uq_incident_alert_map_alert_id
        END
        """
    )

    op.execute(
        """
        IF EXISTS (
            SELECT 1
            FROM sys.key_constraints
            WHERE [name] = 'uq_incident_alert_map_incident_alert'
              AND parent_object_id = OBJECT_ID('icre.incident_alert_map')
              AND [type] = 'UQ'
        )
        BEGIN
            ALTER TABLE icre.incident_alert_map
            DROP CONSTRAINT uq_incident_alert_map_incident_alert
        END
        """
    )

    op.execute(
        """
        IF EXISTS (
            SELECT 1
            FROM sys.key_constraints
            WHERE [name] = 'pk_incident'
              AND parent_object_id = OBJECT_ID('icre.incident')
              AND [type] = 'PK'
        )
        BEGIN
            ALTER TABLE icre.incident
            DROP CONSTRAINT pk_incident
        END
        """
    )
