"""Offline restore, encrypted snapshots and scheduled queue maintenance."""

import hashlib
import io
import os
import re
import secrets
import sqlite3
import time
import zipfile
from contextlib import ExitStack, closing
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

import click
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from flask import current_app
from flask.cli import with_appcontext

from . import db, directory

HEADER = b"QPro-1"


def cipher(salt):
    password = os.getenv("QPRO_BACKUP_PASSPHRASE", "")
    if not password and not current_app.config.get("PUBLIC_ORIGIN"):
        from . import local_secret

        password = local_secret(
            Path(current_app.config["DATABASE"]).parent, "backup-passphrase.txt"
        )
    if len(password) < 20:
        raise click.ClickException(
            "Set a separate QPRO_BACKUP_PASSPHRASE of at least 20 characters."
        )
    key = hashlib.scrypt(
        password.encode(), salt=salt, n=32768, r=8, p=1, dklen=32, maxmem=64 * 1024 * 1024
    )
    return AESGCM(key)


def snapshot(destination):
    salt = secrets.token_bytes(16)
    nonce = secrets.token_bytes(12)
    aes = cipher(salt)
    base = Path(current_app.config["DATABASE"])
    root = base.parent
    stream = io.BytesIO()
    # Hold read snapshots and block new provisioning until all files have been captured.
    with (
        directory.directory() as conn,
        ExitStack() as stack,
        zipfile.ZipFile(stream, "w", zipfile.ZIP_DEFLATED) as archive,
    ):
        conn.execute("BEGIN IMMEDIATE")
        queues = []
        for (org,) in conn.execute("SELECT id FROM organizations WHERE id!='platform' ORDER BY id"):
            path = directory.queue_path(org)
            queue = db.connect_queue(path, expected=org, legacy=True)
            stack.callback(queue.close)
            queue.execute("BEGIN")
            queue.execute("SELECT 1 FROM queue_identity").fetchone()
            queues.append((path, queue))
        for path, queue in [*queues, (base.with_suffix(".directory.sqlite3"), conn)]:
            if (
                queue.execute("PRAGMA quick_check").fetchone()[0] != "ok"
                or queue.execute("PRAGMA foreign_key_check").fetchone()
            ):
                raise click.ClickException("Database validation failed.")
            archive.writestr(path.relative_to(root).as_posix(), queue.serialize())
        for name in ("secret-key", "vapid.pem"):
            if (root / name).is_file():
                archive.write(root / name, name)
    encrypted = aes.encrypt(nonce, stream.getvalue(), HEADER)
    destination.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with destination.open("xb") as output:
        output.write(HEADER + salt + nonce + encrypted)
        output.flush()
        os.fsync(output.fileno())


def restore(source, target):
    if target.exists():
        raise click.ClickException("Choose a new restore directory.")
    payload = source.read_bytes()
    offset = len(HEADER)
    if not payload.startswith(HEADER) or len(payload) < offset + 44:
        raise click.ClickException("Invalid backup.")
    raw = cipher(payload[offset : offset + 16]).decrypt(
        payload[offset + 16 : offset + 28], payload[offset + 28 :], HEADER
    )
    target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    # Validate the entire set before making any restored files available.
    with TemporaryDirectory(dir=target.parent) as temporary:
        stage = Path(temporary) / "restore"
        stage.mkdir(mode=0o700)
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            names = archive.namelist()
            indexes = [n for n in names if re.fullmatch(r"[\w-]+\.directory\.sqlite3", n)]
            if len(indexes) != 1 or len(names) != len(set(names)):
                raise click.ClickException("Invalid backup directory.")
            index = indexes[0]
            stem = index.removesuffix(".directory.sqlite3")
            (stage / index).write_bytes(archive.read(index))
            with closing(sqlite3.connect(stage / index)) as conn:
                validate_restored(conn)
                orgs = {row[0] for row in conn.execute("SELECT id FROM organizations")}
                if not {directory.LOCAL, directory.PLATFORM} <= orgs:
                    raise click.ClickException("Incomplete organization directory.")
                queues = {stem + ".sqlite3": directory.LOCAL}
                for org in orgs - {directory.LOCAL, directory.PLATFORM}:
                    if not re.fullmatch("[0-9a-f]{32}", org):
                        raise click.ClickException("Invalid workspace identity.")
                    queues[f"{stem}-workspaces/{org}.sqlite3"] = org
                keys = {"secret-key", "vapid.pem"}
                if set(names) - keys != {index, *queues}:
                    raise click.ClickException("Incomplete or unexpected backup files.")
                for name in keys.intersection(names):
                    (stage / name).write_bytes(archive.read(name))
                for member, org in queues.items():
                    path = stage / member
                    path.parent.mkdir(mode=0o700, exist_ok=True)
                    path.write_bytes(archive.read(member))
                    with closing(sqlite3.connect(path)) as queue, queue:
                        validate_restored(queue)
                        db.verify_identity(queue, org)
                        if org == directory.LOCAL:
                            db.verify_pair(queue, conn, legacy=True)
                        queue.execute("DELETE FROM pending_alerts")
                with conn:
                    clear_restored_access(conn)
        stage.rename(target)


def validate_restored(conn):
    if (
        conn.execute("PRAGMA integrity_check").fetchone() != ("ok",)
        or conn.execute("PRAGMA foreign_key_check").fetchone()
    ):
        raise click.ClickException("Invalid restored database.")


def clear_restored_access(conn):
    conn.execute("DELETE FROM sessions")
    columns = {r[1] for r in conn.execute("PRAGMA table_info(accounts)")}
    for column in ("invite", "expires", "pending", "pending_session"):
        if column in columns:
            conn.execute(f"UPDATE accounts SET {column}=NULL")
    if conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='worker_status'"
    ).fetchone():
        conn.execute("DELETE FROM worker_status")
    # Incrementing an older snapshot could reissue a link already used after the backup.
    for (org,) in conn.execute("SELECT id FROM organizations").fetchall():
        conn.execute(
            "UPDATE organizations SET display_version=? WHERE id=?",
            (secrets.randbits(60) + 2, org),
        )


@click.command("backup")
@click.argument("file", type=click.Path(path_type=Path))
@with_appcontext
def backup(file):
    snapshot(file)
    click.echo("Encrypted backup written.")


@click.command("restore")
@click.argument("file", type=click.Path(exists=True, path_type=Path))
@click.argument("target", type=click.Path(path_type=Path))
@with_appcontext
def restore_command(file, target):
    try:
        restore(file, target)
    except (InvalidTag, zipfile.BadZipFile, sqlite3.Error, OSError) as exc:
        raise click.ClickException(
            "Restore failed. Check the backup, passphrase and destination."
        ) from exc
    click.echo("Restored into a new directory. Review account changes before bringing it online.")


def check_storage():
    # Validate storage identities only. Never serve operational data in a health response.
    with closing(db.connect_queue(directory.queue_path(directory.LOCAL), expected=directory.LOCAL)):
        pass


def maintain():
    from .reports import cleanup

    if os.getenv("QPRO_BACKUP_PASSPHRASE") or not current_app.config.get("PUBLIC_ORIGIN"):
        folder = Path(
            os.getenv("QPRO_BACKUP_DIR") or Path(current_app.config["DATABASE"]).parent / "backups"
        )
        name = datetime.now(timezone.utc).strftime("%Y-%m-%d.qpro")
        destination = folder / name
        if not destination.exists():
            temp = folder / (name + "." + secrets.token_hex(4) + ".tmp")
            snapshot(temp)
            temp.replace(destination)
    failed = False
    orgs = (
        directory.directory()
        .execute("SELECT id FROM organizations WHERE id!='platform'")
        .fetchall()
    )
    for (org,) in orgs:
        try:
            with closing(db.connect_queue(directory.queue_path(org), expected=org)) as queue:
                days = queue.execute("SELECT retention FROM preferences").fetchone()[0]
                if days:
                    cleanup(queue, int(time.time()) - days * 86400)
        except sqlite3.Error:
            failed = True
            current_app.logger.error("A workspace was unavailable during maintenance.")
    with directory.directory() as conn:
        conn.execute("DELETE FROM sessions WHERE expires<=unixepoch()")
        conn.execute("DELETE FROM failures WHERE expires<=unixepoch()")
        conn.execute("DELETE FROM registrations WHERE created<unixepoch()-2592000")
        conn.execute("UPDATE accounts SET invite=NULL WHERE expires<unixepoch()")
        conn.execute("""UPDATE accounts SET pending=NULL,pending_session=NULL
                        WHERE pending IS NOT NULL AND NOT EXISTS (
                          SELECT 1 FROM sessions WHERE digest=accounts.pending_session
                          AND account=accounts.id AND expires>unixepoch())""")
        if failed:
            conn.execute("UPDATE worker_status SET maintenance=NULL WHERE id=1")
        else:
            conn.execute("""INSERT INTO worker_status(id,maintenance) VALUES(1,unixepoch())
                        ON CONFLICT(id) DO UPDATE SET maintenance=excluded.maintenance""")
    if failed:
        raise sqlite3.OperationalError("Incomplete queue maintenance.")
