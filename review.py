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


def csv_reader(data: bytes):
    if len(data) > MAX_BYTES:
        raise ValueError("Choose a CSV file under 512 KB.")
    try:
        return csv.reader(io.StringIO(data.decode("utf-8-sig"), newline=""), strict=True)
    except UnicodeDecodeError:
        raise ValueError("Save the file as a UTF-8 CSV and try again.") from None


def csv_columns(reader) -> tuple[list[str], dict[str, int]]:
    try:
        header = next(reader, [])
    except csv.Error:
        raise ValueError("Check the CSV header for an unclosed quote or an unusually large field.") from None
    if not any(value.strip() for value in header):
        raise ValueError("The first row must contain the column names.")

    matches = {field: [] for field in COLUMNS}
    for index, value in enumerate(header):
        field = value.strip().lower()
        if field in matches:
            matches[field].append(index)
    return header, {field: indexes[0] for field, indexes in matches.items() if len(indexes) == 1}


def inspect_csv(data: bytes) -> dict:
    header, suggested = csv_columns(csv_reader(data))
    return {"columns": header, "suggested": suggested}


def review_csv(data: bytes, mapping: tuple[int, ...] | None = None) -> dict:
    reader = csv_reader(data)
    header, suggested = csv_columns(reader)
    if mapping is None:
        normalized = [value.strip().lower() for value in header]
        if any(normalized.count(field) > 1 for field in COLUMNS):
            raise ValueError("Use each required operations column name only once, or map the columns.")
        if len(suggested) != len(COLUMNS):
            raise ValueError(
                "The four required operations columns must be present. Map your columns or use the sample CSV."
            )
        mapping = tuple(suggested[field] for field in COLUMNS)
    if len(mapping) != len(COLUMNS) or len(set(mapping)) != len(COLUMNS) or any(
        index < 0 or index >= len(header) for index in mapping
    ):
        raise ValueError("Choose a different CSV column for each of the four required fields.")

    rows = []
    source_rows = []
    try:
        for number, cells in enumerate(reader, start=2):
            if not any(cell.strip() for cell in cells):
                continue
            if len(rows) >= MAX_ROWS:
                raise ValueError("Split the file into batches of up to 2,000 records.")
            rows.append(review_row(number, len(header), mapping, cells))
            source_rows.append(cells)
    except csv.Error:
        raise ValueError("Check the CSV for an unclosed quote or an unusually large field.") from None

    if not rows:
        raise ValueError("The file needs at least one data row.")

    counts = Counter(row["record_id"] for row in rows if RECORD_ID.fullmatch(row["record_id"]))
    rows_by_status = {"ready": [], "review": [], "duplicate": []}
    review_details = []
    for row, cells in zip(rows, source_rows, strict=True):
        repeated = counts[row["record_id"]] > 1
        status = "review" if row["issues"] else "duplicate" if repeated else "ready"
        if repeated:
            row["issues"].append("This record ID appears more than once.")
        row["status"] = status
        rows_by_status[status].append(cells)
        if status == "review":
            review_details.append([str(row["row"]), " ".join(row["issues"])])

    return {
        "total": len(rows),
        "counts": {status: len(cells) for status, cells in rows_by_status.items()},
        "rows": rows,
        "clean_csv": write_csv(header, rows_by_status["ready"]),
        "exports": {
            "all": write_csv(header, source_rows),
            "review": write_review_csv(header, rows_by_status["review"], review_details),
            "duplicate": write_csv(header, rows_by_status["duplicate"]),
        },
    }


def review_row(number: int, width: int, mapping: tuple[int, ...], cells: list[str]) -> dict:
    record_id, occurred_on, team, duration = (
        cells[index].strip() if index < len(cells) else "" for index in mapping
    )
    issues = []
    if len(cells) != width:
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


def write_review_csv(header: list[str], rows: list[list[str]], details: list[list[str]]) -> str:
    width = max(len(header), max(map(len, rows), default=0))
    export_header = header.copy()
    used_names = {name.strip().lower() for name in header}
    extra_names = [f"ops_review_extra_{i}" for i in range(1, width - len(header) + 1)]
    for name in [*extra_names, "ops_review_row", "ops_review_issues"]:
        unique = name
        suffix = 2
        while unique in used_names:
            unique = f"{name}_{suffix}"
            suffix += 1
        used_names.add(unique)
        export_header.append(unique)

    return write_csv(export_header, [
        [*cells, *([""] * (width - len(cells))), *notes]
        for cells, notes in zip(rows, details, strict=True)
    ])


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
