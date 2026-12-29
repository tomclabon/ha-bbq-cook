"""Alert state: condition held for a delay, minus acknowledgements and snoozes."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass
class _State:
    since: float | None = None
    acked: bool = False
    snoozed_until: float | None = None


class AlertBook:
    def __init__(self) -> None:
        self._states: dict[str, _State] = {}

    def evaluate(self, key: str, condition: bool, now: float, delay: float = 0.0) -> bool:
        """True when the alert should be raised now. Resolving the condition clears ack and snooze."""
        s = self._states.setdefault(key, _State())
        if not condition:
            s.since, s.acked, s.snoozed_until = None, False, None
            return False
        if s.since is None:
            s.since = now
        if now - s.since < delay or s.acked:
            return False
        return s.snoozed_until is None or now >= s.snoozed_until

    def acknowledge(self, key: str, now: float, snooze_s: float = 0.0) -> None:
        """Snooze for snooze_s, or (0) stay quiet until the condition resolves and recurs."""
        s = self._states.setdefault(key, _State())
        if snooze_s > 0:
            s.snoozed_until = now + snooze_s
        else:
            s.acked = True

    def clear(self) -> None:
        self._states.clear()
