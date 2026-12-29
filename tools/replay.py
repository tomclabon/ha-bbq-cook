"""Replay a past cook through the cook engine and score its ETA predictions.

Export the history from Home Assistant (History panel -> pick the entities and the time
range -> ⋮ -> Download data), covering the old smoker entities:

  sensor.smoker_probe_N_temperature        probe readings (in --unit)
  input_select.smoker_probe_N_type         Pit / Meat 1..6
  input_number.smoker_meat_N_target        targets (in --unit)
  input_select.smoker_meat_N_stage         Prepping / In Smoker (or Cooking) / Resting
  input_number.smoker_pit_low_threshold, input_number.smoker_pit_high_threshold

    python tools/replay.py history.csv --unit F

For each meat that reached its target, it prints the predicted ETA at points through
the cook against when it actually got there.
"""
from __future__ import annotations

import argparse
import csv
import re
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from custom_components.bbq_cook.core.engine import CookEngine, Settings  # noqa: E402

PROBES = 6
MEATS = 6


def to_c(value: float, unit: str) -> float:
    return (value - 32) / 1.8 if unit == "F" else value


def load(path: str) -> list[tuple[float, str, str]]:
    events = []
    with open(path, newline="") as f:
        for row in csv.DictReader(f):
            when = datetime.fromisoformat(row["last_changed"].replace("Z", "+00:00")).timestamp()
            events.append((when, row["entity_id"], row["state"]))
    events.sort()
    return events


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("csv")
    parser.add_argument("--unit", choices=["F", "C"], default="F")
    parser.add_argument("--prefix", default="smoker", help="old entity prefix (default: smoker)")
    args = parser.parse_args()
    p = re.escape(args.prefix)

    engine = CookEngine(Settings.from_dict({"roles": ["unused"] * PROBES}, PROBES, MEATS))
    readings: list[float | None] = [None] * PROBES
    predictions: dict[int, list[tuple[float, float | None, str]]] = {i: [] for i in range(MEATS)}
    done: dict[int, float] = {}
    started: dict[int, float] = {}
    last_step = 0.0

    for t, entity, state in load(args.csv):
        if m := re.fullmatch(rf"sensor\.{p}_probe_(\d)_temperature", entity):
            try:
                value = float(state)
                readings[int(m[1]) - 1] = to_c(value, args.unit) if value > 0 else None
            except ValueError:
                readings[int(m[1]) - 1] = None
        elif m := re.fullmatch(rf"input_select\.{p}_probe_(\d)_type", entity):
            role = state.lower().replace(" ", "_")
            engine.settings.roles[int(m[1]) - 1] = role if role in engine.settings.role_options() else "unused"
            continue
        elif m := re.fullmatch(rf"input_number\.{p}_meat_(\d)_target", entity):
            try:
                engine.settings.meats[int(m[1]) - 1].target_c = to_c(float(state), args.unit)
            except ValueError:
                pass
            continue
        elif m := re.fullmatch(rf"input_select\.{p}_meat_(\d)_stage", entity):
            stage = {"in smoker": "cooking"}.get(state.lower(), state.lower())
            engine.set_stage(int(m[1]) - 1, stage, t)
            if stage == "cooking":
                started.setdefault(int(m[1]) - 1, t)
            continue
        elif entity == f"input_number.{args.prefix}_pit_low_threshold":
            engine.settings.pit_low_c = to_c(float(state), args.unit)
            continue
        elif entity == f"input_number.{args.prefix}_pit_high_threshold":
            engine.settings.pit_high_c = to_c(float(state), args.unit)
            continue
        else:
            continue
        if t - last_step < 5:  # the thermometer integration publishes every 5 s
            continue
        last_step = t
        snap = engine.step(t, list(readings))
        for meat in snap.meats:
            if meat.stage != "cooking":
                continue
            started.setdefault(meat.index, t)
            if meat.status == "ready":
                done.setdefault(meat.index, t)
            elif meat.index not in done:
                predictions[meat.index].append((t, meat.eta, meat.status))

    def hm(seconds: float) -> str:
        sign = "-" if seconds < 0 else "+"
        seconds = abs(seconds)
        return f"{sign}{int(seconds // 3600)}h{int(seconds % 3600 // 60):02d}m"

    if not done:
        print("No meat reached its target in this history.")
    for i, finished in done.items():
        start = started[i]
        total = finished - start
        print(f"\nMeat {i + 1}: {total / 3600:.1f} h from Cooking to target")
        print("  elapsed   predicted done   error")
        for fraction in (0.25, 0.5, 0.75, 0.9):
            at = start + fraction * total
            before = [pr for pr in predictions[i] if pr[0] <= at]
            if not before:
                print(f"  {fraction:>5.0%}     (no estimate yet)")
                continue
            t, eta, status = before[-1]
            if eta is None:
                print(f"  {fraction:>5.0%}     ({status.replace('_', ' ')})")
                continue
            print(f"  {fraction:>5.0%}     {datetime.fromtimestamp(eta):%H:%M}            {hm(eta - finished)}")


if __name__ == "__main__":
    main()
