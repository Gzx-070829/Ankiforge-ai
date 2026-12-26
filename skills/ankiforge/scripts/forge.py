"""AnkiForge local client. Python 3.9+, no dependencies."""

import argparse
import base64
import hmac
import json
import os
from pathlib import Path
import re
import secrets
import shlex
import socket
import stat
import subprocess
import sys
import time

_LIMIT = 8 * 1024 * 1024
HANDOFFS = {"variation": "variation", "project": "status", "selection": "selection", "feedback": "feedback", "review": "prepare"}


def attach_images(request, directory):
    """Read only specifically named pictures in a folder selected for this client."""
    key = {"submit": "items", "revise": "changes"}.get(request.get("op"))
    if request.get("op") == "project" and request.get("action") in ("create", "append"):
        rows = [request]
    elif not key:
        return
    else:
        rows = request.get(key, [])
    if not isinstance(rows, list) or len(rows) > 30:
        raise ValueError
    total = 0
    for item in rows:
        if not isinstance(item, dict):
            raise ValueError
        if "image_file" not in item:
            continue
        name = item.pop("image_file")
        if (not directory or "image" in item or "png" in item
                or not isinstance(name, str) or not 1 <= len(name) <= 220
                or name.startswith(".") or any(c in name for c in "\\/:\0")
                or Path(name).suffix.lower() not in (".png", ".jpeg", ".jpg")):
            raise ValueError
        root = Path(directory).resolve(strict=True)
        path = root / name
        info = path.lstat()
        if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > 4 * 1024**2
                or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
                or path.resolve(strict=True).parent != root):
            raise ValueError
        total += info.st_size
        if total > 5 * 1024**2:
            raise ValueError
        with path.open("rb") as stream:
            if not os.path.samestat(os.fstat(stream.fileno()), info):
                raise ValueError
            data = stream.read(info.st_size + 1)
        if len(data) != info.st_size or not data.startswith((b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff")):
            raise ValueError
        item["image"] = base64.b64encode(data).decode("ascii")


def exchange(path, body):
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_size > 512:
        raise ValueError
    if os.name != "nt" and (info.st_uid != os.getuid() or info.st_mode & 0o077):
        raise ValueError
    link = json.loads(path.read_bytes())
    if set(link) != {"port", "token"}:
        raise ValueError
    port = link["port"]
    key = bytes.fromhex(link["token"])
    if type(port) is not int or not 1024 <= port <= 65535 or len(key) != 32:
        raise ValueError
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(15)
        sock.connect(("127.0.0.1", port))
        with sock.makefile("rb") as stream:
            challenge = secrets.token_bytes(32)
            sock.sendall(challenge)
            context = challenge + stream.read(32)
            proof = stream.read(32)
            if not hmac.compare_digest(proof, hmac.digest(key, b"server" + context, "sha256")):
                raise ValueError
            mac = hmac.digest(key, b"request" + context + body, "sha256")
            sock.sendall(len(body).to_bytes(4, "big") + mac + body)
            size = int.from_bytes(stream.read(4), "big")
            if not 0 < size <= _LIMIT:
                raise ValueError
            signature = stream.read(32)
            reply = stream.read(size)
            if len(reply) != size or not hmac.compare_digest(
                signature, hmac.digest(key, b"reply" + context + reply, "sha256")
            ):
                raise ValueError
            return json.loads(reply.decode("utf-8"))


def _send(path, request):
    body = json.dumps(request, allow_nan=False, ensure_ascii=False).encode("utf-8")
    if len(body) > _LIMIT:
        return {"error": "request_too_large", "hint": "请求超过 8 MiB，请分批。"}
    try:
        reply = exchange(path, body)
        if isinstance(reply, dict):
            return reply
    except (ValueError, OSError, TypeError, RecursionError) as exc:
        return connection_failure(exc)
    return connection_failure(None)


def _pickup(path, request):
    """Resolve only an explicit handoff. Each read must pass the server's lease check."""
    code, kind = request.get("code"), request.get("kind")
    if (request.keys() - {"op", "pickup", "kind", "code"} or
            ("kind" in request and (not isinstance(kind, str) or kind not in HANDOFFS)) or
            ("code" in request and (not isinstance(code, str) or not re.fullmatch("[A-Z0-9]{6}", code)))):
        return {"error": "invalid_request", "hint": "请核对请求类型和六位短码。"}
    caps = _send(path, {"op": "capabilities", **({"code": code} if code else {})})
    if "error" in caps:
        return caps
    unavailable = {"error": "handoff_unavailable",
                   "hint": "请在 Anki 核对本次交接并提供短码。旧版请复制完整指令。"}
    if kind == "variation" and caps.get("variation_version") != 1:
        return {"error": "unsupported_variation", "hint": "请在 Anki 启用 0.23 或更新的兼容版本，保留本机换题请求。"}
    offers = caps.pop("handoffs", [])
    if (not isinstance(offers, list) or not caps.get("session") or
            not all(isinstance(h, dict) and {"kind", "code", "id", "expires_at"} <= h.keys()
                    and (h["kind"] == "feedback" or type(h.get("version")) is int) for h in offers)):
        return unavailable
    choices = [h for h in offers if (not kind or h["kind"] == kind) and (not code or h["code"] == code)]
    if not choices:
        return unavailable
    if len(choices) != 1:
        return {"error": "choose_handoff", "hint": "请用户选一个请求，带原短码重新接手。",
                "choices": [{k: h[k] for k in ("kind", "code", "expires_at")} for h in choices]}
    handoff = choices[0]
    kind = handoff["kind"]
    if not isinstance(kind, str) or kind not in HANDOFFS:
        return unavailable
    base = dict(session=caps["session"], id=handoff["id"], handoff_code=handoff["code"],
                op="review" if kind == "review" else "project")
    read = dict(base, action=HANDOFFS[kind])
    if kind in ("selection", "review", "variation"):
        read["version"] = handoff["version"]
    data = _send(path, read)
    if "error" in data:
        return data
    if data.get("id") != base["id"] or (kind != "feedback" and data.get("version") != handoff["version"]):
        return unavailable
    if kind == "project":
        sections = data.get("sections", [])
        # Prefetch only a small first reading. Later batches may need only one section.
        if (not data.get("batches") and not data.get("next_offset") and 1 <= len(sections) <= 5
                and 0 < sum(s["chars"] for s in sections) <= 8000):
            ids = [s["id"] for s in sections if s["chars"]]
            text = _send(path, dict(base, action="read", version=data["version"], sections=ids))
            if "error" in text:
                return text
            if (text.get("id") != base["id"] or text.get("version") != data["version"]
                    or [s["section"] for s in text["sections"]] != ids):
                return unavailable
            data["reading"] = text["sections"]
    # Old plug-ins may return the entire connection profile even for a
    # short code. A narrow allowlist also covers discoverable handoffs.
    result = {k: caps[k] for k in ("session", "library", "approval") if k in caps}
    if kind == "project":
        result.update({k: caps[k] for k in ("models", "model_id") if k in caps})
        result["deck_id"] = (data.get("guidance") or {}).get("deck_id") or caps.get("deck_id")
    result["handoff"] = dict(handoff, data=data)
    return result


def invoke(path, request):
    """CLI and MCP share the same read-only shortcuts. Never replay a write."""
    if request["op"] == "capabilities" and request.get("pickup") is True:
        return _pickup(path, request)
    if request["op"] == "capabilities" and set(request) == {"op", "prepare"}:
        result = _send(path, request)
        if (isinstance(request["prepare"], dict) and "course_check" in request["prepare"]):
            # Earlier plug-ins accepted the check only at prepare time. Their
            # use is indistinguishable from ordinary work, even after a switch.
            if "error" in result:
                return result
            info = result.get("guidance")
            use = info.get("use") if isinstance(info, dict) else None
            if (not isinstance(use, dict) or info.get("continuation_version") != 1
                    or not info.get("course_applied") or info.get("deck_id") != request["prepare"].get("deck_id")
                    or not isinstance(use.get("stamp"), str) or not re.fullmatch("[a-f0-9]{64}", use["stamp"])):
                return {"error": "接续核对不可用。请在 Anki 使用配套新版插件与工具，重新核对课程与牌组。"}
            return result
        if str(result.get("error", "")).startswith("请求字段不符"):
            # Only a read is retried. Never silently drop a bad target or the user's choices.
            legacy = _send(path, {"op": "capabilities"})
            if legacy.get("session") and "guidance_version" not in legacy:
                return dict(legacy, guidance_notice="旧插件未返回本课要求。请核对目标，按旧版能力制卡或升级。")
        return result
    if request["op"] == "status" and "wait_seconds" in request:
        query = dict(request)
        seconds, version = query.pop("wait_seconds"), query.pop("version", None)
        if (type(seconds) is not int or not 1 <= seconds <= 20 or type(version) is not int
                or version < 1 or query.get("compact", True) is not True):
            return {"error": "invalid_request", "hint": "等待回执请带当前草稿 version 和 1–20 秒，使用简报。"}
        query["compact"] = True
        deadline = time.monotonic() + seconds
        while True:
            result = _send(path, query)
            if ("error" in result or result.get("state") != "draft" or result.get("version") != version
                    or result.get("problems") or result.get("scope_closed")):
                return result
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return result
            time.sleep(min(1.5, remaining))
    return _send(path, request)


def connection_failure(exc):
    """Explain the next step without disclosing connection material or OS paths."""
    if isinstance(exc, PermissionError):
        advice = "当前进程不能读取连接文件或访问本机端口。请用运行 Anki 的系统用户，并允许客户端访问该文件和本机连接。"
    elif isinstance(exc, FileNotFoundError):
        advice = ("尚未找到连接。请先确认已启用插件，再选择「工具 → AnkiForge AI · 草稿与 Agent → 连接与权限 → 开启本机连接」。"
                  "若已开启，请核对 --link。")
    elif isinstance(exc, TimeoutError):
        advice = "等待 Anki 超时，请检查 Anki 是否正忙。"
    elif isinstance(exc, ConnectionRefusedError):
        advice = "连接已失效，请在目标资料库断开后重新启用本机连接。"
    else:
        advice = "连接校验未通过。请在目标 Anki 断开后重新启用本机连接。"
    return {"error": "connection_failed", "hint": advice + "重新取 capabilities，核实学习库后用原任务 ID 查 status。"}


_SDK_HINT = ("未找到可用的 MCP 环境。可继续用 Python 3.9+ 的 CLI，无需 SDK。"
             "MCP 需 Python 3.10+、mcp==1.30.0 和 jsonschema==4.26.0。"
             "用 --mcp-python 指定已安装 mcp-requirements.txt 依赖的解释器。")


def _mcp_python(explicit):
    """Probe the specified interpreter or known installs without scanning folders or PATH."""
    scripts = Path(__file__).resolve().parent
    if not (scripts / "forge_mcp.py").is_file():
        return None
    candidates = [explicit] if explicit else [Path(sys.executable)]
    if not explicit:
        configured = Path(os.environ.get("FORGE_MCP_PYTHON", ""))
        if configured.is_absolute():
            candidates.insert(0, configured)
        env = scripts.parent / ".mcp-env"
        if (env / "pyvenv.cfg").is_file():
            candidates.append(env / ("Scripts/python.exe" if os.name == "nt" else "bin/python"))
    # A version match alone does not prove that the adapter's imports work.
    probe = ("import forge_mcp; forge_mcp.check_dependencies(); "
             "from jsonschema import Draft202012Validator; from mcp import types; "
             "from mcp.server import Server; from mcp.server.stdio import stdio_server; print('ready')")
    for path in dict.fromkeys(candidates):
        try:
            python = path.expanduser().absolute()  # Resolving a venv symlink loses the environment.
            if not python.is_file() or (os.name == "nt" and python.suffix.lower() != ".exe"):
                continue
            result = subprocess.run([str(python), "-E", "-B", "-c", probe], cwd=scripts, timeout=15,
                                    stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
            if result.returncode == 0 and result.stdout.strip() == b"ready":
                return str(python)
        except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired):
            continue
    return None


def mcp_config(command, link, images, kind):
    """Render a launch command without registering it or opening the link."""
    params = [str(Path(__file__).resolve().with_name("forge_mcp.py")), "--link", str(link)]
    if images:
        params += ["--images", str(images)]
    if kind == "json":
        return json.dumps({"mcpServers": {"ankiforge": {"command": command, "args": params}}})
    values = [command, *params]
    if any(x.splitlines() != [x] for x in values):
        raise ValueError
    if os.name == "nt":
        if any(c in x for x in values for c in "‘’‚‛"):
            raise ValueError
        values = ["'" + x.replace("'", "''") + "'" for x in values]
    else:
        values = [shlex.quote(x) for x in values]
    return "codex mcp add ankiforge -- " + " ".join(values)


def _config(args):
    try:
        images = args.images.expanduser().absolute() if args.images else None
        if images and not images.is_dir():
            raise ValueError
    except (OSError, ValueError, RuntimeError):
        sys.stderr.write("请为 --images 指定存在的专用图片文件夹，或省略该选项。\n")
        return 1
    python = _mcp_python(args.mcp_python)
    if not python:
        sys.stderr.write(_SDK_HINT + "\n")
        return 1
    try:
        config = mcp_config(python, args.link.expanduser().absolute(), images, args.config)
    except (OSError, ValueError, RuntimeError):
        sys.stderr.write("请核对 --link 并避免路径中的特殊引号或换行，或用 --config json。\n")
        return 1
    sys.stdout.buffer.write(config.encode("utf-8") + b"\n")
    return 0


def _doctor(args):
    try:
        reply = exchange(args.link.expanduser(), b'{"op":"capabilities"}')
        if not isinstance(reply, dict) or not reply.get("session") or "error" in reply:
            raise ValueError
        build = reply.get("build") if isinstance(reply.get("build"), dict) else {}
        version, commit = build.get("version"), build.get("commit")
        result = dict(connected=True,
                      version=version if re.fullmatch(r"[0-9]{1,6}(?:\.[0-9]{1,6}){1,3}(?:-dev\.[0-9]{1,6})?", str(version)) else None,
                      commit=commit if re.fullmatch(r"[0-9a-f]{40}", str(commit)) else None)
        if args.mcp:
            ops = reply.get("operations")
            result["review_available"] = isinstance(ops, list) and "review" in ops
            result["project_available"] = isinstance(ops, list) and "project" in ops
    except (OSError, ValueError, TypeError, RecursionError, RuntimeError) as exc:
        result = connection_failure(exc)
    if args.mcp:
        connected = result.get("connected", False)
        ready = bool(_mcp_python(args.mcp_python))
        result.update(connected=connected, mcp_ready=ready, cli_available=True, client_registered=None,
                      agent=("CLI 已连接 Anki。未核实客户端登记或助手接手。" if connected else "尚未连接 Anki。")
                            + "外部 Agent 无需配置内置 Provider。",
                      mcp_hint=("MCP 依赖已就绪。若尚未登记，用 --config codex 或 --config json 生成配置。"
                                if ready else _SDK_HINT))
    return result


def main():
    parser = argparse.ArgumentParser(description="One AnkiForge request on UTF-8 stdin")
    parser.add_argument("--link", type=Path, default=Path.home() / ".ankiforge" / "link.json")
    parser.add_argument("--images", type=Path, help="Folder explicitly selected for image_file attachments")
    parser.add_argument("--mcp", action="store_true", help="配合 doctor 另查 MCP 环境")
    parser.add_argument("--mcp-python", type=Path, help="仅检查指定的可信 Python 解释器")
    parser.add_argument("--config", choices=["codex", "json"], help="只输出 MCP 配置，不安装或登记")
    parser.add_argument("--deck", help="准备制卡时使用的普通牌组全名，省略沿用当前牌组")
    parser.add_argument("--deck-id", type=int, help="接续时使用窗口给出的牌组编号")
    parser.add_argument("--course-check", help="核对本次接续的课程与版本，必须同时提供 --deck-id")
    parser.add_argument("--method", choices=["concept", "formula", "language", "visual"])
    parser.add_argument("--direction", choices=["recognition", "recall", "application", "expression"])
    parser.add_argument("--purpose", choices=["exam", "understand"])
    parser.add_argument("--topic", help="用于筛选方法的简短主题")
    parser.add_argument("command", nargs="?", choices=["capabilities", "prepare", "doctor"],
                        help="doctor checks connectivity without printing profile or session data")
    args = parser.parse_args()
    guide = {k: getattr(args, k) for k in ("deck", "deck_id", "course_check", "method", "direction", "purpose", "topic")
             if getattr(args, k) is not None}
    if guide and args.command != "prepare":
        parser.error("牌组、主题和学习方向请与 prepare 一起使用。")
    if "course_check" in guide and "deck_id" not in guide:
        parser.error("接续时请同时带 --deck-id，不能改用默认牌组。")
    if args.config and (args.command or args.mcp):
        parser.error("--config 请单独使用。")
    if args.mcp and args.command != "doctor":
        parser.error("请使用 doctor --mcp。")
    if args.mcp_python and not (args.mcp or args.config):
        parser.error("--mcp-python 请与 doctor --mcp 或 --config 一起使用。")
    if args.config:
        return _config(args)
    if args.command == "doctor":
        result = _doctor(args)
        sys.stdout.buffer.write(json.dumps(result, ensure_ascii=False).encode("utf-8") + b"\n")
        return 1 if "error" in result or result.get("mcp_ready") is False else 0
    try:
        data = b'{"op":"capabilities"}' if args.command else sys.stdin.buffer.read(_LIMIT + 1)
        if args.command == "prepare":
            data = json.dumps(dict(op="capabilities", prepare=guide)).encode("utf-8")
        if len(data) > _LIMIT:
            raise ValueError
        request = json.loads(data.decode("utf-8-sig"))
        if not isinstance(request, dict) or request.get("op") not in (
            "capabilities", "submit", "revise", "status", "open", "search", "review", "project"
        ):
            raise ValueError
        try:
            attach_images(request, args.images.expanduser() if args.images else None)
        except (ValueError, OSError, RuntimeError):
            sys.stdout.buffer.write(json.dumps({
                "error": "invalid_request",
                "hint": "请核对图片授权目录 --images。只填文件名，支持 4 MiB 内的 PNG 和 JPEG。",
            }, ensure_ascii=False).encode("utf-8") + b"\n")
            return 1
        result = invoke(args.link.expanduser(), request)
    except (ValueError, OSError, RecursionError):
        result = {"error": "invalid_request"}
    sys.stdout.buffer.write(json.dumps(result, ensure_ascii=False).encode("utf-8") + b"\n")
    return 1 if "error" in result else 0


if __name__ == "__main__":
    sys.exit(main())
