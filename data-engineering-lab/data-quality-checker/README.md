# Data quality checker

**Question:** Is this CSV safe to load?

**Answer:** You can only tell if someone has written down what "safe" means. Tested on 170,618 real flights with ten kinds
of fault planted, a contract drafted automatically from past data caught 3 kinds. One written by hand, with rules that
compare columns, caught 8. Neither caught the last two.

![Planted faults caught by each contract](output/planted_faults.png)

## Findings

1. **The most costly faults look normal one column at a time.** Kilometres sent as miles, minutes sent as hours and a delay
   that is 15 minutes out all fall inside the usual range. They show up only when columns are compared, for example
   `distance / air_time` must be a possible speed.
2. **A drafted contract is a start, not a finish.** Used exactly as proposed, the January to June draft rejected all 170,618
   rows from July on, because it had learned that the month never goes above 6.5. With its month and date limits removed, it
   set aside 1 real row.
3. **Some faults cannot be found this way.** A wrong but real airline code, or an air time 10% too high, breaks no rule. You
   need a second source to catch those.
4. **The published data has oddities of its own.** The checker found:

| Found in 336,776 real flights | Rows | What it means |
|---|---:|---|
| Tail number not in the aircraft table | 50,094 | An inner join on aircraft would silently lose 15% of flights |
| Destination not in the airport table | 7,602 | Four codes: SJU, BQN, STT and PSE, in Puerto Rico and the US Virgin Islands |
| Speed above 650 mph | 2 | Air time is probably wrong |
| Distance of 17 miles | 1 | A Newark to LaGuardia flight that never left |
| Days with an odd share of cancelled flights | 40 | February 8 and 9 lead, with 51% and 57%, when a [snowstorm shut New York's airports](https://www.newstribune.com/news/2013/feb/09/flights-resume-nyc-airports-after-snowstorm/) |

Full output: [`real_flights.txt`](output/real_flights.txt), [`planted_faults.csv`](output/planted_faults.csv).

## Run it

```bash
pip install -r requirements.txt
python check_csv.py run sample/orders.csv --contract sample/orders.contract.json --split checked
python check_csv.py propose trusted.csv > draft.contract.json     # then edit it by hand
python flights_study.py                                           # repeats the study above, about a minute
python -m pytest
```

```text
status       rows  allowed  check
FAIL           50       10  city: missing, first at line 12 (None)
FAIL            6        0  order_id: repeated key, first at line 1002 (501)
...
1,006 rows, 22 checks: NOT SAFE TO LOAD
938 rows accepted, 68 set aside in checked
```

## A contract

```json
{
  "key": ["order_id"],
  "columns": {"amount": {"type": "number", "max_missing": 0.01, "min": 0, "severity": "error"}},
  "references": [{"column": "city", "file": "cities.csv", "to": "code", "severity": "warn"}],
  "rules": [{"name": "shipped after ordered", "sql": "ship_date >= order_date"}],
  "daily": {"date": "order_date", "blanks": ["amount"]}
}
```

`columns` also takes `max`, `allowed` and `pattern`. See the full [flights contract](flights/flights.contract.json).

## Design choices

| Choice | Reason |
|---|---|
| Everything is read as text first | A bad value becomes a finding with a line number, not a crash halfway through |
| `error` and `warn` are separate | If every oddity stops the load, people turn the check off |
| Exit code 2 for "could not check" | A broken contract must not look like good data, or like bad data |
| A misspelled setting is an error | Otherwise one typing mistake quietly turns a check off |
| Bad rows are set aside with reasons | One bad row should not block a million good ones. No row disappears: accepted + rejected = total |
| Days are compared with the same weekday, using medians | Weekends differ, and one terrible day should not hide itself by moving the average |

**Size:** a 31 MB file took 3.3 seconds and a 310 MB file 30 seconds, both at about 600 to 650 MB of memory, because
[DuckDB](https://duckdb.org) works from disk when a file does not fit. (2 cores, 500 MB limit set for DuckDB, December 28, 2026.)

## Limits

- The faults and the hand-written contract come from the same author, so 8 of 10 is a best case. Unexpected faults will do worse.
- `sql` rules run as code. Only use contracts you trust.
- The 40 odd days include ordinary bad weather. Treat daily warnings as questions, not faults.
- Line numbers are wrong after a cell that contains a line break, or after a line that could not be read.

## Data

Flights leaving New York in 2013, US Bureau of Transportation Statistics, from the
[nycflights13 package](https://github.com/machow/nycflights13) version 0.0.3 (CC0). `sample/orders.csv` is made up by
`make_sample.py`.
