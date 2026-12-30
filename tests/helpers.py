"""Put scripts/ on the import path and locate the optional source file (kept outside the repo)."""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

# The original Japanese articles are never stored in this repo. Tests that compare against them run only
# when the file exists: set EN_NETAFUL_SOURCE, or keep it at ../netafull-en-posts.jsonl.gz (the last year's
# 396 articles with their HTML; the older ../netafull-weights/posts-text.jsonl.gz also works for the checks).
SOURCE = Path(os.environ.get("EN_NETAFUL_SOURCE") or ROOT.parent / "netafull-en-posts.jsonl.gz")
