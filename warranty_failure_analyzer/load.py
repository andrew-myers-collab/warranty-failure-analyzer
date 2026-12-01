"""Load and validate the four CSV input files."""
import csv
import os
import re
from datetime import date
from typing import NamedTuple


class SchemaError(Exception):
    """Input problem. The message starts with SCHEMA001, SCHEMA002 or ERROR."""


class Ship(NamedTuple):
    serial: str
    model: str
    ship_date: date


class Claim(NamedTuple):
    claim_id: str
    serial: str
    claim_date: date


class Line(NamedTuple):
    serial: str
    part: str
    qty: str  # raw text; the DATA003 check validates it
    repair_date: date


class Data(NamedTuple):
    ships: list
    model_parts: list
    claims: list
    lines: list


COLUMNS = {
    "shipments.csv": ("serial", "model", "ship_date"),
    "model_parts.csv": ("model", "part"),
    "claims.csv": ("claim_id", "serial", "claim_date"),
    "repair_lines.csv": ("serial", "part", "qty", "repair_date"),
}
DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")


def to_date(text):
    """Return a date for strict YYYY-MM-DD text, else None."""
    if not DATE_RE.fullmatch(text):
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def read_rows(folder, name):
    """Return (row number, dict) pairs. Extra columns are ignored."""
    path = os.path.join(folder, name)
    if not os.path.isfile(path):
        raise SchemaError(f"ERROR missing file {name}")
    cols = COLUMNS[name]
    try:
        with open(path, newline="", encoding="utf-8-sig") as f:
            reader = csv.DictReader(f)
            header = [h.strip() for h in (reader.fieldnames or [])]
            for col in cols:
                if col not in header:
                    raise SchemaError(f"SCHEMA001 {name} {col}")
            reader.fieldnames = header
            return [
                (n, {c: (raw.get(c) or "").strip() for c in cols})
                for n, raw in enumerate(reader, start=2)
            ]
    except UnicodeDecodeError:
        raise SchemaError(f"ERROR {name} is not UTF-8") from None


def date_field(name, n, row, col):
    value = to_date(row[col])
    if value is None:
        raise SchemaError(f"SCHEMA002 {name} row {n} {col} {row[col]!r}")
    return value


def load_data(folder):
    ships, parts, claims, lines = [], [], [], []
    for n, r in read_rows(folder, "shipments.csv"):
        ships.append(Ship(r["serial"], r["model"], date_field("shipments.csv", n, r, "ship_date")))
    for n, r in read_rows(folder, "model_parts.csv"):
        parts.append((r["model"], r["part"]))
    for n, r in read_rows(folder, "claims.csv"):
        claims.append(Claim(r["claim_id"], r["serial"], date_field("claims.csv", n, r, "claim_date")))
    for n, r in read_rows(folder, "repair_lines.csv"):
        lines.append(Line(r["serial"], r["part"], r["qty"], date_field("repair_lines.csv", n, r, "repair_date")))
    return Data(ships, parts, claims, lines)
