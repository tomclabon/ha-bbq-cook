"""The cook model: from probe readings + settings to everything Home Assistant shows.

`CookEngine.step()` is the desired-state function: given the time and the current probe
readings it returns a Snapshot (pit and meat temperatures, statuses, ETAs, active alerts).
Settings (roles, names, targets, stages...) are plain data the UI edits.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from statistics import mean
from typing import Any

from .alerts import AlertBook
from .estimator import MeatEstimator, PitMonitor

STAGES = ("prepping", "cooking", "resting")
UNITS = ("fahrenheit", "celsius")

PIT_HYSTERESIS_C = 2.0
PIT_LOW_DELAY_S = 120.0
PIT_HIGH_DELAY_S = 60.0
PROBES_LOST_DELAY_S = 120.0
NEW_SESSION_GAP_S = 1800.0  # thermometer silent this long, then back = a new cook

DEFAULT_TARGET_C = 95.0  # 203 F
DEFAULT_PIT_LOW_C = 107.0  # ~225 F
DEFAULT_PIT_HIGH_C = 163.0  # ~325 F


def meat_role(index: int) -> str:
    return f"meat_{index + 1}"


@dataclass
class MeatSettings:
    name: str = ""
    target_c: float = DEFAULT_TARGET_C
    stage: str = "prepping"
    cook_start: float | None = None  # epoch seconds


@dataclass
class Settings:
    roles: list[str]
    labels: list[str]
    meats: list[MeatSettings]
    pit_low_c: float = DEFAULT_PIT_LOW_C
    pit_high_c: float = DEFAULT_PIT_HIGH_C
    notifications: bool = True
    unit: str = "fahrenheit"

    def role_options(self) -> list[str]:
        return ["unused", "pit"] + [meat_role(i) for i in range(len(self.meats))]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None, probe_count: int, meat_count: int) -> Settings:
        data = data or {}
        meats = [MeatSettings(**m) for m in data.get("meats", [])][:meat_count]
        meats += [MeatSettings() for _ in range(meat_count - len(meats))]
        default_roles = ["pit", "meat_1"] + ["unused"] * probe_count
        roles = (data.get("roles") or default_roles)[:probe_count]
        roles += ["unused"] * (probe_count - len(roles))
        labels = (data.get("labels") or [])[:probe_count]
        labels += [""] * (probe_count - len(labels))
        s = cls(
            roles=roles,
            labels=labels,
            meats=meats,
            pit_low_c=data.get("pit_low_c", DEFAULT_PIT_LOW_C),
            pit_high_c=data.get("pit_high_c", DEFAULT_PIT_HIGH_C),
            notifications=data.get("notifications", True),
            unit=data.get("unit", "fahrenheit"),
        )
        s.roles = [r if r in s.role_options() else "unused" for r in s.roles]
        return s


@dataclass(frozen=True)
class MeatView:
    index: int
    name: str
    target_c: float
    stage: str
    cook_start: float | None
    probes: tuple[int, ...]  # 1-based probe numbers currently reading
    temperature_c: float | None  # coldest assigned probe
    status: str  # no_probes | prepping | estimating | cooking | stalled | wont_reach | cooling | ready | resting
    rate_c_per_h: float | None
    eta: float | None  # epoch seconds
    forecast: tuple[tuple[float, float], ...] = ()


@dataclass(frozen=True)
class Snapshot:
    now: float
    readings: tuple[float | None, ...]
    pit_c: float | None
    pit_probes: tuple[int, ...]
    pit_status: str  # no_probes | warming_up | low | ok | high
    lid_open: bool
    meats: tuple[MeatView, ...]
    cook_in_progress: bool
    cook_start: float | None
    alerts: tuple[str, ...] = field(default=())


class CookEngine:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.estimators = [MeatEstimator() for _ in settings.meats]
        self.pit_monitor = PitMonitor()
        self.alerts = AlertBook()
        self.pit_armed = False
        self.last_reading: float | None = None
        self._pit_low = False
        self._pit_high = False

    # ---- commands ----------------------------------------------------------------------

    def set_stage(self, index: int, stage: str, now: float) -> None:
        meat = self.settings.meats[index]
        if stage not in STAGES or stage == meat.stage:
            return
        if stage == "cooking" and meat.stage == "prepping":
            meat.cook_start = now
            self.estimators[index].reset()
        meat.stage = stage

    def acknowledge(self, key: str, now: float, snooze_s: float = 0.0) -> bool:
        """Acknowledge an alert. Acknowledging "meat ready" means it's come off: stage -> resting."""
        if key.startswith("meat_") and key.endswith("_ready") and snooze_s <= 0:
            try:
                index = int(key.split("_")[1]) - 1
            except ValueError:
                return False
            if not 0 <= index < len(self.settings.meats):
                return False
            self.set_stage(index, "resting", now)
            return True
        self.alerts.acknowledge(key, now, snooze_s)
        return True

    def new_session(self) -> None:
        for i, meat in enumerate(self.settings.meats):
            meat.stage, meat.cook_start = "prepping", None
            self.estimators[i].reset()
        self.alerts.clear()
        self.pit_armed = False

    # ---- the model -----------------------------------------------------------------------

    def step(self, now: float, readings: list[float | None], fresh: bool = True) -> Snapshot:
        """Compute everything. `fresh` = readings changed since last step (feeds the estimators)."""
        s = self.settings
        if any(r is not None for r in readings):
            if fresh and self.last_reading is not None and now - self.last_reading > NEW_SESSION_GAP_S:
                self.new_session()
            self.last_reading = now

        def assigned(role: str) -> list[int]:
            return [p for p, r in enumerate(s.roles) if r == role and readings[p] is not None]

        pit_probes = assigned("pit")
        pit = mean(readings[p] for p in pit_probes) if pit_probes else None
        if pit is not None and fresh:
            self.pit_monitor.update(now, pit)
        lid_open = pit is not None and self.pit_monitor.lid_open(now)

        cooking = any(m.stage == "cooking" for m in s.meats)
        if not cooking:
            self.pit_armed = False
        elif pit is not None and pit >= s.pit_low_c:
            self.pit_armed = True

        if pit is None:
            low = high = False
        else:
            low = pit < s.pit_low_c + (PIT_HYSTERESIS_C if self._pit_low else 0.0)
            high = pit > s.pit_high_c - (PIT_HYSTERESIS_C if self._pit_high else 0.0)
        self._pit_low, self._pit_high = low, high
        if pit is None:
            pit_status = "no_probes"
        elif high:
            pit_status = "high"
        elif low:
            pit_status = "low" if self.pit_armed else "warming_up"
        else:
            pit_status = "ok"

        meats = []
        for i, meat in enumerate(s.meats):
            probes = assigned(meat_role(i))
            temp = min(readings[p] for p in probes) if probes else None
            rate = eta = None
            forecast: list[tuple[float, float]] = []
            trend = None
            if temp is not None and meat.stage == "cooking":
                estimator = self.estimators[i]
                if fresh:
                    estimator.update(now, temp, pit, learn=not lid_open)
                e = estimator.estimate(now, meat.target_c, pit)
                rate, trend = e.rate_per_hour, e.trend
                if e.eta_seconds is not None:
                    eta = now + e.eta_seconds
                forecast = estimator.forecast(now, pit, e)
            if temp is None:
                status = "no_probes"
            elif meat.stage in ("prepping", "resting"):
                status = meat.stage
            elif temp >= meat.target_c:
                status = "ready"
            else:
                status = trend or "estimating"
            meats.append(
                MeatView(
                    index=i,
                    name=meat.name or f"Meat {i + 1}",
                    target_c=meat.target_c,
                    stage=meat.stage,
                    cook_start=meat.cook_start,
                    probes=tuple(p + 1 for p in probes),
                    temperature_c=temp,
                    status=status,
                    rate_c_per_h=rate,
                    eta=eta,
                    forecast=tuple(forecast),
                )
            )

        alerts: list[str] = []

        def raise_if(key: str, condition: bool, delay: float = 0.0) -> None:
            if self.alerts.evaluate(key, condition and s.notifications, now, delay):
                alerts.append(key)

        any_assigned = any(readings[p] is not None for p, r in enumerate(s.roles) if r != "unused")
        raise_if("probes_lost", cooking and not any_assigned, PROBES_LOST_DELAY_S)
        raise_if("pit_low", self.pit_armed and low and not lid_open, PIT_LOW_DELAY_S)
        raise_if("pit_high", cooking and high, PIT_HIGH_DELAY_S)
        for m in meats:
            raise_if(f"meat_{m.index + 1}_ready", m.stage == "cooking" and m.status == "ready")

        starts = [m.cook_start for m in s.meats if m.stage != "prepping" and m.cook_start]
        return Snapshot(
            now=now,
            readings=tuple(readings),
            pit_c=pit,
            pit_probes=tuple(p + 1 for p in pit_probes),
            pit_status=pit_status,
            lid_open=lid_open,
            meats=tuple(meats),
            cook_in_progress=cooking,
            cook_start=min(starts) if starts else None,
            alerts=tuple(alerts),
        )
