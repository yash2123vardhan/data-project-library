# Data quality checker

Point it at a CSV and it tells you what is wrong before the data causes trouble.

![Rows affected by each problem](output/issues.png)

## Run it

```bash
pip install -r requirements.txt
python make_sample.py                                          # made-up orders with planted faults
python check_csv.py sample/orders.csv --rules sample/rules.json
python -m pytest
```

It prints a table and writes `output/report.html` and `output/issues.png`. It never changes your file.

## What it checks

| Check | Meaning |
|---|---|
| missing | Empty cells, or cells that only hold spaces |
| extra spaces | `" paid"` instead of `"paid"` |
| repeated row | The whole row appears twice |
| not a number | Text in a column where at least 80% of values are numbers |
| not a date | Impossible dates in a column with "date" in its name (expects `YYYY-MM-DD`) |
| extreme value | More than three times the middle spread (IQR) outside the middle half of the data |
| only one value | The column never changes, so it may be useless. This is a note, not a fault |

Add your own rules in JSON: `unique`, `allowed`, `min` and `max`. See [`sample/rules.json`](sample/rules.json).

## Does it work?

The sample has faults planted on purpose, such as 50 missing cities and 4 impossible dates. The tests check that every one is found with the right count.

## Use it in a pipeline

It exits with code 1 when it finds a problem and 0 when it does not, so a scheduled job can stop before loading bad data.

## Limits

- An extreme value is not always wrong. Look before you delete.
- The whole file is loaded into memory, so very large files need a different tool.
- It cannot tell whether a believable value is true.
