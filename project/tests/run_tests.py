#!/usr/bin/env python3
"""
Run audit verification tests with mocked external dependencies.
Only mocks mediapipe (C++ binary) and security.validators (Phase 1 module).
Lets concentration_settings.py use its own ENG-3 fallback for config.settings.
"""
import sys
import os
import re
import tempfile
import types
from pathlib import Path

# Force UTF-8 stdio so emoji/unicode prints don't crash on Windows cp1252 consoles/pipes
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except (AttributeError, Exception):
    pass

# Mock mediapipe (requires native binary we don't have)
mp_mock = types.ModuleType('mediapipe')
mp_solutions = types.ModuleType('mediapipe.solutions')
mp_face_mesh_mod = types.ModuleType('mediapipe.solutions.face_mesh')

class FakeFaceMesh:
    def __init__(self, **kwargs): pass
    def process(self, img): return type('R', (), {'multi_face_landmarks': None})()
    def close(self): pass

mp_face_mesh_mod.FaceMesh = FakeFaceMesh
mp_solutions.face_mesh = mp_face_mesh_mod
mp_mock.solutions = mp_solutions
mp_mock.__version__ = "0.10.14-mock"
sys.modules['mediapipe'] = mp_mock
sys.modules['mediapipe.solutions'] = mp_solutions
sys.modules['mediapipe.solutions.face_mesh'] = mp_face_mesh_mod

# Mock security.validators (Phase 1 module)
sec_pkg = types.ModuleType('security')
sec_pkg.__path__ = []
val_mod = types.ModuleType('security.validators')

def _mock_sanitize(n):
    n = str(n).strip()
    if not re.match(r'^[\w\s\-\.]+$', n):
        raise ValueError(f'Invalid student name: {n}')
    return n[:100]

val_mod.sanitize_student_name = _mock_sanitize
val_mod.ValidationError = type('ValidationError', (ValueError,), {})
sys.modules['security'] = sec_pkg
sys.modules['security.validators'] = val_mod

_TMP_BASE = Path(tempfile.gettempdir())
(_TMP_BASE / 'test_logs').mkdir(exist_ok=True)
(_TMP_BASE / 'test_data').mkdir(exist_ok=True)

# Add project root to path
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

# Run tests
from tests.test_audit_verification import main
main()
