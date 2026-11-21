"""
Root pytest configuration and path initialization
"""

import sys
from pathlib import Path

root_dir = Path(__file__).resolve().parent
if str(root_dir) not in sys.path:
    sys.path.insert(0, str(root_dir))

# Support both 'Dataset' and 'dataset' module names
try:
    import Dataset
    sys.modules["dataset"] = Dataset
except ImportError:
    pass
