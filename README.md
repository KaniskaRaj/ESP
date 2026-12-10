# Smart Environmental Monitoring Dashboard for Sustainable Communities

A centralized, **zero-hardware** Streamlit dashboard adapted from the SCEMS repository.
All four community parameters are simulated in Python and combined into one
Composite Sustainability Score with SDG 11 / 12 / 13 recommendations.

## Run

```bash
pip install -r requirements.txt
streamlit run app.py
```

## What it shows

| Parameter | Simulated as | Alert (warn / critical) |
|---|---|---|
| Air quality | PM2.5 (µg/m³) → AQI via US-EPA breakpoints | AQI 100 / 150 |
| Noise | dB(A) with random traffic/construction spikes | 65 / 75 dB |
| Energy | community kWh per interval, evening-peak daily curve | 550 / 700 kWh |
| Waste | fill % across 8 smart bins, with collection trucks | 70 / 85 % (fullest bin) |

**Scenario toggle (sidebar):** `Normal`, `High Pollution / Noise`, `High Energy / Waste`.
Readings drift smoothly towards the new scenario (mean-reverting random walk), like a real event.

## Composite Sustainability Score (0-100)

1. Each parameter is converted to a 0-100 sub-score (piecewise-linear curves in `scems/scoring.py`).
2. `Score = 0.7 × weighted average (Air 30 %, Noise 20 %, Energy 25 %, Waste 25 %) + 0.3 × weakest sub-score`,
   so one failing indicator cannot be hidden by healthy ones.
3. Bands: ≥80 Sustainable · 60-79 Needs Attention · 40-59 At Risk · <40 Critical.

| SDG | Fed by | Typical actions |
|---|---|---|
| SDG 11 Sustainable Cities & Communities | Air, noise, waste | Health advisories, quiet zones, route diversion |
| SDG 12 Responsible Consumption & Production | Energy, waste | Demand-based collection, recycling, efficiency audits |
| SDG 13 Climate Action | Air, energy | Demand response, solar/storage dispatch, emission control |

Each SDG gets its own 0-100 score; recommendations are prioritised (High / Medium / Low) and tagged with the SDG they advance.

## Structure

```
app.py               Streamlit dashboard (single entry point)
scems/simulator.py   Live data simulator + scenarios
scems/scoring.py     Thresholds, alerts, score, SDG mapping, recommendations
requirements.txt
legacy/              Original SCEMS Wokwi/Arduino + backend code (kept for reference)
docs/                Original project report and screenshots
```

Tuning: thresholds, weights, curves and scenario targets are plain constants at the top of
`scoring.py` / `simulator.py`.
