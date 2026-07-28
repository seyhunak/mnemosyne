"""MCP protocol conformance and tool behavior."""

import io
import json

import pytest

from mnemosyne.mcp.server import PROTOCOL_VERSION, MnemosyneMCPServer


@pytest.fixture
def server(engine):
    return MnemosyneMCPServer(engine, version="test")


def call(server, tool, **arguments):
    response = server.handle({
        "jsonrpc": "2.0", "id": 1, "method": "tools/call",
        "params": {"name": tool, "arguments": arguments},
    })
    return response["result"]


def text_of(result):
    return result["content"][0]["text"]


# ------------------------------------------------------------------ protocol


def test_initialize_reports_protocol_and_tools_capability(server):
    result = server.handle({"jsonrpc": "2.0", "id": 1, "method": "initialize"})["result"]

    assert result["protocolVersion"] == PROTOCOL_VERSION
    assert "tools" in result["capabilities"]
    assert result["serverInfo"]["name"] == "mnemosyne"


def test_notifications_get_no_response(server):
    assert server.handle({"jsonrpc": "2.0", "method": "notifications/initialized"}) is None


def test_unknown_method_returns_method_not_found(server):
    response = server.handle({"jsonrpc": "2.0", "id": 7, "method": "no/such"})

    assert response["error"]["code"] == -32601


def test_unknown_notification_is_silently_dropped(server):
    assert server.handle({"jsonrpc": "2.0", "method": "no/such"}) is None


def test_every_tool_declares_a_schema(server):
    tools = server.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})["result"]["tools"]

    assert {t["name"] for t in tools} >= {
        "memory_search", "memory_save", "memory_get",
        "memory_list", "memory_links", "memory_tags",
    }
    for tool in tools:
        assert tool["description"]
        assert tool["inputSchema"]["type"] == "object"


# --------------------------------------------------------------------- tools


def test_search_returns_matching_note(server):
    assert "rate-limits" in text_of(call(server, "memory_search", query="token bucket"))


def test_search_with_no_hits_is_not_an_error(server):
    result = call(server, "memory_search", query="zzzz-nothing")

    assert result["isError"] is False
    assert "No memories found" in text_of(result)


def test_empty_query_is_a_tool_error_not_a_crash(server):
    assert call(server, "memory_search", query="  ")["isError"] is True


def test_save_then_search_round_trip(server):
    call(server, "memory_save", name="mcp/note", content="Deploys run on GitHub Actions.")

    assert "mcp/note.md" in text_of(call(server, "memory_search", query="GitHub Actions"))


def test_save_rejects_empty_content(server):
    assert call(server, "memory_save", name="x", content="")["isError"] is True


def test_save_rejects_path_traversal(server):
    result = call(server, "memory_save", name="../escape", content="hi")

    assert result["isError"] is True
    assert "escapes the vault" in text_of(result)


def test_get_missing_note_is_an_error_result_not_an_exception(server):
    result = call(server, "memory_get", name="does-not-exist")

    assert result["isError"] is True


def test_unknown_tool_is_an_error_result(server):
    assert call(server, "memory_nonexistent")["isError"] is True


def test_links_returns_json(server):
    payload = json.loads(text_of(call(server, "memory_links", name="research/rate-limits.md")))

    assert payload["backlinks"][0]["path"] == "api-design.md"


def test_stats_returns_json(server):
    assert json.loads(text_of(call(server, "memory_stats")))["notes"] == 3


# ----------------------------------------------------------------- transport


def test_serve_reads_newline_delimited_json(server):
    stdin = io.BytesIO(
        b'{"jsonrpc":"2.0","id":1,"method":"initialize"}\n'
        b'{"jsonrpc":"2.0","method":"notifications/initialized"}\n'
        b'{"jsonrpc":"2.0","id":2,"method":"tools/list"}\n'
    )
    stdout = io.BytesIO()

    server.serve(stdin, stdout)
    lines = stdout.getvalue().decode().strip().split("\n")

    # Two requests, one notification — so exactly two responses.
    assert len(lines) == 2
    assert [json.loads(line)["id"] for line in lines] == [1, 2]


def test_invalid_json_gets_a_parse_error_and_the_loop_continues(server):
    stdin = io.BytesIO(b'not json\n{"jsonrpc":"2.0","id":9,"method":"ping"}\n')
    stdout = io.BytesIO()

    server.serve(stdin, stdout)
    responses = [json.loads(line) for line in stdout.getvalue().decode().strip().split("\n")]

    assert responses[0]["error"]["code"] == -32700
    assert responses[1]["id"] == 9


def test_batched_requests_are_handled(server):
    stdin = io.BytesIO(
        b'[{"jsonrpc":"2.0","id":1,"method":"ping"},{"jsonrpc":"2.0","id":2,"method":"ping"}]\n'
    )
    stdout = io.BytesIO()

    server.serve(stdin, stdout)

    assert len(stdout.getvalue().decode().strip().split("\n")) == 2
