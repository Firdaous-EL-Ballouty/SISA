"""L1 helper — verify every .py file imports cleanly. Not a pytest file."""

import importlib
import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

PROJECT = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT))

# .legacy_split is intentionally broken (uses removed split-zone constants).
SKIP_FILES = {PROJECT / "main.py.legacy_split"}

# Test files are imported via pytest; importing them directly would hit fixture
# resolution failures. They're covered in L2.
SKIP_DIRS = {"tests"}

EXCLUDE_PARTS = {"__pycache__", "venv", ".git", "__init__.py"}


def _module_name(p: Path) -> str:
    rel = p.relative_to(PROJECT).with_suffix("")
    return ".".join(rel.parts)


files = []
for p in PROJECT.rglob("*.py"):
    if p in SKIP_FILES:
        continue
    if any(part in EXCLUDE_PARTS for part in p.parts):
        continue
    rel_parts = p.relative_to(PROJECT).parts
    if rel_parts and rel_parts[0] in SKIP_DIRS:
        continue
    files.append(p)

files.sort()

print(f"Found {len(files)} .py files (excl. tests/, .legacy, __init__)\n")

ok, fail = [], []
for p in files:
    mod = _module_name(p)
    try:
        if mod in sys.modules:
            del sys.modules[mod]
        importlib.import_module(mod)
        ok.append(p)
    except Exception as e:
        fail.append((p, f"{type(e).__name__}: {e}"))

print(f"  OK    : {len(ok):2d}")
print(f"  FAIL  : {len(fail):2d}")

if fail:
    print("\nFailures:")
    for p, msg in fail:
        print(f"  FAIL  {p}")
        print(f"          {msg}")
else:
    print("\nAll modules import cleanly.")

print("\nModules tested:")
for p in ok:
    rel = p.relative_to(PROJECT)
    print(f"  OK  {rel}")
