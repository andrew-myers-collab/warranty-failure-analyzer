"""Time-at-risk rates (Byar interval) and Kaplan-Meier survival for one pair."""
import math
from collections import Counter, defaultdict
from datetime import timedelta
from fractions import Fraction
from typing import NamedTuple

from .analyze import Z
from .load import SchemaError

DAYS_PER_YEAR = 365.25


def unit_days(ship, asof, warranty_days):
    """Days a unit is at risk: ship date to the earlier of asof and warranty end."""
    return max(0, (min(asof, ship.ship_date + timedelta(days=warranty_days)) - ship.ship_date).days)


def unit_years(ship, asof, warranty_days):
    return unit_days(ship, asof, warranty_days) / DAYS_PER_YEAR


def model_days(chk, asof, warranty_days):
    """Return model -> summed at-risk days. Only ships on or before asof count."""
    out = Counter()
    for sh in chk.ships.values():
        if sh.ship_date <= asof:
            out[sh.model] += unit_days(sh, asof, warranty_days)
    return out


def byar(x, t):
    """Byar approximation to the 95% Poisson limits for x events in t unit-years.

    Return (low, high) as events per unit-year. Needs t > 0.
    """
    low = 0.0
    if x > 0:
        low = x * (1 - 1 / (9 * x) - Z / (3 * math.sqrt(x))) ** 3 / t
    y = x + 1
    high = y * (1 - 1 / (9 * y) + Z / (3 * math.sqrt(y))) ** 3 / t
    return low, high


class TimeRow(NamedTuple):
    key: str
    failed: int
    days: int  # at-risk days; unit-years = days / 365.25

    @property
    def years(self):
        return self.days / DAYS_PER_YEAR

    def as_dict(self, rank):
        low, high = byar(self.failed, self.years)
        return {
            "rank": rank,
            "key": self.key,
            "failed_units": self.failed,
            "unit_years": round(self.years, 4),
            "per_1000_unit_years": round(1000 * self.failed / self.years, 3),
            "low_per_1000": round(1000 * low, 3),
            "high_per_1000": round(1000 * high, 3),
        }


def time_rows(t, mdays, by="part-model"):
    """Return TimeRows sorted by failures per unit-year, then failed units, then key."""
    pm = {(p, m): mdays[m] for (p, m) in t.pm_exposed if mdays[m] > 0}
    if by == "model":
        rows = [TimeRow(m, t.model_failed[m], d) for m, d in mdays.items() if d > 0]
    elif by == "part":
        days, fail = Counter(), Counter()
        for (p, m), d in pm.items():
            days[p] += d
            fail[p] += t.pm_failed[(p, m)]
        rows = [TimeRow(p, fail[p], d) for p, d in days.items()]
    else:
        rows = [TimeRow(f"{p} / {m}", t.pm_failed[(p, m)], d) for (p, m), d in pm.items()]
    # failed / (days / 365.25) as an exact fraction, so ties sort the same everywhere
    rows.sort(key=lambda r: (-Fraction(r.failed * 1461, r.days * 4), -r.failed, r.key))
    return rows


# ---- Kaplan-Meier ----

def observations(data, chk, asof, warranty_days, part, model):
    """Return a list of (time in days, is_event) for each exposed serial of the model.

    Event time is days_in_service of the claim that holds the first kept line for the part.
    A unit with no such line is censored at its at-risk days.
    """
    known = {m for m, _ in data.model_parts}
    if model not in known:
        raise SchemaError(f"ERROR unknown model {model}")
    if (model, part) not in set(data.model_parts):
        if part not in {p for _, p in data.model_parts}:
            raise SchemaError(f"ERROR unknown part {part}")
        raise SchemaError(f"ERROR part {part} is not listed for model {model}")
    first = {}
    for ln, _, d in chk.kept_lines:
        if ln.part == part:
            first[ln.serial] = min(d, first.get(ln.serial, d))
    obs = []
    for serial in sorted(chk.ships):
        sh = chk.ships[serial]
        if sh.model != model or sh.ship_date > asof:
            continue
        if serial in first:
            obs.append((first[serial], True))
        else:
            obs.append((unit_days(sh, asof, warranty_days), False))
    return obs


def km_table(obs, days):
    """Return one row per day in `days`: (day, at_risk, events, survival, low, high).

    at_risk = units with an observed time of `day` or more. events = events up to `day`.
    At one time point, events come first: a unit censored at an event day is still at risk.
    """
    by_time = defaultdict(lambda: [0, 0])  # time -> [events, censored]
    for t, event in obs:
        by_time[t][0 if event else 1] += 1
    times = sorted(by_time)
    rows = []
    for day in days:
        s, gsum, events = 1.0, 0.0, 0
        for t in times:
            if t > day:
                break
            d = by_time[t][0]
            if d:
                n = sum(1 for u, _ in obs if u >= t)
                events += d
                s *= 1 - d / n
                gsum += d / (n * (n - d)) if n > d else 0.0
        var = s * s * gsum
        half = Z * math.sqrt(var)
        rows.append((day, sum(1 for u, _ in obs if u >= day), events, s,
                     max(0.0, s - half), min(1.0, s + half)))
    return rows


def step_days(step, warranty_days):
    """Days 0, step, 2*step ... up to the warranty. The warranty end is always included."""
    days = list(range(0, warranty_days + 1, step))
    if days[-1] != warranty_days:
        days.append(warranty_days)
    return days
