"""Local, fictional review workspaces. This never touches the operator's queue."""

import secrets
import time
from pathlib import Path

from waitress import serve
from werkzeug.security import generate_password_hash

from . import create_app, db, directory, local_secret


def seed_queue(conn, label, prefix, days, offset):
    now = int(time.time())
    with conn:
        conn.execute(
            """UPDATE preferences SET title=?,prefix=?,theme=?,self_service=1,
            announcement='Please have your ticket ready'""",
            (label, prefix, "ocean" if offset else "jade"),
        )
        conn.execute("UPDATE counters SET name='Reception' WHERE id=1")
        conn.execute("UPDATE counters SET name='Collections',category='Collection' WHERE id=2")
        for day in range(days, 0, -1):
            for num in range(1, 9 + (day + offset) % 8):
                start = now - day * 86400 + num * 1000
                slot = 1 + (num + offset) % 2
                category = "Normal" if slot == 1 else "Collection"
                called = start + ((num + day + offset) % 10 + 1) * 60
                ended = called + (num % 5 + 1) * 60
                uid = conn.execute(
                    """INSERT INTO tickets(series,number,category,token_hash,status,issued_at,updated_at,expires_at)
                    VALUES (?,?,?,?,'closed',?,?,?)""",
                    (days - day, num, category, secrets.token_bytes(32), start, ended, ended),
                ).lastrowid
                conn.execute(
                    "INSERT INTO calls(ticket_id,counter_id,called_at,closed_at) VALUES(?,?,?,?)",
                    (uid, slot, called, ended),
                )
                conn.execute(
                    """INSERT INTO service(ticket,issuer,operator,desk,outcome,rating)
                    VALUES (?,'staff',?,?,'served',?)""",
                    (
                        uid,
                        "staff" if slot == 1 else "admin",
                        "Reception" if slot == 1 else "Collections",
                        5 - num % 3,
                    ),
                )
        conn.execute("UPDATE issued_ids SET last_id=(SELECT max(id) FROM tickets)")
        conn.execute("UPDATE ticket_numbering SET series=?", (days,))
        for num in range(1, 5 + offset):
            issued = now - (6 + offset - num) * 60
            uid = conn.execute(
                """INSERT INTO tickets(series,number,category,token_hash,status,issued_at,updated_at,expires_at)
                    VALUES (?,?,?,?,'waiting',?,?,?)""",
                (
                    days,
                    num,
                    "Normal" if num % 2 else "Collection",
                    secrets.token_bytes(32),
                    issued,
                    issued,
                    now + 86400,
                ),
            ).lastrowid
            conn.execute("INSERT INTO service(ticket,issuer) VALUES (?,'staff')", (uid,))
        conn.execute("UPDATE issued_ids SET last_id=(SELECT max(id) FROM tickets)")
        conn.execute("UPDATE ticket_numbering SET next_number=?", (5 + offset,))


def review_app():
    root = Path("instance/review").resolve()
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    flag = root / ".fictional"
    if not flag.is_file():
        if any(root.iterdir()):
            raise RuntimeError("Review requires its own empty data directory.")
        flag.touch()
    app = create_app(
        dict(
            SECRET_KEY=None,
            STAFF_PASSWORD=None,
            SUPER_ADMIN_PASSWORD=None,
            LOCAL_ADMIN_PASSWORD=None,
            VAPID_KEY_FILE=None,
            DEMO_HOST=None,
            SESSION_COOKIE_NAME="qpro_review_session",
            TRUSTED_HOSTS=["localhost", "127.0.0.1"],
        ),
        data_dir=root,
    )
    with app.app_context():
        db.ensure_schema()
        if not (root / "logins.txt").exists():
            lines = [
                "QPro local review only  |  http://127.0.0.1:5055/login",
                "Organization  |  Username  |  Initial password",
                "platform  |  superadmin  |  " + local_secret(root, "super-admin-password.txt"),
            ]
            with directory.directory() as conn:
                conn.execute("BEGIN IMMEDIATE")
                if conn.execute(
                    "SELECT 1 FROM organizations WHERE id NOT IN ('platform','local')"
                ).fetchone():
                    raise RuntimeError("Existing workspaces found. No changes made.")
                directory.disable_public_board(conn)
                conn.execute(
                    "UPDATE plans SET price=CASE name WHEN 'Standard' THEN 900 WHEN 'Plus' THEN 2400 ELSE 0 END"
                )
                for n, (slug, label, prefix) in enumerate(
                    [("north", "North Point Clinic", "N-"), ("south", "South Bank", "S-")]
                ):
                    org = secrets.token_hex(16)
                    conn.execute(
                        "INSERT INTO organizations(id,code,name,plan,until) VALUES(?,?,?,'Standard',unixepoch()+2592000)",
                        (org, slug, label),
                    )
                    for role in ("admin", "staff"):
                        password = secrets.token_urlsafe(18)
                        lines.append(f"{slug}  |  {role}  |  {password}")
                        conn.execute(
                            "INSERT INTO accounts(org,username,role,password) VALUES (?,?,?,?)",
                            (org, role, role, generate_password_hash(password)),
                        )
                    path = directory.queue_path(org)
                    db.prepare_queue(path, org, create=True)
                    queue = db.connect_queue(path, expected=org)
                    try:
                        seed_queue(queue, label, prefix, 14, n)
                    finally:
                        queue.close()
                    directory.audit(
                        "Created review workspace", slug, org="platform", username="superadmin"
                    )
                conn.execute(
                    "INSERT INTO registrations(name,code,contact) VALUES('Lakeview Services','lakeview','contact@example.org')"
                )
            (root / "logins.txt").write_text("\n".join(lines) + "\n", encoding="utf8")
    return app


if __name__ == "__main__":
    serve(review_app(), host="127.0.0.1", port=5055, max_request_body_size=524288)
