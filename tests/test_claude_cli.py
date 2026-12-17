import json

import pytest

from triage.claude_cli import ClaudeError, build_cmd, extract_json, parse_output


def test_prefers_structured_output():
    env = {"is_error": False, "result": "무시", "structured_output": {"items": [1]}}
    assert parse_output(json.dumps(env)) == {"items": [1]}


def test_falls_back_to_result_text_with_fence():
    env = {"is_error": False, "result": '설명입니다\n```json\n[{"id": "a"}]\n```\n끝'}
    assert parse_output(json.dumps(env)) == [{"id": "a"}]


def test_error_envelope_raises():
    with pytest.raises(ClaudeError):
        parse_output(json.dumps({"is_error": True, "result": "rate limit"}))


def test_non_json_stdout_raises():
    with pytest.raises(ClaudeError):
        parse_output("Error: not logged in")


def test_extract_json_with_surrounding_text():
    assert extract_json('앞 {"items": []} 뒤') == {"items": []}
    with pytest.raises(ClaudeError):
        extract_json("JSON 없음")


def test_cmd_is_isolated_from_tools_and_settings():
    cmd = build_cmd("sonnet", {"type": "object"})
    assert cmd[cmd.index("--tools") + 1] == ""
    assert cmd[cmd.index("--setting-sources") + 1] == ""
    assert "--json-schema" in cmd
