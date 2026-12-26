"""Rebuild or verify the offline trial using one frozen add-on.

Without --sample the trial includes the desktop launcher and the phone capture
tool. A local build can also carry the original synthetic six-card export.
No existing profile is ever used as input.
"""
from __future__ import annotations

import argparse
from hashlib import sha256
import io
import json
from pathlib import Path, PurePosixPath
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts" / "release"), str(ROOT / "scripts" / "trial"), str(ROOT)]
from windows_launchers import ENTRIES, GUIDE, MAC, MAIN, PHONE, SAMPLE, TOOLS, LocalFiles, launcher
from mac_diagnostics import CLI_SHA, VERSION, SKILLS_VERSION
import pocket_sample
from offline_guide import render

TITLE = f"AnkiForge-AI-{VERSION}-隔离体验"
SUMS = "资料/SHA256SUMS.txt"
APPLE = MAC + "/自检.command"
PIN = TOOLS + "/runtime-source.json"
ADDON = TOOLS + "/ankiforge_ai.ankiaddon"
SKILLS = TOOLS + "/ankiforge-skills.zip"


def digest(value):
    return sha256(value).hexdigest()


def require(ok, why):
    if not ok:
        raise ValueError(why)


def manifest(rows):
    return "".join(f"{digest(value)}  {name}\n" for name, value in sorted(rows.items())).encode()


def pack(rows, name, executable=()):
    out = io.BytesIO()
    seen = set()
    with zipfile.ZipFile(out, "w") as archive:
        for path, payload in sorted(rows.items()):
            full = f"{name}/{path}"
            pure = PurePosixPath(full)
            require(pure.as_posix() == full and not pure.is_absolute()
                    and not any(x in full for x in ("\\", ":", "\r", "\n", "\x00"))
                    and ".." not in pure.parts and full.casefold() not in seen, full)
            seen.add(full.casefold())
            entry = zipfile.ZipInfo(full, (2026, 12, 26, 0, 0, 0))
            entry.create_system = 3
            entry.external_attr = (0o100755 if path in executable else 0o100644) << 16
            archive.writestr(entry, payload, compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
    return out.getvalue()


def checked_payload(sample):
    files = LocalFiles()
    rows = launcher(files)
    if sample is not None:
        require(pocket_sample.SAMPLE == SAMPLE and digest(sample) == pocket_sample.FROZEN, "Unknown sample")
        image = pocket_sample.source()
        require(digest(image) == pocket_sample.PNG, "Mismatched graph")
        rows.update({
            PHONE + "/" + SAMPLE: sample,
            PHONE + "/补图/" + pocket_sample.MEDIA: image,
            PHONE + "/先读这个.txt": files["docs/trial/pocket.txt"],
        })
    else:
        rows[PHONE + "/先读这个.txt"] = files["docs/trial/capture.txt"]
    pin = json.loads(rows[PIN])
    require(pin.get("state") == "committed", "Build from a frozen source snapshot")
    with zipfile.ZipFile(io.BytesIO(rows[ADDON])) as archive:
        info = json.loads(archive.read("manifest.json"))
        require(archive.testzip() is None and json.loads(archive.read("build_info.json")) == pin
                and info["version"] == info["human_version"] == VERSION, "Wrong add-on")
        content = sha256()
        for n in sorted(archive.namelist()):
            if n != "build_info.json":
                content.update(n.encode() + b"\0" + sha256(archive.read(n)).digest())
        require(content.hexdigest() == pin["runtime_sha256"], "Runtime content changed")
    with zipfile.ZipFile(io.BytesIO(rows[SKILLS])) as archive:
        cli = archive.read("ankiforge/scripts/forge.py")
        require(archive.testzip() is None and digest(cli) == CLI_SHA, "CLI pin mismatch")
        headers = [archive.read(n).decode().splitlines()
                   for n in archive.namelist() if n.endswith("/SKILL.md")]
        require(len(headers) == 5 and all(f'  version: "{SKILLS_VERSION}"' in h for h in headers),
                "Unexpected Skills versions")
        require(all(rows[TOOLS + "/skills/" + n] == archive.read(n) for n in archive.namelist()),
                "Unpacked tools differ from the archive")
    rows.update({
        GUIDE: render(files),
        "开始前.txt": files["docs/trial/start.txt"],
        "体验记录.txt": files["docs/trial/feedback.txt"],
        "资料/本机文件与回退.txt": files["docs/trial/locations.txt"],
        MAC + "/AnkiForge.ankiaddon": rows[ADDON],
        MAC + "/ankiforge-skills.zip": rows[SKILLS],
        APPLE: files["scripts/release/mac_check.command"],
        MAC + "/mac_diagnostics.py": files["scripts/release/mac_diagnostics.py"],
        MAC + "/先读这个.txt": files["docs/trial/mac.txt"],
        PHONE + "/手机待办.html": files["examples/phone/capture.html"],
        PHONE + "/摘录示例.json": files["examples/phone/course.json"],
    })
    require(rows[APPLE].startswith(b"#!/bin/sh\n") and b"\r" not in rows[APPLE], "Mac requires LF")
    require(set(ENTRIES) == {n for n in rows if n.endswith(".cmd")} and
            [n for n in ENTRIES if "/" not in n] == [MAIN], "Unexpected entry points")
    require(all(digest(rows[ADDON]).encode() in rows[n] and digest(rows[SKILLS]).encode() in rows[n]
                and rows[n].startswith(b"@echo off\r\n") for n in ENTRIES), "Stale launcher")
    rows[SUMS] = manifest(rows)
    return rows


def verify(raw, rows):
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        names = [TITLE + "/" + n for n in sorted(rows)]
        require(z.namelist() == names, "Unexpected or missing files")
        for n in rows:
            member = z.getinfo(TITLE + "/" + n)
            require(member.create_system == 3 and
                    member.external_attr >> 16 == (0o100755 if n == APPLE else 0o100644), n)
            require(z.read(member) == rows[n], n)
    return dict(files=len(rows), bytes=len(raw), sha256=digest(raw), addon=digest(rows[ADDON]),
                skills=digest(rows[SKILLS]), sample=digest(rows[PHONE + "/" + SAMPLE]) if PHONE + "/" + SAMPLE in rows else None,
                runtime=json.loads(rows[PIN]), version=VERSION, skills_version=SKILLS_VERSION)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("zip", type=Path, help="New archive, or an existing archive with --check")
    parser.add_argument("--sample", type=Path, help=SAMPLE)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    require(__debug__, "Use normal Python, not -O")
    sample = None
    if args.sample is not None:
        sample = args.sample.read_bytes()
    elif args.check:
        with zipfile.ZipFile(args.zip) as z:
            path = f"{TITLE}/{PHONE}/{SAMPLE}"
            if path in z.namelist():
                require(z.getinfo(path).file_size < 2_000_000, path)
                sample = z.read(path)
    rows = checked_payload(sample)
    if not args.check:
        raw = pack(rows, TITLE, {APPLE})
        verify(raw, rows)
        with args.zip.open("xb") as f:
            f.write(raw)
    print(json.dumps(verify(args.zip.read_bytes(), rows), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
