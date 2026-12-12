# detection/yolo_detector.py
"""
Phase 3 — YOLOv8 forbidden object detection.

NC2 fix: returns ALL forbidden objects found in the frame (not just the
single highest-confidence one), each with its bounding box, so the fraud
thread can attribute detections to specific students via spatial overlap.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import cv2
import numpy as np

from config.settings_phase3 import (
    YOLO_MODEL_PATH,
    YOLO_CONFIDENCE_THRESHOLD,
    FORBIDDEN_OBJECTS,
)


class YoloDetector:
    """
    Detects forbidden exam objects using YOLOv8.

    analyser() returns a dict with:
        objet_detecte   bool  — True if ≥1 forbidden object found
        type_objet      str   — best (highest-conf) object name
        confiance       float — best object confidence
        boite           list  — best object [x1,y1,x2,y2]
        objets_interdits list — ALL forbidden objects, each as
                                {type_objet, confiance, boite}
                                (NC2 fix — needed for per-student attribution)
    """

    def __init__(self, model_path: Path | None = None) -> None:
        path = Path(model_path) if model_path else YOLO_MODEL_PATH
        if not path.exists():
            raise FileNotFoundError(
                f"YOLOv8 model not found: {path}\n"
                "  Copy yolov8n.pt to the models/ folder, or run:\n"
                "  python -c \"from ultralytics import YOLO; YOLO('yolov8n.pt')\""
            )
        try:
            from ultralytics import YOLO as _YOLO
        except ImportError:
            raise ImportError(
                "ultralytics not installed.\n"
                "  Fix: pip install ultralytics>=8.0.0"
            )
        self._model = _YOLO(str(path))

    # ── Public API ───────────────────────────────────────────────────────────

    def analyser(self, frame: np.ndarray) -> dict[str, Any]:
        """
        Detect forbidden objects in frame.
        Returns a unified result dict (see class docstring).
        """
        result: dict[str, Any] = {
            "objet_detecte":   False,
            "type_objet":      None,
            "confiance":       0.0,
            "boite":           None,
            "objets_interdits": [],   # NC2: all forbidden objects with bboxes
        }

        detections = self._model(frame, verbose=False)

        for det in detections:
            for box in det.boxes:
                cls_id   = int(box.cls)
                name     = self._model.names[cls_id]
                conf     = float(box.conf)
                coords   = [int(c) for c in box.xyxy[0].tolist()]

                if name in FORBIDDEN_OBJECTS and conf >= YOLO_CONFIDENCE_THRESHOLD:
                    # NC2: collect every forbidden object with its bbox
                    result["objets_interdits"].append({
                        "type_objet": name,
                        "confiance":  round(conf, 3),
                        "boite":      coords,      # [x1, y1, x2, y2]
                    })

                    # Keep best (highest-conf) for backward compatibility
                    if conf > result["confiance"]:
                        result["objet_detecte"] = True
                        result["type_objet"]    = name
                        result["confiance"]     = round(conf, 3)
                        result["boite"]         = coords

        return result

    # ── Drawing utility ──────────────────────────────────────────────────────

    def dessiner(self, frame: np.ndarray, result: dict) -> np.ndarray:
        """Draw bounding boxes for all detected forbidden objects."""
        for obj in result.get("objets_interdits", []):
            x1, y1, x2, y2 = obj["boite"]
            label = f"{obj['type_objet']} ({obj['confiance']:.0%})"
            cv2.rectangle(frame, (x1, y1), (x2, y2), (0, 0, 255), 2)
            tw, th = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.6, 2)[0]
            cv2.rectangle(frame, (x1, y1 - th - 8), (x1 + tw + 4, y1), (0, 0, 255), -1)
            cv2.putText(frame, label, (x1 + 2, y1 - 4),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2)
        return frame
