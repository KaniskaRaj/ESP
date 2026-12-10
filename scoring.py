"""
scoring.py - thresholds, alerts, Composite Sustainability Score (0-100) and
SDG-mapped recommendations.

Sub-scores (0-100, higher = better) are piecewise-linear over documented
breakpoints, then combined with weights into one composite score.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List

# ---- Thresholds (warn / critical) ------------------------------------------
# AQI bands follow US EPA; noise follows WHO community guidance (55 dB day
# outdoor, 70 dB = sustained-exposure harm); energy/waste are community-level
# design values that can be tuned in one place here.
THRESHOLDS = {
    "aqi":        {"warn": 100, "crit": 150, "unit": "",      "label": "AQI"},
    "pm25":       {"warn": 35.4, "crit": 55.4, "unit": "µg/m³", "label": "PM2.5"},
    "noise_db":   {"warn": 65,  "crit": 75,  "unit": "dB",    "label": "Noise"},
    "energy_kwh": {"warn": 550, "crit": 700, "unit": "kWh",   "label": "Energy"},
    "bin_fill":   {"warn": 70,  "crit": 85,  "unit": "%",     "label": "Smart-bin fill"},
}

# (metric value, score) anchor points; scores are interpolated between them.
_CURVES = {
    "air":    [(0, 100), (50, 100), (100, 70), (150, 40), (200, 15), (300, 0)],   # AQI
    "noise":  [(40, 100), (55, 100), (65, 70), (75, 35), (90, 0)],                # dB
    "energy": [(0, 100), (450, 100), (550, 70), (700, 35), (900, 0)],             # kWh
    "waste":  [(0, 100), (50, 100), (70, 70), (85, 35), (100, 0)],                # fill %
}

WEIGHTS = {"air": 0.30, "noise": 0.20, "energy": 0.25, "waste": 0.25}

# Which SDG each indicator informs (with the matching UN target)
SDG_MAP = {
    "air":    {"SDG 11": 0.6, "SDG 13": 0.4},   # 11.6.2 air quality / 13.2 emissions
    "noise":  {"SDG 11": 1.0},                  # 11.6 environmental impact of cities
    "energy": {"SDG 12": 0.5, "SDG 13": 0.5},   # 12.2 efficiency / 13.2 climate action
    "waste":  {"SDG 12": 0.6, "SDG 11": 0.4},   # 12.5 waste reduction / 11.6.1 collection
}
SDG_TITLES = {
    "SDG 11": "Sustainable Cities & Communities",
    "SDG 12": "Responsible Consumption & Production",
    "SDG 13": "Climate Action",
}


def _interp(x: float, pts) -> float:
    if x <= pts[0][0]:
        return float(pts[0][1])
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        if x <= x1:
            return y0 + (y1 - y0) * (x - x0) / (x1 - x0)
    return float(pts[-1][1])


def sub_scores(r: Dict) -> Dict[str, float]:
    """r needs: aqi, noise_db, energy_kwh, bin_fill_avg, bin_fill_max."""
    # Waste is judged on a blend of the average and the worst bin (overflow matters)
    waste_level = 0.6 * r["bin_fill_avg"] + 0.4 * r["bin_fill_max"]
    return {
        "air": _interp(r["aqi"], _CURVES["air"]),
        "noise": _interp(r["noise_db"], _CURVES["noise"]),
        "energy": _interp(r["energy_kwh"], _CURVES["energy"]),
        "waste": _interp(waste_level, _CURVES["waste"]),
    }


WEAKEST_LINK = 0.3   # share of the score driven by the worst indicator


def composite_score(subs: Dict[str, float]) -> float:
    """70 % weighted average + 30 % weakest indicator, so one failing parameter
    cannot be hidden by three healthy ones."""
    weighted = sum(subs[k] * w for k, w in WEIGHTS.items())
    return round((1 - WEAKEST_LINK) * weighted + WEAKEST_LINK * min(subs.values()), 1)


def sdg_scores(subs: Dict[str, float]) -> Dict[str, float]:
    """Weighted average of the indicator sub-scores contributing to each SDG."""
    num: Dict[str, float] = {}
    den: Dict[str, float] = {}
    for ind, mapping in SDG_MAP.items():
        for sdg, w in mapping.items():
            num[sdg] = num.get(sdg, 0) + subs[ind] * w
            den[sdg] = den.get(sdg, 0) + w
    return {sdg: round(num[sdg] / den[sdg], 1) for sdg in num}


def grade(score: float) -> Dict[str, str]:
    if score >= 80:
        return {"band": "Sustainable", "color": "#1a9850"}
    if score >= 60:
        return {"band": "Needs Attention", "color": "#e6a700"}
    if score >= 40:
        return {"band": "At Risk", "color": "#f46d43"}
    return {"band": "Critical", "color": "#d73027"}


def level_for(metric: str, value: float) -> str:
    th = THRESHOLDS[metric]
    if value >= th["crit"]:
        return "critical"
    if value >= th["warn"]:
        return "warning"
    return "ok"


@dataclass
class Alert:
    level: str      # "critical" | "warning"
    metric: str
    message: str


def evaluate_alerts(r: Dict) -> List[Alert]:
    out: List[Alert] = []

    def add(metric_key, value, text_fmt):
        lvl = level_for(metric_key, value)
        if lvl != "ok":
            th = THRESHOLDS[metric_key]
            limit = th["crit"] if lvl == "critical" else th["warn"]
            out.append(Alert(lvl, th["label"], text_fmt.format(v=value, lim=limit)))

    add("aqi", r["aqi"], "AQI {v:.0f} exceeds {lim} (PM2.5 " + f"{r['pm25']:.1f}" + " µg/m³)")
    add("noise_db", r["noise_db"], "Noise {v:.1f} dB exceeds {lim} dB")
    add("energy_kwh", r["energy_kwh"], "Load {v:.0f} kWh exceeds {lim} kWh")
    add("bin_fill", r["bin_fill_max"], "Fullest bin at {v:.0f}% (limit {lim}%)")
    if r.get("bins_over_85", 0) >= 3:
        out.append(Alert("critical", "Smart-bin fill",
                         f"{r['bins_over_85']} bins are ≥85 % full - collection backlog"))
    out.sort(key=lambda a: 0 if a.level == "critical" else 1)
    return out


# ---- Recommendations --------------------------------------------------------
def recommendations(r: Dict, subs: Dict[str, float]) -> List[Dict]:
    """Rule-based, prioritised actions; each tagged with the SDG it advances."""
    recs: List[Dict] = []

    def rec(priority, sdg, area, action, why):
        recs.append({"priority": priority, "sdg": sdg, "area": area, "action": action, "why": why})

    a = r["aqi"]
    if a >= 150:
        rec("High", "SDG 11 / SDG 13", "Air Quality",
            "Issue a public health advisory, divert heavy vehicles from residential zones, "
            "pause open burning and dust-generating construction.",
            f"AQI {a:.0f} is unhealthy for the whole population.")
    elif a >= 100:
        rec("Medium", "SDG 11 / SDG 13", "Air Quality",
            "Alert sensitive groups (children, elderly), step up street sweeping/water misting, "
            "and review traffic flow near hotspots.",
            f"AQI {a:.0f} is above the moderate limit.")

    n = r["noise_db"]
    if n >= 75:
        rec("High", "SDG 11", "Noise",
            "Enforce quiet-zone rules near homes/schools/clinics, reroute heavy traffic, "
            "and restrict noisy works to daytime hours.",
            f"{n:.0f} dB risks hearing and sleep harm with sustained exposure.")
    elif n >= 65:
        rec("Medium", "SDG 11", "Noise",
            "Check for the dominant source (traffic, construction, events) and schedule "
            "noisy activity away from sensitive hours.",
            f"{n:.0f} dB is above the 65 dB community comfort limit.")

    e = r["energy_kwh"]
    if e >= 700:
        rec("High", "SDG 12 / SDG 13", "Energy",
            "Trigger demand response: dim non-essential street/public lighting, shift "
            "flexible loads off-peak, and dispatch rooftop solar/battery storage.",
            f"{e:.0f} kWh is near peak capacity, with a high-carbon grid burden.")
    elif e >= 550:
        rec("Medium", "SDG 12 / SDG 13", "Energy",
            "Notify large consumers to curb discretionary load and run an efficiency audit "
            "of the highest-use buildings.",
            f"{e:.0f} kWh is above the efficient-operation band.")

    mx, over = r["bin_fill_max"], r.get("bins_over_85", 0)
    if mx >= 85 or over >= 3:
        rec("High", "SDG 12 / SDG 11", "Waste",
            "Dispatch collection immediately to the fullest bins, re-optimise the route by "
            "fill level, and promote segregation/recycling in those wards.",
            f"{over} bin(s) ≥85 % full (max {mx:.0f} %), overflow risk.")
    elif mx >= 70:
        rec("Medium", "SDG 12 / SDG 11", "Waste",
            "Add the 70 %+ bins to the next pickup route rather than the fixed schedule.",
            f"Fullest bin at {mx:.0f} %.")

    if not recs:
        weakest = min(subs, key=subs.get)
        recs.append({
            "priority": "Low", "sdg": "SDG 11 / SDG 12 / SDG 13", "area": "All indicators",
            "action": "Maintain current operations. Keep demand-based collection and "
                      f"monitor '{weakest}', currently the lowest sub-score.",
            "why": "All four indicators are within safe thresholds.",
        })
    order = {"High": 0, "Medium": 1, "Low": 2}
    recs.sort(key=lambda x: order[x["priority"]])
    return recs
