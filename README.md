# warranty-failure-analyzer

[![ci](https://github.com/andrew-myers-collab/warranty-failure-analyzer/actions/workflows/ci.yml/badge.svg)](https://github.com/andrew-myers-collab/warranty-failure-analyzer/actions/workflows/ci.yml)

Repair shops record the parts they use in one file. The warranty desk records claims in another. Nobody sees which part fails most often on which model. This tool joins repair lines to claims by serial number, cleans the data with eight named checks, and ranks failure rates by part, by model, and by part within model. It uses Wilson confidence intervals and flags pairs that fail unusually often or early. It counts and ranks. It does not decide a recall or a corrective action.

## Quick start

Python 3.12 or later. No third-party packages.

```
python tools/gen_samples.py
python -m warranty_failure_analyzer audit --dir samples
python -m warranty_failure_analyzer rank --dir samples --by part-model --top 5
python -m warranty_failure_analyzer flags --dir samples
python -m unittest discover -s tests
```

Options for all commands: `--dir D` (required), `--asof YYYY-MM-DD` (default: latest `claim_date`), `--warranty-days N` (default 365).
`rank` also takes `--by part|model|part-model`, `--top N`, and `--json OUT`.

Exit codes: `audit` returns 1 if any check fires. `flags` returns 1 if any flag fires. `rank` returns 0. Any command returns 2 for a missing file, a missing column (`SCHEMA001 file column`), or a bad date (`SCHEMA002`).

## File formats

UTF-8 CSV with a header row. Dates are `YYYY-MM-DD`. Extra columns are ignored.

| File | Columns | Example |
|---|---|---|
| `shipments.csv` | `serial,model,ship_date` | `S000001,MDL-A,2026-01-15` |
| `model_parts.csv` | `model,part` | `MDL-A,P-MOTOR` |
| `claims.csv` | `claim_id,serial,claim_date` | `C00001,S000001,2026-05-02` |
| `repair_lines.csv` | `serial,part,qty,repair_date` | `S000001,P-MOTOR,1,2026-05-06` |

A repair line belongs to the claim with the same serial and the latest `claim_date` on or before `repair_date`. The tool joins on serial only, never on claim ID. `days_in_service = claim_date - ship_date`.

## Checks

Rules run in this order. Each row gets at most one reason: the first rule that fires. Excluded rows are counted, not hidden.

| Order | ID | Meaning | Action |
|---|---|---|---|
| 1 | DATA001 | Duplicate claim (same serial and claim date as an earlier claim) | Drop the later claim |
| 2 | JOIN003 | Serial is not in `shipments.csv` (claim or line) | Drop the row |
| 3 | DATE001 | `claim_date` is before `ship_date` | Drop the claim |
| 4 | WARR001 | `days_in_service` is above `--warranty-days` | Drop the claim |
| 5 | (none) | Line of a dropped claim | Drop the line. Reported as `lines_dropped_with_claim` |
| 6 | JOIN001 | Line has no matching claim | Drop the line |
| 7 | JOIN002 | Valid claim has no repair line at all | Keep the claim. Report only. Computed before rules 8 and 9 |
| 8 | DATA002 | Line part is not listed for the unit's model | Drop the line |
| 9 | DATA003 | `qty` is not a whole number of 1 or more | Drop the line |

## Formulas

- `exposed_units(model)` = shipped serials of that model with `ship_date <= asof`.
- `exposed_units(part)` = sum of `exposed_units(model)` over the models that list the part in `model_parts.csv`.
- `failed_units(part, model)` = distinct serials of that model with at least one kept line for that part. `failed_units(part)` is the sum over models.
- `failed_units(model)` = distinct serials of that model with at least one kept claim.
- `rate = failed_units / exposed_units`. `per_1000 = 1000 * rate`.
- Wilson 95% interval, z = 1.96, p = rate, n = exposed units:
  `center = (p + z^2/(2n)) / (1 + z^2/n)`, `half = z * sqrt(p(1-p)/n + z^2/(4n^2)) / (1 + z^2/n)`, `low = center - half`, `high = center + half`, clamped to 0..1.
- Rank by rate (high first), then failed units (high first), then key (A to Z).
- RATE001: for a part-model pair with 5 or more failed units, `ref_rate` = failed over exposed units for the other models that list the same part. It fires when `rate >= 2 * ref_rate` and Wilson low is above `ref_rate`. With no other model, the tool prints a RATE002 note instead.
- EARLY001: for a pair with 5 or more failed units, `share` = failed serials whose earliest claim for that part has `days_in_service <= 90`, divided by failed units. It fires when `share > 0.5`.

These rates are cumulative incidence: the share of exposed units that failed at least once. They are not time-based failure rates.

## Sample output

From `python tools/gen_samples.py` (seed 2026), then the commands above:

```
$ python -m warranty_failure_analyzer audit --dir samples
JOIN001  3
JOIN002  4
JOIN003  3
DATA001  3
DATA002  2
DATA003  2
DATE001  2
WARR001  5
lines_dropped_with_claim  7
examples JOIN001: S000401/P-MOTOR/2026-08-24, S000402/P-MOTOR/2026-08-30, S000403/P-MOTOR/2026-05-06
...

$ python -m warranty_failure_analyzer rank --dir samples --by part-model --top 5
rank  key              failed  exposed     rate  per_1000  wilson_low  wilson_high
   1  P-BOARD / MDL-B      36      300  12.00%     120.0        8.8%        16.2%
   2  P-PUMP / MDL-A       11      424   2.59%      25.9        1.5%         4.6%
   3  P-BOARD / MDL-C       6      300   2.00%      20.0        0.9%         4.3%
   4  P-MOTOR / MDL-B       6      300   2.00%      20.0        0.9%         4.3%
   5  P-PUMP / MDL-C        6      300   2.00%      20.0        0.9%         4.3%

$ python -m warranty_failure_analyzer flags --dir samples
RATE001  P-BOARD / MDL-B  rate 12.00%  ref 1.93%  wilson low 8.8%
EARLY001  P-VALVE / MDL-C  share 83%
```

`flags` exits 1 here.

## Design notes

- Exposure comes from `model_parts.csv` and `shipments.csv`, not from sales or claims. A part that never fails still has a rate of 0 and a row.
- Claims that fail rules 3 and 4 still take part in the join, so their repair lines are dropped with them. They do not show up as JOIN001.
- The sample generator writes `samples/expected.json` from the planted counts, not from the analyzer. One test compares the two.
- The five WARR001 plant claims need 400 to 500 days in service and must fall on or before the `asof` date. Their serials therefore ship in June 2025, before the other sample shipments.
- Standard library only.

## Limits

- No censoring and no time-at-risk. A unit shipped last week counts the same as a unit shipped a year ago.
- No Weibull or life models, no cost analysis, no charts.
- `--asof` filters shipments only. It does not remove claims dated after it.
- The Wilson interval assumes independent units. It does not adjust for many pairs tested at once.
- The tool is an aid for analysis. It does not make a user compliant with any standard.

## References

- E. B. Wilson, "Probable inference, the law of succession, and statistical inference," J. Am. Stat. Assoc. 22 (1927).

All data is synthetic.

## License

MIT. See [LICENSE](LICENSE).
