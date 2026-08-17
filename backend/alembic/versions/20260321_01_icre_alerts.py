"""Create icre.alerts table for canonical ingest records.

Revision ID: 20260321_01
Revises: 20260305_02
Create Date: 2026-03-21 00:00:00
"""

from alembic import op


revision = "20260321_01"
down_revision = "20260305_02"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "mssql":
        return

    op.execute(
        """
        IF NOT EXISTS (SELECT 1 FROM sys.schemas WHERE name = 'icre')
        BEGIN
            EXEC('CREATE SCHEMA icre')
        END
        """
    )

    op.execute(
        """
        IF OBJECT_ID('icre.alerts', 'U') IS NULL
        BEGIN
            CREATE TABLE icre.alerts (
                id VARCHAR(36) NOT NULL,
                source_type VARCHAR(20) NOT NULL,
                event_type VARCHAR(50) NOT NULL,
                [timestamp] DATETIME2(0) NOT NULL,
                location_id VARCHAR(50) NULL,
                zone_id VARCHAR(50) NULL,
                zone_name VARCHAR(100) NULL,
                severity VARCHAR(20) NOT NULL,
                device_id VARCHAR(50) NULL,
                site_code VARCHAR(50) NULL,
                geo_lat FLOAT NULL,
                geo_lng FLOAT NULL,
                payload NVARCHAR(MAX) NULL,
                created_at DATETIME2(0) NOT NULL
                    CONSTRAINT df_icre_alerts_created_at DEFAULT (SYSUTCDATETIME()),
                CONSTRAINT pk_icre_alerts PRIMARY KEY (id)
            )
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
        BEGIN
            DROP TABLE icre.alerts
        END
        """
    )
