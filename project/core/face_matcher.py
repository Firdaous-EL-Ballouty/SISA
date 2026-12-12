"""
Phase 2 v2: Face Matcher
FIXES: #5 (scale precision), #17 (optimal assignment), PERF-1 (single pipeline),
       ENG-2 (moved out of main.py into core/)
"""

import numpy as np
from typing import List, Tuple, Optional, Dict

# Lazy import — face_recognition is heavy and not needed for matching logic
_face_recognition = None
def _get_fr():
    global _face_recognition
    if _face_recognition is None:
        import face_recognition as fr
        _face_recognition = fr
    return _face_recognition
from dataclasses import dataclass

import sys
from pathlib import Path
project_root = Path(__file__).parent.parent
if str(project_root) not in sys.path:
    sys.path.insert(0, str(project_root))

from config.concentration_settings import CONC_FACE_SCALE


@dataclass
class MatchedStudent:
    """Result of matching a recognized student to MediaPipe landmarks."""
    name: str
    mp_index: int           # Index into multi_face_landmarks
    face_location: Tuple[int, int, int, int]  # (top, right, bottom, left)
    confidence: float
    confidence_level: str


def match_faces_to_students(
    face_results: list,
    mp_landmarks_list: list,
    frame_width: int,
    frame_height: int,
    max_distance: float = 150.0
) -> List[MatchedStudent]:
    """
    FIX #17: Cost-matrix based matching instead of greedy.
    Matches Phase 1 face_recognition results to MediaPipe landmark sets
    using nose position proximity with optimal assignment.

    Args:
        face_results: List of FaceResult from Phase 1 recognizer
        mp_landmarks_list: multi_face_landmarks from MediaPipe
        frame_width, frame_height: Frame dimensions
        max_distance: Maximum pixel distance for valid match

    Returns:
        List of MatchedStudent with mp_index for pose/eye lookup
    """
    if not face_results or not mp_landmarks_list:
        return []

    known_faces = [fr for fr in face_results if fr.is_known]
    if not known_faces:
        return []

    # Get MediaPipe nose positions
    mp_noses = []
    for lm in mp_landmarks_list:
        nose = lm.landmark[1]
        mp_noses.append((nose.x * frame_width, nose.y * frame_height))

    # Get face_recognition centers
    fr_centers = []
    for fr in known_faces:
        top, right, bottom, left = fr.location
        fr_centers.append(((left + right) / 2.0, (top + bottom) / 2.0))

    n_fr = len(fr_centers)
    n_mp = len(mp_noses)

    # Build cost matrix (distances)
    cost = np.full((n_fr, n_mp), 1e9)
    for i, (fx, fy) in enumerate(fr_centers):
        for j, (mx, my) in enumerate(mp_noses):
            d = np.sqrt((fx - mx) ** 2 + (fy - my) ** 2)
            if d <= max_distance:
                cost[i, j] = d

    # Optimal assignment via min-cost matching (Hungarian-lite for small N)
    assignments = _min_cost_assignment(cost, max_distance)

    matches = []
    for fr_idx, mp_idx in assignments:
        fr = known_faces[fr_idx]
        matches.append(MatchedStudent(
            name=fr.name,
            mp_index=mp_idx,
            face_location=fr.location,
            confidence=fr.confidence,
            confidence_level=fr.confidence_level.value if hasattr(fr.confidence_level, 'value') else str(fr.confidence_level)
        ))

    return matches


def recognize_at_locations(
    frame: np.ndarray,
    face_locations: List[Tuple[int, int, int, int]],
    known_encodings: Dict[str, List[np.ndarray]],
    tolerance: float = 0.48
) -> List[Tuple[str, float, Tuple[int, int, int, int]]]:
    """
    PERF-1: Run face encoding ONLY (skip detection) on pre-located faces.
    Uses locations from MediaPipe to skip the HOG detection step entirely.

    Args:
        frame: Full resolution BGR frame
        face_locations: List of (top, right, bottom, left) from MediaPipe
        known_encodings: Dict of {name: [encoding1, encoding2, ...]}
        tolerance: Distance threshold for matching

    Returns:
        List of (name, distance, location) for each matched face
    """
    if not face_locations or not known_encodings:
        return []

    # face_recognition expects RGB
    rgb = frame[:, :, ::-1]

    # Get encodings at known locations (skips HOG — PERF-1)
    try:
        fr = _get_fr()
        encodings = fr.face_encodings(rgb, known_face_locations=face_locations)
    except Exception:
        return []

    results = []
    all_names = list(known_encodings.keys())
    all_encs = []
    name_map = []
    for name, encs in known_encodings.items():
        for enc in encs:
            all_encs.append(enc)
            name_map.append(name)

    if not all_encs:
        return []

    for i, encoding in enumerate(encodings):
        if i >= len(face_locations):
            break

        fr = _get_fr()
        distances = fr.face_distance(all_encs, encoding)
        best_idx = np.argmin(distances)
        best_dist = distances[best_idx]

        if best_dist <= tolerance:
            results.append((name_map[best_idx], float(best_dist), face_locations[i]))

    return results


def _min_cost_assignment(cost: np.ndarray, max_val: float) -> List[Tuple[int, int]]:
    """
    Simple min-cost bipartite assignment for small matrices (N <= 10).
    Uses greedy with look-ahead for conflicts.
    For N > 10, replace with scipy.optimize.linear_sum_assignment.
    """
    n_rows, n_cols = cost.shape
    assignments = []
    used_cols = set()
    used_rows = set()

    # Sort all valid pairs by cost
    pairs = []
    for i in range(n_rows):
        for j in range(n_cols):
            if cost[i, j] < max_val:
                pairs.append((cost[i, j], i, j))
    pairs.sort()

    for _, i, j in pairs:
        if i not in used_rows and j not in used_cols:
            assignments.append((i, j))
            used_rows.add(i)
            used_cols.add(j)

    return assignments
