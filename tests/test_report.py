from conftest import make_review

from triage import report
from triage.evaluate import score, stratified_sample


def res(cat, summary="요약", symptom=""):
    return {"category": cat, "summary_ko": summary, "evidence": "", "bug_symptom": symptom, "bug_context": ""}


def test_version_windows_only_counts_first_7_days():
    rows = [
        (make_review(id="1", version="1.0", created_at="2026-12-01T00:00:00+00:00"), res("bug")),
        (make_review(id="2", version="1.0", created_at="2026-12-07T23:00:00+00:00"), res("other")),
        (make_review(id="3", version="1.0", created_at="2026-12-09T00:00:00+00:00"), res("bug")),
        (make_review(id="4", version=None), res("bug")),
    ]
    w = report.version_windows(rows, days=7, min_reviews=1)
    assert w == [{"version": "1.0", "first_seen": "2026-12-01", "total": 2,
                  "counts": {"bug": 1, "other": 1}, "bug_share": 0.5}]


def test_attach_issue_stats_counts_in_code_and_drops_unknown_ids():
    bugs = [
        (make_review(id="a", country="kr"), res("bug", "광고 보상 미지급 A", "광고 보상")),
        (make_review(id="b", country="us"), res("bug", "광고 보상 미지급 B", "광고 보상")),
        (make_review(id="c", country="jp"), res("bug", "접속 불가", "접속")),
    ]
    issues = [{"title": "광고 보상 미지급", "symptom": "s", "review_ids": ["a", "b", "zzz", "a"]}]
    out = report.attach_issue_stats(issues, bugs)
    assert out[0]["count"] == 2 and out[0]["countries"] == ["kr", "us"]
    assert out[1]["title"] == "묶이지 않은 개별 제보" and out[1]["count"] == 1


def test_report_never_contains_original_text():
    secret = "닉네임abc123 보스전에서 튕김"
    r = make_review(id="a", text=secret)
    rows = [(r, res("bug", "보스전 진입 시 튕긴다는 제보", "튕김"))]
    issues = report.attach_issue_stats([{"title": "보스전 튕김", "symptom": "보스전 진입 시 종료", "review_ids": ["a"]}], rows)
    meta = {"since": "2026-12-01", "until": "2026-12-01", "play": 1, "appstore": 0, "countries": 1,
            "windows": report.version_windows(rows, min_reviews=1)}
    md = report.render(rows, issues, report.flag_mismatches(rows), None, meta)
    assert secret not in md and "abc123" not in md
    assert "보스전 튕김 (1건)" in md


def test_flag_mismatch_when_keyword_says_bug_but_model_says_other():
    r = make_review(text="crash 너무 많아요", rating=1)
    assert report.flag_mismatches([(r, res("other"))])
    assert not report.flag_mismatches([(r, res("bug"))])


def test_score_accuracy_and_bug_recall():
    labels = {"a": "bug", "b": "bug", "c": "other"}
    results = {"a": res("bug"), "b": res("balance"), "c": res("other")}
    s = score(labels, results)
    assert s["n"] == 3 and s["accuracy"] == 0.667 and s["bug_recall"] == 0.5
    assert s["wrong"] == [{"id": "b", "label": "bug", "pred": "balance"}]


def test_stratified_sample_size_and_unique():
    reviews = [make_review(id=str(i), text="버그" if i % 3 == 0 else "좋아요", rating=1 + i % 5,
                           country=["kr", "us"][i % 2]) for i in range(60)]
    s = stratified_sample(reviews, 20)
    assert len(s) == 20 and len({r.id for r in s}) == 20


def test_version_already_live_at_collection_start_is_excluded():
    from datetime import datetime
    rows = [
        (make_review(id="1", version="1.0", created_at="2026-09-18T06:00:00+00:00"), res("bug")),
        (make_review(id="2", version="1.1", created_at="2026-09-25T00:00:00+00:00"), res("other")),
    ]
    since = datetime.fromisoformat("2026-09-18T06:00:00+00:00")
    w = report.version_windows(rows, min_reviews=1, collected_since=since)
    assert [x["version"] for x in w] == ["1.1"]
