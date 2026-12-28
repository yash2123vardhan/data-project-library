# Query speed lab

How much do database indexes help, and what do they cost? This lab builds a table of one million made-up orders and measures it.

![Query time with and without indexes](output/index_speed.png)

## Results from one run

| Query | Without index, ms | With index, ms | Result |
|---|---:|---:|---|
| Find one customer's orders | 22.9 | 0.016 | 1,403x faster |
| Newest 20 orders | 37.8 | 0.015 | 2,588x faster |
| One customer, one month | 22.1 | 0.003 | 7,251x faster |
| Rare status (0.1% of rows) | 29.3 | 0.730 | 40x faster |
| Common status (90% of rows) | 49.6 | 64.7 | 1.3x slower |
| Total of everything | 27.8 | 27.9 | about the same |

Adding 20,000 rows: 8 ms -> 86 ms. File size: 22 MB -> 61 MB.

Your times will differ, because they depend on the computer. The pattern should not.

## What it teaches

- **Indexes shine when you need a few rows.** The database jumps to them instead of reading the whole table.
- **They do not help when you need most rows.** For a status that covers 90% of orders, the index can even be slower, because the database looks up rows one by one.
- **They cannot speed up a total of everything.** Every row must be read anyway.
- **They are not free.** Every index makes the file bigger and adding rows slower. Add the ones your real queries need.
- **Column order matters.** The index on `(customer_id, order_day)` answers "one customer, one month" directly.

## Run it

```bash
pip install -r requirements.txt
python speed_lab.py                  # one million rows
python speed_lab.py --rows 5000000   # bigger
python -m pytest
```

It prints how SQLite ran each query (`EXPLAIN QUERY PLAN`) and saves [`output/results.csv`](output/results.csv).

## How it measures

Each query runs once to warm up, then five times, and the middle time is kept. The lab stops if an index ever changes an answer.

## Limits

- SQLite on one computer. Servers such as PostgreSQL choose plans differently and would often skip the index for the 90% case.
- The data is regular on purpose, and all of it fits in memory.
