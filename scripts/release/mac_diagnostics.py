"""Offline macOS package checks. Never import the add-on or access a profile or link."""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import stat
import subprocess
import sys
from zipfile import ZipFile


ADDON = "AnkiForge.ankiaddon"
SKILLS = "ankiforge-skills.zip"
VERSION = "0.26.1"
SKILLS_VERSION = "1.9.0"
# Only this shipped, stdlib-only client may execute for the --help check.
CLI_SHA = "2734bac64a11905252c9329d410be55fd63f2cfccb7c327ac37672410f6f206f"


def _members(path):
    if not stat.S_ISREG(path.lstat().st_mode):
        raise ValueError
    with ZipFile(path) as archive:
        infos = archive.infolist()
        names = [file.filename for file in infos]
        if (len(infos) > 1500 or sum(file.file_size for file in infos) > 128 * 1024**2
                or len(set(name.casefold() for name in names)) != len(names)
                or any("\\" in name or ":" in name or any(part in ("", ".", "..") for part in name.split("/"))
                       for name in names)):
            raise ValueError
        return {name: archive.read(name) for name in names}


def _addon(path):
    data = _members(path)
    manifest = json.loads(data["manifest.json"])
    marker = json.loads(data.pop("build_info.json"))
    required = {"__init__.py", "ui/studio_home.py", "ui/write_one.py", "agent/card_faces/pocket_8.py"}
    if (manifest.get("package") != "ankiforge_ai" or manifest.get("version") != VERSION
            or manifest.get("human_version") != VERSION or not required.issubset(data)
            or f'__version__ = "{VERSION}"'.encode() not in data["__init__.py"]):
        raise ValueError
    fingerprint = sha256()
    for name, content in sorted(data.items()):
        fingerprint.update(name.encode("utf8") + b"\0")
        fingerprint.update(sha256(content).digest())
    if marker["runtime_sha256"] != fingerprint.hexdigest():
        raise ValueError
    return fingerprint.hexdigest()


def _client(path):
    data = _members(path)
    for name in ("ankiforge", "ankiforge-concept", "ankiforge-formula", "ankiforge-language", "ankiforge-visual"):
        lines = data[name + "/SKILL.md"].decode("utf8").splitlines()
        header = lines[1:lines.index("---", 1)]
        if (lines[0] != "---" or "name: " + name not in header
                or [v for v in header if v.startswith("  version:")] != [f'  version: "{SKILLS_VERSION}"']):
            raise ValueError
    cli = data["ankiforge/scripts/forge.py"].replace(b"\r\n", b"\n")
    if sha256(cli).hexdigest() != CLI_SHA:
        raise ValueError
    return cli


def _help(cli, folder):
    # No extraction, credential, socket, MCP import or default user directory.
    env = {"HOME": str(folder), "USERPROFILE": str(folder)}
    if os.name == "nt":
        env["SystemRoot"] = os.environ["SystemRoot"]
    result = subprocess.run([sys.executable, "-I", "-S", "-B", "-X", "utf8", "-", "--help"],
                            cwd=folder, env=env, input=cli, stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL, timeout=15)
    return result.returncode == 0 and all(t in result.stdout for t in (b"--link", b"prepare", b"doctor"))


def check(folder, *, mac=False):
    system = platform.system()
    architecture = platform.machine().lower()
    result = dict(system=system if system in {"Darwin", "Windows", "Linux"} else "other",
                  python_arch=architecture if architecture in {"arm64", "aarch64", "x86_64", "amd64"} else "other",
                  python=".".join(map(str, sys.version_info[:3])), addon="unverified", skills="unverified",
                  cli_help=False, anki_started=False, desktop_tested=False, failed=[])
    if mac and (system != "Darwin" or architecture not in ("arm64", "x86_64", "aarch64")):
        result["failed"].append("mac")
    try:
        result["runtime_sha256"] = _addon(folder / ADDON)
        result["addon"] = VERSION
    except Exception:
        result["failed"].append("addon")
    try:
        cli = _client(folder / SKILLS)
        result["skills"] = SKILLS_VERSION
        if sys.version_info >= (3, 9):
            result["cli_help"] = _help(cli, folder)
    except Exception:
        if result["skills"] != SKILLS_VERSION:
            result["failed"].append("skills")
    if not result["cli_help"]:
        result["failed"].append("cli")
    result["exit_code"] = 4 if result["failed"] else 0
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mac", action="store_true", help="Require macOS and a supported Python architecture")
    parser.add_argument("--human", action="store_true", help="Print a short local checklist")
    args = parser.parse_args()
    report = check(Path(__file__).resolve().parent, mac=args.mac)
    if args.human:
        print(f"独立 Python {report['python']}　{report['python_arch']}")
        print("插件文件　" + (VERSION if report["addon"] == VERSION else "请重新解压完整的 Mac 文件夹"))
        print("配套工具　" + (SKILLS_VERSION if report["skills"] == SKILLS_VERSION else "请核对同目录的工具压缩包"))
        print("CLI 帮助　" + ("可用" if report["cli_help"] else "未通过，请检查工具包与 Python 3.9 或更新版本"))
        if "mac" in report["failed"]:
            print("请在 Mac 上使用 arm64 或 x86_64 的 Python。")
        print("仅检查本地文件和工具。未安装或启动 Anki，未验证插件界面。")
    else:
        print(json.dumps(report, sort_keys=True))
    return report["exit_code"]


if __name__ == "__main__":
    sys.exit(main())
