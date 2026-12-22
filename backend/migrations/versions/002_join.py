from alembic import op

revision = "002"
down_revision = "001"


def upgrade():
    for column in (
        "action TEXT NOT NULL DEFAULT 'film'",
        "target BLOB",
        "expires INTEGER",
        "decision TEXT",
        "decided INTEGER",
    ):
        op.execute("ALTER TABLE tasks ADD COLUMN " + column)
