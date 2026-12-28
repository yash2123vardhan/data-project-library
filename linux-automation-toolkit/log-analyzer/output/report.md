# Log report

18,160 requests, 2026-12-01 00:06 to 2026-12-01 23:55 UTC. 1 lines could not be read.

**99.648% answered without a server error; the target is 99.900%.** This log used 3.5x the errors that the target allows for its traffic.

## Error alerts

- **Page** at 2026-12-01 18:08, until 2026-12-01 19:06: 60 errors, `/cart` 100%

## Pages slower than their own usual

- `/api/search` at 2026-12-01 10:00: slowest 5% took over 3.73s, usually 1.28s
- `/api/search` at 2026-12-01 11:00: slowest 5% took over 3.73s, usually 1.28s

## Bursts of refused requests

- 2026-12-01 03:00 to 2026-12-01 03:30: 1,500 refused, from 1 addresses (one address, 198.51.100.23)
- 2026-12-01 21:00 to 2026-12-01 21:30: 603 refused, from 203 addresses (many addresses, none with more than 3)
