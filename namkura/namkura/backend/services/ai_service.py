"""AI image-analysis service (modular).

Design goal from the spec: the prototype must NOT claim real AI accuracy unless
a real trained model is connected. Two analyzers share one interface:

* PrototypeAnalyzer  — deterministic, clearly-labelled "Prototype AI Analysis".
                       It maps an optional citizen hint (or image heuristics) to
                       a supported issue, category and severity. No model needed.
* YoloAnalyzer       — loads a real model from ai/model/ via ultralytics when
                       AI_MODE=yolo and the dependency is installed. Drop a
                       trained `best.pt` in place and switch AI_MODE to connect.

`get_analyzer()` picks the active implementation and degrades gracefully to the
prototype analyzer if the real model cannot be loaded.
"""
from __future__ import annotations

import hashlib
import logging
from abc import ABC, abstractmethod
from typing import Optional

from config import settings
import reference_data as ref

logger = logging.getLogger("nammaseolution.ai")

SUPPORTED_ISSUES = list(ref.ISSUE_TO_CATEGORY.keys())

SEVERITY_REASONS = {
    "Pothole": "High priority because the detected pothole may affect road safety.",
    "Road Crack": "Medium priority because cracks can spread and weaken the road surface.",
    "Damaged Road": "High priority because major road damage affects traffic safety.",
    "Waterlogging": "High priority because standing water can hide road damage and create a driving hazard.",
    "Fallen Tree": "High priority because a fallen tree can block the road and endanger the public.",
    "Blocked Drain": "High priority because a blocked major drain can cause flooding.",
    "Water Leakage": "Medium priority due to water loss and possible road/surface damage.",
    "Open Drain": "Medium priority because an open drain is a local safety hazard.",
    "Garbage / Waste": "Medium priority due to sanitation and public-health impact.",
    "Overflowing Garbage Bin": "Medium priority due to sanitation and public-health impact.",
    "Damaged Street Light": "Medium priority because poor lighting reduces night-time safety.",
    "Other": "Low priority pending manual verification of the reported issue.",
}


class AnalysisResult:
    def __init__(
        self,
        detected_issue: str,
        category: str,
        confidence: float,
        severity: str,
        severity_reason: str,
        mode: str,
        label: str,
    ) -> None:
        self.detected_issue = detected_issue
        self.category = category
        self.confidence = confidence
        self.severity = severity
        self.severity_reason = severity_reason
        self.mode = mode
        self.label = label

    def as_dict(self) -> dict:
        return {
            "detected_issue": self.detected_issue,
            "category": self.category,
            "confidence": self.confidence,
            "severity": self.severity,
            "severity_reason": self.severity_reason,
            "mode": self.mode,
            "label": self.label,
        }


def _severity_for(issue: str) -> str:
    return ref.ISSUE_BASE_SEVERITY.get(issue, "Low")


def _reason_for(issue: str) -> str:
    return SEVERITY_REASONS.get(
        issue, "Priority is provisional pending manual verification."
    )


class BaseAnalyzer(ABC):
    mode: str = "prototype"
    label: str = "Prototype AI Analysis"

    @abstractmethod
    def analyze(self, image_bytes: Optional[bytes], hint: Optional[str]) -> AnalysisResult:
        ...


class PrototypeAnalyzer(BaseAnalyzer):
    """Clearly-labelled heuristic analyzer used when no real model is connected.

    It does NOT pretend to be a trained computer-vision model. When a hint is
    supplied (the citizen selected/confirmed the issue in the UI) it maps that
    hint to a supported issue. Otherwise it derives a stable, deterministic
    pseudo-detection from the image bytes so repeated demos are reproducible.
    """

    mode = "prototype"
    label = "Prototype AI Analysis"

    def _match_hint(self, hint: str) -> str:
        h = hint.strip().lower()
        for issue in SUPPORTED_ISSUES:
            if issue.lower() == h:
                return issue
        # keyword fallbacks
        keywords = {
            "pothole": "Pothole",
            "crack": "Road Crack",
            "road": "Damaged Road",
            "waterlogging": "Waterlogging",
            "water logging": "Waterlogging",
            "flooding": "Waterlogging",
            "garbage": "Garbage / Waste",
            "waste": "Garbage / Waste",
            "bin": "Overflowing Garbage Bin",
            "water": "Water Leakage",
            "leak": "Water Leakage",
            "drain": "Blocked Drain",
            "sewage": "Open Drain",
            "light": "Damaged Street Light",
            "lamp": "Damaged Street Light",
            "tree": "Fallen Tree",
        }
        for kw, issue in keywords.items():
            if kw in h:
                return issue
        return "Other"

    def _from_bytes(self, image_bytes: bytes) -> str:
        # Deterministic pick from the supported issue list based on a hash of
        # the image. Reproducible across runs; clearly a prototype heuristic.
        digest = hashlib.sha256(image_bytes).hexdigest()
        idx = int(digest[:8], 16) % len(SUPPORTED_ISSUES)
        return SUPPORTED_ISSUES[idx]

    def analyze(self, image_bytes: Optional[bytes], hint: Optional[str]) -> AnalysisResult:
        if hint:
            issue = self._match_hint(hint)
        elif image_bytes:
            issue = self._from_bytes(image_bytes)
        else:
            issue = "Other"

        category = ref.ISSUE_TO_CATEGORY.get(issue, "Other")
        severity = _severity_for(issue)
        # Prototype confidence: deterministic, mid-high, clearly not a real score.
        base = 0.72
        if image_bytes:
            base += (int(hashlib.md5(image_bytes).hexdigest()[:4], 16) % 22) / 100.0
        confidence = round(min(base, 0.96) * 100, 1)

        return AnalysisResult(
            detected_issue=issue,
            category=category,
            confidence=confidence,
            severity=severity,
            severity_reason=_reason_for(issue),
            mode=self.mode,
            label=self.label,
        )


class YoloAnalyzer(BaseAnalyzer):
    """Loads a real YOLO model via ultralytics. Falls back to prototype on error."""

    mode = "yolo"
    label = "AI Analysis (YOLO model)"

    def __init__(self, model_path: str) -> None:
        self._model = None
        self._fallback = PrototypeAnalyzer()
        try:
            from ultralytics import YOLO  # type: ignore

            self._model = YOLO(model_path)
            logger.info("Loaded YOLO model from %s", model_path)
        except Exception as exc:  # pragma: no cover - depends on optional dep
            logger.warning(
                "Could not load YOLO model (%s). Using Prototype AI Analysis.", exc
            )
            self._model = None

    def analyze(self, image_bytes: Optional[bytes], hint: Optional[str]) -> AnalysisResult:
        if self._model is None or not image_bytes:
            return self._fallback.analyze(image_bytes, hint)
        try:  # pragma: no cover - requires real model + dependency
            import numpy as np
            import cv2  # type: ignore

            arr = np.frombuffer(image_bytes, dtype=np.uint8)
            img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
            results = self._model.predict(img, verbose=False)[0]
            best = None
            for box in results.boxes:
                conf = float(box.conf[0])
                cls_id = int(box.cls[0])
                name = results.names.get(cls_id, "Other")
                if best is None or conf > best[1]:
                    best = (name, conf)
            if not best:
                return self._fallback.analyze(image_bytes, hint)
            name, conf = best
            issue = self._fallback._match_hint(name)
            category = ref.ISSUE_TO_CATEGORY.get(issue, "Other")
            return AnalysisResult(
                detected_issue=issue,
                category=category,
                confidence=round(conf * 100, 1),
                severity=_severity_for(issue),
                severity_reason=_reason_for(issue),
                mode=self.mode,
                label=self.label,
            )
        except Exception as exc:  # pragma: no cover
            logger.warning("YOLO inference failed (%s). Using prototype fallback.", exc)
            return self._fallback.analyze(image_bytes, hint)


_analyzer: Optional[BaseAnalyzer] = None


def get_analyzer() -> BaseAnalyzer:
    global _analyzer
    if _analyzer is None:
        if settings.AI_MODE == "yolo":
            model_path = settings.PROJECT_ROOT / settings.YOLO_MODEL_PATH
            _analyzer = YoloAnalyzer(str(model_path))
        else:
            _analyzer = PrototypeAnalyzer()
    return _analyzer


def analyze_image(image_bytes: Optional[bytes], hint: Optional[str] = None) -> dict:
    return get_analyzer().analyze(image_bytes, hint).as_dict()
