"""Make sample/access.log: one made-up day of web traffic with four problems planted.

Addresses come from ranges reserved for documentation, so they belong to nobody.
"""
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path

DAY = datetime(2026, 12, 1, tzinfo=timezone.utc)
PAGES = {"/": 40, "/products/{id}": 90, "/cart": 120, "/api/search": 900, "/about": 35, "/login": 110}  # usual speed, ms


def build(seed: int = 11, visits: int = 16_000) -> list[str]:
    rng = random.Random(seed)
    lines = []

    def add(hours, ip, page, status, ms, agent="Mozilla/5.0"):
        when = DAY + timedelta(hours=hours)
        page = page.format(id=rng.randint(1, 5000))
        lines.append((when, f'{ip} - - [{when:%d/%b/%Y:%H:%M:%S %z}] "GET {page} HTTP/1.1" {status} {rng.randint(300, 9000)} "-" "{agent}" {ms / 1000:.3f}'))

    def visitor():
        return f"192.0.2.{rng.randint(1, 250)}"

    for _ in range(visits):  # ordinary visitors, busiest in the afternoon
        hour = rng.triangular(0, 23.999, 14)
        page = rng.choices(list(PAGES), [30, 25, 10, 15, 5, 15])[0]
        status = rng.choices([200, 304, 404, 500], [90, 7.37, 2.6, 0.03])[0]
        if page == "/login" and rng.random() < 0.05:
            status = 401  # people mistype passwords
        ms = max(5, rng.gauss(PAGES[page], PAGES[page] / 4))
        if page == "/api/search" and 10 <= hour < 12:
            ms *= 3  # planted: search slows down from 10:00 to 12:00, without a single error
        add(hour, visitor(), page, status, ms)
    for _ in range(60):  # planted: the cart breaks from 18:00 to 18:40
        add(18 + rng.uniform(0, 40 / 60), visitor(), "/cart", 500, 30)
    for i in range(1500):  # planted: one address tries to sign in every second from 03:00
        add(3 + i / 3600, "198.51.100.23", "/login", 401, 60, "python-requests/2")
    for i in range(600):  # planted: 200 addresses try three passwords each from 21:00
        add(21 + rng.uniform(0, 0.5), f"203.0.113.{i % 200 + 1}", "/login", 401, 60)
    lines.sort()
    text = [line for _, line in lines]
    return text[:5000] + ["this line is broken on purpose"] + text[5000:]


if __name__ == "__main__":
    out = Path(__file__).parent / "sample" / "access.log"
    made = build()
    out.write_text("\n".join(made) + "\n")
    print(f"Saved {out.name}: {len(made):,} lines")
