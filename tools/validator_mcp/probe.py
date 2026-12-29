"""Exercise all five native binaries via a real local MCP stdio session."""

import asyncio
import json
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from podcast_mcp_core import TOOLS


async def probe():
    here = Path(__file__).resolve().parent
    root = here.parent / "validators"
    params = StdioServerParameters(
        command=sys.executable,
        args=[str(here / "podcast_mcp_server.py"), "--bin-root", str(root)],
    )
    async with stdio_client(params) as (reader, writer):
        async with ClientSession(reader, writer) as client:
            await client.initialize()
            tools = (await client.list_tools()).tools
            assert {t.name for t in tools} == set(TOOLS)
            for tool in tools:
                assert tool.annotations.readOnlyHint
                directory = root / TOOLS[tool.name]
                plans = json.loads((directory / "cases.json").read_text())
                expected = (directory / "expected.txt").read_text().splitlines()
                assert len(expected) == len(plans) and expected[0] == "ok"
                assert any(v != "ok" for v in expected)
                for batch, target in [(plans[:1], expected[:1]), (plans, expected)]:
                    reply = await client.call_tool(tool.name, {"plans": batch})
                    assert not reply.isError, reply
                    report = reply.structuredContent or json.loads(
                        reply.content[0].text
                    )
                    assert report["accepted"] == all(line == "ok" for line in target)
                    assert report["count"] == len(target)
                    assert report["verdicts"] == [
                        {
                            "index": i,
                            "ok": v == "ok",
                            "message": None if v == "ok" else v,
                        }
                        for i, v in enumerate(target)
                    ]
                invalid = await client.call_tool(tool.name, {"plans": []})
                assert invalid.isError
                bad = await client.call_tool(
                    tool.name, {"plans": [dict(plans[0], duration_ms=True)]}
                )
                assert bad.isError
                print(
                    f"{tool.name}: {len(expected)} expected verdicts and empty input checked"
                )


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Enable assertions when running the protocol probe")
    asyncio.run(asyncio.wait_for(probe(), timeout=100))
