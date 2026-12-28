import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import alert_study
import alerts
import analyze_log as al
import make_sample


@pytest.fixture(scope="module")
def log():
    with open(ROOT / "sample/access.log") as f:
        return al.read(f)


def line(ip="192.0.2.1", stamp="01/Dec/2026:10:00:00 +0000", path="/", status=200, end=""):
    return f'{ip} - - [{stamp}] "GET {path} HTTP/1.1" {status} 12 "-" "x"{end}\n'


def test_sample_is_repeatable_and_every_line_is_accounted_for(log):
    assert make_sample.build() == (ROOT / "sample/access.log").read_text().splitlines()
    assert (log.lines, log.bad) == (18_160, 1)


def test_the_planted_outage_is_the_only_page(log):
    found = al.error_alerts(log, 0.999)
    assert [(a["kind"], a["pages"][0][0]) for a in found] == [("page", "/cart")]
    assert "18:00" < al.clock(found[0]["start"])[-5:] < "18:15"


def test_the_planted_slowdown_is_found_and_the_always_slow_page_is_not_blamed_all_day(log):
    assert [(s["page"], s["hour"] % 24) for s in al.slowdowns(log)] == [("/api/search", 10), ("/api/search", 11)]


def test_both_attacks_are_found_and_told_apart(log):
    one, many = al.attacks(log)
    assert (one["kind"], one["top"]) == ("one address", ("198.51.100.23", 1500))
    assert many["kind"] == "many addresses" and many["addresses"] >= 200 and many["top"][1] <= 4


def test_a_day_without_faults_raises_nothing():
    calm = [x for x in make_sample.build() if " 500 " not in x and " 401 " not in x]
    quiet = al.read(calm)
    assert al.error_alerts(quiet, 0.999) == [] and al.attacks(quiet) == []


def test_percentiles_are_within_three_percent():
    times = np.random.default_rng(1).lognormal(-1, 0.7, 20_000)
    log = al.read(line(end=f" {t:.4f}") for t in times)
    (buckets,) = log.times.values()
    for share in (0.5, 0.95, 0.99):
        assert al.percentile(buckets, share) == pytest.approx(np.quantile(times, share), rel=0.03)


def test_ids_are_folded_into_one_page():
    assert al.page_name("/orders/123/items/9?x=1") == "/orders/:id/items/:id"
    assert al.page_name("/v2/users") == "/v2/users"


def test_endless_made_up_addresses_do_not_fill_the_memory():
    log = al.read((line(path=f"/x{i}y") for i in range(500)), max_pages=50)
    assert len(log.pages) <= 51 and log.lines == 500


def test_time_zones_and_escaped_quotes():
    log = al.read([line(stamp="01/Dec/2026:10:00:30 +0000"), line(stamp="01/Dec/2026:11:00:10 +0100"),
                   '192.0.2.1 - - [01/Dec/2026:10:00:00 +0000] "GET / HTTP/1.1" 200 1 "-" "a \\"b\\" c" 0.1\n'])
    assert (len(log.requests), log.lines, log.bad) == (1, 3, 0)


def test_empty_and_unreadable_logs_do_not_crash():
    assert "No readable lines" in al.report(al.read([]), 0.999)
    assert "No readable lines" in al.report(al.read(["nonsense\n"]), 0.999)
    assert "No response times" in al.report(al.read([line()]), 0.999)


def test_burn_rate_by_hand():
    requests = np.full(600, 100)
    errors = np.zeros(600, int)
    errors[300:] = 2                                     # 2% failing against a 0.1% budget is 20x
    on = np.flatnonzero(alerts.burning(requests, errors))
    assert on[0] == 343                                  # 44 minutes x 2 errors passes 14.4 x 0.1% x 6,000 = 86.4
    assert not alerts.burning(requests, np.zeros(600, int)).any()


def test_one_failure_on_a_quiet_night_wakes_nobody():
    requests, errors = np.ones(600, int), np.zeros(600, int)
    errors[300] = 1
    assert not alerts.burning(requests, errors).any()
    assert alerts.burning(requests, errors, least_errors=1).any()


def test_nearby_alerts_are_one_episode():
    on = np.zeros(200, bool)
    on[[10, 11, 30, 150]] = True
    assert alerts.episodes(on) == [(10, 30), (150, 150)]


def test_study_shows_the_same_pattern_on_fewer_months():
    rows = {(r["site"], r["rule"], r["incident"]): r for r in alert_study.study(count=10, seed=1)}
    slow = "3% fail for 3 hours"
    assert rows["busy", "Hourly: 5% and 10 errors", slow]["caught"] < 0.2 < 0.9 < rows["busy", "Error budget (page)", slow]["caught"]
    assert rows["quiet", "5 minutes above 1%", "none"]["false_alarms_per_month"] > 50
    assert rows["quiet", "Error budget (page)", "none"]["false_alarms_per_month"] < 0.5


def test_command_line_reads_standard_input(tmp_path):
    with open(ROOT / "sample/access.log") as f:
        done = subprocess.run([sys.executable, ROOT / "analyze_log.py", "-", "--out", tmp_path], stdin=f, capture_output=True, text=True)
    assert done.returncode == 0 and "/cart" in done.stdout and (tmp_path / "traffic.png").exists()
