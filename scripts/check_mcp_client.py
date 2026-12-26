"""Exercise a separate AnkiForge stdio server with the official MCP Python client."""

import argparse
import asyncio
import base64
from datetime import timedelta
import json
from pathlib import Path
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

SERVER = Path(__file__).resolve().parents[1] / "skills/ankiforge/scripts/forge_mcp.py"


def inventory(tools):
    sizes = {t.name: len(json.dumps(t.inputSchema, ensure_ascii=False, separators=(",", ":")))
             for t in tools}
    hints = {t.name: t.annotations.model_dump(exclude_none=True) for t in tools if t.annotations}
    return {"tools": list(sizes), "input_schema_chars": sizes, "total_schema_chars": sum(sizes.values()),
            "annotations": hints}


def validate_reply(result):
    reply = result.structuredContent
    if reply is None or result.isError != ("error" in reply):
        raise RuntimeError("MCP tool result is missing structured data or error flag")
    if json.loads(result.content[0].text) != reply:
        raise RuntimeError("MCP structured data and text differ")
    blocks = result.content[1:]
    if reply.get("phase") == "image" and not result.isError:
        if ("image_png" in reply or len(blocks) != 1 or blocks[0].type != "image"
                or blocks[0].mimeType != "image/png"
                or not base64.b64decode(blocks[0].data, validate=True).startswith(b"\x89PNG\r\n\x1a\n")):
            raise RuntimeError("Expected exactly one native PNG image block")
    elif blocks:
        raise RuntimeError("Unexpected media")
    return reply


async def check(link, requests=None, *, server=SERVER, images=None, on_image=None):
    params = [str(server.resolve()), "--link", str(link.absolute())]
    if images:
        params.extend(["--images", str(images.absolute())])
    command = StdioServerParameters(command=sys.executable, args=params)
    async with stdio_client(command) as streams:
        async with ClientSession(*streams, read_timeout_seconds=timedelta(seconds=30)) as session:
            info = await session.initialize()
            tools = await session.list_tools()
            if requests is None:
                return {"name": info.serverInfo.name, "protocol": info.protocolVersion,
                        **inventory(tools.tools)}
            results = []
            for req in requests if isinstance(requests, list) else [requests]:
                args = {k: v for k, v in req.items() if k != "op"}
                result = await session.call_tool(req["op"], arguments=args)
                reply = validate_reply(result)
                if on_image is not None:
                    for block in result.content[1:]:
                        if block.type == "image":
                            on_image(block)
                results.append(reply)
            return results if isinstance(requests, list) else results[0]


def main():
    parser = argparse.ArgumentParser(description="UTF-8 stdin: one CLI request or a JSON array")
    parser.add_argument("--link", type=Path, required=True, help="Explicit isolated test connection")
    parser.add_argument("--images", type=Path)
    parser.add_argument("--server", type=Path, default=SERVER, help="Extracted forge_mcp.py")
    parser.add_argument("--list", action="store_true", help="Only initialize and discover tools")
    args = parser.parse_args()
    requests = None
    if not args.list:
        requests = json.loads(sys.stdin.buffer.read().decode("utf-8-sig"))
        if not requests or not all(isinstance(r, dict) and isinstance(r.get("op"), str)
                                   for r in (requests if isinstance(requests, list) else [requests])):
            parser.error("Expected one request with op or a non-empty list of requests")
    output = asyncio.run(check(args.link, requests, server=args.server, images=args.images))
    sys.stdout.buffer.write(json.dumps(output, ensure_ascii=False).encode("utf-8") + b"\n")
    return int(any("error" in item for item in (output if isinstance(output, list) else [output])))


if __name__ == "__main__":
    sys.exit(main())
