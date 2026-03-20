"""Add alert quarantine table for rejected alerts.

Revision ID: 20260305_02
Revises: 20260305_01
Create Date: 2026-03-05 00:10:00
"""

from alembic import op


# revision identifiers, used by Alembic.
revision = "20260305_02"
down_revision = "20260305_01"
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
        IF OBJECT_ID('icre.alert_quarantine', 'U') IS NULL
        BEGIN
            CREATE TABLE icre.alert_quarantine (
                id INT IDENTITY(1,1) NOT NULL,
                alert_id INT NOT NULL,
                reason VARCHAR(64) NOT NULL,
                details NVARCHAR(MAX) NULL,
                quarantined_at DATETIME2(0) NOT NULL
                    CONSTRAINT df_alert_quarantine_quarantined_at DEFAULT (SYSUTCDATETIME()),
                CONSTRAINT pk_alert_quarantine PRIMARY KEY (id),
                CONSTRAINT uq_alert_quarantine_alert_id UNIQUE (alert_id)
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
        IF OBJECT_ID('icre.alert_quarantine', 'U') IS NOT NULL
        BEGIN
            DROP TABLE icre.alert_quarantine
        END
        """
    )
