from alembic import op

revision = "001"
down_revision = None


def upgrade():
    op.execute("""CREATE TABLE devices(
      id TEXT PRIMARY KEY, owner_id TEXT NOT NULL, digest TEXT UNIQUE NOT NULL,
      state TEXT NOT NULL CHECK(state IN ('pending','active','revoked')),
      created INTEGER NOT NULL, expires INTEGER NOT NULL)""")
    op.execute("""CREATE TABLE tasks(
      id TEXT PRIMARY KEY, owner_id TEXT NOT NULL, ref TEXT NOT NULL,
      state TEXT NOT NULL, detail TEXT NOT NULL, title TEXT NOT NULL DEFAULT '',
      created INTEGER NOT NULL, updated INTEGER NOT NULL, UNIQUE(owner_id,ref))""")
    op.execute("""CREATE TABLE ledger(
      id TEXT PRIMARY KEY, owner_id TEXT NOT NULL, month TEXT NOT NULL,
      micros INTEGER NOT NULL, settled INTEGER NOT NULL DEFAULT 0)""")
