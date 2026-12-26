"""An interactive, local-only MCP console for a disposable agent_lab_019.py profile.

Run 'listen --lab DIR --server EXTRACTED/ankiforge/scripts/forge_mcp.py'
with the SDK. Use 'send --lab DIR' (one UTF-8 JSON object on stdin) separately.
{"list":true} discovers tools. {"describe":"name"} shows one discovered schema.
{"name":"name","arguments":{...}} calls one actual SDK tool. {"stop":true} exits.
Use the aliases returned by the console in session and comparison fields.
No conversation, model API, card data, tool choices, UI approval or replay code.
Use only non-sensitive synthetic exercises: the console records arguments and results.
"""
from __future__ import annotations

import argparse
import asyncio
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import re
import secrets
import sys
import time


def publish(path, data):
    temp = path.with_suffix(".tmp")
    with temp.open("x", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2, allow_nan=False)
    temp.replace(path)


def read(path):
    return json.loads(path.read_text("utf-8-sig"))


def utc():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def check(lab):
    ready = read(lab / "ready.json")
    if (ready.get("mode") not in ("external_client", "synthetic_workbench", "synthetic_merge")
            or ready.get("technical_only") is not True or (lab / "report.json").exists()
            or not (lab / "images").is_dir() or (lab / "images").resolve().parent != lab
            or (lab / "link.json").resolve().parent != lab):
        raise ValueError("Expected a running isolated agent_lab_019 profile.")


class Console:
    def __init__(self, session, folder):
        self.session, self.folder = session, folder
        self.tools = {}
        self.aliases = {}

    def hide(self, reply):
        reply = dict(reply)
        for k in ("session", "comparison"):
            if k in reply:
                raw = reply[k]
                alias = next((n for n, v in self.aliases.items() if v == raw), None)
                if not alias:
                    alias = "@" + k + str(len(self.aliases) + 1)
                    self.aliases[alias] = raw
                reply[k] = alias
        return reply

    async def run(self, data, number):
        if data == {"list": True}:
            listed = await self.session.list_tools()
            self.tools = {t.name: t for t in listed.tools}
            return dict(tools={k: t.description for k, t in self.tools.items()})
        if set(data) == {"describe"}:
            tool = self.tools.get(data["describe"])
            return tool.inputSchema if tool else {"console_error": "Discover tools first."}
        if set(data) != {"name", "arguments"} or not isinstance(data["arguments"], dict):
            return {"console_error": "Send one name and arguments object."}
        args = dict(data["arguments"])
        for key in ("session", "comparison"):
            if key in args:
                if args[key] not in self.aliases:
                    return {"console_error": "Unknown local alias."}
                args[key] = self.aliases[args[key]]
        started = time.perf_counter()
        reply = await self.session.call_tool(data["name"], arguments=args)
        latency = round(1000 * (time.perf_counter() - started), 3)
        obj = reply.structuredContent
        if not isinstance(obj, dict) or reply.isError != ("error" in obj) or json.loads(reply.content[0].text) != obj:
            raise RuntimeError("MCP text, result and error flag disagree.")
        result = dict(rpc_ms=latency, isError=reply.isError, data=self.hide(obj))
        for block in reply.content[1:]:
            if block.type != "image" or block.mimeType != "image/png":
                raise ValueError("Unexpected response attachment")
            import base64
            raw = base64.b64decode(block.data, validate=True)
            if hashlib.sha256(raw).hexdigest() != obj.get("image_version"):
                raise ValueError("Image digest differs from metadata")
            path = self.folder / f"image-{number}.png"
            with path.open("xb") as f:
                f.write(raw)
            result["attachment"] = path.name
        return result


async def listen(lab, folder, server, timeout):
    started = time.perf_counter()
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    if server.name != "forge_mcp.py" or not (lab / "link.json").is_file():
        raise ValueError("Expected unpacked adapter and active isolated link")
    folder.mkdir(exist_ok=False)
    command = StdioServerParameters(command=sys.executable,
        args=["-B", str(server), "--link", str(lab / "link.json"), "--images", str(lab / "images")])
    async with stdio_client(command) as streams:
        async with ClientSession(*streams, read_timeout_seconds=timedelta(seconds=30)) as session:
            info = await session.initialize()
            client = Console(session, folder)
            publish(folder / "ready.json", dict(protocol=info.protocolVersion, server=info.serverInfo.name,
                    sdk_init_ms=round(1000*(time.perf_counter()-started), 3), time=utc(),
                    server_sha256=hashlib.sha256(server.read_bytes()).hexdigest()))
            n = 0
            while time.perf_counter() - started < timeout and not (lab / "report.json").exists():
                target = folder / "next.json"
                if not target.exists():
                    await asyncio.sleep(.04)
                    continue
                msg = read(target)
                target.unlink()
                if not re.fullmatch("[a-f0-9]{16}", msg.get("ticket", "")):
                    raise ValueError("Malformed request identifier")
                n += 1
                before = utc()
                payload = msg["payload"]
                stop = payload == {"stop": True}
                try:
                    result = {"closed": True} if stop else await client.run(payload, n)
                except Exception as exc:
                    result = {"console_error": type(exc).__name__}
                row = dict(number=n, start=before, end=utc(), request=payload, reply=result)
                publish(folder / f"step-{n:03}.json", row)
                publish(folder / (msg["ticket"] + ".json"), dict(number=n, **result))
                if stop:
                    break
    publish(folder / "closed.json", dict(time=utc(), steps=n))


def send(folder):
    if not (folder / "ready.json").exists() or (folder / "closed.json").exists():
        raise SystemExit("The isolated console must be listening.")
    data = json.loads(sys.stdin.buffer.read().decode("utf-8-sig"))
    if not isinstance(data, dict):
        raise ValueError("Expected one object")
    ticket = secrets.token_hex(8)
    inbox = folder / "next.json"
    if inbox.exists():
        raise SystemExit("One request at a time")
    publish(inbox, dict(ticket=ticket, payload=data))
    target = folder / (ticket + ".json")
    for _ in range(800):
        if target.is_file():
            sys.stdout.buffer.write(target.read_bytes() + b"\n")
            target.unlink()
            return
        time.sleep(.05)
    raise SystemExit("Timed out. Inspect recorded steps before retrying.")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=("listen", "send"))
    p.add_argument("--lab", type=Path, required=True)
    p.add_argument("--server", type=Path)
    p.add_argument("--timeout", type=int, default=3600)
    args = p.parse_args()
    lab = args.lab.resolve(strict=True)
    check(lab)
    folder = lab / "console"
    if folder.resolve().parent != lab:
        p.error("Console must stay within the disposable profile.")
    if args.action == "send":
        send(folder)
    elif not args.server or args.timeout < 1:
        p.error("Missing --server or invalid timeout.")
    else:
        asyncio.run(listen(lab, folder, args.server.resolve(strict=True), args.timeout))


if __name__ == "__main__":
    main()
