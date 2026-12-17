"""Google Play·App Store에서 슬레이어 키우기 리뷰를 모은다.

작성자 이름과 스토어 원본 ID는 저장하지 않는다. ID는 해시로 바꿔 중복 제거에만 쓴다.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import time
import urllib.request
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

PLAY_APP_ID = "com.gear2.growslayer"
APPSTORE_APP_ID = "1635712706"

# 국가 코드 → Play 리뷰 언어
COUNTRIES: dict[str, str] = {
    "kr": "ko", "us": "en", "jp": "ja", "tw": "zh-TW", "de": "de", "fr": "fr",
    "es": "es", "br": "pt", "th": "th", "id": "id", "vn": "vi",
}

RAW_PATH = Path("data/raw/reviews.jsonl")


@dataclass
class Review:
    id: str
    store: str  # "play" | "appstore"
    country: str
    lang: str | None
    rating: int
    text: str
    created_at: str  # ISO8601, UTC
    app_version: str | None


def hash_id(store: str, source_id: str) -> str:
    return hashlib.sha1(f"{store}:{source_id}".encode()).hexdigest()[:12]


def _to_utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)


def play_item_to_review(item: dict, country: str, lang: str) -> Review | None:
    text = (item.get("content") or "").strip()
    if not text:
        return None
    return Review(
        id=hash_id("play", item["reviewId"]),
        store="play",
        country=country,
        lang=lang,
        rating=int(item["score"]),
        text=text,
        created_at=_to_utc(item["at"]).isoformat(),
        app_version=item.get("reviewCreatedVersion") or item.get("appVersion"),
    )


def appstore_entry_to_review(entry: dict, country: str) -> Review | None:
    # 피드 첫 entry가 앱 정보인 경우가 있어 별점 없는 항목은 건너뛴다
    if "im:rating" not in entry:
        return None
    title = entry.get("title", {}).get("label", "").strip()
    body = entry.get("content", {}).get("label", "").strip()
    text = f"{title}\n{body}".strip() if title and title not in body else body
    if not text:
        return None
    return Review(
        id=hash_id("appstore", entry["id"]["label"]),
        store="appstore",
        country=country,
        lang=None,
        rating=int(entry["im:rating"]["label"]),
        text=text,
        created_at=_to_utc(datetime.fromisoformat(entry["updated"]["label"])).isoformat(),
        app_version=entry.get("im:version", {}).get("label"),
    )


def fetch_play(country: str, lang: str, since: datetime, max_n: int = 1000) -> list[Review]:
    from google_play_scraper import Sort, reviews

    out: list[Review] = []
    token = None
    while len(out) < max_n:
        batch, token = reviews(
            PLAY_APP_ID, lang=lang, country=country, sort=Sort.NEWEST, count=200,
            continuation_token=token,
        )
        if not batch:
            break
        stop = False
        for item in batch:
            if _to_utc(item["at"]) < since:
                stop = True
                break
            r = play_item_to_review(item, country, lang)
            if r:
                out.append(r)
        if stop or token is None:
            break
        time.sleep(0.8)
    return out[:max_n]


def fetch_appstore(country: str, since: datetime, pages: int = 10) -> list[Review]:
    out: list[Review] = []
    for page in range(1, pages + 1):
        url = (
            f"https://itunes.apple.com/{country}/rss/customerreviews/page={page}"
            f"/id={APPSTORE_APP_ID}/sortby=mostrecent/json"
        )
        req = urllib.request.Request(url, headers={"User-Agent": "review-triage/0.1"})
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                data = json.load(resp)
        except Exception as e:  # 마지막 페이지 뒤나 일시 오류
            print(f"  appstore {country} p{page}: {e}")
            break
        entries = data.get("feed", {}).get("entry", [])
        if isinstance(entries, dict):
            entries = [entries]
        if not entries:
            break
        reached_old = False
        for entry in entries:
            r = appstore_entry_to_review(entry, country)
            if not r:
                continue
            if datetime.fromisoformat(r.created_at) < since:
                reached_old = True
                continue
            out.append(r)
        if reached_old:
            break
        time.sleep(0.5)
    return out


def dedupe(items: list[Review]) -> list[Review]:
    seen: set[str] = set()
    out = []
    for r in items:
        if r.id not in seen:
            seen.add(r.id)
            out.append(r)
    return out


def load_reviews(path: Path = RAW_PATH) -> list[Review]:
    with path.open(encoding="utf-8") as f:
        return [Review(**json.loads(line)) for line in f if line.strip()]


def save_reviews(items: list[Review], path: Path = RAW_PATH) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        for r in items:
            f.write(json.dumps(asdict(r), ensure_ascii=False) + "\n")


def main() -> None:
    ap = argparse.ArgumentParser(description="스토어 리뷰 수집")
    ap.add_argument("--days", type=int, default=90)
    ap.add_argument("--countries", default=",".join(COUNTRIES))
    ap.add_argument("--max-per-country", type=int, default=1000)
    args = ap.parse_args()

    since = datetime.now(UTC) - timedelta(days=args.days)
    all_reviews: list[Review] = []
    for cc in args.countries.split(","):
        lang = COUNTRIES[cc]
        play = fetch_play(cc, lang, since, args.max_per_country)
        apps = fetch_appstore(cc, since)
        print(f"{cc}: play {len(play)}, appstore {len(apps)}")
        all_reviews += play + apps
    all_reviews = dedupe(all_reviews)
    save_reviews(all_reviews)
    print(f"total {len(all_reviews)} → {RAW_PATH}")


if __name__ == "__main__":
    main()
