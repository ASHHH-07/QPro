import hashlib
import re
import secrets
import sqlite3
import time
import unicodedata
from pathlib import Path

import click
from flask import current_app, g, has_request_context
from flask.cli import with_appcontext


def connect_queue(path, *, create=False, expected=None, legacy=False):
    from . import directory

    path = Path(path)
    # Opening a missing workspace must fail rather than silently replacing it.
    target = path if create else path.resolve().as_uri() + "?mode=rw"
    connection = sqlite3.connect(target, timeout=5, uri=not create)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    if expected is not None:
        try:
            verify_identity(connection, expected)
            if expected == directory.LOCAL:
                verify_pair(connection, directory.directory(), legacy=legacy)
        except sqlite3.Error:
            connection.close()
            raise
    return connection


def verify_identity(connection, expected):
    identity = connection.execute("SELECT organization FROM queue_identity WHERE id=1").fetchone()
    if not identity or identity[0] != expected:
        raise sqlite3.OperationalError("Workspace database identity mismatch.")


def installation(conn):
    if not conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='installation'"
    ).fetchone():
        return None
    row = conn.execute("SELECT token FROM installation WHERE id=1").fetchone()
    if not row or not row[0]:
        raise sqlite3.DatabaseError("Missing installation identity.")
    return row[0]


def verify_pair(queue, identities, *, legacy=False):
    left, right = installation(queue), installation(identities)
    if left != right or (not left and not legacy):
        raise sqlite3.OperationalError("Restore the matching queue and directory together.")
    return left


def pair_databases(queue, path):
    # SQLite commits the two markers together using the same rollback journal protocol.
    queue.execute("ATTACH DATABASE ? AS identities", (str(path),))
    try:
        with queue:
            queue.execute("BEGIN IMMEDIATE")
            token = secrets.token_hex(32)
            for schema in ("main", "identities"):
                queue.execute(
                    f"CREATE TABLE {schema}.installation (id INTEGER PRIMARY KEY CHECK(id=1), token TEXT NOT NULL)"
                )
                queue.execute(f"INSERT INTO {schema}.installation VALUES (1,?)", (token,))
    finally:
        queue.execute("DETACH DATABASE identities")


def get_db():
    if "db" not in g:
        if has_request_context():
            # No fallback to the original queue on an unbound HTTP request.
            g.db = connect_queue(g.queue_path, expected=g.queue_org)
        else:
            g.db = connect_queue(current_app.config["DATABASE"], expected="local")
    return g.db


def close_db(error=None):
    if "db" in g:
        g.pop("db").close()


def ensure_schema():
    base = Path(current_app.config["DATABASE"])
    identities = base.with_suffix(".directory.sqlite3")
    workspaces = base.parent / (base.stem + "-workspaces")
    if not base.is_file() and (identities.exists() or workspaces.exists()):
        raise RuntimeError("Missing local queue. Restore the matching backup.")
    close_db()
    queue = connect_queue(base, create=not base.exists())
    try:
        initialize_local(queue, identities, workspaces)
    finally:
        queue.close()


def initialize_local(queue, identities, workspaces):
    from . import directory

    linked = queue.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='queue_identity'"
    ).fetchone()
    if queue.execute(
        "SELECT 1 FROM sqlite_master WHERE name IN ('clinics','staff_accounts')"
    ).fetchone():
        raise RuntimeError(
            "Clinic directory detected. Use python -m your_turn.migrate_clinics offline."
        )
    paired = False
    if linked:
        verify_identity(queue, directory.LOCAL)
        if not identities.is_file():
            raise RuntimeError("Missing identity directory. Restore the matching backup.")
        conn = directory.directory()
        if not conn.execute("SELECT 1 FROM organizations WHERE id='local'").fetchone():
            raise RuntimeError("Incomplete identity directory. Restore the matching backup.")
        paired = verify_pair(queue, conn, legacy=True)
    elif identities.exists() or workspaces.exists():
        raise RuntimeError("Unrecognized local queue. Restore the matching backup.")
    migrate_queue(queue)
    directory.initialize(allow_bootstrap=not linked)
    with queue:
        queue.execute("INSERT OR IGNORE INTO queue_identity VALUES (1, ?)", (directory.LOCAL,))
    if not paired:
        pair_databases(queue, identities)


def prepare_queue(path, org, *, create=False):
    if create:
        path.parent.mkdir(mode=0o700, exist_ok=True)
        path.touch(mode=0o600, exist_ok=False)
    connection = connect_queue(path, expected=None if create else org)
    try:
        migrate_queue(connection)
        if create:
            with connection:
                connection.execute("INSERT INTO queue_identity VALUES (1, ?)", (org,))
    finally:
        connection.close()


def migrate_queue(db):
    # Upgrade both the two- and eight-language schemas. Rename both sides
    # of the foreign key so pending deliveries survive the migration.
    version = db.execute("PRAGMA user_version").fetchone()[0]
    if version > 3:
        raise RuntimeError("This database requires a newer version of QPro.")
    upgrade_push = (
        version < 2
        and db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='push_subscriptions'"
        ).fetchone()
    )
    migrate = (
        """
        DROP INDEX IF EXISTS push_expiry;
        ALTER TABLE push_subscriptions RENAME TO old_subscriptions;
        ALTER TABLE pending_alerts RENAME TO old_alerts;
    """
        if upgrade_push
        else ""
    )
    columns = {row["name"] for row in db.execute("PRAGMA table_info(tickets)")}
    rebuild = bool(columns) and "series" not in columns
    if "run" in columns:
        # main numbered each day's run from 1. Workspaces use zero-based series.
        run = db.execute("SELECT run FROM queue_state WHERE id=1").fetchone()
        if (
            not run
            or run[0] < 1
            or db.execute(
                "SELECT 1 FROM tickets WHERE run<1 OR run>? OR (status!='closed' AND run!=?)",
                (run[0], run[0]),
            ).fetchone()
        ):
            raise RuntimeError("Invalid clinic numbering history.")
        migrate += """CREATE TEMP TABLE old_run AS SELECT run FROM queue_state WHERE id=1;
                      DROP TABLE queue_state;"""
    if rebuild:
        # Replace the original positive, globally unique number constraint.
        # Keep every ticket ID so calls and push subscriptions remain linked.
        category = "category" if "category" in columns else "'Normal' AS category"
        series = "run - 1" if "run" in columns else "0"
        migrate += f"""
            CREATE TEMP TABLE saved_tickets AS
                SELECT id, {series}, number, {category}, token_hash, status, issued_at, updated_at, expires_at
                FROM tickets;
            DROP TABLE tickets;
        """
    try:
        if rebuild:
            db.execute("PRAGMA foreign_keys = OFF")
        _apply_schema(db, migrate, rebuild, upgrade_push, "run" in columns)
    finally:
        db.execute("PRAGMA foreign_keys = ON")


def _apply_schema(db, migrate, rebuild, upgrade_push, clinic_runs):
    with db, current_app.open_resource("schema.sql", mode="r") as schema:
        db.executescript("BEGIN IMMEDIATE;\n" + migrate + schema.read())
        if rebuild:
            db.execute("""INSERT INTO tickets
                          (id, series, number, category, token_hash, status, issued_at, updated_at, expires_at)
                          SELECT * FROM saved_tickets""")
            db.execute("DROP TABLE saved_tickets")
        if clinic_runs:
            db.execute("""INSERT INTO ticket_numbering(id,series,next_number)
                SELECT 1,run-1,1+coalesce((SELECT max(number) FROM tickets WHERE series=run-1),0)
                FROM old_run""")
            db.execute("DROP TABLE old_run")
        db.execute("""INSERT OR IGNORE INTO ticket_numbering (id, series, next_number)
                      SELECT 1, 0, coalesce(max(number), 0) + 1 FROM tickets""")
        # Upgrade an unused reset from the previous zero-based numbering scheme.
        db.execute("UPDATE ticket_numbering SET next_number = 1 WHERE next_number = 0")
        if upgrade_push:
            db.execute("INSERT INTO push_subscriptions SELECT * FROM old_subscriptions")
            db.execute("INSERT INTO pending_alerts SELECT * FROM old_alerts")
            db.execute("DROP TABLE old_alerts")
            db.execute("DROP TABLE old_subscriptions")
        for table in ("tickets", "counters"):
            if "category" not in {row["name"] for row in db.execute(f"PRAGMA table_info({table})")}:
                db.execute(
                    f"ALTER TABLE {table} ADD COLUMN category TEXT NOT NULL DEFAULT 'Normal'"
                )
        db.execute("""CREATE INDEX IF NOT EXISTS waiting_by_category
                      ON tickets(category, id) WHERE status = 'waiting'""")
        if db.execute("PRAGMA foreign_key_check").fetchone():
            raise sqlite3.IntegrityError("Queue migration would leave broken ticket references")
        db.execute(
            "UPDATE issued_ids SET last_id=max(last_id,(SELECT coalesce(max(id),0) FROM tickets))"
        )
        db.execute("INSERT OR IGNORE INTO service(ticket) SELECT id FROM tickets")
        if clinic_runs:
            # Old clinics did not distinguish an ended day from a completed visit.
            db.execute("""UPDATE service SET outcome='archived' WHERE ticket IN
                          (SELECT id FROM tickets WHERE status='closed')""")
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
    click.echo("Queue and organization directory ready. See WORKSPACES.md for sign-in details.")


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
    prefixes = [
        labels.get("Counter", "Counter")
        for labels in current_app.extensions["translations"].values()
    ]
    if any(re.fullmatch(re.escape(prefix) + r"\s*\d+", name, re.IGNORECASE) for prefix in prefixes):
        raise ValueError("Use a different name or leave it blank for automatic numbering.")
    for row in db.execute(
        "SELECT id, name FROM counters WHERE slot IS NOT NULL AND name IS NOT NULL"
    ):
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
    categories.extend(
        row[0]
        for row in db.execute("SELECT DISTINCT category FROM counters WHERE slot IS NOT NULL")
    )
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
        record(db, "Added counter", slot)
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
        if (
            data.get("previous", row["name"]) != row["name"]
            or data.get("previous_category", row["category"]) != row["category"]
        ):
            raise QueueConflict("This counter changed. Reopen it and try again.")
        category = None if remove else category_name(db, data.get("category", row["category"]))
        if (
            category != row["category"]
            and db.execute(
                """SELECT 1 FROM tickets WHERE status = 'waiting' AND category = ?
               AND NOT EXISTS (SELECT 1 FROM counters WHERE slot IS NOT NULL
                               AND category = ? AND id <> ?) LIMIT 1""",
                (row["category"], row["category"], counter_id),
            ).fetchone()
        ):
            raise QueueConflict("Keep a counter for this category while tickets are waiting.")
        record(db, "Retired counter" if remove else "Edited counter", counter_id)
        if remove:
            if (
                db.execute("SELECT count(*) FROM counters WHERE slot IS NOT NULL").fetchone()[0]
                == 1
            ):
                raise QueueConflict("Keep at least one counter.")
            db.execute("UPDATE counters SET slot = NULL WHERE id = ?", (counter_id,))
        else:
            name = counter_name(db, data.get("name", row["name"]), counter_id)
            db.execute(
                "UPDATE counters SET name = ?, category = ? WHERE id = ?",
                (name, category, counter_id),
            )


def token_hash(token):
    return hashlib.sha256(token.encode("ascii")).digest()


def numbering(db):
    return dict(
        db.execute("SELECT series, next_number FROM ticket_numbering WHERE id = 1").fetchone()
    )


def check_run(conn, expected):
    if expected is not None and (
        type(expected) is not int or expected != numbering(conn)["series"] + 1
    ):
        raise QueueConflict("The queue changed. Review it and try again.")


def reset_queue(revision):
    """End the service day, including unfinished visits, in one transaction."""
    with get_db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        if conn.execute("SELECT revision FROM queue_state WHERE id=1").fetchone()[0] != revision:
            raise QueueConflict("The queue changed. Review it and try again.")
        conn.execute("""UPDATE service SET outcome='reset' WHERE ticket IN
                        (SELECT id FROM tickets WHERE status IN ('waiting','called'))""")
        conn.execute("UPDATE calls SET closed_at=unixepoch() WHERE closed_at IS NULL")
        closed = conn.execute("""UPDATE tickets SET status='closed',updated_at=unixepoch()
                                  WHERE status IN ('waiting','called')""").rowcount
        conn.execute("DELETE FROM push_subscriptions")
        conn.execute("UPDATE ticket_numbering SET series=series+1,next_number=1 WHERE id=1")
        if settings()["automatic"]:
            conn.execute("UPDATE preferences SET last_day=''")
            rollover(conn)
        record(conn, "Closed queue and reset numbering", closed)


def reset_numbering(expected):
    # Serialize with issue and call operations across every staff desk.
    with get_db() as db:
        db.execute("BEGIN IMMEDIATE")
        if db.execute(
            "SELECT 1 FROM tickets WHERE status IN ('waiting', 'called') LIMIT 1"
        ).fetchone():
            raise QueueConflict("Close all waiting and active tickets before resetting.")
        if numbering(db) != expected:
            raise QueueConflict("Ticket numbering changed. Please confirm again.")
        db.execute("UPDATE ticket_numbering SET series = series + 1, next_number = 1 WHERE id = 1")
        record(db, "Manual numbering reset")
        if settings()["automatic"]:
            db.execute("UPDATE preferences SET last_day=''")
            rollover(db)
        return numbering(db)


def record(conn, action, item="", actor=None):
    username = actor or (g.actor["username"] if g.get("actor") else "System")
    conn.execute(
        "INSERT INTO activity(actor,action,item) VALUES(?,?,?)", (username, action, str(item))
    )


def settings():
    return get_db().execute("SELECT * FROM preferences WHERE id=1").fetchone()


def rollover(conn):
    from datetime import datetime
    from zoneinfo import ZoneInfo

    prefs = settings()
    if not prefs["automatic"]:
        return
    today = datetime.now(ZoneInfo(prefs["zone"])).date().isoformat()
    if prefs["last_day"] and prefs["last_day"] < today:
        if conn.execute("SELECT 1 FROM tickets WHERE status!='closed' LIMIT 1").fetchone():
            return
        conn.execute("UPDATE ticket_numbering SET series=series+1,next_number=1")
        record(conn, "Daily reset", today, "System")
    conn.execute("UPDATE preferences SET last_day=?", (today,))


def issue(category=None, *, priority=False, public=False, nonce=None, expected_run=None):
    token = secrets.token_urlsafe(32)
    with get_db() as db:
        db.execute("BEGIN IMMEDIATE")
        rollover(db)
        check_run(db, expected_run)
        if public:
            from .workspace import check_open

            check_open(settings())
            db.execute("DELETE FROM join_requests WHERE issued_at<=unixepoch()-86400")
            if (
                not nonce
                or not db.execute(
                    "INSERT OR IGNORE INTO join_requests(digest) VALUES(?)", (token_hash(nonce),)
                ).rowcount
            ):
                raise QueueConflict("This check-in was already submitted.")
        if category is None:
            # Older desks can still issue in a single Normal queue only.
            if db.execute(
                "SELECT 1 FROM counters WHERE slot IS NOT NULL AND category <> 'Normal'"
            ).fetchone():
                raise QueueConflict("Choose an available category.")
            category = "Normal"
        if (
            not isinstance(category, str)
            or not db.execute(
                "SELECT 1 FROM counters WHERE slot IS NOT NULL AND category = ?", (category,)
            ).fetchone()
        ):
            raise QueueConflict("Choose an available category.")
        now = int(time.time())
        state = numbering(db)
        number = state["next_number"]
        db.execute("UPDATE ticket_numbering SET next_number = next_number + 1 WHERE id = 1")
        db.execute("UPDATE issued_ids SET last_id=last_id+1")
        created = db.execute(
            """INSERT INTO tickets (id,series, number, category, token_hash, issued_at, updated_at, expires_at)
               VALUES ((SELECT last_id FROM issued_ids),?, ?, ?, ?, ?, ?, ?)""",
            (
                state["series"],
                number,
                category,
                token_hash(token),
                now,
                now,
                now + current_app.config["TICKET_LIFETIME"],
            ),
        )
        issuer = "Visitor" if public else (g.actor["username"] if g.get("actor") else "System")
        db.execute(
            "INSERT INTO service(ticket,priority,issuer) VALUES(?,?,?)",
            (created.lastrowid, int(priority), issuer),
        )
        record(db, "Priority ticket" if priority else "Issued ticket", number, issuer)
    return number, token


def call_next(counter_id, expected_category=None, expected_run=None):
    # Acquire the write lock before reading either the counter or the FIFO head.
    with get_db() as db:
        db.execute("BEGIN IMMEDIATE")
        check_run(db, expected_run)
        counter = available_counter(db, counter_id)
        if expected_category is not None and expected_category != counter["category"]:
            raise QueueConflict("This counter changed. Reopen it and try again.")
        ticket = db.execute(
            """SELECT id, number FROM tickets JOIN service ON service.ticket=tickets.id
               WHERE status = 'waiting' AND category = ? ORDER BY priority DESC,id LIMIT 1""",
            (counter["category"],),
        ).fetchone()
        if ticket is None:
            raise QueueConflict("No tickets are waiting in this category.")
        now = int(time.time())
        db.execute(
            "UPDATE tickets SET status = 'called', updated_at = ? WHERE id = ?",
            (now, ticket["id"]),
        )
        operator = g.actor["username"] if g.get("actor") else "System"
        db.execute(
            "UPDATE service SET operator=?,desk=? WHERE ticket=?",
            (operator, counter["name"] or f"Counter {counter['slot']}", ticket["id"]),
        )
        record(db, "Called ticket", ticket["number"])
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


def close_ticket(ticket_id, *, missed=False):
    with get_db() as db:
        db.execute("BEGIN IMMEDIATE")
        ticket = db.execute("SELECT status FROM tickets WHERE id = ?", (ticket_id,)).fetchone()
        if ticket is None:
            raise LookupError
        if ticket["status"] != "called":
            raise QueueConflict("Only a ticket currently at a counter can be closed.")
        now = int(time.time())
        db.execute(
            "UPDATE tickets SET status = 'closed', updated_at = ? WHERE id = ?",
            (now, ticket_id),
        )
        db.execute("UPDATE calls SET closed_at = ? WHERE ticket_id = ?", (now, ticket_id))
        db.execute("DELETE FROM push_subscriptions WHERE ticket_id = ?", (ticket_id,))
        db.execute(
            "UPDATE service SET outcome=? WHERE ticket=?",
            ("missed" if missed else "served", ticket_id),
        )
        record(db, "Missed" if missed else "Closed", ticket_id)


def queue():
    # Both lists must represent the same snapshot, even during a call.
    with get_db() as db:
        prefs = settings()
        due = False
        if prefs["automatic"]:
            from datetime import datetime
            from zoneinfo import ZoneInfo

            due = prefs["last_day"] != datetime.now(ZoneInfo(prefs["zone"])).date().isoformat()
        db.execute("BEGIN IMMEDIATE" if due else "BEGIN")
        if due:
            rollover(db)
        waiting = db.execute(
            """SELECT number, category, issued_at,priority FROM tickets JOIN service ON service.ticket=tickets.id
               WHERE status='waiting' ORDER BY priority DESC,id"""
        ).fetchall()
        counters = db.execute(
            """SELECT c.id, c.slot AS counter, c.name, c.category, t.id AS ticket_id, t.number, a.called_at
               FROM counters c
               LEFT JOIN calls a ON a.counter_id = c.id AND a.closed_at IS NULL
               LEFT JOIN tickets t ON a.ticket_id = t.id
               WHERE c.slot IS NOT NULL ORDER BY c.slot"""
        ).fetchall()
        state = numbering(db)
        revision = db.execute("SELECT revision FROM queue_state WHERE id=1").fetchone()[0]
        missed = db.execute(
            """SELECT t.id,t.number FROM tickets t JOIN service s ON s.ticket=t.id
                       WHERE s.outcome='missed' AND t.series=? ORDER BY id DESC""",
            (state["series"],),
        ).fetchall()
    return {
        "revision": revision,
        "run": state["series"] + 1,
        "missed": list(map(dict, missed)),
        "waiting": list(map(dict, waiting)),
        "counters": list(map(dict, counters)),
        "numbering": state,
    }


def public_call(row):
    result = dict(row)
    if result["counter_name"] is None:
        del result["counter_name"]
    return result


def board():
    calls = get_db().execute(
        """SELECT c.slot AS counter, c.name AS counter_name, t.number, t.series, s.repeats
           FROM calls a JOIN tickets t ON a.ticket_id = t.id
           JOIN service s ON s.ticket=t.id
           JOIN counters c ON c.id = a.counter_id
           WHERE a.closed_at IS NULL ORDER BY a.id"""
    )
    active = list(map(public_call, calls))
    # All active tickets belong to the same series. Keep the public JSON unchanged.
    series = active[0]["series"] if active else 0
    repeats = {}
    for call in active:
        del call["series"]
        count = call.pop("repeats")
        if count:
            repeats[str(call["number"])] = count
    return {"calls": active, "series": series, "repeats": repeats}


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
