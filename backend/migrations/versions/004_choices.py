from alembic import op

revision = "004"
down_revision = "003"


def upgrade():
    for column in (
        "parent TEXT",
        "film TEXT",
        "choices TEXT",
        "received INTEGER",
        "sample INTEGER NOT NULL DEFAULT 0",
    ):
        op.execute("ALTER TABLE tasks ADD COLUMN " + column)
    # Earlier smoke runs had short-lived synthetic devices. A paired device
    # always receives a seven-day session before it can submit anything.
    op.execute("""UPDATE tasks SET sample=1 WHERE owner_id IN
        (SELECT owner_id FROM devices WHERE expires-created<604800)""")
    op.execute("""CREATE TABLE task_events(
        task_id TEXT NOT NULL, state TEXT NOT NULL, stamp INTEGER NOT NULL)""")
    op.execute("CREATE INDEX task_events_task ON task_events(task_id)")
    op.execute("INSERT INTO task_events SELECT id, state, updated FROM tasks")
    for event in ("INSERT", "UPDATE OF state"):
        op.execute(f"""CREATE TRIGGER task_{event.split()[0]} AFTER {event} ON tasks
            BEGIN INSERT INTO task_events VALUES(NEW.id, NEW.state, CAST(strftime('%s','now') AS INTEGER)); END""")
    op.execute("""CREATE TRIGGER task_delete AFTER DELETE ON tasks
        BEGIN DELETE FROM task_events WHERE task_id=OLD.id; END""")
