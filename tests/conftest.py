import os
import sys
from pathlib import Path

# Offline mode: no API key, no network. The stub processor is used instead.
os.environ.setdefault("SAATHI_MOCK", "1")
os.environ.pop("GEMINI_API_KEY", None)
os.environ.pop("GOOGLE_API_KEY", None)

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
