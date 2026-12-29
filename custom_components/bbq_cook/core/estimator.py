"""Temperature smoothing and time-to-target estimation. Degrees C, seconds.

Model: meat warms like a body in an oven (Newton's law of heating)

    dT/dt = k * (T_pit - T)

k is learned online from the smoothed rate and the pit-meat gap, with exponential
forgetting so it re-learns after wrapping. Given k, the time to reach the target is

    eta = ln((T_pit - T) / (T_pit - T_target)) / k

During the stall, evaporative cooling makes k collapse; we report "stalled" rather
than an ETA. Without a pit probe we fall back to extrapolating the current rate.
"""
from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass

HOUR = 3600.0

STALL_LOW_C = 60.0
STALL_HIGH_C = 82.0
STALL_K_FRACTION = 0.35  # k below this fraction of its pre-stall peak = stalled
MIN_HISTORY_S = 600  # don't estimate until we've watched the meat this long
MIN_GAP_C = 5.0  # ignore samples where pit and meat are nearly equal (k is ill-defined)


class TrendFilter:
    """Kalman filter with a constant-rate model: tracks temperature and its rate (C/s)."""

    RESTART_AFTER_S = 600

    def __init__(self, accel_sd: float, meas_sd: float = 0.15) -> None:
        self.q = accel_sd**2
        self.r = meas_sd**2
        self.t: float | None = None
        self.x = 0.0
        self.v = 0.0
        self.p00 = self.p01 = self.p11 = 0.0

    def update(self, t: float, z: float) -> None:
        if self.t is None or t - self.t > self.RESTART_AFTER_S:
            self.t, self.x, self.v = t, z, 0.0
            self.p00, self.p01, self.p11 = self.r, 0.0, 0.01**2
            return
        dt = t - self.t
        if dt <= 0:
            return
        self.t = t
        q = self.q
        # predict
        x = self.x + self.v * dt
        p00 = self.p00 + 2 * dt * self.p01 + dt * dt * self.p11 + q * dt**4 / 4
        p01 = self.p01 + dt * self.p11 + q * dt**3 / 2
        p11 = self.p11 + q * dt * dt
        # update
        s = p00 + self.r
        k0, k1 = p00 / s, p01 / s
        y = z - x
        self.x = x + k0 * y
        self.v = self.v + k1 * y
        self.p00, self.p01, self.p11 = (1 - k0) * p00, (1 - k0) * p01, p11 - k1 * p01


class NewtonFit:
    """Least-squares fit of rate = k * gap, with exponential forgetting (time constant tau)."""

    def __init__(self, tau_s: float = 2700.0) -> None:
        self.tau = tau_s
        self.sxx = 0.0
        self.sxy = 0.0
        self.t: float | None = None

    def add(self, t: float, gap: float, rate: float) -> None:
        if self.t is None:
            self.t = t
            return
        dt = t - self.t
        if dt <= 0:
            return
        self.t = t
        decay = math.exp(-dt / self.tau)
        w = min(dt, 60.0)
        self.sxx = self.sxx * decay + gap * gap * w
        self.sxy = self.sxy * decay + gap * rate * w

    @property
    def k(self) -> float | None:
        return self.sxy / self.sxx if self.sxx > 1e-9 else None


@dataclass(frozen=True)
class Estimate:
    temperature: float  # smoothed, C
    rate_per_hour: float  # C/h
    trend: str  # estimating | cooking | stalled | wont_reach | cooling
    eta_seconds: float | None  # from now; 0 when at/over target
    k: float | None  # 1/s


class MeatEstimator:
    def __init__(self) -> None:
        self.filter = TrendFilter(accel_sd=2e-5)
        self.fit = NewtonFit()
        self.start: float | None = None
        self.k_peak = 0.0

    def reset(self) -> None:
        self.__init__()

    def update(self, t: float, temp: float, pit: float | None, learn: bool = True) -> None:
        self.filter.update(t, temp)
        if self.start is None:
            self.start = t
        if pit is None or not learn:
            return
        gap = pit - self.filter.x
        if gap > MIN_GAP_C:
            self.fit.add(t, gap, self.filter.v)
        k = self.fit.k
        if k is not None and self.filter.x < STALL_LOW_C and t - self.start >= MIN_HISTORY_S:
            self.k_peak = max(self.k_peak, k)

    def estimate(self, t: float, target: float, pit: float | None) -> Estimate:
        temp, rate = self.filter.x, self.filter.v
        rate_h = rate * HOUR
        k = self.fit.k if pit is not None else None

        def est(trend: str, eta: float | None = None) -> Estimate:
            return Estimate(temp, rate_h, trend, eta, k)

        if self.start is None or t - self.start < MIN_HISTORY_S:
            return est("estimating")
        if temp >= target:
            return est("cooking", 0.0)
        if rate_h < -2:
            return est("cooling")
        if STALL_LOW_C <= temp <= STALL_HIGH_C:
            weak_k = self.k_peak > 0 and (k is None or k < STALL_K_FRACTION * self.k_peak)
            if (weak_k or (pit is None and rate_h < 2)) and rate_h < 3:
                return est("stalled")
        if pit is not None:
            if pit <= target + 0.5:
                return est("wont_reach")
            if k is not None and k > 0:
                return est("cooking", math.log((pit - temp) / (pit - target)) / k)
            return est("estimating")
        if rate_h > 0.5:
            return est("cooking", (target - temp) / rate)
        return est("estimating")

    @staticmethod
    def forecast(
        t: float, pit: float | None, e: Estimate, step: float = 300.0, horizon: float = 8 * HOUR
    ) -> list[tuple[float, float]]:
        """Predicted (epoch seconds, C) points from now until just past the ETA."""
        if e.eta_seconds is None or e.eta_seconds <= 0:
            return []
        end = min(e.eta_seconds + 2 * step, horizon)
        points = []
        for i in range(int(end // step) + 1):
            dt = i * step
            if pit is not None and e.k:
                y = pit - (pit - e.temperature) * math.exp(-e.k * dt)
            else:
                y = e.temperature + e.rate_per_hour / HOUR * dt
            points.append((t + dt, y))
        return points


class PitMonitor:
    """Detects the lid/door being opened: a sharp pit drop. Estimation pauses and low-pit alerts wait."""

    DROP_C = 12.0
    WINDOW_S = 90.0
    HOLD_S = 300.0

    def __init__(self) -> None:
        self.history: deque[tuple[float, float]] = deque()
        self.lid_until = 0.0

    def update(self, t: float, pit: float) -> None:
        self.history.append((t, pit))
        while self.history and t - self.history[0][0] > self.WINDOW_S:
            self.history.popleft()
        if max(p for _, p in self.history) - pit >= self.DROP_C:
            self.lid_until = t + self.HOLD_S

    def lid_open(self, t: float) -> bool:
        return t < self.lid_until
