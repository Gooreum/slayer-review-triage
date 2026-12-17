"""분류 결과를 집계해 reports/summary.md를 만든다.

리포트에는 리뷰 원문을 넣지 않는다. 분류기가 한국어로 다시 쓴 요약만 쓴다.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from pathlib import Path

from triage.classify import load_cache
from triage.claude_cli import run_claude
from triage.collect import RAW_PATH, Review, load_reviews
from triage.prefilter import keyword_flags

REPORT_PATH = Path("reports/summary.md")
GROUP_PROMPT = Path(__file__).resolve().parents[2] / "prompts" / "group_issues.md"
CATS = ["bug", "payment", "balance", "other", "unclassified"]
CAT_KO = {"bug": "버그", "payment": "결제", "balance": "밸런스", "other": "기타", "unclassified": "분류 실패"}

ISSUE_SCHEMA = {
    "type": "object",
    "properties": {
        "issues": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "symptom": {"type": "string"},
                    "review_ids": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["title", "symptom", "review_ids"],
            },
        }
    },
    "required": ["issues"],
}


def joined(reviews: list[Review], results: dict[str, dict]) -> list[tuple[Review, dict]]:
    return [(r, results[r.id]) for r in reviews if r.id in results]


def category_table(rows: list[tuple[Review, dict]], key) -> dict[str, Counter]:
    table: dict[str, Counter] = defaultdict(Counter)
    for r, res in rows:
        table[key(r)][res["category"]] += 1
    return dict(table)


def version_windows(rows: list[tuple[Review, dict]], days: int = 7, min_reviews: int = 5,
                    collected_since: datetime | None = None) -> list[dict]:
    """버전마다 처음 리뷰가 달린 날부터 days일 동안 그 버전에 달린 리뷰의 카테고리 분포.

    수집 시작 첫날에 이미 리뷰가 있는 버전은 실제 출시일을 알 수 없어 뺀다.
    """
    by_ver: dict[str, list[tuple[datetime, str]]] = defaultdict(list)
    for r, res in rows:
        if r.app_version:
            by_ver[r.app_version].append((datetime.fromisoformat(r.created_at), res["category"]))
    out = []
    for ver, items in by_ver.items():
        start = min(t for t, _ in items)
        if collected_since and start < collected_since + timedelta(days=1):
            continue
        window = [c for t, c in items if t < start + timedelta(days=days)]
        if len(window) < min_reviews:
            continue
        cnt = Counter(window)
        out.append({
            "version": ver,
            "first_seen": start.date().isoformat(),
            "total": len(window),
            "counts": dict(cnt),
            "bug_share": round(cnt["bug"] / len(window), 3),
        })
    return sorted(out, key=lambda x: x["first_seen"])


def flag_mismatches(rows: list[tuple[Review, dict]]) -> list[tuple[Review, dict]]:
    """키워드 규칙은 버그·결제라고 보는데 분류기는 다르게 본 리뷰. 사람이 다시 볼 목록."""
    out = []
    for r, res in rows:
        flags = keyword_flags(r.text)
        if ("bug" in flags and res["category"] not in ("bug", "payment")) or (
            "payment" in flags and res["category"] == "other" and r.rating <= 2
        ):
            out.append((r, res))
    return out


def group_bug_issues(rows: list[tuple[Review, dict]], model: str = "opus") -> list[dict]:
    bugs = [(r, res) for r, res in rows if res["category"] == "bug"]
    if not bugs:
        return []
    lines = [
        json.dumps({"id": r.id, "symptom": res["bug_symptom"], "summary": res["summary_ko"],
                    "context": res.get("bug_context", "")}, ensure_ascii=False)
        for r, res in bugs
    ]
    prompt = GROUP_PROMPT.read_text(encoding="utf-8") + "\n" + "\n".join(lines) + "\n"
    out = run_claude(prompt, model=model, schema=ISSUE_SCHEMA)
    return attach_issue_stats(out.get("issues", []), bugs)


def attach_issue_stats(issues: list[dict], bugs: list[tuple[Review, dict]]) -> list[dict]:
    """LLM이 준 id 중 실제 버그 제보만 남기고, 건수·국가·버전은 코드로 센다."""
    by_id = {r.id: (r, res) for r, res in bugs}
    used: set[str] = set()
    out = []
    for it in issues:
        ids = [i for i in dict.fromkeys(it.get("review_ids", [])) if i in by_id and i not in used]
        if not ids:
            continue
        used.update(ids)
        members = [by_id[i] for i in ids]
        out.append({
            "title": it["title"],
            "symptom": it["symptom"],
            "count": len(ids),
            "countries": sorted({r.country for r, _ in members}),
            "stores": sorted({r.store for r, _ in members}),
            "versions": sorted({r.app_version for r, _ in members if r.app_version}),
            "first_seen": min(r.created_at for r, _ in members)[:10],
            "last_seen": max(r.created_at for r, _ in members)[:10],
            "examples": [res["summary_ko"] for _, res in members[:2]],
        })
    leftover = [i for i in by_id if i not in used]
    if leftover:
        members = [by_id[i] for i in leftover]
        out.append({
            "title": "묶이지 않은 개별 제보", "symptom": "다른 이슈와 묶이지 않은 버그 제보",
            "count": len(leftover), "countries": sorted({r.country for r, _ in members}),
            "stores": sorted({r.store for r, _ in members}),
            "versions": sorted({r.app_version for r, _ in members if r.app_version}),
            "first_seen": min(r.created_at for r, _ in members)[:10],
            "last_seen": max(r.created_at for r, _ in members)[:10],
            "examples": [res["summary_ko"] for _, res in members[:2]],
        })
    return sorted(out, key=lambda x: (x["title"] == "묶이지 않은 개별 제보", -x["count"]))


def _row(label: str, cnt: Counter) -> str:
    total = sum(cnt.values())
    cells = " | ".join(str(cnt.get(c, 0)) for c in CATS)
    return f"| {label} | {total} | {cells} |"


def render(rows, issues: list[dict], mismatches, eval_summary: dict | None, meta: dict) -> str:
    head = "| 구분 | 합계 | " + " | ".join(CAT_KO[c] for c in CATS) + " |"
    sep = "|" + "---|" * (len(CATS) + 2)
    total = Counter(res["category"] for _, res in rows)
    md = [
        "# 슬레이어 키우기 스토어 리뷰 분류 결과",
        "",
        f"- 수집 기간: {meta['since']} ~ {meta['until']} (UTC)",
        f"- 리뷰 수: {len(rows)}건 (Google Play {meta['play']}건, App Store {meta['appstore']}건, "
        f"국가 {meta['countries']}곳)",
        "- 리뷰 원문과 작성자 정보는 저장소에 올리지 않았습니다. 아래 예시는 분류기가 한국어로 다시 쓴 요약입니다.",
        "",
        "## 카테고리별",
        "",
        head, sep, _row("전체", total),
    ]
    by_store = category_table(rows, lambda r: r.store)
    md += [_row({"play": "Google Play", "appstore": "App Store"}[k], v) for k, v in sorted(by_store.items())]
    md += ["", "## 국가별", "", head.replace("구분", "국가"), sep]
    by_country = category_table(rows, lambda r: r.country)
    for k, v in sorted(by_country.items(), key=lambda kv: -sum(kv[1].values())):
        md.append(_row(k.upper(), v))

    md += ["", "## 업데이트 직후 7일", "",
           "버전마다 처음 리뷰가 달린 날부터 7일 동안 그 버전으로 달린 리뷰입니다. 5건 미만인 버전과, "
           "수집 시작 전에 이미 나와 있던 버전은 뺐습니다.", "",
           "| 버전 | 첫 리뷰 | 리뷰 | 버그 | 결제 | 밸런스 | 버그 비율 |", "|---|---|---|---|---|---|---|"]
    for w in meta["windows"]:
        c = w["counts"]
        md.append(f"| {w['version']} | {w['first_seen']} | {w['total']} | {c.get('bug', 0)} | "
                  f"{c.get('payment', 0)} | {c.get('balance', 0)} | {w['bug_share']:.0%} |")

    md += ["", "## 버그 이슈 초안", "",
           "버그로 분류된 제보를 증상별로 묶었습니다. 건수·국가·버전은 코드가 셉니다.", ""]
    for i, it in enumerate(issues, 1):
        md += [
            f"### {i}. {it['title']} ({it['count']}건)",
            "",
            f"- 증상: {it['symptom']}",
            f"- 국가: {', '.join(c.upper() for c in it['countries'])} · 스토어: {', '.join(it['stores'])}",
            f"- 버전: {', '.join(it['versions']) or '정보 없음'} · 기간: {it['first_seen']} ~ {it['last_seen']}",
            "- 제보 요약 예시:",
            *[f"  - {e}" for e in it["examples"]],
            "",
        ]

    md += ["## 사람이 다시 볼 리뷰", "",
           f"키워드 규칙은 버그·결제로 봤지만 분류기는 다르게 본 리뷰 {len(mismatches)}건입니다.", ""]
    for r, res in mismatches[:10]:
        md.append(f"- [{CAT_KO.get(res['category'], res['category'])}] {r.country.upper()} ★{r.rating} · "
                  f"{res['summary_ko']}")

    if eval_summary:
        md += ["", "## 분류 정확도", "",
               f"- 평가 세트 {eval_summary['n']}건, 정답 라벨은 사람이 확인",
               f"- 카테고리 정확도: {eval_summary['accuracy']:.0%}",
               f"- 버그 재현율: {eval_summary['bug_recall']:.0%} (정답이 버그인 리뷰 중 버그로 분류된 비율)",
               f"- 근거 인용 검증 실패로 분류하지 못한 리뷰: {eval_summary['unclassified']}건"]
    return "\n".join(md) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser(description="리포트 생성")
    ap.add_argument("--no-issues", action="store_true", help="이슈 묶기(Opus 호출) 생략")
    args = ap.parse_args()

    reviews = load_reviews(RAW_PATH)
    rows = joined(reviews, load_cache())
    issues = [] if args.no_issues else group_bug_issues(rows)
    stores = Counter(r.store for r, _ in rows)
    meta = {
        "since": min(r.created_at for r, _ in rows)[:10],
        "until": max(r.created_at for r, _ in rows)[:10],
        "play": stores["play"], "appstore": stores["appstore"],
        "countries": len({r.country for r, _ in rows}),
        "windows": version_windows(rows, collected_since=datetime.fromisoformat(min(r.created_at for r, _ in rows))),
    }
    eval_path = Path("data/eval/score.json")
    eval_summary = json.loads(eval_path.read_text()) if eval_path.exists() else None
    if eval_summary and not eval_summary.get("checked_only"):
        eval_summary = None  # 사람이 확인하지 않은 라벨로 잰 정확도는 리포트에 싣지 않는다
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text(render(rows, issues, flag_mismatches(rows), eval_summary, meta), encoding="utf-8")
    print(f"{REPORT_PATH} 작성 ({len(rows)}건, 이슈 {len(issues)}개)")


if __name__ == "__main__":
    main()
