import hashlib
import re
import secrets
import sqlite3
import time
import unicodedata
from pathlib import Path

import click
from flask import current_app, g
from flask.cli import with_appcontext


def directory():
    # The original queue file also holds the clinic and account directory.
    if "directory" not in g:
        g.directory = connect(current_app.config["DATABASE"])
    return g.directory


def connect(path, *, existing=False):
    if existing:
        path = Path(path).resolve().as_uri() + "?mode=rw"
    connection = sqlite3.connect(path, timeout=5, uri=existing)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def clinic_path(key):
    if not re.fullmatch("[0-9a-f]{16}", key):
        raise ValueError("Invalid clinic key.")
    return Path(current_app.config["DATABASE"]).with_name(f"clinic-{key}.sqlite3")


def get_db():
    key = g.get("clinic_key", "")
    if not key:
        return directory()
    if "db" not in g:
        # A missing file must never silently start a new queue.
        g.db = connect(clinic_path(key), existing=True)
    return g.db


def close_db(error=None):
    if "db" in g:
        g.pop("db").close()
    if "directory" in g:
        g.pop("directory").close()


def ensure_schema():
    db = directory()
    _ensure_queue(db)
    with db, current_app.open_resource("directory.sql", mode="r") as schema:
        db.executescript("BEGIN IMMEDIATE;\n" + schema.read())
    for key, in db.execute("SELECT key FROM clinics WHERE key != ''"):
        connection = connect(clinic_path(key), existing=True)
        try:
            _ensure_queue(connection)
        finally:
            connection.close()


def create_clinic(key, name):
    db = directory()
    path = clinic_path(key)
    with db:
        db.execute("INSERT INTO clinics (key, name) VALUES (?, ?)", (key, name))
        path.touch(mode=0o600, exist_ok=False)
        connection = connect(path, existing=True)
        try:
            _ensure_queue(connection)
        finally:
            connection.close()


def _ensure_queue(db):
    # Upgrade both the two- and eight-language schemas. Rename both sides
    # of the foreign key so pending deliveries survive the migration.
    version = db.execute("PRAGMA user_version").fetchone()[0]
    if version > 3:
        raise RuntimeError("This database requires a newer version of QPro.")
    upgrade_push = version < 2 and db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='push_subscriptions'"
    ).fetchone()
    migrate = """
        DROP INDEX IF EXISTS push_expiry;
        ALTER TABLE push_subscriptions RENAME TO old_subscriptions;
        ALTER TABLE pending_alerts RENAME TO old_alerts;
    """ if upgrade_push else ""
    columns = {row["name"] for row in db.execute("PRAGMA table_info(tickets)")}
    rebuild = columns and "run" not in columns
    if rebuild:
        # Replace the global UNIQUE(number) constraint without changing any
        # ticket IDs referenced by calls, subscriptions or private links.
        migrate += """
            CREATE TEMP TABLE old_tickets AS SELECT * FROM tickets;
            DROP TABLE tickets;
        """
        db.execute("PRAGMA foreign_keys = OFF")
    try:
        _install_schema(db, migrate, upgrade_push, rebuild, columns)
    finally:
        if rebuild:
            db.execute("PRAGMA foreign_keys = ON")


def _install_schema(db, migrate, upgrade_push, rebuild, columns):
    with db, current_app.open_resource("schema.sql", mode="r") as schema:
        db.executescript("BEGIN IMMEDIATE;\n" + migrate + schema.read())
        if rebuild:
            category = "category" if "category" in columns else "'Normal'"
            db.execute(f"""INSERT INTO tickets
                (id, number, category, token_hash, status, issued_at, updated_at, expires_at)
                SELECT id, number, {category}, token_hash, status, issued_at, updated_at, expires_at
                FROM old_tickets""")
            db.execute("DROP TABLE old_tickets")
        if upgrade_push:
            db.execute("INSERT INTO push_subscriptions SELECT * FROM old_subscriptions")
            db.execute("INSERT INTO pending_alerts SELECT * FROM old_alerts")
            db.execute("DROP TABLE old_alerts")
            db.execute("DROP TABLE old_subscriptions")
        if "category" not in {row["name"] for row in db.execute("PRAGMA table_info(counters)")}:
            db.execute("ALTER TABLE counters ADD COLUMN category TEXT NOT NULL DEFAULT 'Normal'")
        db.execute("""CREATE INDEX IF NOT EXISTS waiting_by_category
                      ON tickets(category, id) WHERE status = 'waiting'""")
        if rebuild and db.execute("PRAGMA foreign_key_check").fetchone():
            raise RuntimeError("Could not preserve ticket references.")
        db.execute("PRAGMA user_version = 3")
        # Upgrade the original ID-only table without rewriting foreign keys.
        if "slot" not in {row["name"] for row in db.execute("PRAGMA table_info(counters)")}:
            db.execute("ALTER TABLE counters ADD COLUMN slot INTEGER CHECK (slot > 0)")
            db.execute("ALTER TABLE counters ADD COLUMN name TEXT")
            db.execute("UPDATE counters SET slot = id")
            db.execute("CREATE UNIQUE INDEX counter_slots ON counters(slot)")
        if not db.execute("SELECT 1 FROM counters LIMIT 1").fetchone():
            db.execute("INSERT INTO counters (slot) VALUES (1), (2)")


@click.command("init-db")
@with_appcontext
def init_db():
    """Create missing tables and counters without clearing the queue."""
    ensure_schema()
    click.echo("Queue ready. Sign in as staff with your configured password.")
    click.echo("The default local password is in instance/staff-password.txt.")


class QueueConflict(Exception):
    """A valid action that the current queue state prevents."""


def clean_label(value):
    name = " ".join(unicodedata.normalize("NFC", value).split())
    # Joiners belong in several Indic scripts, but cannot form a label alone.
    visible = name.replace("\u200c", "").replace("\u200d", "").strip()
    if not visible or len(name) > 32 or not visible.isprintable():
        raise ValueError("Enter a name of 1 to 32 visible characters.")
    return name


def counter_name(db, value, counter_id=None):
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError("Enter a counter name.")
    name = clean_label(value)
    # Numbered labels are generated in either language and must stay unambiguous.
    prefixes = [labels.get("Counter", "Counter")
                for labels in current_app.extensions["translations"].values()]
    if any(re.fullmatch(re.escape(prefix) + r"\s*\d+", name, re.IGNORECASE) for prefix in prefixes):
        raise ValueError("Use a different name or leave it blank for automatic numbering.")
    for row in db.execute("SELECT id, name FROM counters WHERE slot IS NOT NULL AND name IS NOT NULL"):
        if row["id"] != counter_id and row["name"].casefold() == name.casefold():
            raise QueueConflict("That counter name is already in use.")
    return name


def category_name(db, value):
    if not isinstance(value, str):
        raise ValueError("Enter a valid category.")
    label = clean_label(value)
    categories = ["Normal", "Homeo"]
    for messages in current_app.extensions["translations"].values():
        for preset in categories:
            if label.casefold() == messages.get(preset, preset).casefold():
                return preset
    categories.extend(row[0] for row in db.execute(
        "SELECT DISTINCT category FROM counters WHERE slot IS NOT NULL"
    ))
    return next((name for name in categories if name.casefold() == label.casefold()), label)


def add_counter(value, category="Normal"):
    with get_db() as db:
        db.execute("BEGIN IMMEDIATE")
        name = counter_name(db, value)
        category = category_name(db, category)
        slot = 1
        for row in db.execute("SELECT slot FROM counters WHERE slot IS NOT NULL ORDER BY slot"):
            if row["slot"] != slot:
                break
            slot += 1
        result = db.execute(
            "INSERT INTO counters (slot, name, category) VALUES (?, ?, ?)", (slot, name, category)
        )
    return {"id": result.lastrowid, "counter": slot, "name": name, "category": category}


def available_counter(db, counter_id):
    row = db.execute(
        """SELECT c.slot, c.name, c.category, a.id AS call_id FROM counters c
           LEFT JOIN calls a ON a.counter_id = c.id AND a.closed_at IS NULL
           WHERE c.id = ? AND c.slot IS NOT NULL""",
        (counter_id,),
    ).fetchone()
    if row is None:
        raise LookupError
    if row["call_id"] is not None:
        raise QueueConflict("This counter is busy. Close its ticket first.")
    return row


def change_counter(counter_id, data, *, remove):
    with get_db() as db:
        db.execute("BEGIN IMMEDIATE")
        row = available_counter(db, counter_id)
        if (data.get("previous", row["name"]) != row["name"]
                or data.get("previous_category", row["category"]) != row["category"]):
            raise QueueConflict("This counter changed. Reopen it and try again.")
        category = None if remove else category_name(db, data.get("category", row["category"]))
        if category != row["category"] and db.execute(
            """SELECT 1 FROM tickets WHERE status = 'waiting' AND category = ?
               AND NOT EXISTS (SELECT 1 FROM counters WHERE slot IS NOT NULL
                               AND category = ? AND id <> ?) LIMIT 1""",
            (row["category"], row["category"], counter_id),
        ).fetchone():
            raise QueueConflict("Keep a counter for this category while tickets are waiting.")
        if remove:
            if db.execute("SELECT count(*) FROM counters WHERE slot IS NOT NULL").fetchone()[0] == 1:
                raise QueueConflict("Keep at least one counter.")
            db.execute("UPDATE counters SET slot = NULL WHERE id = ?", (counter_id,))
        else:
            name = counter_name(db, data.get("name", row["name"]), counter_id)
            db.execute("UPDATE counters SET name = ?, category = ? WHERE id = ?",
                       (name, category, counter_id))


def token_hash(token):
    return hashlib.sha256(token.encode("ascii")).digest()


def current_run(db, expected=None):
    run = db.execute("SELECT run FROM queue_state").fetchone()[0]
    if expected is not None and expected != run:
        raise QueueConflict("The queue changed. Review it and try again.")
    return run


def reset_queue(revision):
    with get_db() as db:
        db.execute("BEGIN IMMEDIATE")
        # Reject a stale confirmation, including a duplicate submission.
        changed = db.execute("""UPDATE queue_state SET run = run + 1, revision = revision + 1
                                WHERE revision = ?""", (revision,))
        if not changed.rowcount:
            raise QueueConflict("The queue changed. Review it and try again.")
        now = int(time.time())
        db.execute("UPDATE calls SET closed_at = ? WHERE closed_at IS NULL", (now,))
        db.execute("""UPDATE tickets SET status = 'closed', updated_at = ?
                      WHERE status IN ('waiting', 'called')""", (now,))
        db.execute("DELETE FROM push_subscriptions")


def issue(category=None, expected_run=None):
    token = secrets.token_urlsafe(32)
    with get_db() as db:
        db.execute("BEGIN IMMEDIATE")
        if category is None:
            # Older desks can still issue in a single Normal queue only.
            if db.execute("SELECT 1 FROM counters WHERE slot IS NOT NULL AND category <> 'Normal'").fetchone():
                raise QueueConflict("Choose an available category.")
            category = "Normal"
        if not isinstance(category, str) or not db.execute(
            "SELECT 1 FROM counters WHERE slot IS NOT NULL AND category = ?", (category,)
        ).fetchone():
            raise QueueConflict("Choose an available category.")
        now = int(time.time())
        run = current_run(db, expected_run)
        number = db.execute(
            "SELECT coalesce(max(number), 0) + 1 FROM tickets WHERE run = ?", (run,)
        ).fetchone()[0]
        db.execute("UPDATE queue_state SET revision = revision + 1")
        db.execute(
            """INSERT INTO tickets (run, number, category, token_hash, issued_at, updated_at, expires_at)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (
                run,
                number,
                category,
                token_hash(token),
                now,
                now,
                now + current_app.config["TICKET_LIFETIME"],
            ),
        )
    return number, token


def call_next(counter_id, expected_category=None, expected_run=None):
    # Acquire the write lock before reading either the counter or the FIFO head.
    with get_db() as db:
        db.execute("BEGIN IMMEDIATE")
        current_run(db, expected_run)
        counter = available_counter(db, counter_id)
        if expected_category is not None and expected_category != counter["category"]:
            raise QueueConflict("This counter changed. Reopen it and try again.")
        ticket = db.execute(
            """SELECT id, number FROM tickets
               WHERE status = 'waiting' AND category = ? ORDER BY id LIMIT 1""",
            (counter["category"],),
        ).fetchone()
        if ticket is None:
            raise QueueConflict("No tickets are waiting in this category.")
        now = int(time.time())
        db.execute("UPDATE queue_state SET revision = revision + 1")
        db.execute(
            "UPDATE tickets SET status = 'called', updated_at = ? WHERE id = ?",
            (now, ticket["id"]),
        )
        call = db.execute(
            "INSERT INTO calls (counter_id, ticket_id, called_at) VALUES (?, ?, ?)",
            (counter_id, ticket["id"], now),
        )
        db.execute(
            """INSERT INTO pending_alerts (call_id, subscription_id)
               SELECT ?, s.id FROM push_subscriptions s JOIN tickets t ON t.id = s.ticket_id
               WHERE t.id = ? AND s.expires_at > ? AND t.expires_at > ?""",
            (call.lastrowid, ticket["id"], now, now),
        )
    return dict(ticket, counter=counter["slot"], call_id=call.lastrowid)


def close_ticket(ticket_id):
    with get_db() as db:
        db.execute("BEGIN IMMEDIATE")
        ticket = db.execute(
            "SELECT status FROM tickets WHERE id = ?", (ticket_id,)
        ).fetchone()
        if ticket is None:
            raise LookupError
        if ticket["status"] != "called":
            raise QueueConflict("Only a ticket currently at a counter can be closed.")
        db.execute("UPDATE queue_state SET revision = revision + 1")
        now = int(time.time())
        db.execute(
            "UPDATE tickets SET status = 'closed', updated_at = ? WHERE id = ?",
            (now, ticket_id),
        )
        db.execute(
            "UPDATE calls SET closed_at = ? WHERE ticket_id = ?", (now, ticket_id)
        )
        db.execute("DELETE FROM push_subscriptions WHERE ticket_id = ?", (ticket_id,))


def queue():
    # Both lists must represent the same snapshot, even during a call.
    with get_db() as db:
        db.execute("BEGIN")
        state = db.execute("SELECT run, revision FROM queue_state").fetchone()
        waiting = db.execute(
            "SELECT number, category, issued_at FROM tickets WHERE status = 'waiting' ORDER BY id"
        ).fetchall()
        counters = db.execute(
            """SELECT c.id, c.slot AS counter, c.name, c.category, t.id AS ticket_id, t.number, a.called_at
               FROM counters c
               LEFT JOIN calls a ON a.counter_id = c.id AND a.closed_at IS NULL
               LEFT JOIN tickets t ON a.ticket_id = t.id
               WHERE c.slot IS NOT NULL ORDER BY c.slot"""
        ).fetchall()
    return {**dict(state), "waiting": list(map(dict, waiting)), "counters": list(map(dict, counters))}


def public_call(row):
    result = dict(row)
    if result["counter_name"] is None:
        del result["counter_name"]
    return result


def board():
    with get_db() as db:
        db.execute("BEGIN")
        run = current_run(db)
        calls = db.execute(
            """SELECT c.slot AS counter, c.name AS counter_name, t.number
               FROM calls a JOIN tickets t ON a.ticket_id = t.id
               JOIN counters c ON c.id = a.counter_id
               WHERE a.closed_at IS NULL ORDER BY a.id"""
        )
        return {"run": run, "calls": list(map(public_call, calls))}


def find_ticket(token):
    db = get_db()
    row = db.execute(
        """SELECT t.number, t.category, t.status, t.updated_at, c.slot AS counter, c.name AS counter_name
           FROM tickets t LEFT JOIN calls a ON a.ticket_id = t.id AND a.closed_at IS NULL
           LEFT JOIN counters c ON c.id = a.counter_id
           WHERE t.token_hash = ? AND t.expires_at > ?""",
        (token_hash(token), int(time.time())),
    ).fetchone()
    return public_call(row) if row else None
