import sys
from pathlib import Path

# Ensure root dir in path
root_dir = Path(__file__).resolve().parent.parent
if str(root_dir) not in sys.path:
    sys.path.insert(0, str(root_dir))

# Alias Dataset to dataset for case-insensitive module import
try:
    import Dataset
    sys.modules["dataset"] = Dataset
except ImportError:
    pass

from .settings import settings, Settings

__all__ = ["settings", "Settings"]
