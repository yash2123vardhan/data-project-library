import gzip
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import analyze_log as al


@pytest.fixture(scope="module")
def log():
    return al.read(ROOT / "sample/access.log")


def test_all_good_lines_are_read_and_the_broken_one_is_counted(log):
    assert (len(log[0]), log[1]) == (13_900, 1)


def test_planted_outage_is_the_only_one_found(log):
    found = al.server_errors(log[0])
    assert [(h.hour, page) for h, _, _, page in found] == [(18, "/cart")]
    assert found[0][1] >= 400


def test_password_guessing_is_found(log):
    assert al.busy_visitors(log[0]) == [("198.51.100.23", 1500, 100.0)]


def test_slowest_page(log):
    assert al.slow_pages(log[0])[0][0] == "/api/search"


def test_zipped_logs_and_logs_without_times(tmp_path):
    p = tmp_path / "a.log.gz"
    with gzip.open(p, "wt") as f:
        f.write('192.0.2.1 - - [01/Dec/2026:10:00:00 +0000] "GET /a?x=1 HTTP/1.1" 200 12 "-" "x"\n')
    rows, bad = al.read(p)
    assert rows[0]["path"] == "/a" and rows[0]["secs"] is None and bad == 0
    assert "No response times" in al.report(rows, bad)
