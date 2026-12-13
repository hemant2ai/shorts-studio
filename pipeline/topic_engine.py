"""Automated India-context Zack D. Films topic bank, selector, and Ollama refresher."""

from __future__ import annotations

import json
import subprocess
from datetime import date
from pathlib import Path
from typing import Any

from common import STUDIO_ROOT

BANK_PATH = STUDIO_ROOT / "topics_bank.json"


def load_bank() -> dict[str, Any]:
    if not BANK_PATH.exists():
        return {"updated_at": str(date.today()), "topics": []}
    return json.loads(BANK_PATH.read_text(encoding="utf-8"))


def save_bank(bank: dict[str, Any]) -> None:
    bank["updated_at"] = str(date.today())
    BANK_PATH.write_text(json.dumps(bank, indent=2), encoding="utf-8")


def list_topics(status: str | None = None) -> list[dict[str, Any]]:
    bank = load_bank()
    topics = bank.get("topics", [])
    if status:
        topics = [t for t in topics if t.get("status") == status]
    return sorted(topics, key=lambda t: t.get("viral_score", 0), reverse=True)


def pick_next_topics(count: int = 3) -> list[dict[str, Any]]:
    """Return top `count` queued topics sorted by viral_score."""
    return list_topics(status="queued")[:count]


def mark_topic_status(slug: str, status: str) -> None:
    bank = load_bank()
    for t in bank.get("topics", []):
        if t["slug"] == slug:
            t["status"] = status
            break
    save_bank(bank)


def add_topic(
    slug: str,
    title: str,
    category: str,
    hook: str,
    viral_score: int = 88,
    backend: str = "threejs",
) -> dict[str, Any]:
    bank = load_bank()
    existing = {t["slug"] for t in bank.get("topics", [])}
    if slug in existing:
        raise ValueError(f"Topic slug '{slug}' already exists in topics_bank.json")
    entry = {
        "slug": slug,
        "title": title,
        "category": category,
        "hook": hook,
        "viral_score": viral_score,
        "status": "queued",
        "backend": backend,
    }
    bank.setdefault("topics", []).append(entry)
    save_bank(bank)
    return entry


def refresh_topics_with_ollama(count: int = 3) -> list[dict[str, Any]]:
    """Use local Ollama (if a model is installed) to propose fresh unique India topics."""
    try:
        tags = subprocess.check_output(["ollama", "list"], text=True, stderr=subprocess.DEVNULL)
    except Exception as exc:
        raise RuntimeError(f"Ollama unavailable: {exc}") from exc

    lines = [ln.strip() for ln in tags.splitlines()[1:] if ln.strip()]
    if not lines:
        raise RuntimeError("No local Ollama models pulled. Run `ollama pull llama3.2` first.")
    model = lines[0].split()[0]

    bank = load_bank()
    existing_titles = [t["title"] for t in bank.get("topics", [])]
    prompt = (
        f"Return ONLY a JSON array of {count} unique Zack D. Films-style 3D explainer YouTube Short "
        "ideas in an India context (engineering marvels, everyday physics dangers, medical/nature anomalies). "
        f"Do NOT repeat any of these: {existing_titles}. "
        'Each item must have keys: "slug", "title", "category", "hook", "viral_score" (85-98).'
    )
    raw = subprocess.check_output(["ollama", "run", model, prompt], text=True)
    start = raw.find("[")
    end = raw.rfind("]")
    if start == -1 or end == -1:
        raise ValueError(f"Ollama did not return JSON array: {raw[:200]}")
    items = json.loads(raw[start : end + 1])

    added = []
    for item in items:
        try:
            added.append(
                add_topic(
                    slug=item["slug"],
                    title=item["title"],
                    category=item.get("category", "India Science"),
                    hook=item["hook"],
                    viral_score=int(item.get("viral_score", 90)),
                )
            )
        except Exception:
            continue
    return added
