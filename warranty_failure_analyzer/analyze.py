"""Join, data checks, failure rates, ranking and flags."""
import math
from collections import Counter, defaultdict
from fractions import Fraction
from statistics import NormalDist
from typing import NamedTuple

IDS = ("JOIN001", "JOIN002", "JOIN003", "DATA001", "DATA002", "DATA003", "DATE001", "WARR001")
EARLY_DAYS = 90
MIN_FAILED = 5
Z = 1.96


class Checked(NamedTuple):
    hits: dict  # check ID -> list of example keys
    kept_claims: list  # (Claim, days_in_service)
    kept_lines: list  # (Line, Claim, days_in_service)
    dropped_with_claim: int
    ships: dict  # serial -> Ship


def valid_qty(text):
    return text.isascii() and text.isdigit() and int(text) >= 1


def run_checks(data, warranty_days=365, asof=None):
    """Apply the nine rules in order. Each row gets at most one reason.

    With `asof`, rule 0 (ASOF001) runs first and drops claims and lines dated after it.
    """
    hits = {} if asof is None else {"ASOF001": []}
    hits.update({i: [] for i in IDS})
    claims, lines = data.claims, data.lines
    if asof is not None:
        claims = [c for c in data.claims if c.claim_date <= asof]
        lines = [ln for ln in data.lines if ln.repair_date <= asof]
        hits["ASOF001"] = [c.claim_id for c in data.claims if c.claim_date > asof] + [
            f"{ln.serial}/{ln.part}/{ln.repair_date}" for ln in data.lines if ln.repair_date > asof
        ]
    ships = {}
    for s in data.ships:
        ships.setdefault(s.serial, s)
    listed = set(data.model_parts)

    seen, dropped, days = set(), set(), {}
    by_serial = defaultdict(list)
    kept_claims = []
    for c in claims:
        key = (c.serial, c.claim_date)
        if key in seen:
            hits["DATA001"].append(c.claim_id)
            continue
        seen.add(key)
        ship = ships.get(c.serial)
        if ship is None:
            hits["JOIN003"].append(c.claim_id)
            continue
        d = (c.claim_date - ship.ship_date).days
        days[key] = d
        by_serial[c.serial].append(c)  # dropped claims still take part in the join
        if d < 0:
            hits["DATE001"].append(c.claim_id)
            dropped.add(key)
        elif d > warranty_days:
            hits["WARR001"].append(c.claim_id)
            dropped.add(key)
        else:
            kept_claims.append((c, d))
    for lst in by_serial.values():
        lst.sort(key=lambda c: c.claim_date)

    matched, pending, dropped_with_claim = Counter(), [], 0
    for ln in lines:
        lkey = f"{ln.serial}/{ln.part}/{ln.repair_date}"
        if ln.serial not in ships:
            hits["JOIN003"].append(lkey)
            continue
        claim = None
        for c in by_serial.get(ln.serial, ()):
            if c.claim_date <= ln.repair_date:
                claim = c  # list is sorted, so the last match is the latest
        if claim is None:
            hits["JOIN001"].append(lkey)
            continue
        ckey = (claim.serial, claim.claim_date)
        matched[ckey] += 1
        if ckey in dropped:
            dropped_with_claim += 1
        else:
            pending.append((ln, claim, lkey))

    for c, _ in kept_claims:  # before the DATA002 and DATA003 drops
        if matched[(c.serial, c.claim_date)] == 0:
            hits["JOIN002"].append(c.claim_id)

    kept_lines = []
    for ln, c, lkey in pending:
        if (ships[ln.serial].model, ln.part) not in listed:
            hits["DATA002"].append(lkey)
        elif not valid_qty(ln.qty):
            hits["DATA003"].append(lkey)
        else:
            kept_lines.append((ln, c, days[(c.serial, c.claim_date)]))
    return Checked(hits, kept_claims, kept_lines, dropped_with_claim, ships)


def wilson(x, n, z=Z):
    """Wilson interval (low, high) for x of n. Default z gives 95%. Needs n > 0."""
    p = x / n
    z2 = z * z
    denom = 1 + z2 / n
    center = (p + z2 / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z2 / (4 * n * n)) / denom
    return max(0.0, center - half), min(1.0, center + half)


class Tally(NamedTuple):
    model_exposed: Counter
    model_failed: Counter
    pm_exposed: dict  # (part, model) -> exposed units
    pm_failed: Counter  # (part, model) -> failed units
    pm_early: Counter  # (part, model) -> failed units with an early claim


def tally(data, chk, asof):
    """Count exposed and failed units. Only ships on or before asof count."""
    exposed = {s for s, sh in chk.ships.items() if sh.ship_date <= asof}
    model_exposed = Counter(chk.ships[s].model for s in exposed)
    parts_of = defaultdict(set)
    for m, p in data.model_parts:
        parts_of[m].add(p)
    pm_exposed = {
        (p, m): model_exposed[m] for m in parts_of for p in parts_of[m] if model_exposed[m] > 0
    }
    model_failed = Counter()
    for m, serials in _by_model({c.serial for c, _ in chk.kept_claims if c.serial in exposed}, chk).items():
        model_failed[m] = len(serials)
    earliest = {}  # (serial, part) -> smallest days_in_service
    for ln, _, d in chk.kept_lines:
        if ln.serial in exposed:
            k = (ln.serial, ln.part)
            earliest[k] = min(d, earliest.get(k, d))
    pm_failed, pm_early = Counter(), Counter()
    for (serial, part), d in earliest.items():
        k = (part, chk.ships[serial].model)
        pm_failed[k] += 1
        if d <= EARLY_DAYS:
            pm_early[k] += 1
    return Tally(model_exposed, model_failed, pm_exposed, pm_failed, pm_early)


def _by_model(serials, chk):
    out = defaultdict(set)
    for s in serials:
        out[chk.ships[s].model].add(s)
    return out


class Row(NamedTuple):
    key: str
    failed: int
    exposed: int

    def as_dict(self, rank):
        low, high = wilson(self.failed, self.exposed)
        rate = self.failed / self.exposed
        return {
            "rank": rank,
            "key": self.key,
            "failed_units": self.failed,
            "exposed_units": self.exposed,
            "rate": round(rate, 6),
            "per_1000": round(1000 * rate, 3),
            "wilson_low": round(low, 6),
            "wilson_high": round(high, 6),
        }


def rank_rows(t, by="part-model"):
    """Return rows sorted by rate, then failed units, then key."""
    if by == "model":
        rows = [Row(m, t.model_failed[m], e) for m, e in t.model_exposed.items() if e > 0]
    elif by == "part":
        exp, fail = Counter(), Counter()
        for (p, m), e in t.pm_exposed.items():
            exp[p] += e
            fail[p] += t.pm_failed[(p, m)]
        rows = [Row(p, fail[p], e) for p, e in exp.items() if e > 0]
    else:
        rows = [Row(f"{p} / {m}", t.pm_failed[(p, m)], e) for (p, m), e in t.pm_exposed.items()]
    rows.sort(key=lambda r: (-Fraction(r.failed, r.exposed), -r.failed, r.key))
    return rows


def tested_pairs(t):
    """Count the pairs that RATE001 tests: enough failed units and a reference model."""
    m = 0
    for (part, model) in t.pm_exposed:
        if t.pm_failed[(part, model)] >= MIN_FAILED and any(
                k[0] == part and k[1] != model for k in t.pm_exposed):
            m += 1
    return m


def bonferroni_z(m):
    """Two-sided z for 5% family error over m tests. m = 1 gives 1.96."""
    return NormalDist().inv_cdf(1 - 0.05 / (2 * max(m, 1)))


def find_flags(t, adjust="none"):
    """Return (hits, notes). Hits are RATE001 and EARLY001 dicts.

    With adjust="bonferroni", RATE001 uses an adjusted z for the Wilson low bound.
    """
    hits, notes = [], []
    z = bonferroni_z(tested_pairs(t)) if adjust == "bonferroni" else Z
    for (part, model) in sorted(t.pm_exposed):
        failed = t.pm_failed[(part, model)]
        if failed < MIN_FAILED:
            continue
        key = f"{part} / {model}"
        exposed = t.pm_exposed[(part, model)]
        others = [k for k in t.pm_exposed if k[0] == part and k[1] != model]
        ref_f = sum(t.pm_failed[k] for k in others)
        ref_e = sum(t.pm_exposed[k] for k in others)
        if ref_e == 0:
            notes.append({"id": "RATE002", "key": key})
        else:
            ref = Fraction(ref_f, ref_e)
            rate = Fraction(failed, exposed)
            low, _ = wilson(failed, exposed, z)
            if rate >= 2 * ref and low > float(ref):
                hit = {"id": "RATE001", "key": key, "rate": float(rate),
                       "ref_rate": float(ref), "wilson_low": low}
                if adjust == "bonferroni":
                    hit["adjusted_z"] = z
                hits.append(hit)
        early = t.pm_early[(part, model)]
        if 2 * early > failed:
            hits.append({"id": "EARLY001", "key": key, "share": early / failed})
    return hits, notes
