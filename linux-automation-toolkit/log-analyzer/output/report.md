# Log report

13,900 requests from 251 addresses. 1 lines could not be read.

## Hours with many server errors

- 2026-12-01 18:00: 402 errors, 39% of requests, mostly `/cart`

## Slowest pages

| Page | Requests | Typical | 95% are faster than |
|---|---:|---:|---:|
| `/api/search` | 1,833 | 0.90s | 1.26s |
| `/cart` | 1,583 | 0.11s | 0.17s |
| `/login` | 3,266 | 0.07s | 0.15s |
| `/products` | 3,032 | 0.09s | 0.13s |
| `/` | 3,578 | 0.04s | 0.06s |

## Unusually busy addresses

- 198.51.100.23: 1,500 requests, 100% refused. Looks like password guessing
