from conftest import make_review

from triage import classify


def good(r, **kw):
    it = {"id": r.id, "category": "other", "summary_ko": "칭찬", "evidence": r.text[:4],
          "bug_symptom": "", "bug_context": ""}
    it.update(kw)
    return it


def test_merge_results_splits_valid_and_retry():
    a, b, c = make_review(id="a", text="재밌어요"), make_review(id="b", text="좋아요"), make_review(id="c")
    ok, retry = classify.merge_results([a, b, c], [good(a), good(b, evidence="지어낸 인용")])
    assert set(ok) == {"a"}
    assert [r.id for r in retry] == ["b", "c"]


def test_classify_batch_retries_then_marks_unclassified(monkeypatch):
    a, b = make_review(id="a", text="재밌어요"), make_review(id="b", text="좋아요")
    calls = []

    def fake_run(prompt, model, schema):
        calls.append(prompt)
        if len(calls) == 1:
            return {"items": [good(a), good(b, evidence="없는 말")]}
        return {"items": [good(b, evidence="또 없는 말")]}

    monkeypatch.setattr(classify, "run_claude", fake_run)
    res = classify.classify_batch([a, b])
    assert len(calls) == 2 and '"id": "b"' in calls[1] and '"id": "a"' not in calls[1]
    assert res["a"]["category"] == "other"
    assert res["b"]["category"] == "unclassified" and res["b"]["retry_failed"]


def test_chunks():
    assert classify.chunks(list(range(5)), 2) == [[0, 1], [2, 3], [4]]
