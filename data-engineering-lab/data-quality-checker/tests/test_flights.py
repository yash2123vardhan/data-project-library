import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
pytest.importorskip("nycflights13")
import flights_study as ft


def test_planted_faults_on_two_weeks_of_real_flights(tmp_path):
    flights = ft.save_tables(tmp_path)
    part = flights[(flights.month == 7) & (flights.day <= 14)]
    damaged, label = ft.plant(part, each=40)
    assert (label != "").sum() == 40 * len(ft.FAULTS)
    damaged.to_csv(tmp_path / "damaged.csv", index=False)
    contract = json.loads((ROOT / "flights/flights.contract.json").read_text())
    bad = ft.flagged(tmp_path / "damaged.csv", contract, tmp_path)
    missed = {"Wrong but real airline", "Air time 10% too high"}
    for fault in ft.FAULTS:
        share = bad[label == fault].mean()
        assert (share < 0.1) if fault in missed else (share > 0.95), fault
    assert bad[label == ""].mean() < 0.001
