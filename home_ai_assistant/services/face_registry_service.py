from __future__ import annotations

import json
import math
import os
import time
import uuid
from pathlib import Path


class FaceRegistryService:
    """Small persistent face registry.

    The actual face embedding must come from the vision pipeline. This service
    stores known people and performs cosine-similarity matching.
    """

    def __init__(self, path: str | None = None) -> None:
        self.path = Path(path or os.getenv("FACE_REGISTRY_JSON_PATH", "data/face_registry.json"))
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.data = self._load()

    def list_people(self) -> list[dict]:
        people = self.data.get("people", [])
        safe_people = []
        for person in people:
            item = dict(person)
            item.pop("embedding", None)
            safe_people.append(item)
        return safe_people

    def register(self, name: str, embedding: list[float], person_id: str | None = None) -> dict:
        vector = self._normalize_embedding(embedding)
        if not vector:
            raise ValueError("missing face embedding")
        person = {
            "id": person_id or uuid.uuid4().hex[:12],
            "name": name.strip() or "未命名成员",
            "embedding": vector,
            "created_at": int(time.time()),
            "updated_at": int(time.time()),
        }
        people = self.data.setdefault("people", [])
        people.append(person)
        self._save()
        public = dict(person)
        public.pop("embedding", None)
        return public

    def recognize(self, embedding: list[float], threshold: float | None = None) -> dict:
        vector = self._normalize_embedding(embedding)
        if not vector:
            raise ValueError("missing face embedding")
        threshold = float(threshold if threshold is not None else os.getenv("FACE_MATCH_THRESHOLD", "0.72"))

        best_person: dict | None = None
        best_score = -1.0
        for person in self.data.get("people", []):
            score = self._cosine(vector, person.get("embedding") or [])
            if score > best_score:
                best_score = score
                best_person = person

        known = bool(best_person and best_score >= threshold)
        if not known:
            return {
                "known": False,
                "identity": "unknown",
                "name": "陌生人",
                "score": max(0.0, best_score),
                "threshold": threshold,
            }

        return {
            "known": True,
            "identity": best_person.get("id", ""),
            "name": best_person.get("name", ""),
            "score": best_score,
            "threshold": threshold,
        }

    def _load(self) -> dict:
        if not self.path.exists():
            return {"people": []}
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except Exception:
            return {"people": []}
        return data if isinstance(data, dict) else {"people": []}

    def _save(self) -> None:
        self.path.write_text(json.dumps(self.data, ensure_ascii=False, indent=2), encoding="utf-8")

    def _normalize_embedding(self, embedding) -> list[float]:
        if not isinstance(embedding, list):
            return []
        vector: list[float] = []
        for value in embedding:
            try:
                vector.append(float(value))
            except (TypeError, ValueError):
                return []
        return vector

    def _cosine(self, left: list[float], right: list[float]) -> float:
        if not left or not right or len(left) != len(right):
            return -1.0
        dot = sum(a * b for a, b in zip(left, right))
        left_norm = math.sqrt(sum(a * a for a in left))
        right_norm = math.sqrt(sum(b * b for b in right))
        if left_norm <= 0 or right_norm <= 0:
            return -1.0
        return dot / (left_norm * right_norm)
