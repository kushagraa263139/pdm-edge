"""
Main Entry Point & Orchestrated Demonstration Launcher
======================================================
Industrial Predictive Maintenance and Agentic Decision Support System
"""

import sys
import os
import time
import asyncio
import argparse
import logging
from pathlib import Path

# Add project root to path
root_dir = Path(__file__).resolve().parent
if str(root_dir) not in sys.path:
    sys.path.insert(0, str(root_dir))

from config.settings import settings
from dataset.loader import SCADatasetLoader
from sensor_simulator.simulator import SensorSimulator
from industrial_protocol.opcua_server import IndustrialOPCUAServer
from industrial_protocol.opcua_client import IndustrialOPCUAClient
from edge.edge_processor import EdgeProcessor
from database.repository import DatabaseRepository
from agent.schemas import ApprovalDecision

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("MainPDMOrchestrator")


async def run_end_to_end_demo(num_recordings: int = 8):
    """
    Executes a complete end-to-end orchestrated demonstration:
    Simulator -> OPC UA Server -> OPC UA Client -> Edge Processor ->
    Feature Extraction -> Isolation Forest -> Anomaly Event ->
    AI Maintenance Agent -> Human Approval -> SQLite Audit Trail.
    """
    print("\n" + "=" * 75)
    print("INDUSTRIAL AGENTIC PREDICTIVE MAINTENANCE SYSTEM: LIVE DEMONSTRATION")
    print("=" * 75)
    print(f"Asset: {settings.MACHINE_ID} ({settings.ASSET_NAME})")
    print(f"Component: {settings.COMPONENT_NAME} (Bearing: {settings.BEARING_DESIGNATION_PAPER})")
    print(f"Sampling: {settings.NOMINAL_SAMPLING_RATE} Hz | 16,384 Samples (2.0s duration)")
    print(f"OPC UA Protocol: {settings.OPCUA_ENDPOINT}")
    print("=" * 75 + "\n")
    
    # 1. Initialize Database
    print("[Phase 1/5] Initializing SQLite database and audit trail...")
    db = DatabaseRepository()
    processor = EdgeProcessor(db_repository=db)
    print(f"  Database connected at: {settings.DATABASE_PATH}\n")
    
    # 2. Start OPC UA Server
    print("[Phase 2/5] Initializing and starting OPC UA Server...")
    server = IndustrialOPCUAServer()
    await server.init()
    await server.start()
    print(f"  OPC UA Server active on {settings.OPCUA_ENDPOINT}\n")
    
    # 3. Connect OPC UA Client
    print("[Phase 3/5] Connecting Edge OPC UA Client...")
    client = IndustrialOPCUAClient()
    await client.connect(retry_count=5, retry_delay=1.0)
    print("  Edge Client connected to pump telemetry nodes.\n")
    
    # 4. Initialize Simulator
    print(f"[Phase 4/5] Loading real Case 4 dataset and streaming {num_recordings} recordings...")
    loader = SCADatasetLoader(settings.TRAIN_MAT_PATH, settings.TEST_MAT_PATH)
    sim = SensorSimulator(loader, mode="transition_demo")
    print(f"  Simulator loaded transition sequence ({sim.total_recordings} total recordings available).\n")
    
    generated_recommendation_id = None
    
    try:
        for step in range(1, num_recordings + 1):
            rec = sim.get_next_recording()
            if rec is None:
                break
                
            print("-" * 75)
            print(f"Step {step}/{num_recordings}: Publishing Recording '{rec.recording_id}'")
            print(f"  Timestamp: {rec.timestamp} | RPM: {rec.rpm:.1f} | Replay label (not sent to edge): {rec.ground_truth_label}")
            
            # Step A: Publish through OPC UA
            await server.publish_recording(rec)
            
            # Step B: Read via OPC UA Client
            telemetry = await client.read_telemetry()
            
            # Step C: Edge Processor (Validation, Feature Extraction, Inference, Event, Agent)
            res = processor.process_telemetry(telemetry)
            # Replay evaluation annotation: joined by recording id from the dataset,
            # never transmitted over OPC UA.
            db.set_ground_truth(rec.recording_id, rec.ground_truth_label)
            
            feats = res["features"]
            inf = res["inference"]
            is_anomaly = res["is_anomaly"]
            
            print(f"  Extracted Features: RMS={feats['RMS']:.4f} m/s² | Kurtosis={feats['Kurtosis']:.4f} | Crest={feats['Crest_Factor']:.4f} | P2P={feats['Peak_to_Peak']:.4f}")
            print(f"  ML Inference: Score={inf['anomaly_score']:.4f} (Threshold: 0.0) -> Condition: {inf['predicted_condition']}")
            
            if is_anomaly:
                evt = res["event"]
                rec_info = res["recommendation"]
                print(f"  [ALARM] ANOMALY EVENT: {evt['event_id']} (Severity: {evt['severity']})")
                if rec_info:
                    generated_recommendation_id = rec_info["recommendation_id"]
                    print(f"  [AGENT] Recommendation [{rec_info['recommended_priority']} via {rec_info['source']}]:")
                    print(f"     Summary: {rec_info['summary']}")
                    print(f"     Evidence: {rec_info['evidence_summary']}")
                    print(f"     Inspection Steps: {len(rec_info['suggested_inspection_steps'])} steps suggested.")
            else:
                print("  [OK] Condition normal. Telemetry logged.")
                
            await asyncio.sleep(0.3)
            
        # 5. Human-in-the-Loop Approval Demo
        print("\n" + "=" * 75)
        print("[Phase 5/5] Human-in-the-Loop Decision Support & Audit Trail")
        print("=" * 75)
        
        pending_recs = db.get_pending_recommendations()
        print(f"Pending recommendations in queue: {len(pending_recs)}")
        
        if pending_recs:
            sample_rec = pending_recs[0]
            print(f"\nSimulating Maintenance Engineer Review for Recommendation #{sample_rec['id']}:")
            print(f"  Target Recording: {sample_rec['recording_id']} (Anomaly Score: {sample_rec['anomaly_score']:.4f})")
            print(f"  [SIMULATED REVIEW] A scripted demo reviewer accepts the recommendation...")
            
            approval = ApprovalDecision(
                recommendation_id=sample_rec["id"],
                decision="ACCEPT",
                reviewer="DEMO_SCRIPT (simulated reviewer)",
                comments="High kurtosis and crest factor confirmed. Vibration technician dispatched with handheld probe."
            )
            db.save_approval(approval)
            print(f"  Decision Recorded: ACCEPTED by {approval.reviewer} at {approval.decision_timestamp}")
            print(f"  Audit trail entry successfully committed to SQLite database.")
            
        print("\n" + "=" * 75)
        print("DEMONSTRATION RUN COMPLETED SUCCESSFULLY!")
        print("=" * 75)
        print("All data has been persisted to the SQLite database:")
        print(f"  Location: {settings.DATABASE_PATH}")
        print("\nTo explore the interactive dashboard:")
        print("  streamlit run dashboard/app.py")
        print("  or: python main.py --mode dashboard")
        print("=" * 75 + "\n")
        
    finally:
        await client.disconnect()
        await server.stop()


def main():
    parser = argparse.ArgumentParser(description="Industrial Predictive Maintenance System Launcher")
    parser.add_argument(
        "--mode",
        choices=["demo", "server", "edge", "simulator", "dashboard", "test"],
        default="demo",
        help="Execution mode (default: demo)"
    )
    parser.add_argument("--steps", type=int, default=8, help="Number of recordings to stream in demo mode")
    args = parser.parse_args()
    
    if args.mode == "demo":
        asyncio.run(run_end_to_end_demo(num_recordings=args.steps))
    elif args.mode == "server":
        import scripts.run_opcua_server as srv
        asyncio.run(srv.main())
    elif args.mode == "simulator":
        import scripts.run_simulator as sim_runner
        asyncio.run(sim_runner.main())
    elif args.mode == "edge":
        import scripts.run_edge_client as edge_runner
        asyncio.run(edge_runner.main())
    elif args.mode == "dashboard":
        import scripts.run_dashboard as dash_runner
        dash_runner.main()
    elif args.mode == "test":
        import pytest
        sys.exit(pytest.main(["-v", "tests"]))


if __name__ == "__main__":
    main()
