"""Check the optional stdio test environment without opening a link or starting a server."""

import argparse
from importlib import metadata, util
import json
from pathlib import Path
import sys

PINS = Path(__file__).resolve().parents[1] / "skills/ankiforge/scripts/mcp-requirements.txt"


def diagnose():
    expected = dict(row.split("==") for row in PINS.read_text("utf8").splitlines() if row)
    found = {}
    for package in expected:
        try:
            found[package] = metadata.version(package)
        except metadata.PackageNotFoundError:
            found[package] = None
    report = dict(python=".".join(map(str, sys.version_info[:3])), required=expected, installed=found)
    if found["mcp"] is None and util.find_spec("mcp") is None:
        return dict(report, state="absent", detail="未安装可选 MCP SDK。仅可运行基础回归。")
    wrong = [f"{p} 需要 {v}，当前 {found[p] or '缺失'}" for p, v in expected.items() if found[p] != v]
    if sys.version_info < (3, 10):
        wrong.insert(0, "MCP 需要 Python 3.10+")
    if wrong:
        return dict(report, state="mismatch", detail="。".join(wrong))
    try:
        from jsonschema import Draft202012Validator  # noqa: F401
        from mcp import ClientSession, StdioServerParameters, types  # noqa: F401
        from mcp.client.stdio import stdio_client  # noqa: F401
        from mcp.server import Server  # noqa: F401
        from mcp.server.stdio import stdio_server  # noqa: F401
    except Exception as exc:
        return dict(report, state="broken", detail=f"SDK 导入失败（{type(exc).__name__}）")
    return dict(report, state="ready", detail="依赖匹配，可运行独立 MCP 回归。")


def require_sdk():
    result = diagnose()
    if result["state"] != "ready":
        raise RuntimeError(result["detail"] + "。请先运行 python -IB scripts/check_mcp_env.py --require")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--require", action="store_true", help="Fail if SDK is absent too")
    args = parser.parse_args()
    result = diagnose()
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if result["state"] != "ready" and (args.require or result["state"] != "absent"):
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
