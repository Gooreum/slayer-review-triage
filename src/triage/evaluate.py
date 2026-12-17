"""평가 세트로 분류 정확도를 잰다.

1. sample: 스토어·국가·별점이 고르게 섞이도록 리뷰를 뽑는다
2. draft:  분류기와 다른 모델(Opus)이 정답 라벨 초안을 붙여 data/eval/labels.csv로 쓴다
3. (사람) labels.csv를 열어 label 열을 확인하고 고친다. 확인을 마친 행은 checked 열에 y
4. score:  사람이 확인한 라벨과 분류 결과를 비교한다
"""

from __future__ import annotations

import argparse
import csv
import json
import random
from collections import defaultdict
from pathlib import Path

from triage.classify import CATEGORIES, build_prompt, load_cache
from triage.claude_cli import run_claude
from triage.collect import RAW_PATH, Review, load_reviews
from triage.prefilter import keyword_flags

EVAL_DIR = Path("data/eval")
LABELS = EVAL_DIR / "labels.csv"
SCORE = EVAL_DIR / "score.json"

LABEL_SCHEMA = {
    "type": "object",
    "properties": {
        "items": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"id": {"type": "string"}, "category": {"type": "string", "enum": list(CATEGORIES)}},
                "required": ["id", "category"],
            },
        }
    },
    "required": ["items"],
}


def stratified_sample(reviews: list[Review], n: int, seed: int = 7) -> list[Review]:
    """키워드가 걸린 리뷰와 저별점 리뷰를 먼저 채워, 버그·결제 사례가 평가 세트에 충분히 들어가게 한다."""
    rng = random.Random(seed)
    flagged = [r for r in reviews if keyword_flags(r.text)]
    low = [r for r in reviews if r.rating <= 2 and r not in flagged]
    rest = [r for r in reviews if r not in flagged and r not in low]
    picked: list[Review] = []
    for pool, quota in ((flagged, n * 3 // 8), (low, n * 3 // 8), (rest, n)):
        by_bucket: dict[tuple, list[Review]] = defaultdict(list)
        for r in pool:
            by_bucket[(r.store, r.country)].append(r)
        buckets = list(by_bucket.values())
        for b in buckets:
            rng.shuffle(b)
        take = 0
        while take < quota and any(buckets) and len(picked) < n:
            for b in buckets:
                if b and take < quota and len(picked) < n:
                    picked.append(b.pop())
                    take += 1
    return picked


def score(labels: dict[str, str], results: dict[str, dict]) -> dict:
    ids = [i for i in labels if i in results]
    correct = sum(results[i]["category"] == labels[i] for i in ids)
    bug_ids = [i for i in ids if labels[i] == "bug"]
    bug_hit = sum(results[i]["category"] == "bug" for i in bug_ids)
    wrong = [
        {"id": i, "label": labels[i], "pred": results[i]["category"]}
        for i in ids if results[i]["category"] != labels[i]
    ]
    return {
        "n": len(ids),
        "accuracy": round(correct / len(ids), 3) if ids else 0.0,
        "bug_n": len(bug_ids),
        "bug_recall": round(bug_hit / len(bug_ids), 3) if bug_ids else 0.0,
        "unclassified": sum(results[i]["category"] == "unclassified" for i in ids),
        "wrong": wrong,
    }


def cmd_draft(n: int) -> None:
    reviews = load_reviews(RAW_PATH)
    sample = stratified_sample(reviews, n)
    out = run_claude(build_prompt(sample), model="opus", schema=LABEL_SCHEMA)
    drafted = {it["id"]: it["category"] for it in out.get("items", [])}
    EVAL_DIR.mkdir(parents=True, exist_ok=True)
    with LABELS.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["id", "label", "checked", "store", "country", "rating", "text"])
        for r in sample:
            w.writerow([r.id, drafted.get(r.id, ""), "", r.store, r.country, r.rating, r.text])
    print(f"{LABELS} 에 {len(sample)}건 초안 작성. label을 확인하고 checked에 y를 적은 뒤 score를 돌린다")


def load_labels(only_checked: bool = True) -> dict[str, str]:
    with LABELS.open(encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    return {
        r["id"]: r["label"].strip() for r in rows
        if r["label"].strip() in CATEGORIES and (not only_checked or r["checked"].strip().lower() == "y")
    }


def cmd_score(include_unchecked: bool) -> None:
    labels = load_labels(only_checked=not include_unchecked)
    s = score(labels, load_cache())
    s["checked_only"] = not include_unchecked
    SCORE.write_text(json.dumps(s, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in s.items() if k != "wrong"}, ensure_ascii=False))
    for w in s["wrong"]:
        print(f"  틀림 {w['id']}: 정답 {w['label']} / 분류 {w['pred']}")


def main() -> None:
    ap = argparse.ArgumentParser(description="분류 정확도 평가")
    sub = ap.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("draft")
    d.add_argument("-n", type=int, default=80)
    s = sub.add_parser("score")
    s.add_argument("--include-unchecked", action="store_true")
    args = ap.parse_args()
    if args.cmd == "draft":
        cmd_draft(args.n)
    else:
        cmd_score(args.include_unchecked)


if __name__ == "__main__":
    main()
