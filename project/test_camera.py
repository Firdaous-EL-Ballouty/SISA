#!/usr/bin/env python3
"""
Camera diagnostic — probe each of the 3 cameras configured in .env.

Tests:
  1. Local USB / built-in cameras (indices 0..3)
  2. ENTRY  camera   (CAMERA_ENTRY_URL)
  3. EXIT   camera   (CAMERA_EXIT_URL)
  4. CLASSROOM cam   (CONCENTRATION_CAMERA_URL)
  5. Optional: a URL/index passed on the command line

For each source, opens it, reads 5 frames, reports resolution, FPS, and whether
the read succeeded. No GUI — pure stdout, safe for ssh/CI.
"""
import sys
from pathlib import Path

# UTF-8 stdio for Windows
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except (AttributeError, Exception):
    pass

# Project on path
PROJECT_ROOT = Path(__file__).parent
sys.path.insert(0, str(PROJECT_ROOT))

import time
import cv2


def probe(source, label, timeout_sec=5.0):
    """Try opening `source`, read up to 5 frames, print results. Returns True on success."""
    print(f"\n── {label} ── source={source!r}")
    t0 = time.time()
    cap = cv2.VideoCapture(source)
    open_ms = (time.time() - t0) * 1000

    if not cap or not cap.isOpened():
        print(f"   ❌ Could not open  ({open_ms:.0f}ms)")
        return False

    w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    fps = cap.get(cv2.CAP_PROP_FPS)
    print(f"   ✅ Opened in {open_ms:.0f}ms  resolution={w}x{h}  reported_fps={fps:.1f}")

    # Read 5 frames
    n_ok, n_fail = 0, 0
    read_t0 = time.time()
    deadline = read_t0 + timeout_sec
    while n_ok + n_fail < 5 and time.time() < deadline:
        ret, frame = cap.read()
        if ret and frame is not None:
            n_ok += 1
        else:
            n_fail += 1
            time.sleep(0.05)
    elapsed = time.time() - read_t0
    cap.release()

    measured_fps = (n_ok / elapsed) if elapsed > 0 else 0
    if n_ok == 0:
        print(f"   ❌ Could open but reads failed: 0 ok / {n_fail} fail")
        return False
    print(f"   ✅ Read {n_ok}/{n_ok + n_fail} frames in {elapsed:.2f}s  measured_fps={measured_fps:.1f}")
    return True


def main():
    print("=" * 70)
    print("  CAMERA DIAGNOSTIC")
    print(f"  OpenCV {cv2.__version__}")
    print("=" * 70)

    extra = sys.argv[1] if len(sys.argv) > 1 else None
    results = {}

    # 1. Local cameras
    print("\n[1] Probing local cameras (USB / built-in)...")
    for idx in range(4):
        results[f"local_{idx}"] = probe(idx, f"Local index {idx}", timeout_sec=2.0)

    # 2. Phase 1 ENTRY camera
    print("\n[2] Probing Phase 1 ENTRY camera (.env CAMERA_ENTRY_URL)...")
    try:
        from config.settings import CAMERA_ENTRY_SOURCE
        results["entry"] = probe(CAMERA_ENTRY_SOURCE, "Phase 1 — ENTRY")
    except Exception as e:
        print(f"   ❌ Could not load CAMERA_ENTRY_URL: {e}")
        results["entry"] = False

    # 3. Phase 1 EXIT camera
    print("\n[3] Probing Phase 1 EXIT camera (.env CAMERA_EXIT_URL)...")
    try:
        from config.settings import CAMERA_EXIT_SOURCE
        results["exit"] = probe(CAMERA_EXIT_SOURCE, "Phase 1 — EXIT")
    except Exception as e:
        print(f"   ❌ Could not load CAMERA_EXIT_URL: {e}")
        results["exit"] = False

    # 4. Phase 2 CLASSROOM camera
    print("\n[4] Probing Phase 2 CLASSROOM camera (.env CONCENTRATION_CAMERA_URL)...")
    try:
        from config.concentration_settings import CONCENTRATION_CAMERA_SOURCE
        results["classroom"] = probe(
            CONCENTRATION_CAMERA_SOURCE, "Phase 2 — CLASSROOM"
        )
    except Exception as e:
        print(f"   ❌ Could not load CONCENTRATION_CAMERA_URL: {e}")
        results["classroom"] = False

    # 5. CLI override
    if extra:
        print(f"\n[5] Probing CLI-provided source: {extra}")
        # Try integer first
        try:
            iv = int(extra)
            results["cli"] = probe(iv, f"CLI source (index {iv})")
        except ValueError:
            results["cli"] = probe(extra, "CLI source (URL/path)")

    # Summary
    print("\n" + "=" * 70)
    print("  SUMMARY")
    print("=" * 70)
    for k, v in results.items():
        status = "✅ WORKS" if v else "❌ FAILED"
        print(f"   {status}   {k}")
    working = [k for k, v in results.items() if v]
    print()
    if working:
        print(f"   {len(working)} working source(s): {', '.join(working)}")
    else:
        print("   ⚠️  No cameras available.")
        print("   For phone: install 'IP Webcam' (Android) or 'EpocCam' (iOS),")
        print("   start the server, then set CAMERA_ENTRY_URL / CAMERA_EXIT_URL /")
        print("   CONCENTRATION_CAMERA_URL in .env to the displayed addresses.")
    print("=" * 70)


if __name__ == "__main__":
    main()
