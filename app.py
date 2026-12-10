"""
Smart Environmental Monitoring Dashboard for Sustainable Communities
Run:  streamlit run app.py      (no hardware required)
"""

from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from scems.scoring import (SDG_TITLES, THRESHOLDS, composite_score, evaluate_alerts,
                           grade, level_for, recommendations, sdg_scores, sub_scores)
from scems.simulator import SCENARIOS, CommunitySimulator, aqi_category

st.set_page_config(page_title="Smart Environmental Monitoring Dashboard",
                   page_icon="🌍", layout="wide")

HISTORY = 60          # points kept on the trend charts
LEVEL_ICON = {"ok": "🟢", "warning": "🟠", "critical": "🔴"}
LINE = "#2b7bba"

# ---------------------------------------------------------------- state ----
if "sim" not in st.session_state:
    sim = CommunitySimulator(scenario="Normal")
    st.session_state.sim = sim
    st.session_state.rows = sim.warm_up(HISTORY)
if "paused" not in st.session_state:
    st.session_state.paused = False

sim: CommunitySimulator = st.session_state.sim

# -------------------------------------------------------------- sidebar ----
with st.sidebar:
    st.header("Simulation controls")
    scenario = st.radio("Scenario", SCENARIOS, index=SCENARIOS.index(sim.scenario),
                        help="Switch conditions live; readings drift smoothly to the new level.")
    sim.set_scenario(scenario)
    refresh = st.slider("Refresh every (seconds)", 1, 10, 2)
    c1, c2 = st.columns(2)
    if c1.button("⏸ Pause" if not st.session_state.paused else "▶ Resume", use_container_width=True):
        st.session_state.paused = not st.session_state.paused
        st.rerun()
    if c2.button("↺ Reset", use_container_width=True):
        for k in ("sim", "rows"):
            st.session_state.pop(k, None)
        st.rerun()
    st.caption("All data is simulated in Python. Each tick represents 5 minutes of community time.")
    st.divider()
    st.caption("Powers: SDG 11 · SDG 12 · SDG 13")


# ------------------------------------------------------------- helpers -----
def trend(df: pd.DataFrame, col: str, title: str, unit: str, th_key: str,
          extra: tuple[str, str] | None = None) -> go.Figure:
    th = THRESHOLDS[th_key]
    fig = go.Figure()
    fig.add_scatter(x=df["timestamp"], y=df[col], mode="lines", name=title,
                    line=dict(color=LINE, width=2.5))
    if extra:  # secondary series, e.g. max bin fill
        fig.add_scatter(x=df["timestamp"], y=df[extra[0]], mode="lines", name=extra[1],
                        line=dict(color="#7a7a7a", width=1.5, dash="dot"))
    fig.add_hline(y=th["warn"], line=dict(color="#e6a700", dash="dash", width=1),
                  annotation_text="warn", annotation_position="top left")
    fig.add_hline(y=th["crit"], line=dict(color="#d73027", dash="dash", width=1),
                  annotation_text="critical", annotation_position="top left")
    fig.update_layout(title=dict(text=f"{title} ({unit})" if unit else title, font=dict(size=15)),
                      height=270, margin=dict(l=10, r=10, t=40, b=10), showlegend=bool(extra),
                      legend=dict(orientation="h", y=-0.2), hovermode="x unified",
                      template="plotly_white", paper_bgcolor="rgba(0,0,0,0)",
                      plot_bgcolor="rgba(0,0,0,0)")
    return fig


def gauge(score: float, color: str) -> go.Figure:
    fig = go.Figure(go.Indicator(
        mode="gauge+number", value=score, number=dict(font=dict(size=54)),
        gauge=dict(axis=dict(range=[0, 100]), bar=dict(color=color, thickness=0.3),
                   steps=[dict(range=[0, 40], color="#f7d4d0"), dict(range=[40, 60], color="#fbdccf"),
                          dict(range=[60, 80], color="#fbefc7"), dict(range=[80, 100], color="#d3ecd9")])))
    fig.update_layout(height=250, margin=dict(l=30, r=30, t=20, b=0), paper_bgcolor="rgba(0,0,0,0)")
    return fig


# -------------------------------------------------------- live fragment ----
@st.fragment(run_every=None if st.session_state.paused else refresh)
def live_dashboard() -> None:
    if not st.session_state.paused:
        st.session_state.rows.append(sim.step())
        st.session_state.rows = st.session_state.rows[-600:]

    df = pd.DataFrame(st.session_state.rows)
    view = df.tail(HISTORY)
    cur = df.iloc[-1].to_dict()

    # smooth the score over the last 5 readings to avoid flicker from single spikes
    recent = df.tail(5).mean(numeric_only=True).to_dict()
    subs = sub_scores(recent)
    score = composite_score(subs)
    g = grade(score)
    sdgs = sdg_scores(subs)
    alerts = evaluate_alerts(cur)

    st.title("🌍 Smart Environmental Monitoring Dashboard")
    st.caption(f"Sustainable Communities · Scenario: **{cur['scenario']}** · "
               f"{cur['timestamp']:%d %b %Y, %H:%M} (simulated)"
               + ("  ·  ⏸ paused" if st.session_state.paused else "  ·  🔴 live"))

    # ---- Row 1: score + alerts ---------------------------------------------
    top_l, top_r = st.columns([1, 2], gap="large")
    with top_l:
        with st.container(border=True):
            st.markdown("**Composite Sustainability Score**")
            st.plotly_chart(gauge(score, g["color"]), use_container_width=True,
                            config={"displayModeBar": False})
            st.markdown(f"<div style='text-align:center;font-size:1.2rem;font-weight:600;"
                        f"color:{g['color']}'>{g['band']}</div>", unsafe_allow_html=True)
    with top_r:
        with st.container(border=True):
            st.markdown(f"**Threshold alerts** ({len(alerts)} active)")
            if not alerts:
                st.success("All indicators within safe thresholds.")
            for a in alerts:
                (st.error if a.level == "critical" else st.warning)(
                    f"**{a.metric}**: {a.message}", icon="🚨" if a.level == "critical" else "⚠️")
        s_cols = st.columns(3)
        for col, sdg in zip(s_cols, ["SDG 11", "SDG 12", "SDG 13"]):
            col.metric(f"{sdg} score", f"{sdgs[sdg]:.0f}/100", help=SDG_TITLES[sdg])
            col.caption(SDG_TITLES[sdg])

    # ---- Row 2: four KPI tiles ---------------------------------------------
    k = st.columns(4)
    prev = df.iloc[-2].to_dict() if len(df) > 1 else cur
    with k[0]:
        with st.container(border=True):
            st.metric(f"{LEVEL_ICON[level_for('aqi', cur['aqi'])]} Air Quality (AQI)", f"{cur['aqi']:.0f}",
                      f"{cur['aqi'] - prev['aqi']:+.0f}", delta_color="inverse")
            st.caption(f"PM2.5 {cur['pm25']:.1f} µg/m³ · {aqi_category(cur['aqi'])}")
    with k[1]:
        with st.container(border=True):
            st.metric(f"{LEVEL_ICON[level_for('noise_db', cur['noise_db'])]} Noise Level",
                      f"{cur['noise_db']:.1f} dB", f"{cur['noise_db'] - prev['noise_db']:+.1f}",
                      delta_color="inverse")
            st.caption(f"Sub-score {subs['noise']:.0f}/100")
    with k[2]:
        with st.container(border=True):
            st.metric(f"{LEVEL_ICON[level_for('energy_kwh', cur['energy_kwh'])]} Energy Use",
                      f"{cur['energy_kwh']:.0f} kWh", f"{cur['energy_kwh'] - prev['energy_kwh']:+.0f}",
                      delta_color="inverse")
            st.caption(f"Sub-score {subs['energy']:.0f}/100")
    with k[3]:
        with st.container(border=True):
            st.metric(f"{LEVEL_ICON[level_for('bin_fill', cur['bin_fill_max'])]} Smart Bin Fill (avg)",
                      f"{cur['bin_fill_avg']:.0f} %", f"{cur['bin_fill_avg'] - prev['bin_fill_avg']:+.1f}",
                      delta_color="inverse")
            st.caption(f"Fullest {cur['bin_fill_max']:.0f}% · {int(cur['bins_over_85'])} of {sim.n_bins} bins ≥85%")

    # ---- Row 3: live trend charts ------------------------------------------
    st.subheader("Live trends")
    c1, c2 = st.columns(2)
    cfg = {"displayModeBar": False}
    c1.plotly_chart(trend(view, "aqi", "Air Quality Index", "", "aqi"), use_container_width=True, config=cfg)
    c2.plotly_chart(trend(view, "noise_db", "Noise Level", "dB", "noise_db"), use_container_width=True, config=cfg)
    c3, c4 = st.columns(2)
    c3.plotly_chart(trend(view, "energy_kwh", "Energy Consumption", "kWh per interval", "energy_kwh"),
                    use_container_width=True, config=cfg)
    c4.plotly_chart(trend(view, "bin_fill_avg", "Smart Bin Fill (avg)", "%", "bin_fill",
                          extra=("bin_fill_max", "Fullest bin")), use_container_width=True, config=cfg)

    # ---- Row 4: recommendations --------------------------------------------
    st.subheader("Decision-making recommendations")
    badge = {"High": "🔴 High", "Medium": "🟠 Medium", "Low": "🟢 Low"}
    for r in recommendations(cur, subs):
        with st.container(border=True):
            a, b = st.columns([1, 5])
            a.markdown(f"**{badge[r['priority']]}**  \n`{r['sdg']}`")
            b.markdown(f"**{r['area']}**: {r['action']}  \n<span style='opacity:.7'>{r['why']}</span>",
                       unsafe_allow_html=True)

    # ---- Details -----------------------------------------------------------
    with st.expander("Score breakdown & data export"):
        st.write("Composite = 70 % weighted average (Air 30 · Noise 20 · Energy 25 · Waste 25) + 30 % weakest indicator.")
        st.dataframe(pd.DataFrame({"Indicator": ["Air", "Noise", "Energy", "Waste"],
                                   "Sub-score (0-100)": [round(subs[x], 1) for x in ("air", "noise", "energy", "waste")],
                                   "Weight": ["30%", "20%", "25%", "25%"]}), hide_index=True)
        st.dataframe(df.tail(20).iloc[::-1], hide_index=True, use_container_width=True)
        st.download_button("Download full session log (CSV)", df.to_csv(index=False),
                           "scems_session_log.csv", "text/csv")


live_dashboard()
