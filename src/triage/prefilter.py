"""LLM 앞단의 규칙 기반 표시. 분류는 하지 않고, LLM 결과와 어긋나는 리뷰를 찾는 데만 쓴다."""

from __future__ import annotations

import re

PATTERNS: dict[str, re.Pattern[str]] = {
    "payment": re.compile(
        r"결제|환불|구매|과금|현질|패키지|purchase|refund|paid|payment|charged|課金|返金|購入|"
        r"儲值|退款|kauf|achat|rembours|compra|reembols|pagamento|pembelian|thanh toán|ซื้อ",
        re.IGNORECASE,
    ),
    "bug": re.compile(
        r"버그|튕|팅기|오류|에러|멈춤|멈춰|렉|접속\s*안|로딩|crash|bug|error|freez|glitch|lag|won'?t load|"
        r"can'?t (log|connect|open)|不具合|落ちる|バグ|エラー|閃退|當機|錯誤|absturz|fehler|plantage|"
        r"erreur|fallo|travou|lỗi|แครช|บัค",
        re.IGNORECASE,
    ),
}


def keyword_flags(text: str) -> set[str]:
    return {name for name, pat in PATTERNS.items() if pat.search(text)}
