"""Offline restore, encrypted snapshots and scheduled queue maintenance."""

import hashlib
import io
import os
import secrets
import sqlite3
import time
import zipfile
from contextlib import ExitStack
from datetime import datetime, timezone
from pathlib import Path

import click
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
            queue = db.connect_queue(path, expected=org)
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
    payload = source.read_bytes()
    if not payload.startswith(HEADER):
        raise click.ClickException("Invalid backup.")
    offset = len(HEADER)
    raw = cipher(payload[offset : offset + 16]).decrypt(
        payload[offset + 16 : offset + 28], payload[offset + 28 :], HEADER
    )
    target.mkdir(mode=0o700, parents=True, exist_ok=False)
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        for member in archive.namelist():
            path = (target / member).resolve()
            if not path.is_relative_to(target.resolve()):
                raise click.ClickException("Unexpected backup path.")
            path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            with path.open("xb") as out:
                out.write(archive.read(member))
            if path.suffix == ".sqlite3":
                with ExitStack() as stack:
                    conn = sqlite3.connect(path)
                    stack.callback(conn.close)
                    if (
                        conn.execute("PRAGMA integrity_check").fetchone() != ("ok",)
                        or conn.execute("PRAGMA foreign_key_check").fetchone()
                    ):
                        raise click.ClickException("Invalid restored database.")
                    if path.name.endswith(".directory.sqlite3"):
                        with conn:
                            conn.execute("DELETE FROM sessions")
                            conn.execute("UPDATE accounts SET invite=NULL,expires=NULL")
                            if "pending" in {
                                r[1] for r in conn.execute("PRAGMA table_info(accounts)")
                            }:
                                conn.execute("UPDATE accounts SET pending=NULL")
                            conn.execute(
                                "UPDATE organizations SET display_version=display_version+1"
                            )
                    else:
                        with conn:
                            conn.execute("DELETE FROM pending_alerts")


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
    restore(file, target)
    click.echo("Restored into a new directory. Review account changes before bringing it online.")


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
    for row in directory.directory().execute("SELECT id FROM organizations WHERE id!='platform'"):
        queue = db.connect_queue(directory.queue_path(row[0]), expected=row[0])
        try:
            days = queue.execute("SELECT retention FROM preferences").fetchone()[0]
            if days:
                cleanup(queue, int(time.time()) - days * 86400)
        finally:
            queue.close()
    with directory.directory() as conn:
        conn.execute("DELETE FROM sessions WHERE expires<=unixepoch()")
        conn.execute("DELETE FROM failures WHERE expires<=unixepoch()")
        conn.execute("DELETE FROM registrations WHERE created<unixepoch()-2592000")
        conn.execute("UPDATE accounts SET invite=NULL WHERE expires<unixepoch()")
        conn.execute("INSERT OR REPLACE INTO worker_status(id,maintenance) VALUES(1,unixepoch())")
