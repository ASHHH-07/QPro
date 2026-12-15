"""Reporting runs only inside the selected organization's queue."""

import io
from collections import Counter
from datetime import date, datetime, time, timedelta
from statistics import mean
from zoneinfo import ZoneInfo

from flask import abort, flash, g, redirect, render_template, request, send_file
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from reportlab.lib.pagesizes import A4, landscape
from reportlab.pdfgen.canvas import Canvas

from . import db
from .workspace import bp


def midnight(day, zone):
    try:
        return int(datetime.combine(day, time.min, tzinfo=zone).timestamp())
    except (ValueError, OverflowError, OSError):
        abort(400, "Choose a date in the supported range.")


def cleanup(conn, cutoff):
    # Keep records for unexpired private links, including after a close.
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute(
            """CREATE TEMP TABLE IF NOT EXISTS obsolete AS SELECT id FROM tickets WHERE 0"""
        )
        conn.execute("DELETE FROM obsolete")
        conn.execute(
            """INSERT INTO obsolete SELECT id FROM tickets WHERE status='closed'
                     AND updated_at<? AND expires_at<=unixepoch()""",
            (cutoff,),
        )
        conn.execute("DELETE FROM calls WHERE ticket_id IN (SELECT id FROM obsolete)")
        count = conn.execute("DELETE FROM tickets WHERE id IN (SELECT id FROM obsolete)").rowcount
        conn.execute("DELETE FROM activity WHERE at<?", (cutoff,))
        if count:
            db.record(conn, "Deleted old visits", count)
    return count


@bp.post("/purge")
def purge():
    if request.form.get("confirm") != g.actor["code"]:
        abort(400, "Type the workspace code to confirm.")
    zone = ZoneInfo(db.settings()["zone"])
    try:
        day = date.fromisoformat(request.form.get("before", ""))
    except ValueError:
        abort(400, "Choose a date.")
    cutoff = min(midnight(day, zone), int(datetime.now().timestamp()) - 86400)
    count = cleanup(db.get_db(), cutoff)
    flash(f"Removed {count} completed visits.")
    return redirect("/workspace", 303)


def average(values):
    values = [v for v in values if v is not None]
    return round(mean(values), 1) if values else None


def summary(rows):
    served = [r for r in rows if r["outcome"] == "served"]
    return dict(
        total=len(rows),
        served=len(served),
        wait=average(r["waiting"] for r in served),
        duration=average(r["duration"] for r in served),
        rating=average(r["rating"] for r in served),
    )


def group(rows, key):
    grouped = {}
    for row in rows:
        grouped.setdefault(row[key] or "Unassigned", []).append(row)
    return [(label, summary(items)) for label, items in sorted(grouped.items())]


@bp.get("/reports")
def reports():
    zone = ZoneInfo(db.settings()["zone"])
    today = datetime.now(zone).date()
    try:
        span = int(request.args.get("days", 1))
        if span not in (1, 7, 30):
            raise ValueError
        start = (
            date.fromisoformat(request.args["start"])
            if request.args.get("start")
            else today - timedelta(days=span - 1)
        )
        end = date.fromisoformat(request.args["end"]) if request.args.get("end") else today
        if not 0 <= (end - start).days <= 365 or end > today:
            raise ValueError
        page = max(1, int(request.args.get("page", 1)))
    except (ValueError, OverflowError):
        abort(400, "Choose a past or current range of up to 366 days.")
    conn = db.get_db()
    bounds = (midnight(start, zone), midnight(end + timedelta(days=1), zone))
    rows = [
        dict(row)
        for row in conn.execute(
            """SELECT t.series,t.number,t.issued_at,t.category,s.desk,
        s.issuer,s.operator,s.rating,s.priority,coalesce(s.outcome,case when t.status='closed' then 'served' else t.status end) AS outcome,
        round((a.called_at-t.issued_at)/60.0,1) AS waiting,round((a.closed_at-a.called_at)/60.0,1) AS duration
        FROM tickets t JOIN service s ON s.ticket=t.id LEFT JOIN calls a ON a.ticket_id=t.id
        WHERE t.issued_at>=? AND t.issued_at<? ORDER BY t.id DESC""",
            bounds,
        )
    ]
    for row in rows:
        row["issued_at"] = datetime.fromtimestamp(row["issued_at"], zone).strftime("%Y-%m-%d %H:%M")
        row["day"] = row["issued_at"][:10]
    groups = {
        label: group(rows, key)
        for key, label in (
            ("day", "Daily totals"),
            ("category", "Service categories"),
            ("desk", "Counters"),
            ("operator", "Serving staff"),
        )
    }
    hours = Counter(r["issued_at"][11:13] for r in rows)
    totals = summary(rows)
    report = request.args.get("format")
    if report:
        headers = [
            "Series",
            "Ticket",
            "Issued",
            "Category",
            "Counter",
            "Issued by",
            "Served by",
            "Result",
            "Wait min",
            "Service min",
            "Rating",
            "Priority",
        ]
        table = [headers] + [
            [
                r[k]
                for k in (
                    "series",
                    "number",
                    "issued_at",
                    "category",
                    "desk",
                    "issuer",
                    "operator",
                    "outcome",
                    "waiting",
                    "duration",
                    "rating",
                    "priority",
                )
            ]
            for r in rows
        ]
        title = f"{g.actor['name']}  |  {start} to {end}"
        sheets = {
            "Overview": [
                ["Period", "Issued", "Served", "Wait min", "Service min", "Rating"],
                [title, *totals.values()],
            ]
        }
        for name, items in groups.items():
            sheets[name] = [
                [name, *sheets["Overview"][0][1:]],
                *[[label, *stats.values()] for label, stats in items],
            ]
        sheets["Visits"] = table
        with conn:
            db.record(conn, "Downloaded report", f"{start} to {end}")
        return download(sheets, report, title)
    events = conn.execute(
        "SELECT * FROM activity WHERE at>=? AND at<? ORDER BY id DESC LIMIT 100", bounds
    )
    return render_template(
        "reports.html",
        groups=groups,
        totals=totals,
        rows=rows[(page - 1) * 50 : page * 50],
        page=page,
        start=start,
        end=end,
        events=events,
        zone=zone,
        peak=hours.most_common(1)[0][0] + ":00" if hours else "—",
        stamp=lambda t: datetime.fromtimestamp(t, zone).strftime("%d %b %H:%M"),
    )


def download(sheets, fmt, title):
    buffer = io.BytesIO()
    if fmt == "xlsx":
        book = Workbook()
        book.remove(book.active)
        for name, lines in sheets.items():
            sheet = book.create_sheet(name)
            for index, row in enumerate(lines, 1):
                sheet.append(row)
                for col in range(1, len(row) + 1):
                    cell = sheet.cell(index, col)
                    if isinstance(cell.value, str):
                        cell.data_type = "s"  # Labels are never spreadsheet formulas.
            for cell in sheet[1]:
                cell.font = Font(color="FFFFFF", bold=True)
                cell.fill = PatternFill("solid", fgColor="006E60")
                sheet.column_dimensions[cell.column_letter].width = 26
            sheet.freeze_panes = "A2"
            sheet.auto_filter.ref = sheet.dimensions
        book.save(buffer)
    elif fmt == "pdf":
        canvas = Canvas(buffer, pagesize=landscape(A4))
        for name, lines in sheets.items():
            for offset in range(0, max(len(lines) - 1, 1), 30):
                canvas.setFont("Helvetica-Bold", 14)
                canvas.drawString(28, 560, "QPro   /   " + name)
                canvas.setFont("Helvetica", 10)
                canvas.drawString(28, 538, title)
                widths = (
                    [34, 34, 80, 94, 94, 85, 85, 54, 46, 54, 38, 38]
                    if name == "Visits"
                    else [285, 75, 75, 92, 92, 75]
                )
                for i, row in enumerate([lines[0]] + lines[offset + 1 : offset + 31]):
                    x = 28
                    for w, v in zip(widths, row):
                        font = "Helvetica" if i else "Helvetica-Bold"
                        value = str(v if v is not None else "-")
                        size = min(8, (w - 4) * 8 / max(canvas.stringWidth(value, font, 8), 1))
                        canvas.setFont(font, size)
                        canvas.drawString(x, 511 - i * 15, value)
                        x += w
                canvas.showPage()
        canvas.save()
    else:
        abort(400)
    buffer.seek(0)
    return send_file(buffer, as_attachment=True, download_name=f"qpro-{g.actor['code']}.{fmt}")
