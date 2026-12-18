"""Offline conversion of a stopped QPro clinic installation into a NEW workspace folder."""

import argparse
import json
import os
import re
import secrets
import shutil
import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from werkzeug.security import generate_password_hash

from . import create_app, db, directory


def require(condition, message):
    if not condition:
        raise ValueError(message)


def regular(path):
    require(path.is_file() and not path.is_symlink(), f"Missing or linked input file: {path.name}")
    return path


def validate(conn):
    require(
        conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        and not conn.execute("PRAGMA foreign_key_check").fetchone(),
        "Database integrity check failed.",
    )


def copy_queue(source, destination, *, primary=False):
    # The operator must supply a stopped installation or a consistent offline snapshot.
    uri = regular(source).as_uri() + "?mode=ro"
    destination.parent.mkdir(mode=0o700, exist_ok=True)
    destination.touch(mode=0o600, exist_ok=False)
    with (
        closing(sqlite3.connect(uri, uri=True)) as old,
        closing(db.connect_queue(destination)) as new,
    ):
        old.execute("BEGIN")
        validate(old)
        tables = {
            row[0]
            for row in old.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
            )
        }
        expected = {
            "tickets",
            "calls",
            "counters",
            "queue_state",
            "push_subscriptions",
            "pending_alerts",
        }
        if primary:
            expected.update({"clinics", "staff_accounts"})
        require(
            tables == expected
            and not old.execute(
                "SELECT 1 FROM sqlite_master WHERE type IN ('trigger','view')"
            ).fetchone()
            and "run" in {col[1] for col in old.execute("PRAGMA table_info(tickets)")},
            "Expected an original clinic database. Check the source and QPro version.",
        )
        require(
            not old.execute("""SELECT 1 FROM tickets t LEFT JOIN calls c
                ON t.id=c.ticket_id AND c.closed_at IS NULL
                WHERE (t.status='called') != (c.ticket_id IS NOT NULL)""").fetchone(),
            "Inconsistent active calls.",
        )
        old.backup(new)
        if primary:
            clinics = dict(old.execute("SELECT key,name FROM clinics"))
            users = old.execute(
                "SELECT clinic,username,password_hash,enabled FROM staff_accounts ORDER BY username"
            ).fetchall()
            new.execute("PRAGMA secure_delete=ON")
            new.executescript("DROP TABLE staff_accounts; DROP TABLE clinics; VACUUM;")
            return clinics, users


def import_staff(conn, orgs, users, fallback):
    conn.execute("DELETE FROM accounts WHERE role='staff'")
    occupied = {name for _, name, _, _ in users}
    report = []
    for key, name, password, enabled in users:
        require(
            re.fullmatch(r"[a-z0-9][a-z0-9._-]{2,31}", name)
            and name != "owner"
            and enabled in (0, 1),
            "Invalid staff account.",
        )
        if password is None:
            require(name == "staff" and not key and fallback, "Original staff password required.")
            password = generate_password_hash(fallback)
        require(
            isinstance(password, str)
            and password.count("$") == 2
            and password.startswith(("scrypt:", "pbkdf2:")),
            "Unknown staff password format.",
        )
        login = name
        if name == "admin":
            login = "admin.staff"
            while login in occupied:
                login = "staff-" + secrets.token_hex(6)
        conn.execute(
            """INSERT INTO accounts(org,username,role,password,enabled)
                        VALUES(?,?,'staff',?,?)""",
            (orgs[key], login, password, enabled),
        )
        report.append(
            dict(previous=name, username=login, organization=key or "local", enabled=bool(enabled))
        )
    return report


def convert(source, stage):
    clinics, users = copy_queue(source / "queue.sqlite3", stage / "queue.sqlite3", primary=True)
    require(
        "" in clinics and all(re.fullmatch("[0-9a-f]{16}", k) for k in clinics if k != ""),
        "Invalid clinic identifier.",
    )
    require(
        {f"clinic-{key}.sqlite3" for key in clinics if key}
        == {p.name for p in source.glob("clinic-*.sqlite3")},
        "Missing or unrecognized clinic file.",
    )
    fallback = os.getenv("YOUR_TURN_STAFF_PASSWORD")
    if not fallback and any(password is None for _, _, password, _ in users):
        fallback = regular(source / "staff-password.txt").read_text(encoding="ascii").strip()
    key_file = Path(os.getenv("YOUR_TURN_VAPID_KEY_FILE") or source / "vapid.pem")
    shutil.copyfile(regular(key_file), stage / "vapid.pem")
    (stage / "vapid.pem").chmod(0o600)
    # Start with new administrative credentials. A clinic staff password must
    # never implicitly grant access to the platform or an organization admin.
    app = create_app(
        {"STAFF_PASSWORD": secrets.token_urlsafe(32), "VAPID_KEY_FILE": str(stage / "vapid.pem")},
        data_dir=stage,
    )
    orgs = {"": directory.LOCAL}
    with app.app_context():
        db.ensure_schema()
        with directory.directory() as conn:
            conn.execute("BEGIN IMMEDIATE")
            directory.disable_public_board(conn)
            for key, name in clinics.items():
                name = db.clean_label(name)
                if not key:
                    conn.execute(
                        "UPDATE organizations SET name=?,plan='Standard' WHERE id='local'", (name,)
                    )
                    continue
                org = orgs[key] = secrets.token_hex(16)
                path = directory.queue_path(org)
                copy_queue(source / f"clinic-{key}.sqlite3", path)
                with closing(db.connect_queue(path)) as queue, queue:
                    db.migrate_queue(queue)
                    queue.execute("INSERT INTO queue_identity VALUES(1,?)", (org,))
                conn.execute(
                    "INSERT INTO organizations(id,code,name,plan) VALUES(?,?,?,'Standard')",
                    (org, key, name),
                )
                conn.execute("INSERT INTO legacy_clinics VALUES(?,?)", (key, org))
                conn.execute(
                    "INSERT INTO accounts(org,username,role) VALUES(?,'admin','admin')", (org,)
                )
            report = import_staff(conn, orgs, users, fallback)
    with app.app_context():
        db.ensure_schema()
        validate(directory.directory())
        for org in orgs.values():
            with closing(db.connect_queue(directory.queue_path(org), expected=org)) as queue:
                validate(queue)
    (stage / "migration.json").write_text(
        json.dumps(
            {"organizations": {k or "local": v for k, v in clinics.items()}, "staff": report},
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )


def migrate(source, target):
    source = Path(source).resolve(strict=True)
    target = Path(target).absolute()
    require(
        not target.exists()
        and not target.is_symlink()
        and target.parent.is_dir()
        and not target.resolve().is_relative_to(source),
        "Choose a new destination outside the source.",
    )
    require(
        not (source / "queue.directory.sqlite3").exists()
        and not (source / "queue-workspaces").exists(),
        "Already contains workspace data.",
    )
    with TemporaryDirectory(dir=target.parent) as tmp:
        stage = Path(tmp) / "converted"
        stage.mkdir(mode=0o700)
        convert(source, stage)
        require(not target.exists(), "Destination already exists.")
        stage.rename(target)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("target", type=Path)
    args = parser.parse_args()
    try:
        migrate(args.source, args.target)
    except (sqlite3.Error, OSError, RuntimeError, ValueError) as exc:
        parser.exit(1, f"Conversion stopped: {exc}\n")
    print("Converted into a new folder. Review migration.json privately before switching.")
