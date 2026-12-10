"""
simulator.py - software-only community data simulator (no hardware needed).

Simulates four live parameters:
  * Air quality   : PM2.5 (ug/m3) and AQI (derived from PM2.5, US EPA breakpoints)
  * Noise         : dB(A)
  * Energy        : community consumption, kWh per interval
  * Waste         : smart-bin fill % across a fleet of bins (mean + max reported)

Each parameter follows a mean-reverting random walk (Ornstein-Uhlenbeck style)
towards a scenario-specific target, so switching scenarios produces a smooth,
realistic transition rather than a jump.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Dict, List

SCENARIOS = ["Normal", "High Pollution / Noise", "High Energy / Waste"]

# Per-scenario targets: (mean, volatility)
_TARGETS: Dict[str, Dict[str, tuple]] = {
    "Normal": {
        "pm25": (18.0, 2.5), "noise": (52.0, 1.8),
        "energy": (400.0, 14.0), "bin_rate": (0.9, 0.25),
    },
    "High Pollution / Noise": {
        "pm25": (105.0, 9.0), "noise": (79.0, 3.0),
        "energy": (430.0, 16.0), "bin_rate": (1.0, 0.3),
    },
    "High Energy / Waste": {
        "pm25": (24.0, 3.0), "noise": (58.0, 2.0),
        "energy": (790.0, 28.0), "bin_rate": (3.2, 0.6),
    },
}

# US EPA PM2.5 (24h) -> AQI breakpoints: (C_lo, C_hi, I_lo, I_hi)
_AQI_BP = [
    (0.0, 9.0, 0, 50), (9.1, 35.4, 51, 100), (35.5, 55.4, 101, 150),
    (55.5, 125.4, 151, 200), (125.5, 225.4, 201, 300), (225.5, 500.4, 301, 500),
]


def pm25_to_aqi(pm25: float) -> int:
    pm25 = max(0.0, min(pm25, 500.4))
    pm25 = math.floor(pm25 * 10) / 10  # EPA truncates to 0.1
    for c_lo, c_hi, i_lo, i_hi in _AQI_BP:
        if pm25 <= c_hi:
            return round((i_hi - i_lo) / (c_hi - c_lo) * (pm25 - c_lo) + i_lo)
    return 500


def aqi_category(aqi: float) -> str:
    for limit, name in [(50, "Good"), (100, "Moderate"), (150, "Unhealthy (Sensitive)"),
                        (200, "Unhealthy"), (300, "Very Unhealthy")]:
        if aqi <= limit:
            return name
    return "Hazardous"


@dataclass
class CommunitySimulator:
    """Stateful generator: call .step() to get the next reading."""

    scenario: str = "Normal"
    n_bins: int = 8
    interval_minutes: int = 5          # simulated time covered by one tick
    seed: int | None = None
    clock: datetime = field(default_factory=lambda: datetime.now().replace(microsecond=0))
    _rng: random.Random = field(init=False, repr=False)
    _pm25: float = field(init=False, default=18.0)
    _noise: float = field(init=False, default=52.0)
    _energy: float = field(init=False, default=400.0)
    _bins: List[float] = field(init=False, default_factory=list)

    def __post_init__(self) -> None:
        self._rng = random.Random(self.seed)
        self._bins = [self._rng.uniform(15, 55) for _ in range(self.n_bins)]

    # -- helpers -----------------------------------------------------------
    def _revert(self, x: float, mean: float, vol: float, speed: float = 0.25) -> float:
        return x + speed * (mean - x) + self._rng.gauss(0, vol)

    def _diurnal_energy_factor(self) -> float:
        """Evening peak (~19:00) and night trough, +-15 %."""
        h = self.clock.hour + self.clock.minute / 60
        return 1.0 + 0.15 * math.sin((h - 13) / 24 * 2 * math.pi)

    # -- main API ----------------------------------------------------------
    def step(self) -> Dict[str, float]:
        t = _TARGETS[self.scenario]
        self.clock += timedelta(minutes=self.interval_minutes)

        self._pm25 = max(2.0, self._revert(self._pm25, *t["pm25"]))
        # occasional noise spike (traffic horn, construction)
        spike = self._rng.uniform(6, 14) if self._rng.random() < 0.06 else 0.0
        self._noise = max(30.0, self._revert(self._noise, *t["noise"]))
        noise_now = self._noise + spike
        self._energy = max(150.0, self._revert(
            self._energy, t["energy"][0] * self._diurnal_energy_factor(), t["energy"][1]))

        rate_mean, rate_vol = t["bin_rate"]
        for i, level in enumerate(self._bins):
            level += max(0.0, self._rng.gauss(rate_mean, rate_vol))
            # collection truck: reliable in Normal, slow when scenario is stressed
            stressed = self.scenario == "High Energy / Waste"
            trigger, pickup_p = (90, 0.04) if stressed else (65, 0.6)
            if level >= trigger and self._rng.random() < pickup_p:
                level = self._rng.uniform(2, 8)
            self._bins[i] = min(100.0, level)

        return {
            "timestamp": self.clock,
            "pm25": round(self._pm25, 1),
            "aqi": pm25_to_aqi(self._pm25),
            "noise_db": round(noise_now, 1),
            "energy_kwh": round(self._energy, 1),
            "bin_fill_avg": round(sum(self._bins) / len(self._bins), 1),
            "bin_fill_max": round(max(self._bins), 1),
            "bins_over_85": sum(b >= 85 for b in self._bins),
            "scenario": self.scenario,
        }

    def set_scenario(self, scenario: str) -> None:
        if scenario not in SCENARIOS:
            raise ValueError(f"Unknown scenario: {scenario}")
        self.scenario = scenario

    def warm_up(self, n: int = 60) -> List[Dict[str, float]]:
        """Pre-generate history so charts are populated on first load."""
        self.clock -= timedelta(minutes=self.interval_minutes * n)
        return [self.step() for _ in range(n)]
