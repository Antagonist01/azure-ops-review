import csv
import io
import re
from collections import Counter
from datetime import date

COLUMNS = ("record_id", "occurred_on", "team", "duration_minutes")
MAX_BYTES = 512 * 1024
MAX_ROWS = 2000
RECORD_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,47}")

SAMPLE = b"""record_id,occurred_on,team,duration_minutes
OPS-101,2026-11-24,Fulfillment,35
OPS-102,2026-11-24,Support,18
OPS-103,2026-11-25,Platform,52
OPS-104,2026-11-26,Support,-4
OPS-105,2026-11-26,Fulfillment,26
OPS-105,2026-11-26,Fulfillment,26
OPS-106,2026-02-30,Platform,85
OPS-107,2026-11-27,Platform,12
OPS-108,2026-11-28,,8
OPS-109,2026-11-28,Support,24
OPS-110,2026-11-29,Fulfillment,41
OPS-111,2026-11-30,Platform,9
"""


def review_csv(data: bytes) -> dict:
    if len(data) > MAX_BYTES:
        raise ValueError("Choose a CSV file under 512 KB.")
    try:
        reader = csv.reader(io.StringIO(data.decode("utf-8-sig"), newline=""), strict=True)
        header = next(reader, [])
        column_names = [value.strip().lower() for value in header]
        if not set(COLUMNS).issubset(column_names):
            raise ValueError(
                "The four required operations columns must be present. Download the sample CSV to check their names."
            )
        if any(column_names.count(column) > 1 for column in COLUMNS):
            raise ValueError("Use each required operations column name only once.")

        rows = []
        source_rows = []
        for number, cells in enumerate(reader, start=2):
            if not any(cell.strip() for cell in cells):
                continue
            if len(rows) >= MAX_ROWS:
                raise ValueError("Split the file into batches of up to 2,000 records.")
            rows.append(review_row(number, column_names, cells))
            source_rows.append(cells)
    except UnicodeDecodeError:
        raise ValueError("Save the file as a UTF-8 CSV and try again.") from None
    except csv.Error:
        raise ValueError("Check the CSV for an unclosed quote or an unusually large field.") from None

    if not rows:
        raise ValueError("The file needs at least one data row.")

    counts = Counter(row["record_id"] for row in rows if RECORD_ID.fullmatch(row["record_id"]))
    rows_by_status = {"ready": [], "review": [], "duplicate": []}
    for row, cells in zip(rows, source_rows, strict=True):
        repeated = counts[row["record_id"]] > 1
        status = "review" if row["issues"] else "duplicate" if repeated else "ready"
        if repeated:
            row["issues"].append("This record ID appears more than once.")
        row["status"] = status
        rows_by_status[status].append(cells)

    return {
        "total": len(rows),
        "counts": {status: len(cells) for status, cells in rows_by_status.items()},
        "rows": rows,
        "clean_csv": write_csv(header, rows_by_status["ready"]),
        "exports": {
            "all": write_csv(header, source_rows),
            "review": write_csv(header, rows_by_status["review"]),
            "duplicate": write_csv(header, rows_by_status["duplicate"]),
        },
    }


def review_row(number: int, header: list[str], cells: list[str]) -> dict:
    values = dict(zip(header, (cell.strip() for cell in cells)))
    record_id = values.get("record_id", "")
    occurred_on = values.get("occurred_on", "")
    team = values.get("team", "")
    duration = values.get("duration_minutes", "")
    issues = []
    if len(cells) != len(header):
        issues.append("The row has the wrong number of columns.")
    if not RECORD_ID.fullmatch(record_id):
        issues.append("Enter a record ID using up to 48 letters, numbers, periods, dashes, or underscores.")
    try:
        valid_date = date.fromisoformat(occurred_on).isoformat() == occurred_on
    except ValueError:
        valid_date = False
    if not valid_date:
        issues.append("Enter a valid date in YYYY-MM-DD format.")
    if not team or len(team) > 60 or not team.isprintable() or not team[0].isalnum():
        issues.append("Enter a team name beginning with a letter or number.")
    valid_duration = 0 < len(duration) <= 9 and duration.isascii() and duration.isdecimal()
    if not valid_duration:
        issues.append("Enter duration as a non-negative whole number of minutes.")
    return {
        "row": number, "record_id": record_id[:80], "occurred_on": occurred_on[:30],
        "team": team[:80], "duration_minutes": int(duration) if valid_duration else None, "issues": issues,
    }


def spreadsheet_text(value: str) -> str:
    # Extra columns can contain arbitrary text, including spreadsheet formulas.
    formula_prefixes = ("=", "+", "-", "@", "＝", "＋", "－", "＠")
    if value.startswith(("\t", "\r", "\n")) or value.lstrip().startswith(formula_prefixes):
        return "'" + value
    return value


def write_csv(header: list[str], rows: list[list[str]]) -> str:
    target = io.StringIO(newline="")
    writer = csv.writer(target)
    writer.writerow(map(spreadsheet_text, header))
    writer.writerows(map(spreadsheet_text, row) for row in rows)
    return target.getvalue()
