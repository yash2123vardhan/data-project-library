# Data project library

Small, tested data projects. Each folder stands alone, with code, data or a script that gets it, a graph, tests and a guide
that says what was found and what the limits are.

See the [publishing schedule](SCHEDULE.md) for all 100 projects and their planned dates.

## Data engineering and SQL

| Project | Question | What it shows |
|---|---|---|
| [Data quality checker](data-engineering-lab/data-quality-checker) | Is this CSV safe to use? | On 170,618 real flights, a contract drafted from past data caught 3 of 10 kinds of planted fault; one that compares columns caught 8 |
| [A/B test toolkit](data-engineering-lab/a-b-test-toolkit) | Did the change really work? | Three common shortcuts give 19% to 39% false alarms instead of 5%, and small tests that win overstate the gain up to 3.9 times |
| [Query speed lab](data-engineering-lab/query-speed-lab) | How much do indexes help? | In PostgreSQL, where rows sit matters as much as how many you read; a common tuning tip made one query 4.3 times slower |

## Linux and automation

| Project | Question | What it shows |
|---|---|---|
| [Log analyzer](linux-automation-toolkit/log-analyzer) | What is going wrong on this server? | An hourly 5% rule missed every slow incident on a busy site; error-budget alerts caught them with almost no false alarms |

## How it works

- Pick a folder, install its `requirements.txt`, and follow its README.
- Real data comes from free public sources, named with dates and links. Where data is made up for practice, the README says so.
- Every project's tests run automatically on each push.
- These projects are built with help from Claude, an AI system made by Anthropic.
