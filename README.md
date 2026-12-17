# slayer-review-triage

슬레이어 키우기(Slayer Legend) 스토어 리뷰를 모아 네 가지로 분류하는 MVP입니다. 분류 기준은 버그와 결제, 밸런스, 기타입니다. 버그 제보는 증상별로 묶어 개발팀에 넘길 이슈 초안으로 만듭니다.

결과는 [reports/summary.md](reports/summary.md)에 있습니다.

## 왜 만들었나

글로벌로 서비스하는 라이브 게임은 업데이트가 나갈 때마다 여러 언어로 리뷰가 들어옵니다. 대부분은 칭찬이나 감상이고, 버그 제보는 그 사이에 섞여 있습니다. 버그 제보를 빨리 골라내 개발팀이 바로 볼 수 있게 정리하는 데까지 만들어 봤습니다.

## 실제로 돌려 본 결과

| 항목 | 값 |
|---|---|
| 수집 기간 | 2026-09-18 ~ 2026-12-15, 최근 90일 |
| 리뷰 | 515건 (Google Play 507건, App Store 8건) |
| 국가 | 11곳 (KR, US, JP, TW, DE, FR, ES, BR, TH, ID, VN) |
| 분류 | 버그 41, 결제 7, 밸런스 50, 기타 417, 분류 실패 0 |
| 버그 이슈 초안 | 19개 |

이슈 초안 가운데 로그인 실패와 반복 튕김이 각각 7건으로 가장 많았습니다. 그다음은 광고를 보고도 보상을 받지 못했다는 제보로 5건입니다. 같은 증상이 여러 나라에서 서로 다른 언어로 들어왔고, 이 도구는 이런 제보를 한 이슈로 묶습니다.

## 동작 순서

```
collect  → 스토어 2곳, 국가 11곳에서 최근 90일 리뷰 수집 (작성자 정보는 버림)
classify → 리뷰 30개씩 claude -p(Sonnet)로 분류, 결과 검증, 실패한 것만 다시 분류
report   → 국가·버전별 집계, 버그 제보를 Opus로 증상별로 묶어 이슈 초안 작성
evaluate → 사람이 확인한 평가 세트로 정확도 측정
```

설계 이유와 검증 방식은 [docs/design.md](docs/design.md)에 정리했습니다.

## 실행

```bash
python3 -m venv .venv && .venv/bin/pip install -e '.[dev]'
.venv/bin/python -m triage.collect --days 90
.venv/bin/python -m triage.classify
.venv/bin/python -m triage.report
.venv/bin/pytest -q && .venv/bin/ruff check .
```

분류에는 [Claude Code](https://claude.com/claude-code) CLI가 필요합니다. API 키 대신 로그인한 Claude Code로 `claude -p`를 호출합니다.

## 개인정보

리뷰 원문, 작성자 이름, 스토어 리뷰 ID는 `data/` 아래에만 두고 저장소에는 올리지 않습니다. 리포트에는 분류기가 한국어로 다시 쓴 요약만 넣습니다. 원문이 리포트에 새지 않는지는 테스트로 확인합니다.

## 한계

- App Store 공개 RSS 피드는 국가별로 최근 500건까지만 줍니다. 이번 기간에 모인 App Store 리뷰는 8건뿐이라 분석은 사실상 Google Play 리뷰 기준입니다.
- 스토어 리뷰에는 기기나 재현 순서가 거의 적혀 있지 않습니다. 이슈 초안은 개발팀이 재현을 시작할 단서 수준입니다.
- 실제 운영에 붙이려면 고객 문의와 커뮤니티 글도 모아야 하고, 버그를 처음 알아챈 시점이 얼마나 앞당겨졌는지 재야 합니다.
