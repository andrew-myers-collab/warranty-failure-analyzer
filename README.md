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
python -m warranty_failure_analyzer rank --dir samples --exposure time --top 5
python -m warranty_failure_analyzer survival --dir samples --part P-BOARD --model MDL-B --step 60
python -m warranty_failure_analyzer flags --dir samples --adjust bonferroni
python -m warranty_failure_analyzer audit --dir samples --asof 2026-09-30 --asof-claims
python -m unittest discover -s tests
```

Options for all commands: `--dir D` (required), `--asof YYYY-MM-DD` (default: latest `claim_date`), `--warranty-days N` (default 365), `--asof-claims` (see ASOF001).
`rank` also takes `--by part|model|part-model`, `--top N`, `--json OUT`, and `--exposure units|time` (default `units`).
`flags` also takes `--adjust none|bonferroni` (default `none`).
`survival --part P --model M` takes `--step N` (default 30) and `--json OUT`.

Exit codes: `audit` returns 1 if any check fires. `flags` returns 1 if any flag fires. `rank` returns 0. Any command returns 2 for a missing file, a missing column (`SCHEMA001 file column`), or a bad date (`SCHEMA002`). `survival` also returns 2 for an unknown part or model, or a part that the model does not list.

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

With `--asof-claims`, a rule 0 runs first (see below). Without it, the rules below are the only ones.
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

### ASOF001 (only with `--asof-claims`)

Runs before DATA001. It drops every claim with `claim_date > asof` and every repair line with `repair_date > asof`, and counts them under `ASOF001` (the first line of `audit`). Lines of a dropped claim are dropped here, so they never show as JOIN001. A kept claim whose lines are all after `asof` shows as JOIN002, because it has no line as of that date. Without the flag, `--asof` filters shipments only, and the output is the same as before.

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

By default these rates are cumulative incidence: the share of exposed units that failed at least once. They are not time-based failure rates. For time-based rates, use `--exposure time`.

### Time-at-risk rates (`rank --exposure time`)

- `unit_years(serial) = (min(asof, ship_date + warranty_days) - ship_date).days / 365.25`, only for shipments with `ship_date <= asof`. A unit shipped on `asof` adds 0.
- `unit_years(model)` is the sum over its serials. `unit_years(part)` is the sum over the models that list the part. `failed` is unchanged.
- `rate = failed / unit_years`. The columns are `failed  unit_years  per_1000_unit_years  low  high`. Rows with 0 unit-years are left out.
- Rank by rate, then failed units, then key.
- Interval: Byar approximation to the Poisson limits, z = 1.96, x = failed, T = unit-years: `low = x (1 - 1/(9x) - z/(3 sqrt(x)))^3 / T` (0 when x = 0), `high = (x+1) (1 - 1/(9(x+1)) + z/(3 sqrt(x+1)))^3 / T`. The `low` and `high` columns are multiplied by 1000, so they use the same unit as `per_1000_unit_years`.
- A unit counts as failed once, but is at risk for its full period. The tool does not stop the clock at the failure. This keeps `failed` the same as in the default mode.

### Survival for one pair (`survival`)

- For each exposed serial of model M: the event time is `days_in_service` of the claim that holds the first kept line for part P (the same day count as EARLY001). A unit with no such line is censored at `min(asof, ship_date + warranty_days) - ship_date` days.
- `S(t) = product over event times t_i <= t of (1 - d_i / n_i)`. `n_i` = units with an observed time of `t_i` or more, so a unit censored on an event day is still at risk (events first).
- Greenwood: `var = S^2 * sum d_i / (n_i (n_i - d_i))`. Interval: `S +- 1.96 sqrt(var)`, clamped to 0..1. When `n_i = d_i`, S is 0 and the interval is 0 to 0.
- Rows: days 0, `step`, 2 x `step` and so on up to `--warranty-days`. The warranty end is always the last row. `at_risk` = units with an observed time of that day or more. `events` = events up to and including that day.

### Adjustment for many pairs (`flags --adjust bonferroni`)

- `m` = number of pairs RATE001 tests: pairs with 5 or more failed units and at least one other model that lists the part.
- With `bonferroni`, the Wilson low bound uses `z = NormalDist().inv_cdf(1 - 0.05 / (2m))` instead of 1.96. For m = 1, z is 1.96. The 2x rate condition stays. Each RATE001 line adds `adjusted z <value>`. EARLY001 is not changed.
- This controls the chance of any false RATE001 hit across the pairs. It is conservative when the pairs are not independent.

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

Round 1 options on the same samples:

```
$ python -m warranty_failure_analyzer rank --dir samples --exposure time --top 5
rank  key              failed  unit_years  per_1000_unit_years    low   high
   1  P-BOARD / MDL-B      36       213.2                168.9  118.2  233.8
   2  P-PUMP / MDL-A       11       297.1                 37.0   18.5   66.3
   3  P-BOARD / MDL-C       6       212.3                 28.3   10.3   61.5
   4  P-PUMP / MDL-C        6       212.3                 28.3   10.3   61.5
   5  P-VALVE / MDL-C       6       212.3                 28.3   10.3   61.5

$ python -m warranty_failure_analyzer survival --dir samples --part P-BOARD --model MDL-B --step 60
day  at_risk  events  survival     low    high
  0      300       0    1.0000  1.0000  1.0000
 60      300       0    1.0000  1.0000  1.0000
120      294       6    0.9800  0.9642  0.9958
180      280      20    0.9333  0.9051  0.9616
240      181      30    0.8986  0.8642  0.9331
300       43      36    0.8336  0.7686  0.8986
360        0      36    0.8336  0.7686  0.8986
365        0      36    0.8336  0.7686  0.8986

$ python -m warranty_failure_analyzer flags --dir samples --adjust bonferroni
RATE001  P-BOARD / MDL-B  rate 12.00%  ref 1.93%  wilson low 7.6%  adjusted z 2.838
EARLY001  P-VALVE / MDL-C  share 83%

$ python -m warranty_failure_analyzer audit --dir samples --asof 2026-09-30 --asof-claims
ASOF001  84
JOIN001  3
JOIN002  5
...
```

## Design notes

- Exposure comes from `model_parts.csv` and `shipments.csv`, not from sales or claims. A part that never fails still has a rate of 0 and a row.
- Claims that fail rules 3 and 4 still take part in the join, so their repair lines are dropped with them. They do not show up as JOIN001.
- The sample generator writes `samples/expected.json` from the planted counts, not from the analyzer. One test compares the two.
- The five WARR001 plant claims need 400 to 500 days in service and must fall on or before the `asof` date. Their serials therefore ship in June 2025, before the other sample shipments.
- `--exposure time`, `survival`, `--asof-claims` and `--adjust` are options. Without them, the output of `audit`, `rank` and `flags` is the same as before.
- `samples/expected_extra.json` holds unit-days per model and the ASOF001 count for 2026-09-30. The generator computes both from the planted rows, not from the analyzer. `tests/test_time_rates.py` and `tests/test_asof_claims.py` compare them.
- Standard library only.

## Limits

- The default rates ignore time: a unit shipped last week counts the same as a unit shipped a year ago. Use `--exposure time` or `survival` for that.
- Time-at-risk uses the full warranty period for a failed unit. It does not stop the clock at the first failure, and it counts one failure per unit.
- `survival` takes one part and one model at a time. It does not compare curves with a test.
- No Weibull or life models, no cost analysis, no charts.
- Without `--asof-claims`, `--asof` filters shipments only.
- The Wilson and Byar intervals assume independent units. The Bonferroni option is conservative.
- The tool is an aid for analysis. It does not make a user compliant with any standard.

## References

- E. B. Wilson, "Probable inference, the law of succession, and statistical inference," J. Am. Stat. Assoc. 22 (1927).
- E. L. Kaplan and P. Meier, "Nonparametric estimation from incomplete observations," J. Am. Stat. Assoc. 53 (1958).
- M. Greenwood, "The natural duration of cancer," Reports on Public Health and Medical Subjects 33 (1926).
- D. Byar approximation to Poisson limits, as given in Breslow and Day, Statistical Methods in Cancer Research, Vol. 2 (1987).

All data is synthetic.

## License

MIT. See [LICENSE](LICENSE).
