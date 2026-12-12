"""
pytest fixtures + headless Qt platform for tests/test_qt_widgets.py.

Sets QT_QPA_PLATFORM=offscreen *before* PyQt6 is imported by any test, so the
suite runs without a display server (CI / SSH safe).
"""

import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

# Project root on sys.path so `from core.* import ...` works in tests.
_PROJECT_ROOT = Path(__file__).parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))


# ─────────────────────────────────────────────────────────────────────────────
# Shared fixtures for the Qt test suite
# ─────────────────────────────────────────────────────────────────────────────

import pytest
from datetime import datetime, timedelta


@pytest.fixture
def tracker_with_data():
    """A ConcentrationTracker pre-populated with three students of varying scores."""
    from core.concentration_tracker import ConcentrationTracker
    from data.concentration_models import EngagementLevel

    tr = ConcentrationTracker("TEST_QT", actual_fps=5.0)
    tr.start_session()
    tr.HISTORY_SAMPLE_INTERVAL_SEC = 0.0  # let every update populate `history`

    now = datetime.now()
    for i, sc in enumerate([90, 85, 80, 35, 20]):
        lvl = (
            EngagementLevel.HIGH if sc >= 70
            else EngagementLevel.MEDIUM if sc >= 40
            else EngagementLevel.LOW
        )
        tr.update_student(
            "Alice", sc, None, None, lvl, (50, 200, 150, 100),
            now + timedelta(seconds=i),
        )
    for i, sc in enumerate([60, 65, 70]):
        tr.update_student(
            "Bob", sc, None, None, EngagementLevel.MEDIUM,
            (50, 400, 150, 300), now + timedelta(seconds=i),
        )
    # Carol: present in tracker but face_location=None (face lost)
    for i, sc in enumerate([20, 30, 25]):
        tr.update_student(
            "Carol", sc, None, None, EngagementLevel.LOW,
            None, now + timedelta(seconds=i),
        )
    return tr


@pytest.fixture
def snapshot(tracker_with_data):
    """ClassStateSnapshot derived from the populated tracker."""
    return tracker_with_data.get_class_state(db=None, fps=12.0, latency_ms=85.0)
