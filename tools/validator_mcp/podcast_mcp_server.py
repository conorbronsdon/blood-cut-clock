"""Local read-only MCP stdio server for the five podcast validators (prototype).

Usage: python podcast_mcp_server.py --bin-root /absolute/path/to/built/tools
The official `mcp` Python SDK is imported lazily, only when the server starts.
"""

import argparse

from podcast_mcp_core import (
    DEFAULT_TIMEOUT,
    MAX_PLANS,
    TOOLS,
    check_timeout,
    run_validator,
    validate_root,
)
from schema import FIELDS, check_record


def build_server(bin_root, timeout=DEFAULT_TIMEOUT):
    from mcp.server.fastmcp import FastMCP  # lazy: core stays stdlib-testable
    from mcp.types import ToolAnnotations

    root = validate_root(bin_root)
    timeout = check_timeout(timeout)
    server = FastMCP("podcast-validators")
    hints = ToolAnnotations(
        readOnlyHint=True,
        destructiveHint=False,
        idempotentHint=True,
        openWorldHint=False,
    )

    def make(tool):
        def handler(plans: list[dict]) -> dict:
            if not 1 <= len(plans) <= MAX_PLANS:
                raise ValueError("Expected 1 to 256 plans")
            for plan in plans:
                check_record(plan, FIELDS[TOOLS[tool]])
            return run_validator(tool, plans, root, timeout)

        handler.__name__ = tool
        return handler

    for tool, name in TOOLS.items():
        desc = (
            "Run the fixed %s validator over a nonempty array of plan "
            "objects and return one verdict per plan." % name
        )
        desc += (
            " Signed 64-bit fields: "
            + FIELDS[name]
            + ". Times are integer milliseconds."
        )
        if name == "caption":
            desc += " cues is an array of objects with start, end and characters."
        if name == "audio":
            desc += " Loudness and peak fields ending in x10 use tenths."
        server.add_tool(make(tool), name=tool, description=desc, annotations=hints)
    return server


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Read-only podcast validator MCP server"
    )
    parser.add_argument(
        "--bin-root", required=True, help="absolute directory holding <tool>/check"
    )
    parser.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT)
    args = parser.parse_args(argv)
    build_server(args.bin_root, args.timeout).run(transport="stdio")


if __name__ == "__main__":
    main()
