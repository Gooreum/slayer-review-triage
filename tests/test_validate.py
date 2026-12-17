from conftest import make_review

from triage.validate import normalize, validate_item


def item(**kw):
    base = {"id": "r1", "category": "bug", "summary_ko": "보스전 튕김 제보", "evidence": "자꾸 튕겨요",
            "bug_symptom": "보스전 튕김", "bug_context": ""}
    base.update(kw)
    return base


def test_valid_item_passes():
    assert validate_item(item(), make_review()) == []


def test_evidence_must_be_in_original_text():
    errs = validate_item(item(evidence="게임이 멈춰요"), make_review())
    assert "evidence_not_in_text" in errs


def test_evidence_tolerates_whitespace_case_and_quote_style():
    r = make_review(text='It  "CRASHES"\non boss')
    assert validate_item(item(evidence="it “crashes” on boss"), r) == []


def test_translated_evidence_is_rejected():
    r = make_review(text="ボス戦で落ちる")
    assert "evidence_not_in_text" in validate_item(item(evidence="보스전에서 튕김"), r)


def test_bad_category_id_and_missing_symptom():
    errs = validate_item(item(category="ux", id="other"), make_review())
    assert {"category", "id"} <= set(errs)
    assert "bug_symptom" in validate_item(item(bug_symptom=" "), make_review())


def test_normalize_nfkc():
    assert normalize("ＡＢＣ　d") == "abc d"
