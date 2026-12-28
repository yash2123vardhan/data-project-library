# Query speed lab

**Question:** When is an index worth its cost, and can you trust the database to use it well?

**Answer:** Share of rows read is only half the story. Where the rows sit in the table matters as much. On a 3-million-row
PostgreSQL table, an index read of 10% took 39 ms when the rows sat together and 225 ms when they were scattered. Reading
the whole table took about 143 to 168 ms.

![Time by share of the table read, for three ways of reading](output/pg_crossover.png)

## Findings

| # | Measured | What to do about it |
|---|---|---|
| 1 | With scattered rows, a plain index scan lost to reading the whole table somewhere between 3% and 10%. A bitmap scan, which sorts the lookups by page first, held on until 20% to 35% | Do not use one "index if under 5%" rule. Check `pg_stats.correlation` for the column |
| 2 | With default settings the planner was never worse than 1.4x the best plan in 24 cases | Leave it alone until you have a measured problem |
| 3 | Lowering `random_page_cost` to 1.1, common advice for SSDs, made it choose an index scan at 50% of scattered rows. That took 1,012 ms against 234 ms, **4.3x slower** | Test that setting on your own queries before changing it for a whole server |
| 4 | An index that also stores the needed column cut a 1% read from 25 ms to 4 ms. The index grew from 67 to 95 MB | Worth it for a few hot queries, not as a habit |
| 5 | Five indexes made inserts 6.4x slower and the write-ahead log 3.4x bigger | Drop unused indexes. `pg_stat_user_indexes` shows which are never read |
| 6 | Five indexes on *other* columns barely slowed updates (71 to 79 ms). One index on the *updated* column slowed them 5.4x | Think twice before indexing counters, statuses and "last seen" times |
| 7 | With three linked columns, the planner expected 1,151 rows and got 60,000. Extended statistics fixed the estimate, **but the new plan was 2.4x slower** (256 to 606 ms) | A correct estimate is not a faster query. Check the time as well as the row count |

![Cost of indexes on inserts and updates](output/pg_writes.png)

### Why finding 6 happens

PostgreSQL writes a new copy of a row on every update. If no indexed column changed and the page has room, it links the new
copy inside the same page and leaves every index alone (a "heap-only" update). All updates worked that way in the first four
setups, and none did once the updated column was indexed. The test table leaves half of each page free. On full pages, more
updates would touch the indexes.

### Why finding 7 happens

The planner's default prices assume that random reads often go to disk. Here the whole table was in memory, so thousands of
"expensive" index lookups were really cheap, and the plan based on a wrong estimate won by luck. With a table larger than
memory, the result could reverse.

## Run it

```bash
pip install -r requirements.txt
sudo apt install postgresql          # only the programs are needed; the lab starts its own temporary server
python pg_lab.py                     # 3 million rows, about 2 minutes here
python pg_lab.py --rows 300000       # quick look
python pg_charts.py
python -m pytest
```

No PostgreSQL? `python speed_lab.py` runs a smaller comparison in SQLite, which comes with Python. There, finding one
customer among a million orders took 0.016 ms with an index and 22.9 ms without
([results](output/results.csv), [chart](output/index_speed.png)).

## Method

- **Same values, two layouts.** Two columns hold the numbers 1 to 3,000,000. One follows the order of the table and the other
  is shuffled, so the only difference between them is where the rows sit.
- **Every plan is timed, not only the chosen one.** The lab forces each scan type in turn, checks that PostgreSQL really used
  it, then compares the planner's own choice with the best.
- **Quiet server.** One core, no JIT, no autovacuum. One warm-up run, then the middle of five (three for writes).
- **Tests check behaviour, not speed.** They cover which scan ran, how many pages it touched, whether updates stayed in the
  page, and that forcing a plan never changes the answer. They run on any computer.

Raw results: [crossover](output/pg_crossover.csv), [covering index](output/pg_covering.csv), [writes](output/pg_writes.csv),
[estimates](output/pg_estimates.csv).

## Limits

- **Everything fits in memory.** This measures processor and page work, not disk reads. With a cold cache, scattered reads
  would cost more and indexes would stop paying off sooner.
- One user at a time. Locks and competing queries are not measured.
- One machine with 2 cores and PostgreSQL 16.16, run on December 28, 2026. Your times will differ. Differences under about
  1.4x moved between runs, so treat them as noise.
- All data is made up.
