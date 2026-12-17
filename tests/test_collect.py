from datetime import UTC, datetime

from conftest import make_review

from triage.collect import appstore_entry_to_review, dedupe, hash_id, play_item_to_review


def test_play_item_drops_author_and_hashes_id():
    item = {"reviewId": "gp:AOqpTOE", "userName": "홍길동", "content": " 재밌어요 ", "score": 5,
            "at": datetime(2026, 12, 1, 9, 0), "reviewCreatedVersion": "700.1.0"}
    r = play_item_to_review(item, "kr", "ko")
    assert r.text == "재밌어요"
    assert r.id == hash_id("play", "gp:AOqpTOE") and len(r.id) == 12
    assert "홍길동" not in str(r)
    assert r.created_at == "2026-12-01T09:00:00+00:00"
    assert r.app_version == "700.1.0"


def test_play_item_without_text_is_skipped():
    item = {"reviewId": "x", "content": "", "score": 5, "at": datetime(2026, 12, 1, tzinfo=UTC)}
    assert play_item_to_review(item, "kr", "ko") is None


def test_appstore_entry_parses_and_skips_app_info():
    app_info = {"im:name": {"label": "Slayer Legend"}}
    assert appstore_entry_to_review(app_info, "us") is None
    entry = {
        "id": {"label": "1234"}, "author": {"name": {"label": "someone"}},
        "im:rating": {"label": "2"}, "im:version": {"label": "700.0.4"},
        "title": {"label": "Unplayable"}, "content": {"label": "Crashes on boss stage"},
        "updated": {"label": "2026-11-30T21:10:00-07:00"},
    }
    r = appstore_entry_to_review(entry, "us")
    assert r.rating == 2 and r.app_version == "700.0.4"
    assert r.text == "Unplayable\nCrashes on boss stage"
    assert r.created_at == "2026-12-01T04:10:00+00:00"
    assert "someone" not in str(r)


def test_dedupe_keeps_first():
    a, b = make_review(id="a"), make_review(id="a", text="다른 글")
    assert dedupe([a, b]) == [a]


def test_appstore_title_skipped_when_repeated_in_body():
    entry = {"id": {"label": "9"}, "im:rating": {"label": "5"}, "title": {"label": "재밌어요"},
             "content": {"label": "재밌어요 최고"}, "updated": {"label": "2026-12-01T00:00:00+09:00"}}
    assert appstore_entry_to_review(entry, "kr").text == "재밌어요 최고"
