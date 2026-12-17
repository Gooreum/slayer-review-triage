"""리뷰를 claude -p로 묶어서 분류하고, 검증을 통과한 결과만 캐시에 남긴다."""

from __future__ import annotations

import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from triage.claude_cli import ClaudeError, run_claude
from triage.collect import RAW_PATH, Review, load_reviews
from triage.validate import CATEGORIES, validate_item

CACHE_DIR = Path("data/classified")
PROMPT_PATH = Path(__file__).resolve().parents[2] / "prompts" / "classify.md"
BATCH_SIZE = 30
MAX_BATCH_FAILURES = 3

ITEM_SCHEMA = {
    "type": "object",
    "properties": {
        "id": {"type": "string"},
        "category": {"type": "string", "enum": list(CATEGORIES)},
        "summary_ko": {"type": "string"},
        "evidence": {"type": "string"},
        "bug_symptom": {"type": "string"},
        "bug_context": {"type": "string"},
    },
    "required": ["id", "category", "summary_ko", "evidence", "bug_symptom", "bug_context"],
}
SCHEMA = {
    "type": "object",
    "properties": {"items": {"type": "array", "items": ITEM_SCHEMA}},
    "required": ["items"],
}


def build_prompt(reviews: list[Review], note: str = "") -> str:
    head = PROMPT_PATH.read_text(encoding="utf-8")
    body = "\n".join(
        json.dumps({"id": r.id, "rating": r.rating, "text": r.text}, ensure_ascii=False) for r in reviews
    )
    return head + (f"\n{note}\n" if note else "") + "\n" + body + "\n"


def merge_results(reviews: list[Review], items: list[dict]) -> tuple[dict[str, dict], list[Review]]:
    """검증을 통과한 항목과 다시 물어야 할 리뷰를 나눈다."""
    by_id = {it.get("id"): it for it in items if isinstance(it, dict)}
    ok: dict[str, dict] = {}
    retry: list[Review] = []
    for r in reviews:
        it = by_id.get(r.id)
        if it is None or validate_item(it, r):
            retry.append(r)
        else:
            ok[r.id] = it
    return ok, retry


def _items(out) -> list:
    return out if isinstance(out, list) else out.get("items", [])


def classify_batch(reviews: list[Review], model: str = "sonnet") -> dict[str, dict]:
    out = run_claude(build_prompt(reviews), model=model, schema=SCHEMA)
    ok, retry = merge_results(reviews, _items(out))
    if retry:
        note = "이전 답에서 evidence가 원문과 글자 그대로 일치하지 않았다. 원문에서 복사해 다시 답한다."
        out2 = run_claude(build_prompt(retry, note), model=model, schema=SCHEMA)
        ok2, still_bad = merge_results(retry, _items(out2))
        ok.update(ok2)
        for r in still_bad:
            ok[r.id] = {"id": r.id, "category": "unclassified", "summary_ko": "", "evidence": "",
                        "bug_symptom": "", "bug_context": "", "retry_failed": True}
    return ok


def load_cache() -> dict[str, dict]:
    if not CACHE_DIR.exists():
        return {}
    return {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in CACHE_DIR.glob("*.json")}


def save_cache(results: dict[str, dict]) -> None:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    for rid, item in results.items():
        (CACHE_DIR / f"{rid}.json").write_text(json.dumps(item, ensure_ascii=False), encoding="utf-8")


def chunks(seq: list, n: int) -> list[list]:
    return [seq[i : i + n] for i in range(0, len(seq), n)]


def main() -> None:
    ap = argparse.ArgumentParser(description="리뷰 분류")
    ap.add_argument("--limit", type=int, default=0, help="이번에 새로 분류할 최대 건수(0=전체)")
    ap.add_argument("--ids", help="이 id 목록 파일의 리뷰만 분류")
    ap.add_argument("--model", default="sonnet")
    ap.add_argument("--workers", type=int, default=2)
    args = ap.parse_args()

    reviews = load_reviews(RAW_PATH)
    if args.ids:
        wanted = set(Path(args.ids).read_text().split())
        reviews = [r for r in reviews if r.id in wanted]
    cache = load_cache()
    todo = [r for r in reviews if r.id not in cache]
    if args.limit:
        todo = todo[: args.limit]
    print(f"분류 대상 {len(todo)}건 (캐시 {len(cache)}건)")

    failures = 0
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = [pool.submit(classify_batch, b, args.model) for b in chunks(todo, BATCH_SIZE)]
        for f in futures:
            try:
                res = f.result()
                save_cache(res)
                print(f"  배치 완료 {len(res)}건")
            except (ClaudeError, TimeoutError, OSError) as e:
                failures += 1
                print(f"  배치 실패: {e}")
                if failures >= MAX_BATCH_FAILURES:
                    print("배치 실패가 3번이라 멈춤")
                    for other in futures:
                        other.cancel()
                    break
    print(f"캐시 합계 {len(load_cache())}건")


if __name__ == "__main__":
    main()
