"""Send one UTF-8 command to agent_lab_020. Only use non-sensitive original exercises.

python -B scripts/compat/mcp_lab.py send --lab DIR --json '{"list":true}'
Use --file PATH or stdin instead of --json for larger requests.
{"describe":"submit"} or {"name":"capabilities","arguments":{}}
{"name":"status","arguments":{"session":"@session","id":"example_01"}}
{"ui":"state"} or {"ui":"capture","id":"example_01","index":0}
{"ui":"restart"} or {"ui":"stop"}

The internal SDK subprocess communicates through anonymous pipes. Only it knows
the raw MCP session/comparison values. Private link files are never archived.
"""
from __future__ import annotations

import argparse
import asyncio
import base64
from datetime import timedelta
import hashlib
import json
from pathlib import Path
import re
import secrets
import sys
import time

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

if __package__:
    from .mcp_console import Console, publish, read, utc
else:
    from mcp_console import Console, publish, read, utc


def offline(event, args):
    if event in ("socket.connect", "socket.bind") and isinstance(args[1], tuple):
        if args[1][0] not in ("127.0.0.1", "::1"):
            raise PermissionError("Only loopback sockets are allowed in the test process")
    if event == "socket.getaddrinfo" and args[0] not in ("127.0.0.1", "::1", "localhost", None):
        raise PermissionError("External DNS disabled for this test")



MAX_REQUEST = 8 * 1024 * 1024
MODE = "isolated_mcp_020"
_SECRET = {"session", "comparison", "selection", "token", "secret", "link", "authorization", "api_key", "password", "path"}
_PATH = re.compile(r"(?:[A-Za-z]:[\\/]|\\\\[\w.?-]+\\|/(?:Users|tmp|home)/)[^\r\n]*")


def safe(data):
    """Keep synthetic content and counts, but never connection credentials or paths."""
    if isinstance(data, dict):
        result = {}
        for key, item in data.items():
            if key.lower() in _SECRET and not isinstance(item, dict) and not (
                    isinstance(item, str) and re.fullmatch(r"@(?:session|comparison|selection)\d*", item)):
                result[key] = "[private]"
            elif key in ("png", "image_png", "image") and isinstance(item, str) and len(item) > 255:
                result[key] = {"base64_chars": len(item)}
            else:
                result[key] = safe(item)
        return result
    if isinstance(data, list):
        return [safe(item) for item in data]
    if isinstance(data, str):
        return _PATH.sub("[local path]", data)
    return data


def encode(data):
    return json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()


def measure(data):
    payload = encode(data)
    return {"chars": len(payload.decode()), "bytes": len(payload)}


def check(lab):
    try:
        ready = read(lab / "ready.json")
    except (OSError, ValueError):
        raise ValueError("No running isolated lab") from None
    if (ready.get("mode") != MODE or ready.get("technical_only") is not True
            or (lab / "report.json").exists() or (lab / "ready.json").is_symlink()):
        raise ValueError("Not an active isolated profile")


class Client(Console):
    def hide(self, reply):
        reply = super().hide(reply)
        if isinstance(reply.get("selection"), str):
            key = "@selection" + str(len(self.aliases) + 1)
            self.aliases[key], reply["selection"] = reply["selection"], key
        return reply

    async def run(self, data, number):
        if data == {"list": True} or set(data) == {"describe"}:
            return await super().run(data, number)
        if set(data) != {"name", "arguments"} or not isinstance(data["arguments"], dict):
            raise ValueError("One MCP call expected")
        args = dict(data["arguments"])
        for key in ("session", "comparison", "selection"):
            if key not in args:
                continue
            alias = args[key]
            if alias == "@session":
                alias = next((k for k in reversed(self.aliases) if k.startswith("@session")), None)
            if not isinstance(alias, str) or alias not in self.aliases or not alias.startswith("@" + key):
                return {"console_error": "unknown_" + key + "_alias"}
            args[key] = self.aliases[alias]
        started = time.perf_counter()
        reply = await self.session.call_tool(data["name"], arguments=args)
        latency = round(1000 * (time.perf_counter() - started), 3)
        obj = reply.structuredContent
        if not isinstance(obj, dict) or reply.isError != ("error" in obj) or json.loads(reply.content[0].text) != obj:
            raise RuntimeError("Inconsistent MCP reply")
        result = dict(rpc_ms=latency, isError=reply.isError, data=self.hide(obj),
                      arguments_size=measure(args), structured_size=measure(obj))
        for block in reply.content[1:]:
            if block.type != "image" or block.mimeType != "image/png":
                raise ValueError("Unexpected attachment")
            raw = base64.b64decode(block.data, validate=True)
            sha = hashlib.sha256(raw).hexdigest()
            if (not raw.startswith(b"\x89PNG\r\n\x1a\n") or len(raw) > 4 * 1024 * 1024
                    or obj.get("image_version", sha) != sha):
                raise ValueError("Invalid PNG attachment")
            path = self.folder / f"image-{int(number):04}.png"
            with path.open("xb") as stream:
                stream.write(raw)
            result.update(attachment=path.name, attachment_bytes=len(raw), attachment_sha256=sha,
                          attachment_base64_chars=len(block.data))
        return result


def respond(data):
    sys.stdout.buffer.write(encode(data) + b"\n")
    sys.stdout.buffer.flush()


async def listen(lab, server, images):
    started = time.perf_counter()
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    if server.name != "forge_mcp.py" or not (lab / "link.json").is_file():
        raise ValueError("Missing packaged server or isolated link")
    command = StdioServerParameters(command=sys.executable, args=[
        "-B", str(server), "--link", str(lab / "link.json"), "--images", str(images)])
    async with stdio_client(command) as streams:
        async with ClientSession(*streams, read_timeout_seconds=timedelta(seconds=35)) as session:
            info = await session.initialize()
            client = Client(session, lab)
            elapsed = round(1000 * (time.perf_counter() - started), 3)
            listed = await client.run({"list": True}, 0)
            reply = await client.run(dict(name="capabilities", arguments={}), 0)
            if reply["isError"]:
                raise RuntimeError("Cannot reach isolated Anki")
            respond(dict(protocol=info.protocolVersion, server=info.serverInfo.name, sdk_init_ms=elapsed,
                         server_sha256=hashlib.sha256(server.read_bytes()).hexdigest(),
                         tools=list(listed["tools"]), initial_capabilities=safe(reply)))
            while True:
                line = await asyncio.to_thread(sys.stdin.buffer.readline)
                if not line:
                    return
                try:
                    msg = json.loads(line)
                    result = await client.run(msg["payload"], msg["number"])
                    respond(safe(result))
                except Exception as exc:
                    respond({"console_error": type(exc).__name__})


def send(lab, data, timeout):
    check(lab)
    generation = read(lab / "ready.json")["generation"]
    if not isinstance(data, dict) or len(encode(data)) > MAX_REQUEST:
        raise ValueError("Expected one bounded JSON object")
    ticket = secrets.token_hex(8)
    path = lab / ("result-" + ticket + ".json")
    inbox = lab / "next.json"
    if inbox.exists() or (lab / "running.json").exists():
        raise ValueError("One request at a time. Check the last step before retrying.")
    publish(inbox, dict(ticket=ticket, payload=data))
    until = time.monotonic() + timeout
    while time.monotonic() < until:
        if path.is_file():
            payload = path.read_bytes()
            if data.get("ui") == "restart" and json.loads(payload).get("exit") == "restart":
                ready = read(lab / "ready.json")
                if ready["generation"] == generation and not (lab / "report.json").exists():
                    time.sleep(.1)
                    continue
                payload = encode(dict(json.loads(payload), generation=ready["generation"],
                                      restarted=ready["generation"] > generation))
            path.unlink()
            sys.stdout.buffer.write(payload + b"\n")
            return
        if (lab / "report.json").exists():
            break
        time.sleep(.05)
    raise SystemExit("Lab stopped or timed out. Check saved steps before retrying.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("listen", "send"))
    parser.add_argument("--lab", type=Path, required=True)
    parser.add_argument("--server", type=Path)
    parser.add_argument("--images", type=Path)
    parser.add_argument("--timeout", type=int, default=100)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--file", type=Path)
    source.add_argument("--json")
    args = parser.parse_args()
    lab = args.lab.resolve(strict=True)
    if args.action == "send":
        if args.json is not None:
            raw = args.json.encode()
        elif args.file:
            with args.file.open("rb") as stream:
                raw = stream.read(MAX_REQUEST + 1)
        else:
            raw = sys.stdin.buffer.read(MAX_REQUEST + 1)
        if len(raw) > MAX_REQUEST:
            parser.error("Request too large")
        send(lab, json.loads(raw.decode("utf-8-sig")), args.timeout)
    else:
        sys.addaudithook(offline)
        asyncio.run(listen(lab, args.server, args.images))


if __name__ == "__main__":
    main()
