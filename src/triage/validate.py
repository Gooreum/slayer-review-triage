"""LLM 분류 결과 검증. 형식이 맞는지, 근거로 든 인용이 실제 리뷰 원문에 있는지 확인한다."""

from __future__ import annotations

import re
import unicodedata

from triage.collect import Review

CATEGORIES = ("bug", "balance", "payment", "other")

_ws = re.compile(r"\s+")
_quotes = str.maketrans({"“": '"', "”": '"', "‘": "'", "’": "'", "「": '"', "」": '"'})


def normalize(s: str) -> str:
    s = unicodedata.normalize("NFKC", s).translate(_quotes).lower()
    return _ws.sub(" ", s).strip()


def validate_item(item: dict, source: Review) -> list[str]:
    errs: list[str] = []
    if item.get("id") != source.id:
        errs.append("id")
    category = item.get("category")
    if category not in CATEGORIES:
        errs.append("category")
    if not (item.get("summary_ko") or "").strip():
        errs.append("summary")
    evidence = (item.get("evidence") or "").strip()
    if not evidence or normalize(evidence) not in normalize(source.text):
        errs.append("evidence_not_in_text")
    if category == "bug" and not (item.get("bug_symptom") or "").strip():
        errs.append("bug_symptom")
    return errs
