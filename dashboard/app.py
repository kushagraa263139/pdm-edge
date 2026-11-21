"""
Industrial Predictive Maintenance Monitoring Dashboard
======================================================
Streamlit dashboard for condition monitoring, anomaly tracking,
AI maintenance decision support, and human-in-the-loop approvals.
"""

import os
import sys
import json
from pathlib import Path
from datetime import datetime
import numpy as np
import pandas as pd
import streamlit as st
import matplotlib.pyplot as plt

# Ensure workspace root is in python path
current_dir = Path(__file__).resolve().parent
root_dir = current_dir.parent
if str(root_dir) not in sys.path:
    sys.path.insert(0, str(root_dir))

from config.settings import settings
from dataset.loader import SCADatasetLoader
from sensor_simulator.simulator import SensorSimulator
from edge.edge_processor import EdgeProcessor
from database.repository import DatabaseRepository
from agent.schemas import ApprovalDecision

# Set Streamlit Page Configuration
st.set_page_config(
    page_title="Industrial PDM & Agentic Decision Support",
    page_icon="⚙️",
    layout="wide",
    initial_sidebar_state="expanded"
)

# Initialize singletons in session state
@st.cache_resource
def get_services():
    loader = SCADatasetLoader(settings.TRAIN_MAT_PATH, settings.TEST_MAT_PATH)
    sim = SensorSimulator(loader, mode="transition_demo")
    db = DatabaseRepository()
    processor = EdgeProcessor(db_repository=db)
    return loader, sim, processor, db

loader, sim, processor, db = get_services()


# ---------------------------------------------------------
# Sidebar Controls
# ---------------------------------------------------------
st.sidebar.title("⚙️ PDM Control Console")
st.sidebar.markdown(f"**Asset:** `{settings.MACHINE_ID}` ({settings.ASSET_NAME})")
st.sidebar.markdown(f"**Component:** `{settings.COMPONENT_NAME}`")
st.sidebar.markdown(f"**Bearing Model:** `{settings.BEARING_DESIGNATION_PAPER}`")

st.sidebar.divider()
st.sidebar.subheader("Sensor Simulator")

sim_mode = st.sidebar.selectbox(
    "Replay Mode",
    options=["transition_demo", "chronological", "healthy_only", "faulty_only"],
    index=0,
    help="Transition Demo replays normal recordings (85-88) transitioning into fault recordings (89-98)."
)

if sim_mode != sim.mode:
    sim.set_mode(sim_mode)

st.sidebar.markdown(f"**Queue:** {sim.current_index} / {sim.total_recordings} recordings")

col_btn1, col_btn2 = st.sidebar.columns(2)
with col_btn1:
    if st.button("▶ Inject Next", use_container_width=True, help="Replay next 2-second recording"):
        rec = sim.get_next_recording()
        if rec:
            telemetry = {
                "recording_id": rec.recording_id,
                "timestamp": rec.timestamp,
                "rpm": rec.rpm,
                "sampling_rate": rec.sampling_rate,
                "sample_count": len(rec.raw_data),
                "raw_data": rec.raw_data,
                "data_quality": "GOOD"
            }
            res = processor.process_telemetry(telemetry)
            db.set_ground_truth(rec.recording_id, rec.ground_truth_label)  # replay annotation only
            st.session_state["last_processed"] = res
            st.session_state["last_raw_signal"] = rec.raw_data
            st.rerun()

with col_btn2:
    if st.button("↺ Reset Queue", use_container_width=True):
        sim.reset()
        st.sidebar.success("Queue reset.")
        st.rerun()

# Batch simulation trigger
if st.sidebar.button("⏩ Run 5 Steps", use_container_width=True):
    for _ in range(5):
        rec = sim.get_next_recording()
        if rec:
            telemetry = {
                "recording_id": rec.recording_id,
                "timestamp": rec.timestamp,
                "rpm": rec.rpm,
                "sampling_rate": rec.sampling_rate,
                "sample_count": len(rec.raw_data),
                "raw_data": rec.raw_data,
                "data_quality": "GOOD"
            }
            res = processor.process_telemetry(telemetry)
            db.set_ground_truth(rec.recording_id, rec.ground_truth_label)  # replay annotation only
            st.session_state["last_processed"] = res
            st.session_state["last_raw_signal"] = rec.raw_data
    st.rerun()

st.sidebar.divider()
st.sidebar.subheader("Reviewer Authentication")
reviewer_name = st.sidebar.text_input("Reviewer Name / ID", value="", help="Signatory for maintenance approvals")

st.sidebar.divider()
st.sidebar.caption("System Architecture: Real Case 4 Replay → Edge Isolation Forest → LLM Maintenance Agent → SQLite Audit Trail")


# ---------------------------------------------------------
# Main Dashboard View
# ---------------------------------------------------------
st.title("🏭 Industrial Predictive Maintenance & Agentic Decision Support")
st.markdown("Real-time condition monitoring, anomaly isolation, and AI-assisted human approval workflow.")

# Fetch latest status from database
latest = db.get_latest_status()

# Top KPI Metric Cards
kpi_col1, kpi_col2, kpi_col3, kpi_col4, kpi_col5 = st.columns(5)

if latest:
    is_anomaly = bool(latest["is_anomaly"])
    score = float(latest["anomaly_score"])
    rpm = float(latest["rpm"])
    rms = float(latest["rms"]) if latest["rms"] is not None else 0.0
    kurt = float(latest["kurtosis"]) if latest["kurtosis"] is not None else 3.0
    rec_id = latest["recording_id"]
    
    with kpi_col1:
        if is_anomaly:
            st.metric("Machine Condition", "ANOMALY", delta="Deviation Flagged", delta_color="inverse")
        else:
            st.metric("Machine Condition", "NORMAL", delta="Healthy Operation", delta_color="normal")
            
    with kpi_col2:
        st.metric(f"Anomaly Score ({latest['model_name']})", f"{score:.4f}", delta=f"Threshold: {latest['threshold']:.3f}" if latest["threshold"] is not None else "Threshold: n/a", delta_color="inverse" if is_anomaly else "normal")
        
    with kpi_col3:
        st.metric("Operating Speed", f"{rpm:.1f} RPM", delta=f"{latest['original_timestamp'][:10]}")
        
    with kpi_col4:
        st.metric("Vibration RMS", f"{rms:.3f} m/s²", delta="Baseline: ~1.54")
        
    with kpi_col5:
        st.metric("Pearson Kurtosis", f"{kurt:.3f}", delta="Baseline: ~3.00")
else:
    with kpi_col1:
        st.metric("Machine Condition", "STANDBY")
    with kpi_col2:
        st.metric("Anomaly Score", "N/A")
    with kpi_col3:
        st.metric("Operating Speed", "0.0 RPM")
    with kpi_col4:
        st.metric("Vibration RMS", "0.000 m/s²")
    with kpi_col5:
        st.metric("Kurtosis", "0.000")

st.divider()


# ---------------------------------------------------------
# Human-in-the-Loop Decision Support Center (Pending Approvals)
# ---------------------------------------------------------
st.subheader("🛡️ AI Maintenance Decision Support & Human Approval")

pending_recs = db.get_pending_recommendations()

if pending_recs:
    for rec in pending_recs:
        p_badge_color = {
            "CRITICAL": "red",
            "HIGH": "orange",
            "MEDIUM": "blue",
            "LOW": "green",
            "ADVISORY": "gray"
        }.get(rec["priority"], "gray")
        
        with st.expander(f"⚠️ Recommendation #{rec['id']} - Priority: :{p_badge_color}[{rec['priority']}] (Asset: {rec['recording_id']})", expanded=True):
            st.markdown(f"**AI Agent Summary:** {rec['summary']}")
            st.markdown(f"**Evidence Breakdown:** {rec['evidence_summary']}")
            
            st.markdown("**Suggested Non-Intrusive Inspection Steps:**")
            steps = rec.get("inspection_steps", [])
            for idx, s in enumerate(steps, 1):
                st.markdown(f"{idx}. {s}")
                
            st.info(f"🔍 **Uncertainty & Technical Limitations:** {rec['uncertainty_and_limitations']}")
            
            # Action Form
            with st.form(key=f"form_{rec['id']}"):
                col_dec, col_comm = st.columns([1, 3])
                with col_dec:
                    decision = st.radio(
                        "Engineering Decision",
                        options=["ACCEPT", "REJECT", "REQUEST_REVISION"],
                        horizontal=False,
                        help="Acceptance documents agreement and assigns work order. Rejection records technical disagreement."
                    )
                with col_comm:
                    comments = st.text_area("Reviewer Technical Comments / Justification", placeholder="e.g., Confirmed with secondary handheld probe. Scheduling vibration tech.")
                
                submitted = st.form_submit_button("Submit Final Decision", use_container_width=True)
                if submitted:
                    if not reviewer_name.strip():
                        st.error("Enter your reviewer name / ID in the sidebar before signing a decision.")
                    else:
                        try:
                            db.save_approval(ApprovalDecision(
                                recommendation_id=rec["id"],
                                decision=decision,
                                reviewer=reviewer_name.strip(),
                                comments=comments,
                            ))
                            st.success(f"Decision recorded as {decision} by {reviewer_name}.")
                            st.rerun()
                        except ValueError as exc:
                            st.error(str(exc))
else:
    st.info("✅ No pending maintenance approvals. The system is operating normally or all alerts have been reviewed.")

st.divider()


# ---------------------------------------------------------
# Charts and Waveform Analysis Tabs
# ---------------------------------------------------------
tab_timeline, tab_waveform, tab_features, tab_audit = st.tabs([
    "📈 Anomaly Score Timeline",
    "🌊 High-Frequency Waveform (16,384 Samples)",
    "📊 Feature Trends & Evidence",
    "📜 Completed Approvals & Audit Trail"
])

# Tab 1: Timeline
with tab_timeline:
    st.subheader("Historical Anomaly Score Progression")
    recent_inferences = db.get_recent_inferences(limit=100)
    
    if recent_inferences:
        df_inf = pd.DataFrame(recent_inferences)
        df_inf["recording_num"] = range(1, len(df_inf) + 1)
        
        fig, ax = plt.subplots(figsize=(12, 4), dpi=150)
        ax.plot(df_inf["recording_num"], df_inf["anomaly_score"], color="slategray", marker="o", markersize=4, linestyle="-", label="Anomaly Score")
        thr = df_inf["threshold"].dropna().iloc[-1] if df_inf["threshold"].notna().any() else 0.0
        ax.axhline(thr, color="darkred", linestyle="--", linewidth=1.5, label=f"Decision Threshold ({thr:.3f})")
        
        # Color-code anomalies
        anom_rows = df_inf[df_inf["is_anomaly"] == 1]
        if not anom_rows.empty:
            ax.scatter(anom_rows["recording_num"], anom_rows["anomaly_score"], color="crimson", s=60, zorder=5, label="Flagged Anomaly")
            
        norm_rows = df_inf[df_inf["is_anomaly"] == 0]
        if not norm_rows.empty:
            ax.scatter(norm_rows["recording_num"], norm_rows["anomaly_score"], color="forestgreen", s=30, zorder=4, label="Normal Operation")
            
        ax.set_xlabel("Processed Sequence Number", fontsize=9)
        ax.set_ylabel("Primary-model anomaly score", fontsize=9)
        ax.set_title("Edge Inference Progression Timeline", fontsize=11, fontweight="bold")
        ax.grid(True, linestyle=":", alpha=0.6)
        ax.legend(loc="upper left", fontsize=8)
        st.pyplot(fig)
        plt.close(fig)
        
        st.dataframe(
            df_inf[["recording_id", "original_timestamp", "rpm", "rms", "kurtosis", "anomaly_score", "predicted_condition"]].tail(10),
            use_container_width=True
        )
    else:
        st.warning("No inference data in database yet. Inject recordings using the sidebar to begin.")

# Tab 2: Waveform
with tab_waveform:
    st.subheader("Current 2.0-Second Vibration Signal (8,192 Hz)")
    raw_signal = st.session_state.get("last_raw_signal")
    
    if raw_signal is not None and len(raw_signal) > 0:
        time_axis = np.linspace(0, 2.0, len(raw_signal))
        fig, ax = plt.subplots(figsize=(12, 3.5), dpi=150)
        ax.plot(time_axis, raw_signal, color="#1f77b4", linewidth=0.6)
        ax.set_xlabel("Time (seconds)", fontsize=9)
        ax.set_ylabel("Acceleration (m/s²)", fontsize=9)
        ax.set_title(f"Waveform for {latest['recording_id'] if latest else 'Current'} (16,384 samples)", fontsize=10, fontweight="bold")
        ax.grid(True, linestyle=":", alpha=0.6)
        st.pyplot(fig)
        plt.close(fig)
    else:
        st.info("Inject a recording to visualize the raw 16,384-sample waveform.")

# Tab 3: Feature Trends
with tab_features:
    st.subheader("Time-Domain Feature Tracking")
    if recent_inferences:
        df_feat = pd.DataFrame(recent_inferences)
        f_col1, f_col2 = st.columns(2)
        
        with f_col1:
            fig_rms, ax_rms = plt.subplots(figsize=(6, 3), dpi=150)
            ax_rms.plot(df_feat["rms"], color="teal", marker=".", label="RMS (m/s²)")
            ax_rms.set_title("Vibration RMS Trend", fontsize=10, fontweight="bold")
            ax_rms.grid(True, linestyle=":")
            st.pyplot(fig_rms)
            plt.close(fig_rms)
            
        with f_col2:
            fig_kurt, ax_kurt = plt.subplots(figsize=(6, 3), dpi=150)
            ax_kurt.plot(df_feat["kurtosis"], color="purple", marker=".", label="Kurtosis")
            ax_kurt.axhline(3.0, color="gray", linestyle="--", label="Gaussian (3.0)")
            ax_kurt.set_title("Kurtosis Trend", fontsize=10, fontweight="bold")
            ax_kurt.grid(True, linestyle=":")
            st.pyplot(fig_kurt)
            plt.close(fig_kurt)
    else:
        st.info("Feature trends will display once recordings are processed.")

# Tab 4: Audit Trail
with tab_audit:
    st.subheader("Human Approvals Audit Trail")
    all_recs = db.get_all_recommendations(limit=50)
    if all_recs:
        df_audit = pd.DataFrame(all_recs)
        st.dataframe(
            df_audit[["id", "recording_id", "priority", "status", "source", "reviewer", "approval_time", "approval_comments", "summary"]],
            use_container_width=True
        )
    else:
        st.info("No approval records in audit trail.")
