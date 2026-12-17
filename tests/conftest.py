from triage.collect import Review


def make_review(id="r1", text="게임이 보스전에서 자꾸 튕겨요", rating=1, country="kr", store="play",
                version="700.0.3", created_at="2026-12-01T00:00:00+00:00") -> Review:
    return Review(id=id, store=store, country=country, lang="ko", rating=rating, text=text,
                  created_at=created_at, app_version=version)
