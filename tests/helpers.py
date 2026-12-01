"""Shared helpers: build small CSV folders and run the analysis."""
import contextlib
import os
import tempfile
from datetime import date, timedelta

from warranty_failure_analyzer.analyze import run_checks, tally
from warranty_failure_analyzer.load import load_data

HEADERS = {
    "shipments.csv": "serial,model,ship_date",
    "model_parts.csv": "model,part",
    "claims.csv": "claim_id,serial,claim_date",
    "repair_lines.csv": "serial,part,qty,repair_date",
}
# One clean unit: a claim at day 59 and one line.
CLEAN = dict(
    ships=[("S1", "M", "2026-01-01")],
    parts=[("M", "P")],
    claims=[("C1", "S1", "2026-03-01")],
    lines=[("S1", "P", "1", "2026-03-05")],
)
ASOF = date(2026, 12, 31)


@contextlib.contextmanager
def folder(ships=(), parts=(), claims=(), lines=(), raw=None):
    """Write the four files to a temp folder. `raw` replaces file text by name."""
    rows = {"shipments.csv": ships, "model_parts.csv": parts,
            "claims.csv": claims, "repair_lines.csv": lines}
    with tempfile.TemporaryDirectory() as d:
        for name, data in rows.items():
            text = "\n".join([HEADERS[name]] + [",".join(r) for r in data]) + "\n"
            with open(os.path.join(d, name), "w", encoding="utf-8", newline="") as f:
                f.write((raw or {}).get(name, text))
        yield d


def checked(warranty_days=365, **kw):
    """Return (data, checks) for the given rows. Defaults to the clean unit."""
    args = {**CLEAN, **kw}
    with folder(**args) as d:
        data = load_data(d)
    return data, run_checks(data, warranty_days)


def hits(**kw):
    _, chk = checked(**kw)
    return {k: v for k, v in chk.hits.items() if v}


def scenario(units, parts, failures, asof=ASOF):
    """Build many units. `failures` maps (part, model) to a list of days_in_service.

    Each failure uses its own serial, ships 2026-01-01 and has one claim and one line.
    Returns the Tally.
    """
    ships, claims, lines, n = [], [], [], 0
    for model, count in units.items():
        for _ in range(count):
            n += 1
            ships.append((f"U{n}", model, "2026-01-01"))
    used = {m: 0 for m in units}
    for (part, model), days_list in failures.items():
        for days in days_list:
            serial = [s for s in ships if s[1] == model][used[model]][0]
            used[model] += 1
            cdate = date(2026, 1, 1) + timedelta(days=days)
            claims.append((f"C{len(claims)}", serial, cdate.isoformat()))
            lines.append((serial, part, "1", (cdate + timedelta(days=1)).isoformat()))
    model_parts = [(m, p) for m, ps in parts.items() for p in ps]
    with folder(ships, model_parts, claims, lines) as d:
        data = load_data(d)
    return tally(data, run_checks(data), asof)
