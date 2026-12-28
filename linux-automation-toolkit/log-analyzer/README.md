# Log analyzer

**Question:** What is going wrong on this server, and which problems deserve to wake someone up?

**Answer:** Alert on how fast errors use up the budget your target allows, not on a fixed error rate. Over 100 simulated months
per case, a simple "5% of requests in an hour" rule missed almost every slow incident. A "1% in five minutes" rule caught
everything but raised 94 false alarms a month on a quiet site. The error-budget rule, with tickets for slow leaks, caught 95%
or more of every incident type with almost no false alarms.

![Incidents caught and false alarms by alert rule](output/alert_study.png)

## Findings

| Incident on a busy site | Hourly 5% rule | Error-budget page |
|---|---|---|
| Everything fails for 10 minutes | caught, after about 32 minutes | caught, after 1 minute |
| 20% fail for 30 minutes | 98% caught, after 49 minutes | all caught, after 5 minutes |
| 3% fail for 3 hours | **never caught** | all caught, after 29 minutes |
| 0.5% fail for 2 days | **never caught** | 1% paged. The slower ticket alert caught all, after about 12 hours |

- **No single rule does everything.** The page alert ignores a slow leak on purpose, because nobody needs waking for it. That
  is what the ticket alert is for.
- **"100% caught" can mean nothing.** On the quiet site the five-minute rule goes off about three times a day whatever happens, so
  it is bound to be on during an incident.
- **Quiet sites need a floor.** At 8 requests a minute, one failure can look like a disaster. The rule here also asks for 10
  errors. The price: it missed 4% to 5% of the short and medium incidents on the quiet site.

All numbers, including waiting times: [`alert_study.csv`](output/alert_study.csv).

## What the analyzer reports

![Traffic and error budget for the sample day](output/traffic.png)

The sample is one made-up day with four problems planted. The analyzer finds all four, and the tests check it:

| Planted | How it is found |
|---|---|
| The cart breaks from 18:00 to 18:40 | Error-budget alert at 18:08, with `/cart` behind all 60 errors |
| Search takes three times as long from 10:00 to 12:00, with no errors | Each page is compared with **its own** usual time, so a page that is always slow is not blamed every hour |
| One address tries 1,500 passwords | Burst of refused requests, "one address" |
| 200 addresses try 3 passwords each | The same check, "many addresses". Counting requests per address cannot see this one |

Full report: [`report.md`](output/report.md).

## Run it

```bash
pip install -r requirements.txt
python analyze_log.py sample/access.log
python analyze_log.py /var/log/nginx/access.log --target 0.995
zcat access.log.*.gz | python analyze_log.py -       # many files at once
python alert_study.py                                # repeats the study above, about 10 seconds
python -m pytest
```

Nginx does not log response times by default. Add `$request_time` to the end of your `log_format` line. Without it,
everything else still works.

## Built for large logs

- It reads one line at a time and keeps only totals. A log of 18,160 requests and one of 1.8 million both needed about 69 MB
  of memory, at roughly 340,000 lines a second (one core, December 28, 2026). The long log repeats the same day, so a log with
  many more addresses, pages or days needs more.
- Response times go into buckets 5% wide, which keeps any percentile within about 3%.
- `/orders/123` and `/orders/456` count as one page. After 2,000 pages the rest are grouped, because scanners invent addresses
  without end.

## Method

- **Error budget:** a 99.9% target allows 0.1% of requests to fail. Burn rate 1 uses exactly that. A page needs 14.4x over both 1
  hour and 5 minutes, or 6x over both 6 hours and 30 minutes. A ticket needs 1x over both 3 days and 6 hours. The long window shows that it
  matters, the short one that it is still happening. Source: Google,
  [The Site Reliability Workbook, chapter 5](https://sre.google/workbook/alerting-on-slos/), table 5-8.
- **Slowdown:** the slowest 5% of a page's requests took at least twice as long as in that page's middle hour. It needs 20
  requests in the hour and 5 such hours.
- **Attack:** at least 50 refused requests (401 or 403) in 10 minutes, and 10 times the usual number.
- **Study:** 30-day months, traffic that rises and falls each day, 0.03% normal errors, and one incident at a random time. An
  alert up to an hour after the incident still counts as caught.

## Limits

- The study uses simulated traffic. Real errors come in clumps, so expect more false alarms than shown here.
- It reads finished logs. For live alerts, put the same windows into your monitoring system.
- A problem that lasts more than half the log looks "usual", and will not be reported as a slowdown.
- An address is not a person. Offices and phone networks share one, so treat attack findings as leads.
- Only the Nginx and Apache "combined" format is read.
- Real logs hold visitors' addresses. Do not publish them.
