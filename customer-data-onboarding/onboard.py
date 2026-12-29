"""Load a customer's CSV export into SQLite and report the rows that need fixing.

Uses only the Python standard library, so it runs on a locked-down customer machine.
"""

import argparse
import csv
import json
import re
import sqlite3
import sys
from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

FIELDS = ("account_id", "name", "email", "signup_date", "monthly_spend")
EMAIL = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")


class OnboardingError(Exception):
    """A problem with the config or file as a whole, rather than with one row."""


def load_config(path):
    try:
        config = json.loads(Path(path).read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise OnboardingError(f"{path} is not valid JSON: {exc}") from exc
    missing = [key for key in ("customer", "date_formats", "columns") if key not in config]
    if missing:
        raise OnboardingError(f"{path} is missing: {', '.join(missing)}")
    unmapped = [field for field in FIELDS if field not in config["columns"]]
    if unmapped:
        raise OnboardingError(f"{path} has no column for: {', '.join(unmapped)}")
    return config


def parse_date(text, formats):
    for fmt in formats:
        try:
            return datetime.strptime(text, fmt).date().isoformat()
        except ValueError:
            pass
    raise ValueError(f"unrecognised date '{text}'")


def parse_cents(text):
    """Return money as whole cents, which avoids floating point rounding."""
    try:
        cents = Decimal(text.replace("$", "").replace(",", "").strip()) * 100
    except InvalidOperation:
        raise ValueError(f"unrecognised amount '{text}'") from None
    if not cents.is_finite() or cents != cents.to_integral_value():
        raise ValueError(f"unrecognised amount '{text}'")
    if cents < 0:
        raise ValueError(f"negative amount '{text}'")
    return int(cents)


def clean_row(row, config):
    """Return (record, problems). The record is only usable if problems is empty."""
    record = {}
    problems = []
    for field in FIELDS:
        text = " ".join((row.get(config["columns"][field]) or "").split())
        if not text:
            problems.append(f"{field} is missing")
            continue
        try:
            if field == "email":
                text = text.lower()
                if not EMAIL.fullmatch(text):
                    raise ValueError(f"invalid email '{text}'")
            elif field == "signup_date":
                text = parse_date(text, config["date_formats"])
            elif field == "monthly_spend":
                text = parse_cents(text)
            record[field] = text
        except ValueError as exc:
            problems.append(str(exc))
    return record, problems


def read_export(path, config):
    """Split the export into clean records and rejected rows."""
    clean, rejected, seen = [], [], set()
    # utf-8-sig also accepts the byte order mark that Excel adds.
    with open(path, encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        headers = reader.fieldnames or []
        missing = [c for f, c in config["columns"].items() if f in FIELDS and c not in headers]
        if missing:
            raise OnboardingError(f"{path} has no column named: {', '.join(missing)}")
        for number, row in enumerate(reader, start=1):
            record, problems = clean_row(row, config)
            account_id = record.get("account_id")
            if account_id in seen:
                problems.append(f"duplicate account_id '{account_id}'")
            if problems:
                rejected.append(
                    {"row": number, "account_id": account_id or "", "problems": "; ".join(problems)}
                )
            else:
                seen.add(account_id)
                clean.append(record)
    return clean, rejected


def load_database(path, records):
    """Insert or update by account_id, so the same export can be loaded twice."""
    connection = sqlite3.connect(path)
    try:
        with connection:
            connection.execute(
                """CREATE TABLE IF NOT EXISTS customers (
                    account_id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    email TEXT NOT NULL,
                    signup_date TEXT NOT NULL,
                    monthly_spend_cents INTEGER NOT NULL
                )"""
            )
            connection.executemany(
                """INSERT INTO customers
                   VALUES (:account_id, :name, :email, :signup_date, :monthly_spend)
                   ON CONFLICT(account_id) DO UPDATE SET
                       name = excluded.name,
                       email = excluded.email,
                       signup_date = excluded.signup_date,
                       monthly_spend_cents = excluded.monthly_spend_cents""",
                records,
            )
    finally:
        connection.close()


def write_rejects(path, rejected):
    with open(path, "w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=("row", "account_id", "problems"))
        writer.writeheader()
        writer.writerows(rejected)


def write_report(path, config, clean, rejected):
    total = sum(record["monthly_spend"] for record in clean)
    lines = [
        f"# Onboarding report: {config['customer']}",
        "",
        f"- Rows read: {len(clean) + len(rejected)}",
        f"- Loaded: {len(clean)}",
        f"- Need fixing: {len(rejected)}",
        f"- Monthly spend loaded: ${total / 100:,.2f}",
    ]
    if rejected:
        lines += ["", "## Rows to fix", ""]
        lines += [
            f"- Row {item['row']} ({item['account_id'] or 'no id'}): {item['problems']}"
            for item in rejected
        ]
    Path(path).write_text("\n".join(lines) + "\n", encoding="utf-8")


def run(export, config_path, output):
    config = load_config(config_path)
    clean, rejected = read_export(export, config)
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    load_database(output / "customers.db", clean)
    write_rejects(output / "rejected_rows.csv", rejected)
    write_report(output / "report.md", config, clean, rejected)
    return clean, rejected


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("export", help="the customer's CSV export")
    parser.add_argument("--config", required=True, help="the customer's column mapping (JSON)")
    parser.add_argument("--output", default="output", help="folder for the results")
    args = parser.parse_args(argv)
    try:
        clean, rejected = run(args.export, args.config, args.output)
    except (OnboardingError, OSError, UnicodeDecodeError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    print(f"Loaded {len(clean)} rows, {len(rejected)} need fixing. See {Path(args.output) / 'report.md'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
