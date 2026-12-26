"""Compare ZIP host defaults on a disposable, fixed set of build inputs."""

import io
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path, PurePosixPath

from scripts import build_ankiaddon as builder


def _make_sources(root):
    (root / "scripts").mkdir()
    shutil.copyfile(builder.__file__, root / "scripts" / "build_ankiaddon.py")
    runtime = root / builder.SOURCE_DIRECTORY
    for name in builder.REQUIRED_ARCHIVE_FILES | {"Zebra.py"}:
        path = runtime / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"pass\r\n" if path.suffix == ".py" else b"{}\r\n")
    (runtime / "icon.png").write_bytes(b"\x89PNG\r\n\x1a\n")

    (root / "LICENSE").write_bytes(b"test license\r\n")
    for suffix in ("", "-concept", "-formula", "-language", "-visual"):
        folder = root / "skills" / ("ankiforge" + suffix)
        folder.mkdir(parents=True)
        (folder / "SKILL.md").write_bytes((
            f"---\r\nname: ankiforge{suffix}\r\ndescription: test skill\r\nmetadata:\r\n"
            '  version: "1.0.0"\r\n---\r\n# Example\r\n').encode())
    scripts = root / "skills" / "ankiforge" / "scripts"
    refs = root / "skills" / "ankiforge" / "references"
    refs.mkdir()
    for name in ("notes.md", "projects.md", "revision.md", "variation.md"):
        (refs / name).write_bytes(b"# Details\r\n")
    scripts.mkdir()
    for name in ("forge.py", "forge_mcp.py", "mcp-requirements.txt"):
        (scripts / name).write_bytes(b"# test\r\n")


def _build_for_host(root, platform):
    # Simulate only the default platform seen by ZipInfo, in a child process.
    subprocess.run(
        [sys.executable, "-B", "-E", "-S", "-c",
         "import sys; from scripts import build_ankiaddon as b; "
         "sys.platform = sys.argv.pop(); sys.exit(b.main())", platform],
        cwd=root, check=True, stdout=subprocess.PIPE,
    )
    return {name: (root / "dist" / name).read_bytes()
            for name in ("ankiforge_ai.ankiaddon", "ankiforge-skills.zip")}


class ArchivePlatformTests(unittest.TestCase):
    def test_both_packages_are_independent_of_zip_host(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            _make_sources(root)
            windows = _build_for_host(root, "win32")
            linux = _build_for_host(root, "linux")

        for name in windows:
            with zipfile.ZipFile(io.BytesIO(windows[name])) as win, \
                    zipfile.ZipFile(io.BytesIO(linux[name])) as unix:
                with self.subTest(package=name, check="extracted files"):
                    files = {path: win.read(path) for path in win.namelist()}
                    self.assertEqual(files, {path: unix.read(path) for path in unix.namelist()})
                    if name.endswith(".ankiaddon"):
                        self.assertIn("build_info.json", files)
                        self.assertEqual(files["icon.png"], b"\x89PNG\r\n\x1a\n")
                        self.assertEqual(files["Zebra.py"], b"pass\n")
                with self.subTest(package=name, check="archive bytes"):
                    self.assertEqual(windows[name], linux[name])
                with self.subTest(package=name, check="metadata"):
                    for info in win.infolist():
                        self.assertEqual(info.create_system, 3, info.filename)
                        self.assertEqual(info.external_attr, 0o100644 << 16, info.filename)
                        self.assertEqual(info.date_time, (1980, 1, 1, 0, 0, 0), info.filename)
                if name.endswith(".ankiaddon"):
                    with self.subTest(check="platform-independent order"):
                        names = [n for n in win.namelist() if n != "build_info.json"]
                        self.assertEqual(names, sorted(names, key=PurePosixPath))


if __name__ == "__main__":
    unittest.main()
