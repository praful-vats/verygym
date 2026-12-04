from pathlib import Path

from alembic import op

revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(Path(__file__).with_name("0001_schema.sql").read_text(encoding="utf-8"))


def downgrade() -> None:
    raise RuntimeError("Keep historical evidence by restoring a pre-migration backup")
