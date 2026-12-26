"""Read-only, redacted checks for a trusted local AnkiForge distribution."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import sys

SCRIPTS = Path(__file__).resolve().parents[2] / "skills" / "ankiforge" / "scripts"
PYTHON = Path(sys.executable)  # Do not resolve a virtual environment's symlink.


def _run(*args):
    try:
        process = subprocess.run(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                 stderr=subprocess.DEVNULL, timeout=18)
        return process.returncode, process.stdout.strip()
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None, b""


def _probe(code, *args):
    if not PYTHON.is_absolute() or sys.version_info < (3, 9):
        return False
    prefix = "import sys; sys.path.insert(0, sys.argv[1]); "
    return _run(str(PYTHON), "-I", "-B", "-c", prefix + code, str(SCRIPTS), *args) == (0, b"ready")


def connection(link):
    # The authenticated transport rejects {} before it can dispatch to a collection.
    try:
        if not link.is_absolute() or str(link).replace("\\", "/").startswith("//"):
            return "unverified"
        link.lstat()
    except FileNotFoundError:
        return "missing"
    except (OSError, ValueError):
        return "unverified"
    ok = _probe("from pathlib import Path; import forge; "
                "reply = forge.exchange(Path(sys.argv[2]), b'{}'); "
                "print('ready' if reply == {'error': 'invalid_request'} else 'invalid')", str(link))
    return "authenticated" if ok else "unverified"


def collect(link=None):
    system = platform.system()
    machine = platform.machine().lower()
    result = dict(system=system if system in ("Darwin", "Windows", "Linux") else "other",
                  python_arch=machine if machine in ("arm64", "x86_64", "amd64", "aarch64", "x86") else "other",
                  external_python=platform.python_version(), anki_process="unverified",
                  registered_client="unverified", anki_version="unverified", anki_arch="unverified",
                  qt_version="unverified")
    if system == "Darwin":
        status, version = _run("/usr/bin/sw_vers", "-productVersion")
        result["macos"] = (version.decode() if status == 0 and re.fullmatch(rb"\d+(\.\d+){1,2}", version)
                           else "unverified")
        status, arm = _run("/usr/sbin/sysctl", "-n", "hw.optional.arm64")
        result["arm64_capable"] = {b"1": "yes", b"0": "no"}.get(arm if status == 0 else b"", "unverified")
        status, translated = _run("/usr/sbin/sysctl", "-n", "sysctl.proc_translated")
        result["python_translated"] = {b"1": "yes", b"0": "no"}.get(
            translated if status == 0 else b"", "unverified")
        status, _ = _run("/usr/bin/pgrep", "-u", str(os.getuid() if hasattr(os, "getuid") else 0),
                         "-x", "[Aa]nki")
        result["anki_process"] = {0: "detected", 1: "not_detected"}.get(status, "unverified")
    result["connection"] = connection(link) if link is not None else "not_requested"
    code, out = _run(str(PYTHON), "-I", "-B", "-X", "utf8", str(SCRIPTS / "forge.py"), "--help") if (
        PYTHON.is_absolute() and sys.version_info >= (3, 9)) else (None, b"")
    result["cli"] = "ready" if code == 0 and all(x in out for x in (b"--link", b"prepare", b"doctor")) else "failed"
    sdk = _probe("import forge_mcp; forge_mcp.check_dependencies(); "
                 "from jsonschema import Draft202012Validator; from mcp import types; "
                 "from mcp.server import Server; from mcp.server.stdio import stdio_server; print('ready')")
    result["mcp_sdk"] = "ready" if sdk else "unverified"
    return result


def assess(result, mode, mac=False):
    """A zero exit certifies only the checks requested in 'required'."""
    if mode not in ("tools", "desktop", "mcp"):
        raise ValueError("Unknown check scope")
    checks = {"cli": result.get("cli") == "ready"}
    if mac:
        checks.update(
            system=result.get("system") == "Darwin",
            macos=bool(re.fullmatch(r"\d+(\.\d+){1,2}", result.get("macos") or "")),
            python_arch=result.get("python_arch") in ("arm64", "x86_64", "aarch64"),
            arm64_capable=result.get("arm64_capable") in ("yes", "no"))
        if mode != "tools":
            checks["anki_process"] = result.get("anki_process") == "detected"
    if mode != "tools":
        checks["connection"] = result.get("connection") == "authenticated"
    if mode == "mcp":
        checks["mcp_sdk"] = result.get("mcp_sdk") == "ready"
    failed = [name for name, ok in checks.items() if not ok]
    manual = ["registered_client", "anki_version", "qt_version", "anki_arch"]
    if mac and result.get("python_translated") == "unverified":
        manual.append("python_translated")
    return dict(result, scope=mode, mac_required=mac, required=list(checks), failed=failed,
                manual=manual, result="incomplete" if failed else "checks_passed",
                exit_code=4 if failed else 0)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--link", type=Path)
    parser.add_argument("--mode", choices=("tools", "desktop", "mcp"), default="tools")
    parser.add_argument("--mac", action="store_true", help="Require macOS hardware, OS and process checks.")
    args = parser.parse_args()
    try:
        link = args.link
        if link is None and args.mode != "tools":
            link = Path.home() / ".ankiforge" / "link.json"
        report = assess(collect(link), args.mode, args.mac or platform.system() == "Darwin")
    except Exception:
        report = dict(result="unavailable", failed=["diagnostic"], scope=args.mode, exit_code=5)
    print(json.dumps(report, indent=2))
    return report["exit_code"]


if __name__ == "__main__":
    sys.exit(main())
