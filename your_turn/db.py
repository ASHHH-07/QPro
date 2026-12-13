import hashlib
import secrets
import sqlite3
import time

import click
from flask import current_app, g
from flask.cli import with_appcontext


def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(current_app.config["DATABASE"], timeout=5)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


def close_db(error=None):
    if "db" in g:
        g.pop("db").close()


@click.command("init-db")
@with_appcontext
def init_db():
    """Create missing tables and counters without clearing the queue."""
    with current_app.open_resource("schema.sql", mode="r") as schema:
        get_db().executescript(schema.read())
    click.echo("Queue ready. Sign in as staff with your configured password.")
    click.echo("The default local password is in instance/staff-password.txt.")


class QueueConflict(Exception):
    """A valid action that the current queue state prevents."""


def token_hash(token):
    return hashlib.sha256(token.encode("ascii")).digest()


def issue():
    token = secrets.token_urlsafe(32)
    with get_db() as db:
        db.execute("BEGIN IMMEDIATE")
        now = int(time.time())
        number = db.execute(
            "SELECT coalesce(max(number), 0) + 1 FROM tickets"
        ).fetchone()[0]
        db.execute(
            """INSERT INTO tickets (number, token_hash, issued_at, updated_at, expires_at)
               VALUES (?, ?, ?, ?, ?)""",
            (
                number,
                token_hash(token),
                now,
                now,
                now + current_app.config["TICKET_LIFETIME"],
            ),
        )
    return number, token


def call_next(counter_id):
    # Acquire the write lock before reading either the counter or the FIFO head.
    with get_db() as db:
        db.execute("BEGIN IMMEDIATE")
        if not db.execute(
            "SELECT 1 FROM counters WHERE id = ?", (counter_id,)
        ).fetchone():
            raise LookupError
        if db.execute(
            "SELECT 1 FROM calls WHERE counter_id = ? AND closed_at IS NULL",
            (counter_id,),
        ).fetchone():
            raise QueueConflict(f"Counter {counter_id} is already busy.")
        ticket = db.execute(
            "SELECT id, number FROM tickets WHERE status = 'waiting' ORDER BY id LIMIT 1"
        ).fetchone()
        if ticket is None:
            raise QueueConflict("No tickets are waiting.")
        now = int(time.time())
        db.execute(
            "UPDATE tickets SET status = 'called', updated_at = ? WHERE id = ?",
            (now, ticket["id"]),
        )
        call = db.execute(
            "INSERT INTO calls (counter_id, ticket_id, called_at) VALUES (?, ?, ?)",
            (counter_id, ticket["id"], now),
        )
    return dict(ticket, counter=counter_id, call_id=call.lastrowid)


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
        now = int(time.time())
        db.execute(
            "UPDATE tickets SET status = 'closed', updated_at = ? WHERE id = ?",
            (now, ticket_id),
        )
        db.execute(
            "UPDATE calls SET closed_at = ? WHERE ticket_id = ?", (now, ticket_id)
        )


def queue():
    # Both lists must represent the same snapshot, even during a call.
    with get_db() as db:
        db.execute("BEGIN")
        waiting = db.execute(
            "SELECT number, issued_at FROM tickets WHERE status = 'waiting' ORDER BY id"
        ).fetchall()
        counters = db.execute(
            """SELECT c.id AS counter, t.id AS ticket_id, t.number, a.called_at
               FROM counters c
               LEFT JOIN calls a ON a.counter_id = c.id AND a.closed_at IS NULL
               LEFT JOIN tickets t ON a.ticket_id = t.id ORDER BY c.id"""
        ).fetchall()
    return {"waiting": list(map(dict, waiting)), "counters": list(map(dict, counters))}


def board():
    calls = get_db().execute(
        """SELECT a.id AS call_id, a.counter_id AS counter, t.number
           FROM calls a JOIN tickets t ON a.ticket_id = t.id
           WHERE a.closed_at IS NULL ORDER BY a.counter_id"""
    )
    return {"calls": list(map(dict, calls))}


def find_ticket(token):
    db = get_db()
    return db.execute(
        """SELECT t.number, t.status, t.updated_at, a.counter_id AS counter
           FROM tickets t LEFT JOIN calls a ON a.ticket_id = t.id AND a.closed_at IS NULL
           WHERE t.token_hash = ? AND t.expires_at > ?""",
        (token_hash(token), int(time.time())),
    ).fetchone()
