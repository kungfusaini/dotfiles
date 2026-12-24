#!/usr/bin/env python3
"""Exercise the packaged MCP CLI without a model, desktop, or saved user project."""
import json
import signal
import subprocess
import sys
import tempfile

def deadline_expired(_signum, _frame):
    raise TimeoutError("FashionCraft MCP smoke test exceeded 30 seconds")


signal.signal(signal.SIGALRM, deadline_expired)
signal.alarm(30)

with tempfile.TemporaryDirectory(prefix="fashioncraft-smoke-") as documents:
    process = subprocess.Popen(
        [sys.argv[1], "mcp", "--headless", "--documents", documents],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
    )

    def request(identifier, method, params):
        process.stdin.write(json.dumps({
            "jsonrpc": "2.0", "id": identifier, "method": method, "params": params,
        }) + "\n")
        process.stdin.flush()
        for line in process.stdout:
            response = json.loads(line)
            if response.get("id") == identifier:
                assert "error" not in response, response
                return response["result"]
        raise RuntimeError("MCP server exited before responding")

    try:
        initialized = request(1, "initialize", {
            "protocolVersion": "2024-11-05", "capabilities": {},
            "clientInfo": {"name": "fashioncraft-smoke", "version": "1"},
        })
        assert "tools" in initialized["capabilities"]
        process.stdin.write('{"jsonrpc":"2.0","method":"notifications/initialized"}\n')
        process.stdin.flush()
        tools = request(2, "tools/list", {})["tools"]
        assert {"scene_summary", "create_piece", "command_run"} <= {
            tool["name"] for tool in tools
        }
        result = request(3, "tools/call", {"name": "scene_summary", "arguments": {}})
        assert not result.get("isError"), result
        scene = json.loads(result["content"][0]["text"])
        assert scene["headless"] and scene["avatar"]["present"], scene
        assert scene["pieces"] == [], scene
        print(f"PASS: MCP initialize, {len(tools)} tools, empty scene and bundled avatar")
    finally:
        signal.alarm(0)
        process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)
