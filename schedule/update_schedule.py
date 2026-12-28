"""Write SCHEDULE.md from plan.csv. A project counts as published once its folder has a README."""
import csv
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def load_plan(path=ROOT / "schedule" / "plan.csv"):
    with open(path, newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def is_published(row, root=ROOT):
    return (root / row["folder"] / "README.md").is_file()


def nice_date(text):
    day = date.fromisoformat(text)
    return f"{day:%a} {day:%b} {day.day}, {day.year}"


def render(plan, root=ROOT):
    waiting = [row for row in plan if not is_published(row, root)]
    lines = [
        "# Publishing schedule",
        "",
        f"**{len(plan) - len(waiting)} of {len(plan)} projects published.**",
        "",
    ]
    if waiting:
        lines += [f"Next: **{waiting[0]['project']}**, planned for {nice_date(waiting[0]['planned_date'])}.", ""]
    lines += [
        "Dates are plans and can move. This page is made by `schedule/update_schedule.py`, "
        "which GitHub runs after each push to main.",
        "",
        "| No. | Planned date | Project | Question | Area | Status |",
        "|---|---|---|---|---|---|",
    ]
    for row in plan:
        done = is_published(row, root)
        name = f"[{row['project']}]({row['folder']})" if done else row["project"]
        lines.append(
            f"| {row['number']} | {nice_date(row['planned_date'])} | {name} | {row['question']} "
            f"| {row['area']} | {'✅ Published' if done else 'Planned'} |"
        )
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    (ROOT / "SCHEDULE.md").write_text(render(load_plan()), encoding="utf-8")
