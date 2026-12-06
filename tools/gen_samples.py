"""Write synthetic sample data and expected.json into samples/. Seed 2026."""
import csv
import json
import os
import random
from datetime import date, timedelta
from fractions import Fraction

ASOF = date(2026, 11, 15)
OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "samples")
rng = random.Random(2026)

PARTS = {
    "MDL-A": ["P-MOTOR", "P-PUMP", "P-BOARD", "P-SENSOR"],
    "MDL-B": ["P-MOTOR", "P-BOARD", "P-SENSOR", "P-VALVE"],
    "MDL-C": ["P-PUMP", "P-BOARD", "P-VALVE"],
}
BASE = {"MDL-A": 8, "MDL-B": 6, "MDL-C": 6}
UNITS = {"MDL-A": 424, "MDL-B": 300, "MDL-C": 300}  # MDL-A: 400 regular + 24 reserved


def ship_date():
    return date(2026, 1, 1) + timedelta(days=rng.randint(0, 119))  # 2026-01-01 to 2026-04-30


def serial_name(n):
    return f"S{n:06d}"


# Build the units. Serials 1-400 are regular MDL-A, 401-424 are reserved plant serials.
ships = {}
by_model = {}
n = 0
for model, count in UNITS.items():
    by_model[model] = []
    for _ in range(count):
        n += 1
        ships[serial_name(n)] = (model, ship_date())
        by_model[model].append(serial_name(n))
regular = {"MDL-A": by_model["MDL-A"][:400], "MDL-B": by_model["MDL-B"], "MDL-C": by_model["MDL-C"]}
reserved = by_model["MDL-A"][400:]

claims = []  # (serial, claim_date)
lines = []  # (serial, part, qty, repair_date)


def days_after(serial, lo, hi):
    """Pick a day count that keeps the claim on or before ASOF."""
    hi = min(hi, (ASOF - ships[serial][1]).days)
    return rng.randint(lo, hi)


def claim_on(serial, days):
    return ships[serial][1] + timedelta(days=days)


def repair_after(claim_date, gap):
    return min(claim_date + timedelta(days=gap), ASOF)


# Regular failures: one failed serial, one claim and one line each.
failures = {}
forced_asof = True
for model in UNITS:
    pool = list(regular[model])
    rng.shuffle(pool)
    for part in PARTS[model]:
        count = 36 if (part, model) == ("P-BOARD", "MDL-B") else BASE[model]
        failures[(part, model)] = count
        for i in range(count):
            s = pool.pop()
            if forced_asof:  # make the latest claim date equal ASOF
                forced_asof = False
                cdate = ASOF
            elif (part, model) == ("P-VALVE", "MDL-C") and i < 5:
                cdate = claim_on(s, rng.randint(20, 80))  # EARLY001 plant
            else:
                cdate = claim_on(s, days_after(s, 100, 330))
            claims.append((s, cdate))
            lines.append((s, part, "1", repair_after(cdate, rng.randint(1, 10))))

# Plant rows on reserved MDL-A serials only.
res = iter(reserved)
for _ in range(3):  # JOIN001: line with no claim
    s = next(res)
    lines.append((s, "P-MOTOR", "1", date(2026, 5, 1) + timedelta(days=rng.randint(0, 180))))
for _ in range(4):  # JOIN002: claim with no line
    s = next(res)
    claims.append((s, claim_on(s, days_after(s, 150, 300))))
for _ in range(3):  # DATA001: two identical claims, one line
    s = next(res)
    c = claim_on(s, days_after(s, 150, 300))
    claims.extend([(s, c), (s, c)])
    lines.append((s, "P-PUMP", "1", repair_after(c, 3)))
    failures[("P-PUMP", "MDL-A")] += 1  # this line is kept
for sid in ("X900001", "X900002"):  # JOIN003: claims on serials not shipped
    claims.append((sid, date(2026, 6, 1) + timedelta(days=rng.randint(0, 120))))
lines.append(("X900001", "P-MOTOR", "1", date(2026, 8, 1)))
for _ in range(2):  # DATE001: claim before ship date, with a line
    s = next(res)
    c = ships[s][1] - timedelta(days=rng.randint(5, 60))
    claims.append((s, c))
    lines.append((s, "P-MOTOR", "1", c + timedelta(days=3)))
for _ in range(5):  # WARR001: 400 to 500 days; these serials ship in 2025
    s = next(res)
    ships[s] = ("MDL-A", date(2025, 6, 1) + timedelta(days=rng.randint(0, 29)))
    c = claim_on(s, rng.randint(400, 500))
    claims.append((s, c))
    lines.append((s, "P-MOTOR", "1", c + timedelta(days=3)))
for _ in range(2):  # DATA002: P-VALVE is not a part of MDL-A
    s = next(res)
    c = claim_on(s, days_after(s, 150, 300))
    claims.append((s, c))
    lines.append((s, "P-VALVE", "1", repair_after(c, 3)))
for qty in ("0", "x"):  # DATA003: bad qty
    s = next(res)
    c = claim_on(s, days_after(s, 150, 300))
    claims.append((s, c))
    lines.append((s, "P-MOTOR", qty, repair_after(c, 3)))
# The last 3 reserved serials have no rows.


def write(name, header, rows):
    with open(os.path.join(OUT, name), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(header)
        w.writerows(rows)


os.makedirs(OUT, exist_ok=True)
claims.sort(key=lambda c: (c[1], c[0]))
lines.sort(key=lambda ln: (ln[0], ln[3], ln[1]))
write("shipments.csv", ["serial", "model", "ship_date"],
      [(s, m, d.isoformat()) for s, (m, d) in sorted(ships.items())])
write("model_parts.csv", ["model", "part"], [(m, p) for m, ps in PARTS.items() for p in ps])
write("claims.csv", ["claim_id", "serial", "claim_date"],
      [(f"C{i:05d}", s, d.isoformat()) for i, (s, d) in enumerate(claims, start=1)])
write("repair_lines.csv", ["serial", "part", "qty", "repair_date"],
      [(s, p, q, d.isoformat()) for s, p, q, d in lines])

# Expected results come from the plant counts, not from the analyzer.
top = sorted(failures, key=lambda k: (-Fraction(failures[k], UNITS[k[1]]), -failures[k], f"{k[0]} / {k[1]}"))[:3]
expected = {
    "asof": ASOF.isoformat(),
    "counts": {"JOIN001": 3, "JOIN002": 4, "JOIN003": 3, "DATA001": 3,
               "DATA002": 2, "DATA003": 2, "DATE001": 2, "WARR001": 5},
    "lines_dropped_with_claim": 7,  # 2 DATE001 lines and 5 WARR001 lines
    "flags": {"RATE001": ["P-BOARD / MDL-B"], "EARLY001": ["P-VALVE / MDL-C"]},
    "top_part_model": [
        {"rank": i, "key": f"{p} / {m}", "failed_units": failures[(p, m)], "exposed_units": UNITS[m]}
        for i, (p, m) in enumerate(top, start=1)
    ],
}
with open(os.path.join(OUT, "expected.json"), "w", encoding="utf-8") as f:
    json.dump(expected, f, indent=2)
    f.write("\n")

# Extra expected values, computed from the planted rows (not from the analyzer).
CUT = date(2026, 9, 30)
unit_days = {}
for model, ship in ships.values():
    unit_days[model] = unit_days.get(model, 0) + (min(ASOF, ship + timedelta(days=365)) - ship).days
extra = {
    "asof": ASOF.isoformat(),
    "unit_days_by_model": unit_days,  # warranty 365 days
    "asof_claims": {
        "asof": CUT.isoformat(),
        "ASOF001": sum(1 for _, d in claims if d > CUT) + sum(1 for ln in lines if ln[3] > CUT),
    },
}
with open(os.path.join(OUT, "expected_extra.json"), "w", encoding="utf-8") as f:
    json.dump(extra, f, indent=2, sort_keys=True)
    f.write("\n")
print(f"wrote {len(ships)} shipments, {len(claims)} claims, {len(lines)} lines to {OUT}")
