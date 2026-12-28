# Data project library

Small, tested data projects. Each folder stands alone, with code, data or a script that gets it, a graph, tests and a guide
that says what was found and what the limits are.

See the [publishing schedule](SCHEDULE.md) for all 100 projects and their planned dates.

## Data engineering and SQL

| Project | Question | What it shows |
|---|---|---|
| [Data quality checker](data-engineering-lab/data-quality-checker) | Is this CSV safe to use? | Finds all nine kinds of fault planted in a sample file |
| [A/B test toolkit](data-engineering-lab/a-b-test-toolkit) | Did the change really work? | Checking a test 10 times raises false alarms from 5% to about 19% |
| [Query speed lab](data-engineering-lab/query-speed-lab) | How much do indexes help? | Over 1,000 times faster for one customer, but 1.3 times slower when 90% of rows are needed |

## Linux and automation

| Project | Question | What it shows |
|---|---|---|
| [Log analyzer](linux-automation-toolkit/log-analyzer) | What is going wrong on this server? | Finds a planted outage and a password-guessing attempt |

## How it works

- Pick a folder, install its `requirements.txt`, and follow its README.
- Real data comes from free public sources, named with dates and links. Where data is made up for practice, the README says so.
- Every project's tests run automatically on each push.
- These projects are built with help from Claude, an AI system made by Anthropic.
