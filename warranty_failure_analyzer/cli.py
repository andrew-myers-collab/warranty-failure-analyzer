"""Command line interface."""
import argparse
import json
import sys

from .analyze import find_flags, rank_rows, run_checks, tally, wilson
from .load import SchemaError, load_data, to_date
from .timerisk import byar, km_table, model_days, observations, step_days, time_rows


def pct(x, digits):
    return f"{x * 100:.{digits}f}%"


def table(rows, left=1):
    """Format rows of strings. Left-align column `left`, right-align the rest."""
    widths = [max(len(r[i]) for r in rows) for i in range(len(rows[0]))]
    return "\n".join(
        "  ".join(c.ljust(w) if i == left else c.rjust(w) for i, (c, w) in enumerate(zip(r, widths)))
        for r in rows
    )


def build_parser():
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--dir", required=True, help="folder with the four CSV files")
    common.add_argument("--asof", help="YYYY-MM-DD (default: latest claim_date)")
    common.add_argument("--warranty-days", type=int, default=365)
    common.add_argument("--asof-claims", action="store_true",
                        help="also drop claims and repair lines dated after --asof (ASOF001)")
    parser = argparse.ArgumentParser(prog="warranty_failure_analyzer")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("audit", parents=[common], help="list data and join problems")
    rank = sub.add_parser("rank", parents=[common], help="rank failure rates")
    rank.add_argument("--by", choices=["part", "model", "part-model"], default="part-model")
    rank.add_argument("--top", type=int)
    rank.add_argument("--exposure", choices=["units", "time"], default="units",
                      help="rate per exposed unit (default) or per unit-year at risk")
    rank.add_argument("--json", metavar="OUT", help="also write the rows to a JSON file")
    flags = sub.add_parser("flags", parents=[common], help="show RATE001 and EARLY001 hits")
    flags.add_argument("--adjust", choices=["none", "bonferroni"], default="none",
                       help="adjust the RATE001 interval for the number of pairs tested")
    surv = sub.add_parser("survival", parents=[common], help="Kaplan-Meier curve for one part and model")
    surv.add_argument("--part", required=True)
    surv.add_argument("--model", required=True)
    surv.add_argument("--step", type=int, default=30, help="days between rows (default 30)")
    surv.add_argument("--json", metavar="OUT", help="also write the rows to a JSON file")
    return parser


def default_asof(data):
    dates = [c.claim_date for c in data.claims] or [s.ship_date for s in data.ships]
    return max(dates) if dates else to_date("0001-01-01")


def run_rank_time(args, t, mdays):
    rows = time_rows(t, mdays, args.by)
    if args.top is not None:
        rows = rows[: args.top]
    out = [["rank", "key", "failed", "unit_years", "per_1000_unit_years", "low", "high"]]
    for n, r in enumerate(rows, start=1):
        low, high = byar(r.failed, r.years)
        out.append([str(n), r.key, str(r.failed), f"{r.years:.1f}",
                    f"{1000 * r.failed / r.years:.1f}", f"{1000 * low:.1f}", f"{1000 * high:.1f}"])
    print(table(out))
    if args.json:
        with open(args.json, "w", encoding="utf-8") as f:
            json.dump([r.as_dict(n) for n, r in enumerate(rows, start=1)], f, indent=2)
    return 0


def run_survival(args, data, chk, asof):
    if args.step < 1:
        raise SchemaError("ERROR --step must be 1 or more")
    obs = observations(data, chk, asof, args.warranty_days, args.part, args.model)
    rows = km_table(obs, step_days(args.step, args.warranty_days))
    out = [["day", "at_risk", "events", "survival", "low", "high"]]
    for day, n, ev, s, lo, hi in rows:
        out.append([str(day), str(n), str(ev), f"{s:.4f}", f"{lo:.4f}", f"{hi:.4f}"])
    print(table(out, left=None))
    if args.json:
        keys = ("day", "at_risk", "events", "survival", "low", "high")
        with open(args.json, "w", encoding="utf-8") as f:
            json.dump([dict(zip(keys, r)) for r in rows], f, indent=2, sort_keys=True)
    return 0


def run(args):
    data = load_data(args.dir)
    if args.asof is None:
        asof = default_asof(data)
    else:
        asof = to_date(args.asof)
        if asof is None:
            raise SchemaError(f"SCHEMA002 --asof {args.asof!r}")
    chk = run_checks(data, args.warranty_days, asof if args.asof_claims else None)

    if args.cmd == "audit":
        for i in chk.hits:
            print(f"{i}  {len(chk.hits[i])}")
        print(f"lines_dropped_with_claim  {chk.dropped_with_claim}")
        for i in chk.hits:
            if chk.hits[i]:
                print(f"examples {i}: " + ", ".join(chk.hits[i][:3]))
        return 1 if any(chk.hits.values()) else 0

    if args.cmd == "survival":
        return run_survival(args, data, chk, asof)

    t = tally(data, chk, asof)
    if args.cmd == "rank" and args.exposure == "time":
        return run_rank_time(args, t, model_days(chk, asof, args.warranty_days))
    if args.cmd == "rank":
        rows = rank_rows(t, args.by)
        if args.top is not None:
            rows = rows[: args.top]
        out = [["rank", "key", "failed", "exposed", "rate", "per_1000", "wilson_low", "wilson_high"]]
        for n, r in enumerate(rows, start=1):
            low, high = wilson(r.failed, r.exposed)
            rate = r.failed / r.exposed
            out.append([str(n), r.key, str(r.failed), str(r.exposed), pct(rate, 2),
                        f"{1000 * rate:.1f}", pct(low, 1), pct(high, 1)])
        print(table(out))
        if args.json:
            with open(args.json, "w", encoding="utf-8") as f:
                json.dump([r.as_dict(n) for n, r in enumerate(rows, start=1)], f, indent=2)
        return 0

    hits, notes = find_flags(t, args.adjust)
    for h in hits:
        if h["id"] == "RATE001":
            print(f"RATE001  {h['key']}  rate {pct(h['rate'], 2)}  ref {pct(h['ref_rate'], 2)}"
                  f"  wilson low {pct(h['wilson_low'], 1)}"
                  + (f"  adjusted z {h['adjusted_z']:.3f}" if "adjusted_z" in h else ""))
        else:
            print(f"EARLY001  {h['key']}  share {pct(h['share'], 0)}")
    for n in notes:
        print(f"RATE002  {n['key']}  note: no other model lists this part")
    if not hits:
        print("No RATE001 or EARLY001 hits.")
    return 1 if hits else 0


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        return run(args)
    except SchemaError as e:
        print(e, file=sys.stderr)
        return 2
