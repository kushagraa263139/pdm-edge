"""
Standalone Script: Launch Streamlit Monitoring Dashboard
=========================================================
"""

import os
import sys
import subprocess
from pathlib import Path

root_dir = Path(__file__).resolve().parent.parent
app_path = root_dir / "dashboard" / "app.py"


def main():
    print(f"Launching Streamlit PDM Dashboard from {app_path}...")
    cmd = [sys.executable, "-m", "streamlit", "run", str(app_path)]
    try:
        subprocess.run(cmd, check=True)
    except KeyboardInterrupt:
        print("\nDashboard closed.")


if __name__ == "__main__":
    main()
