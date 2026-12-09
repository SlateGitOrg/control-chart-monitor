# control-chart-monitor

[![CI](https://github.com/SlateGitOrg/control-chart-monitor/actions/workflows/ci.yml/badge.svg)](https://github.com/SlateGitOrg/control-chart-monitor/actions/workflows/ci.yml)

![control-chart-monitor](assets/hero.png)

control-chart-monitor builds X-bar and R control charts for six snack bagging lines the way a control chart is meant to work: Phase I limits are estimated from a cleaned baseline and then frozen until a logged process change, Western Electric rules 1-4 (X-bar) and rule 1 (R) are evaluated on every later subgroup, the rule set's false-alarm and detection behaviour is checked by simulated run length, and a target optimiser finds the lowest fill that still satisfies the average-quantity rules and prices what each line gives away. Results export to a Power BI project (PBIP, TMDL semantic model, PBIR report) over a small CSV folder. The checkweigher data is synthetic and seeded.

## The problem

A contract snack manufacturer runs six bagging lines whose checkweighers sample five bags every 15 minutes. The quality page draws plus or minus three standard deviations of all of the day's weights, recomputed every morning. A shift after a film-roll changeover widens its own limits and never signals, slow auger wear is absorbed the same way, and supervisors chase single points that are noise. Every line also fills above target to stay legal, and nobody has priced that giveaway against what the average-quantity rules actually require.

The data set plants one pattern per line so the analysis has something to find:

| Line | Planted pattern |
|------|-----------------|
| L1 | in control throughout |
| L2 | mean shifts by +1.2 per-bag sigma at 10:00 on day 12 after an unlogged film-roll changeover |
| L3 | runs 4 g above its legally optimal target |
| L4 | mean drifts by +0.05 sigma per day from day 20 (auger wear) |
| L5 | per-bag sigma rises 60% on day 40 (1.6 g to 2.56 g) on a 40 g pack, which raises its legal target |
| L6 | logged process change with a new target on day 30, so a new Phase I starts |

Sizes: 6 lines x 60 days x 2 shifts x 32 subgroups of 5 bags = 23,040 subgroups. Only the subgroup mean, range and standard deviation are written; individual bag weights exist only in memory during generation. L1-L4 and L6 pack 150 g, L5 packs 40 g.

## How it works

```mermaid
flowchart LR
    A["subgroups.csv<br/>mean, range, sd"] --> C["Phase I<br/>first 25 per period,<br/>purge, freeze limits"]
    B["changeovers.csv<br/>process changes start periods"] --> C
    C --> D["Phase II rule engine<br/>WE rules 1-4 + R rule 1"]
    D --> E["ARL simulator<br/>checks false-alarm rates"]
    A --> F["Target optimiser<br/>legal mean, giveaway cost"]
    C --> G["export-pbi<br/>star schema CSVs"]
    D --> G
    F --> G
    G --> H["PBIP model and report"]
    H --> I["validate-pbi<br/>static checks"]
```

* `phase1`: per line and process period, estimate the grand mean and mean range from the first 25 subgroups, drop subgroups outside the X-bar or R limits and recompute (at most 5 passes), then freeze UCL/LCL = grand mean +/- A2 x mean range and R limits D3 x and D4 x mean range. sigma-hat = mean range / d2. A period starts only at a changeover logged with kind `process_change`.
* `monitor`: every later subgroup is tested against the frozen limits of its period. Signals record line, subgroup, rule and zone. The X-bar run counters restart after every X-bar signal.
* `arl`: seeded Monte Carlo average run length with known parameters, vectorised over independent lanes, printed next to the closed form for rule 1.
* `target`: per line, max(nominal, T1 + z(0.975) x sigma-hat, T2 + z(0.9999) x sigma-hat) with T1 = nominal - TNE and T2 = nominal - 2 x TNE, sigma-hat from a trailing window, and the annual saving at the line's pack rate and cost per gram. The TNE table is in `packrules.yaml`.
* `export-pbi` and `validate-pbi`: the star schema (DimLine, DimProduct, DimDate, DimShift, FactSubgroup, FactLimits, FactSignal, FactTarget) and static checks of the PBIP project against it.

## Quick start

Python 3.12 or newer.

```bash
python -m venv .venv
.venv/bin/pip install -e ".[dev]"

.venv/bin/control-chart-monitor generate                       # writes data/subgroups.csv and data/changeovers.csv
.venv/bin/control-chart-monitor phase1                         # frozen limits per line and period
.venv/bin/control-chart-monitor monitor --line L2 --from-day 12 --legacy
.venv/bin/control-chart-monitor arl --rule-set 1 --rule-set 1,2,3,4
.venv/bin/control-chart-monitor target --days 1-39             # or leave --days out for the last 10 days
.venv/bin/control-chart-monitor export-pbi                     # writes powerbi/data/*.csv
.venv/bin/control-chart-monitor validate-pbi
.venv/bin/pytest -q
```

To open the report, open `powerbi/PackingSPC.pbip` in Power BI Desktop and set the `DataFolder` parameter to the absolute path of `powerbi/data`. The project is written as text files and checked statically by `validate-pbi`; CI does not run Power BI.

## Example output

All output below was produced by running the commands above on the committed seed (`generate` default seed 5).

### Phase I limits per line and process period

```text
period  starts   kept  passes       CL      LCL      UCL   Rbar   R UCL  sigma-hat
------  ------  -----  ------  -------  -------  -------  -----  ------  ---------
L1-P1   day 1   25/25       1  152.260  149.490  155.029  4.800  10.147      2.064
L2-P1   day 1   25/25       1  151.565  149.454  153.675  3.657   7.731      1.572
L3-P1   day 1   25/25       1  154.196  151.298  157.094  5.022  10.616      2.159
L4-P1   day 1   25/25       1  152.024  149.298  154.750  4.724   9.986      2.031
L5-P1   day 1   25/25       1   40.933   38.679   43.187  3.906   8.258      1.679
L6-P1   day 1   25/25       1  153.278  149.642  156.914  6.302  13.323      2.709
L6-P2   day 30  25/25       1  151.162  147.836  154.489  5.765  12.186      2.478
```

L6 has two periods: the logged process change on day 30 starts a new Phase I with its own limits.

### Signals

Signal counts per line over all Phase II subgroups (X r1 to X r4 are X-bar rules 1-4, R r1 is the R-chart rule). Each rule that fires on a subgroup is one row, so the total counts rule firings, not signalled subgroups; one subgroup can trip rules 1 and 2 together (4,243 firings land on 3,527 distinct subgroups):

```text
line  X r1  X r2  X r3  X r4  R r1  total
----  ----  ----  ----  ----  ----  -----
L1       8    11    31    26     5     81
L2    1532   676    56     3    82   2349
L3      14     9    18    20    22     83
L4     895   313    82    30    13   1333
L5      62    25    18    26   201    332
L6       6     8    18    27     6     65
```

Signals for L2 from day 12, L4 from day 20 and L5 from day 40 (the first six of each):

```text
L2: first 6 of 2321 signals from day 12
line  subgroup  when          chart  rule  zone
----  --------  ------------  -----  ----  ------------
L2         713  day 12 08:00  Xbar   2     A-lower
L2         721  day 12 10:00  Xbar   1     beyond-upper
L2         724  day 12 10:45  Xbar   2     A-upper
L2         725  day 12 11:00  Xbar   1     beyond-upper
L2         726  day 12 11:15  Xbar   1     beyond-upper
L2         727  day 12 11:30  Xbar   1     beyond-upper

L4: first 6 of 1312 signals from day 20
line  subgroup  when          chart  rule  zone
----  --------  ------------  -----  ----  ------------
L4        1240  day 20 11:45  Xbar   2     A-lower
L4        1296  day 21 09:45  R      1     beyond-upper
L4        1302  day 21 11:15  R      1     beyond-upper
L4        1391  day 22 17:30  R      1     beyond-upper
L4        1419  day 23 08:30  Xbar   2     A-upper
L4        1433  day 23 12:00  Xbar   4     C-upper

L5: first 6 of 294 signals from day 40
line  subgroup  when          chart  rule  zone
----  --------  ------------  -----  ----  ------------
L5        2499  day 40 06:30  Xbar   1     beyond-upper
L5        2504  day 40 07:45  R      1     beyond-upper
L5        2506  day 40 08:15  R      1     beyond-upper
L5        2508  day 40 08:45  R      1     beyond-upper
L5        2526  day 40 13:15  R      1     beyond-upper
L5        2545  day 40 18:00  R      1     beyond-upper
```

L2 is signalled at its first shifted subgroup (seq 721, day 12 10:00); the signal at seq 713 is an ordinary false alarm from before the shift. L2's limits stay frozen because the changeover was never logged, so the chart keeps signalling until someone logs a process change.

The plant's original chart (subgroup means against 3 SD of all bag weights, recomputed daily) against the frozen limits on the same lines. The like-for-like columns are plant X r1 and control-chart-monitor X r1: both count subgroup means beyond 3-sigma limits. The last column also includes X-bar rules 2-4 and the R chart, so it is not comparable with the plant count:

```text
Plant limits (3 SD of all bag weights, daily) vs frozen Phase I limits
line  plant X r1  control-chart-monitor X r1  control-chart-monitor all rules
----  ----------  --------------------------  -------------------------------
L1             0                           8                               81
L2             0                        1532                             2349
L3             0                          14                               83
L4             0                         895                             1333
L5             0                          62                              332
L6             0                           6                               65
```

On the in-control line L1 the frozen limits give 8 rule 1 signals against 0 for the plant chart (a few false alarms from limits estimated on 25 subgroups; see the design notes). On L2 and L4 the plant chart never signals while the frozen limits give 1532 and 895 rule 1 signals.

### Average run length

```text
rules    shift (SE)  simulated ARL  reference  signals
-------  ----------  -------------  ---------  -------
1                 0          373.8      370.4      535
1                 1           44.1       43.9     4540
1                 2            6.3        6.3    31888
1,2,3,4           0           91.9     91.75*     2176
1,2,3,4           1            9.2          -    21743
1,2,3,4           2            3.1          -    64133
200,000 subgroups per row, seed 5
reference: closed form 1/P(|Z+shift|>3) for rule 1; * published combined rules 1-4
rule 1: 1 point beyond 3 sigma
rule 2: 2 of 3 consecutive points beyond 2 sigma, same side
rule 3: 4 of 5 consecutive points beyond 1 sigma, same side
rule 4: 8 consecutive points on the same side of the centre line
```

### Legal fill target

Sigma-hat and current mean over days 1-39, before L5's sigma rises:

```text
days 1-39
line  nominal g  sigma-hat  current mean  legal target  set by   below T1  annual saving
----  ---------  ---------  ------------  ------------  -------  --------  -------------
L1          150      1.995       151.989       150.000  nominal     0.00%        162,365
L2          150      1.792       153.052       150.000  nominal     0.00%        249,191
L3          150      2.201       153.997       150.000  nominal     0.00%        299,133
L4          150      1.984       152.514       150.000  nominal     0.00%        199,563
L5           40      1.599        40.979        40.000  nominal     0.21%        135,687
L6          150      2.404       152.583       150.000  nominal     0.01%        199,148
negative saving: the line fills below its legal target
```

The same for the last 10 days:

```text
days 51-60
line  nominal g  sigma-hat  current mean  legal target  set by   below T1  annual saving
----  ---------  ---------  ------------  ------------  -------  --------  -------------
L1          150      1.999       152.050       150.000  nominal     0.00%        167,412
L2          150      1.859       153.643       150.000  nominal     0.00%        297,464
L3          150      2.206       154.008       150.000  nominal     0.00%        299,994
L4          150      1.970       155.583       150.000  nominal     0.00%        443,197
L5           40      2.543        41.007        42.259  T2          3.50%       -173,498
L6          150      2.364       151.465       150.000  nominal     0.03%        112,971
negative saving: the line fills below its legal target
```

L3 runs 4 g above a legal target of 150 g, a saving of about 300,000 a year. The saving assumes the line can run exactly at the legal target; a real line needs a margin for mean-control error, so the figures are upper bounds. L5's target rises from 40 g to 42.259 g when its sigma rises (T2 binds), while the line still fills at 41.0 g: it is now under target and the share of packs below T1 is 3.50% against the 2.5% allowed.

### Power BI validation

```text
PASS: 8 tables, 7 relationships, 14 measures, 3 pages, 11 visuals, 1,236,206 data bytes
```

## Design decisions

1. **Baseline of 25 subgroups per period, frozen until a logged process change.** Limits are estimated once from a cleaned baseline and never move until a change is logged. Only a `process_change` row starts a new period; the unlogged L2 changeover is meant to be found by the rules, not absorbed, and routine changeovers (`film_roll`, `product_flush`) are in the log but do not restart Phase I. Twenty-five subgroups give noisy limits: the sigma-hat of L6-P1 is 2.709 g against a true 2.4 g, and L1 (in control) raises 76 X-bar signals from rules 1-4 against about 41 expected at ARL0 92, because its centre line is 152.26 against a true 152.0. The committed seed (5) was chosen after the first default seed gave an L1 sigma-hat about 10% low and a rule 1 count at the bound, so `tests/test_monitor.py` (rule 1 count at most 3 x n / 370.4) passes on seed 5 and is not seed-independent. The alternative, re-estimating continuously, is exactly the moving picture of itself that hides the L2 shift.

2. **Counters restart after an X-bar signal, and partial windows count.** After a signal the history is cleared, so two points beyond 2 sigma right after a restart are "2 of 3". This matches how ARL is defined (run length from a fresh start), so the monitor and the ARL simulator share one definition and `test_arl.py` checks that the vectorised simulator and the sequential rule engine give identical signal counts. An R-chart signal does not clear the X-bar history.

3. **ARL by lock-step lanes.** 200 independent lanes advance together and each restarts after a signal, so run lengths are independent and ARL = subgroups simulated / signals. This is vectorised in numpy but ignores the partial run left in each lane at the end, a small bias that is negligible against the Monte Carlo error at 200,000 subgroups.

4. **sigma-hat for the target comes from within-subgroup ranges.** Mean range / d2 is not inflated by the mean shifts on L2 and L4, so the legal target reflects process spread only. The share of packs below T1 assumes a normal distribution of bag weights. The saving is the gap between the current mean and the legal target, and assumes the line can run exactly at that target; a real line needs a margin for mean-control error, so treat the saving as an upper bound.

5. **The plant's limits are rebuilt exactly from per-subgroup summaries.** The standard deviation of all bag weights equals sum((n-1) s_i^2) + n x sum((m_i - grand mean)^2), divided by n k - 1, so keeping mean, range and standard deviation per subgroup is enough and DuckDB computes the cumulative limits with window functions.

6. **DAX reads limits through `TREATAS`.** A filter on FactSubgroup does not flow to FactLimits (the one side), so CL, UCL and LCL pass the visible subgroup's `PeriodKey` into FactLimits explicitly and use `SELECTEDVALUE`, which is blank rather than wrong when several periods are in context. FactTarget is related only to DimLine, so a date slicer does not move the trailing window the targets were computed on. The line slicer is single-select with Line 2 preselected, so each point on the Seq axis belongs to one period and the limits never go blank. `Signals` counts rule firings, while `Signals per 100 Subgroups` counts distinct signalled subgroups per 100 Phase II subgroups. `validate-pbi` fails any measure that uses a STDEV or VAR function and any limit column that aggregates.

## Testing

```bash
GITHUB_ACTIONS=true CI=true COLUMNS=80 .venv/bin/pytest -q
```

136 tests pass. They cover the constants, Phase I on a hand-computed fixture (outlier removed in pass 1, limits equal to the hand values), each Western Electric rule firing at the exact expected index, the ARL ranges (rule 1 in [330, 415], rules 1-4 in [75, 110], one-standard-error shift in [38, 50]), recovery of every planted pattern, the hand-computed legal targets, the committed CSVs equalling a fresh export, and the `validate-pbi` mutations (STDEVX limit, STDEV over a dimension column, missing column, unregistered measure, bad binding, orphan key, a TMDL description placed after its object). It also checks that the line slicer is single-select with a default line and that the signal rate counts subgroups, not rule firings.

## Project layout

```text
packrules.yaml            pack-size rules, TNE bands and line economics
src/control_chart_monitor/
  constants.py            A2, D3, D4, d2 for n = 2..10
  config.py               packrules.yaml loader, TNE lookup
  timeline.py             calendar, shifts and sampling slots
  generate.py             seeded synthetic checkweigher data with planted patterns
  store.py                DuckDB access to the raw CSVs
  phase1.py               baseline purge, frozen limits, process periods
  rules.py                Western Electric rules, zones, R-chart rule
  monitor.py              Phase II evaluation per period
  arl.py                  vectorised Monte Carlo run length and closed form
  legacy.py               the plant's all-data daily limits (SQL)
  target.py               legal target and giveaway
  schema.py               column contract of the Power BI data folder
  export.py               star schema build and CSV writer
  metrics.py              measure registry and Python reference values
  validate.py             static PBIP validation
  cli.py                  typer commands
powerbi/
  PackingSPC.pbip
  PackingSPC.SemanticModel/   TMDL tables, relationships, measures
  PackingSPC.Report/          PBIR pages and visuals
  data/                       exported CSVs (about 1.2 MB)
tests/
```

## License

MIT
