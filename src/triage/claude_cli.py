"""`claude -p` 호출 래퍼.

프로젝트 설정·훅·MCP가 섞이지 않게 빈 임시 폴더에서, 도구 없이, 사용자 설정을 읽지 않고 돌린다.
"""

from __future__ import annotations

import json
import re
import subprocess
import tempfile


class ClaudeError(RuntimeError):
    pass


def build_cmd(model: str, schema: dict | None) -> list[str]:
    cmd = [
        "claude", "-p", "--model", model, "--output-format", "json",
        "--tools", "", "--setting-sources", "", "--strict-mcp-config", "--no-session-persistence",
    ]
    if schema is not None:
        cmd += ["--json-schema", json.dumps(schema, ensure_ascii=False)]
    return cmd


def parse_output(stdout: str) -> dict | list:
    try:
        envelope = json.loads(stdout)
    except json.JSONDecodeError as e:
        raise ClaudeError(f"CLI 출력이 JSON이 아님: {stdout[:200]}") from e
    if envelope.get("is_error"):
        raise ClaudeError(f"claude 오류: {str(envelope.get('result'))[:200]}")
    if envelope.get("structured_output") is not None:
        return envelope["structured_output"]
    return extract_json(envelope.get("result") or "")


_fence = re.compile(r"```(?:json)?\s*(.*?)```", re.DOTALL)


def extract_json(text: str) -> dict | list:
    """구조화 출력이 비었을 때 본문에서 JSON을 찾는다. 코드 펜스와 앞뒤 잡문을 허용한다."""
    m = _fence.search(text)
    candidate = m.group(1) if m else text
    starts = [i for i in (candidate.find("["), candidate.find("{")) if i >= 0]
    if not starts:
        raise ClaudeError("응답에서 JSON을 찾지 못함")
    start = min(starts)
    end = max(candidate.rfind("]"), candidate.rfind("}"))
    try:
        return json.loads(candidate[start : end + 1])
    except json.JSONDecodeError as e:
        raise ClaudeError(f"JSON 파싱 실패: {e}") from e


def run_claude(prompt: str, model: str = "sonnet", schema: dict | None = None, timeout: int = 600):
    with tempfile.TemporaryDirectory() as cwd:
        proc = subprocess.run(
            build_cmd(model, schema), input=prompt, capture_output=True, text=True,
            timeout=timeout, cwd=cwd,
        )
    if proc.returncode != 0 and not proc.stdout.strip():
        raise ClaudeError(f"claude 종료 코드 {proc.returncode}: {proc.stderr[:300]}")
    return parse_output(proc.stdout)
