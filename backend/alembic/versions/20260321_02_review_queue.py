"""Create icre.review_queue table.

Revision ID: 20260321_02
Revises: 20260321_01
Create Date: 2026-03-21 00:10:00
"""

from alembic import op


revision = "20260321_02"
down_revision = "20260321_01"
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
        IF OBJECT_ID('icre.review_queue', 'U') IS NULL
        BEGIN
            CREATE TABLE icre.review_queue (
                id INT IDENTITY(1,1) NOT NULL,
                alert_id VARCHAR(64) NOT NULL,
                candidate_incident_id VARCHAR(36) NULL,
                score FLOAT NOT NULL,
                explanation NVARCHAR(MAX) NULL,
                status VARCHAR(20) NOT NULL
                    CONSTRAINT df_review_queue_status DEFAULT ('PENDING'),
                created_at DATETIME2(0) NOT NULL
                    CONSTRAINT df_review_queue_created_at DEFAULT (SYSUTCDATETIME()),
                resolved_at DATETIME2(0) NULL,
                operator_id VARCHAR(50) NULL,
                CONSTRAINT pk_review_queue PRIMARY KEY (id)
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
        IF OBJECT_ID('icre.review_queue', 'U') IS NOT NULL
        BEGIN
            DROP TABLE icre.review_queue
        END
        """
    )
