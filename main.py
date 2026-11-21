"""
PdM Edge - Industrial Predictive Maintenance & Agentic Decision Support
=======================================================================
Single entry point.

  python main.py serve      [--host 127.0.0.1] [--port 8000] [--autostart]   API + dashboard + live pipeline
  python main.py demo       [--steps 30] [--start 80] [--db outputs/demo/demo.db]   headless end-to-end replay (scratch DB only)
  python main.py validate   OPC UA pipeline validation report (promotion gate evidence)
  python main.py train      retrain the envelope health model on train.mat (frozen protocol)
  python main.py evaluate   re-run the frozen SCA evaluation
  python main.py test       run the automated test suite
"""

import argparse
import asyncio
import logging
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def serve(host: str, port: int, autostart: bool) -> None:
    import uvicorn
    if autostart:
        os.environ["PDM_AUTOSTART"] = "true"
    from config.settings import settings
    print(f"PdM Edge on http://{host}:{port}  (database: {settings.DATABASE_PATH})")
    uvicorn.run("server.api:app", host=host, port=port, log_level="info")


async def demo(steps: int, start: int, db_path: Path) -> None:
    """Headless replay through the real OPC UA simulator -> edge -> alarms -> agent, on a scratch DB."""
    from config.settings import settings
    from database.repository import DatabaseRepository
    from server.runtime import Runtime

    if db_path.resolve() == Path(settings.DATABASE_PATH).resolve():
        raise SystemExit("Refusing to run the demo against the production database; pass --db <scratch path>.")
    db_path.parent.mkdir(parents=True, exist_ok=True)
    db = DatabaseRepository(db_path=db_path)
    rt = Runtime(db, endpoint="opc.tcp://127.0.0.1:4845/freeopcua/demo/", agent_background=False)
    rt.sim._current_index = start
    await rt.start()
    print(f"Demo database: {db_path}\nPrimary: {rt.processor.primary.name}  Shadow: {[s.name for s in rt.processor.shadows]}")
    print("Source: HISTORICAL REPLAY of SCA Case 4 test.mat through the OPC UA simulator\n")
    try:
        for _ in range(steps):
            try:
                pub = await rt.step()
            except ValueError as e:
                print(e)
                break
            for _ in range(100):
                await asyncio.sleep(0.05)
                if rt.latest and rt.latest["recording_id"] == pub["recording_id"]:
                    break
            v = rt.latest
            if not v["valid"]:
                print(f"{v['recording_id']:<12} {v['measurement_ts'][:10]}  INVALID: {v['error']}")
                continue
            p = v["primary"]
            sh = v["shadow"][0] if v["shadow"] else None
            line = (f"{v['recording_id']:<12} {v['measurement_ts'][:10]}  primary {p['anomaly_score']:6.2f}/{p['threshold']:.2f} "
                    f"{'ANOMALY' if p['is_anomaly'] else 'normal ':7}")
            if sh:
                line += f"  shadow {sh['score']:+.3f} {'ANOMALY' if sh['is_anomaly'] else 'normal'}"
            print(line)
        alarms = rt.processor.alarms.list_alarms()
        print(f"\nAlarms: {len(alarms)}")
        for a in alarms:
            print(f"  {a['id']} {a['alarm_type']} {a['state']} severity={a['severity']} detections={a['n_detections']}/{a['n_observations']}")
        for r in db.query("SELECT id, version, status, priority, confidence, requires_engineer_review, source FROM recommendations ORDER BY created_at"):
            print(f"  recommendation {r['id']} v{r['version']} {r['status']} {r['priority']} confidence={r['confidence']} "
                  f"review={'yes' if r['requires_engineer_review'] else 'no'} ({r['source']})")
        print("\nNo approvals are written by the demo. Review recommendations in the dashboard (python main.py serve, with DATABASE_PATH set to this file).")
    finally:
        await rt.stop()


def main() -> None:
    ap = argparse.ArgumentParser(description="PdM Edge launcher")
    sub = ap.add_subparsers(dest="mode")
    s = sub.add_parser("serve"); s.add_argument("--host", default="127.0.0.1"); s.add_argument("--port", type=int, default=8000)
    s.add_argument("--autostart", action="store_true", help="start the historical replay immediately")
    d = sub.add_parser("demo"); d.add_argument("--steps", type=int, default=30); d.add_argument("--start", type=int, default=80)
    d.add_argument("--db", type=Path, default=ROOT / "outputs" / "demo" / "demo.db")
    for m in ("validate", "train", "evaluate", "test"):
        sub.add_parser(m)
    a = ap.parse_args()
    logging.basicConfig(level=logging.WARNING, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    if a.mode in (None, "serve"):
        serve(getattr(a, "host", "127.0.0.1"), getattr(a, "port", 8000), getattr(a, "autostart", False))
    elif a.mode == "demo":
        asyncio.run(demo(a.steps, a.start, a.db))
    elif a.mode == "validate":
        import runpy
        runpy.run_path(str(ROOT / "scripts" / "validate_pipeline.py"), run_name="__main__")
    elif a.mode == "train":
        from ml.train_health_model import main as train_main
        train_main()
    elif a.mode == "evaluate":
        from ml.evaluate_sca import main as eval_main
        eval_main(dry_run=False)
    elif a.mode == "test":
        import pytest
        sys.exit(pytest.main(["-q", str(ROOT / "tests")]))


if __name__ == "__main__":
    main()
