# Log analyzer

Reads a web-server log and tells you what went wrong: when errors spiked, which pages are slow, and who is behaving oddly.

![Requests and errors by hour](output/traffic.png)

## Run it

```bash
pip install -r requirements.txt
python make_sample.py                       # one made-up day of traffic
python analyze_log.py sample/access.log
python -m pytest
```

On a real server: `python analyze_log.py /var/log/nginx/access.log`. Files ending in `.gz` work too. The log is only read, never changed.

## What it found in the sample

- **An outage:** the cart page failed about 400 times between 18:00 and 19:00.
- **Password guessing:** one address tried to sign in 1,500 times from 03:00, and every try was refused.
- **A slow page:** `/api/search` typically takes 0.90 seconds, far longer than any other page.

These problems were planted on purpose, and the tests check that all of them are found. The full output is in [`output/report.md`](output/report.md).

## What counts as a problem

| Finding | Rule |
|---|---|
| Error spike | At least 10 server errors (5xx) in an hour, and at least 5% of that hour's requests |
| Slow page | Ranked by the time that 95% of its requests beat |
| Busy address | At least 100 requests and 20 times the usual number. More than half refused looks like password guessing |

## Showing response times

Nginx does not log these by default. Add `$request_time` to the end of your `log_format` line. Without it, everything else still works.

## Limits

- Several people can share one address, so a busy address is a clue, not proof.
- It reads the common Nginx and Apache "combined" format only.
- Real logs hold visitors' addresses. Do not publish them.
