"""Make sample/access.log: one made-up day of web traffic with known problems planted.

Addresses come from ranges reserved for documentation, so they belong to nobody.
"""
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path

random.seed(11)
day = datetime(2026, 12, 1, tzinfo=timezone.utc)
PAGES = {"/": 40, "/products": 90, "/cart": 120, "/api/search": 900, "/about": 35, "/login": 110}  # usual speed, ms
lines = []


def add(when, ip, page, status, ms, agent="Mozilla/5.0"):
    lines.append((when, f'{ip} - - [{when:%d/%b/%Y:%H:%M:%S %z}] "GET {page} HTTP/1.1" {status} {random.randint(300, 9000)} "-" "{agent}" {ms / 1000:.3f}'))


for _ in range(12_000):  # ordinary visitors, busiest in the afternoon
    hour = min(23.99, max(0, random.gauss(14, 4.5)))
    page = random.choices(list(PAGES), [30, 25, 10, 15, 5, 15])[0]
    status = random.choices([200, 304, 404, 500], [90, 7, 2.6, 0.4])[0]
    add(day + timedelta(hours=hour), f"192.0.2.{random.randint(1, 250)}", page, status, max(5, random.gauss(PAGES[page], PAGES[page] / 4)))
for _ in range(400):  # planted: the cart breaks between 18:00 and 19:00
    add(day + timedelta(hours=18, seconds=random.uniform(0, 3599)), f"192.0.2.{random.randint(1, 250)}", "/cart", 500, 30)
for i in range(1500):  # planted: one address tries to sign in every second from 03:00
    add(day + timedelta(hours=3, seconds=i), "198.51.100.23", "/login", 401, 60, "python-requests/2")
lines.sort()
out = Path(__file__).parent / "sample" / "access.log"
out.write_text("\n".join(t for _, t in lines[:5000]) + "\nthis line is broken on purpose\n" + "\n".join(t for _, t in lines[5000:]) + "\n")
print(f"Saved {out.name}: {len(lines) + 1:,} lines")
