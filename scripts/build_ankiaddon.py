"""Build and validate the AnkiForge AI AnkiWeb package.

Run this script from the repository root. The archive contains files relative
to ``ankiforge_ai/`` so Anki sees ``__init__.py`` and ``manifest.json`` at the
archive root. Repository documentation, configuration examples, and licenses
are intentionally excluded: the .ankiaddon is a runtime-only package.
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import posixpath
import subprocess
import re
import sys
import zipfile
from pathlib import Path, PurePosixPath


SOURCE_DIRECTORY = "ankiforge_ai"
OUTPUT_PATH = Path("dist") / "ankiforge_ai.ankiaddon"
SKILLS_PATH = Path("dist") / "ankiforge-skills.zip"
CHECKSUM_PATH = Path("dist") / "SHA256SUMS.txt"
TEMP_OUTPUT_NAME = ".ankiforge_ai.ankiaddon.tmp"

BLOCKED_PARTS = {
    ".git",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    "__pycache__",
    "addons21",
    "docs",
    "eval",
    "fixtures",
    "config",
    "configs",
    "log",
    "logs",
    "model",
    "screenshots",
    "screen",
    "screens",
    "screenshot",
    "secret",
    "secrets",
    "native",
    "natives",
    "research",
    "raw_samples",
    "diagnostics",
    "optional_dependencies",
    "models",
    "weights",
    "cache",
    "temp",
    "tmp",
    "tools",
    "tests",
    "user_files",
}
BLOCKED_FILENAMES = {
    ".env",
    ".ds_store",
    "collection.anki2",
    "config.json",
    "credentials.json",
    "secrets.json",
    "thumbs.db",
}
BLOCKED_SUFFIXES = {
    ".anki2",
    ".apkg",
    ".log",
    ".pyc",
    ".key",
    ".pem",
    ".p12",
    ".pfx",
    ".dll",
    ".dylib",
    ".exe",
    ".so",
    ".bin",
    ".model",
    ".onnx",
    ".pt",
    ".pth",
}
NON_RUNTIME_FILENAMES = {
    "config.example.json",
    "config.md",
}
ALLOWED_RUNTIME_SUFFIXES = {
    ".css",
    ".gif",
    ".html",
    ".ico",
    ".jpeg",
    ".jpg",
    ".js",
    ".json",
    ".otf",
    ".png",
    ".py",
    ".svg",
    ".ttf",
    ".webp",
    ".woff",
    ".woff2",
}
TEXT_RUNTIME_SUFFIXES = {
    ".css",
    ".html",
    ".js",
    ".json",
    ".md",
    ".py",
    ".svg",
}
REQUIRED_ARCHIVE_FILES = {
    "__init__.py",
    "agent/__init__.py",
    "agent/collection.py",
    "ai/source_labels.py",
    "agent/card_faces/__init__.py",
    "agent/card_faces/learning_1.py",
    "agent/card_faces/learning_2.py",
    "agent/card_faces/learning_3.py",
    "agent/card_faces/pocket_4.py",
    "agent/card_faces/pocket_5.py",
    "agent/card_faces/pocket_6.py",
    "agent/card_faces/pocket_7.py",
    "agent/card_faces/pocket_8.py",
    "agent/mobile_capture.py",
    "ui/review_summary.py",
    "agent/service.py",
    "agent/quality.py",
    "agent/transport.py",
    "ui/agent_controller.py",
    "ui/agent_review.py",
    "anki_writer/minimal_write.py",
    "document/__init__.py",
    "importers/source_import.py",
    "intelligence/__init__.py",
    "manifest.json",
    "pipeline/openai_compatible_provider.py",
    "ui/ai_settings_dialog.py",
    "ui/anki_entrypoints.py",
    "ui/card_maker_panel.py",
    "ui/file_drop_text_edit.py",
    "ui/main_dialog.py",
    "ui/review_session_adapter.py",
    "ui/window_experience.py",
    "ui/window_state_adapter.py",
    "ui/workbench_factory.py",
    "ui/workbench_preferences_adapter.py",
    "workbench/__init__.py",
    "workbench/generation_lifecycle.py",
    "workbench/legacy_bridge.py",
    "workbench/models.py",
    "workbench/preferences.py",
    "workbench/review_use_cases.py",
    "workbench/store.py",
    "workbench/transitions.py",
    "workbench/write_coordinator.py",
    "workbench/window_state.py",
}
SECRET_PATTERNS = {
    "OpenAI-style API key": re.compile(rb"sk-[A-Za-z0-9_-]{20,}"),
    "AWS access key": re.compile(rb"AKIA[0-9A-Z]{16}"),
    "GitHub token": re.compile(
        rb"(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{20,})"
    ),
    "private key": re.compile(
        rb"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"
    ),
}


class BuildError(RuntimeError):
    """Raised when the package cannot be built safely."""


def _uses_pipe_annotation(tree: ast.AST) -> bool:
    for node in ast.walk(tree):
        annotations: list[ast.expr] = []
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            arguments = (
                *node.args.posonlyargs,
                *node.args.args,
                *node.args.kwonlyargs,
            )
            annotations.extend(
                argument.annotation
                for argument in arguments
                if argument.annotation is not None
            )
            if node.args.vararg and node.args.vararg.annotation is not None:
                annotations.append(node.args.vararg.annotation)
            if node.args.kwarg and node.args.kwarg.annotation is not None:
                annotations.append(node.args.kwarg.annotation)
            if node.returns is not None:
                annotations.append(node.returns)
        elif isinstance(node, ast.AnnAssign):
            annotations.append(node.annotation)
        if any(
            isinstance(part, ast.BinOp) and isinstance(part.op, ast.BitOr)
            for annotation in annotations
            for part in ast.walk(annotation)
        ):
            return True
    return False


def _postpones_annotations(tree: ast.Module) -> bool:
    return any(
        isinstance(node, ast.ImportFrom)
        and node.module == "__future__"
        and any(alias.name == "annotations" for alias in node.names)
        for node in tree.body
    )


def _validate_python_member(archive_name: str, content: bytes) -> None:
    try:
        source = content.decode("utf-8")
    except UnicodeDecodeError as error:
        raise BuildError(
            f"Python archive member is not UTF-8: {archive_name}"
        ) from error
    try:
        tree = ast.parse(
            source,
            filename=archive_name,
            feature_version=(3, 9),
        )
    except SyntaxError as error:
        raise BuildError(
            "Python archive member is not valid Python 3.9 syntax: "
            f"{archive_name}:{error.lineno}"
        ) from error
    if _uses_pipe_annotation(tree) and not _postpones_annotations(tree):
        raise BuildError(
            "Python archive member must postpone annotations for the supported "
            f"Python 3.9 runtime: {archive_name}"
        )

    for node in ast.walk(tree):
        modules = ()
        if isinstance(node, ast.Import):
            modules = tuple(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            modules = (node.module,)
        if any(
            module == SOURCE_DIRECTORY
            or module.startswith(f"{SOURCE_DIRECTORY}.")
            for module in modules
        ):
            raise BuildError(
                "Python archive member uses an absolute self-import; "
                f"use a package-relative import: {archive_name}:{node.lineno}"
            )


def _blocked_reason(path: PurePosixPath) -> str | None:
    lowered_parts = tuple(part.casefold() for part in path.parts)
    if any(part in BLOCKED_PARTS for part in lowered_parts):
        return "blocked directory"
    if any("backup" in part for part in lowered_parts):
        return "backup path"

    name = lowered_parts[-1]
    if name in BLOCKED_FILENAMES:
        return "blocked filename"
    if name.startswith(".env."):
        return "environment file"
    if any(name.endswith(suffix) for suffix in BLOCKED_SUFFIXES):
        return "blocked file type"
    return None


def _is_non_runtime_file(relative_path: Path) -> bool:
    name = relative_path.name.casefold()
    if name in NON_RUNTIME_FILENAMES:
        return True
    if name == "readme" or name.startswith("readme."):
        return True
    return name == "license" or name.startswith("license.")


def _collect_runtime_files(source_directory: Path) -> list[tuple[Path, str]]:
    runtime_files: list[tuple[Path, str]] = []
    # Native Windows Path ordering folds case, unlike POSIX ordering.
    for candidate in sorted(source_directory.rglob("*"), key=lambda path: path.parts):
        relative_path = candidate.relative_to(source_directory)
        archive_name = relative_path.as_posix()
        archive_path = PurePosixPath(archive_name)

        if _blocked_reason(archive_path) is not None:
            continue
        if candidate.is_symlink():
            raise BuildError(f"Symlinks are not allowed: {relative_path}")
        if candidate.is_dir():
            continue
        if not candidate.is_file():
            raise BuildError(f"Unsupported filesystem entry: {relative_path}")
        if _is_non_runtime_file(relative_path):
            continue
        if candidate.suffix.casefold() not in ALLOWED_RUNTIME_SUFFIXES:
            raise BuildError(
                f"Unclassified file type; explicitly include or exclude it: "
                f"{relative_path}"
            )

        runtime_files.append((candidate, archive_name))

    if not runtime_files:
        raise BuildError("No runtime files were found to package.")
    return runtime_files


def _archive_member(name: str) -> zipfile.ZipInfo:
    info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
    info.create_system = 3  # Unix, matching the regular-file mode below on every host.
    info.external_attr = 0o100644 << 16
    return info


def _member_bytes(source_path: Path, archive_name: str) -> bytes:
    content = source_path.read_bytes()
    member = PurePosixPath(archive_name)
    if member.suffix.casefold() in TEXT_RUNTIME_SUFFIXES or member.name in {"LICENSE", "mcp-requirements.txt"}:
        return content.replace(b"\r\n", b"\n").replace(b"\r", b"\n")
    return content


def _write_archive(
    archive_path: Path,
    runtime_files: list[tuple[Path, str]],
) -> None:
    with zipfile.ZipFile(
        archive_path,
        mode="w",
        compression=zipfile.ZIP_DEFLATED,
        compresslevel=9,
    ) as archive:
        for source_path, archive_name in runtime_files:
            info = _archive_member(archive_name)
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, _member_bytes(source_path, archive_name))


def _validate_archive(archive_path: Path, expected_names: set[str]) -> int:
    with zipfile.ZipFile(archive_path, mode="r") as archive:
        bad_member = archive.testzip()
        if bad_member is not None:
            raise BuildError(f"Corrupt archive member: {bad_member}")

        names = archive.namelist()
        if len(names) != len(set(names)):
            raise BuildError("The archive contains duplicate paths.")

        for name in names:
            if "\\" in name:
                raise BuildError(f"Archive path uses a backslash: {name}")
            member_path = PurePosixPath(name)
            if member_path.is_absolute() or ".." in member_path.parts:
                raise BuildError(f"Unsafe archive path: {name}")
            reason = _blocked_reason(member_path)
            if reason is not None:
                raise BuildError(f"Forbidden archive member ({reason}): {name}")

            content = archive.read(name)
            for label, pattern in SECRET_PATTERNS.items():
                if pattern.search(content):
                    raise BuildError(f"Possible {label} found in archive member: {name}")
            if member_path.suffix.casefold() == ".py":
                _validate_python_member(name, content)

        actual_names = set(names)
        if actual_names != expected_names:
            missing = sorted(expected_names - actual_names)
            unexpected = sorted(actual_names - expected_names)
            raise BuildError(
                f"Archive contents differ from the build plan; "
                f"missing={missing}, unexpected={unexpected}"
            )

        missing_required = sorted(REQUIRED_ARCHIVE_FILES - actual_names)
        if missing_required:
            raise BuildError(f"Required add-on files are missing: {missing_required}")
        return len(names)


BUILD_PIN = Path("dist") / "runtime-source.json"


def _runtime_digest(archive: zipfile.ZipFile) -> str:
    """Fingerprint all normalized runtime bytes, excluding the marker itself."""
    hasher = hashlib.sha256()
    for name in sorted(archive.namelist()):
        if name != "build_info.json":
            hasher.update(name.encode("utf-8") + b"\0")
            hasher.update(hashlib.sha256(archive.read(name)).digest())
    return hasher.hexdigest()


def _build_info(archive, freeze=False):
    digest = _runtime_digest(archive)
    info = {"runtime_sha256": digest, "state": "development", "commit": None}
    if freeze:
        # Compare bytes against the commit, including any extra ignored runtime files.
        commit = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
        files = subprocess.check_output(
            ["git", "ls-tree", "-r", "-z", commit, "--", SOURCE_DIRECTORY])
        blobs = {}
        for entry in files.split(b"\0"):
            if entry:
                metadata, name = entry.split(b"\t", 1)
                blobs[name.split(b"/", 1)[1].decode()] = metadata.split()[2].decode()
        if subprocess.check_output(["git", "diff", "--name-only", commit, "--", SOURCE_DIRECTORY]):
            raise BuildError("Commit add-on changes before freezing.")
        for name in archive.namelist():
            data = archive.read(name)
            blob = hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()
            if blobs.get(name) != blob:
                raise BuildError(f"Uncommitted or untracked source: {name}")
        info.update(state="committed", commit=commit)
    elif BUILD_PIN.is_file():
        pin = json.loads(BUILD_PIN.read_text(encoding="utf-8"))
        if (pin.get("runtime_sha256") == digest and pin.get("state") == "committed"
                and re.fullmatch("[0-9a-f]{40}", str(pin.get("commit")))):
            info.update(state="committed", commit=pin["commit"])
    return (json.dumps(info, sort_keys=True) + "\n").encode()


def build(*, freeze: bool = False) -> tuple[Path, int, int]:
    repository_root = Path(__file__).resolve().parents[1]
    if Path.cwd().resolve() != repository_root:
        raise BuildError(
            f"Run this script from the repository root: {repository_root}"
        )

    source_directory = repository_root / SOURCE_DIRECTORY
    if not source_directory.is_dir():
        raise BuildError(f"Source directory does not exist: {source_directory}")

    output_path = repository_root / OUTPUT_PATH
    output_path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = output_path.parent / TEMP_OUTPUT_NAME

    if temporary_path.exists():
        temporary_path.unlink()

    runtime_files = _collect_runtime_files(source_directory)
    expected_names = {archive_name for _, archive_name in runtime_files}

    if "build_info.json" in expected_names:
        raise BuildError("The build marker is generated, not a runtime source file.")
    expected_names.add("build_info.json")
    try:
        _write_archive(temporary_path, runtime_files)
        with zipfile.ZipFile(temporary_path, "a") as archive:
            stamp = _archive_member("build_info.json")
            archive.writestr(stamp, _build_info(archive, freeze))
        file_count = _validate_archive(temporary_path, expected_names)
        with zipfile.ZipFile(temporary_path) as archive:
            marker = archive.read("build_info.json")
            if json.loads(marker)["runtime_sha256"] != _runtime_digest(archive):
                raise BuildError("Runtime fingerprint mismatch")
            if freeze:
                BUILD_PIN.write_bytes(marker)
        temporary_path.replace(output_path)
    finally:
        if temporary_path.exists():
            temporary_path.unlink()

    size_bytes = output_path.stat().st_size
    return output_path.relative_to(repository_root), file_count, size_bytes


def _validate_skill_header(name: str, data: bytes) -> str:
    # Our five headers use single-line YAML scalars. Require a complete header,
    # a name matching the directory, and one version across the bundle.
    lines = data.decode("utf-8").splitlines()
    if not lines or lines[0] != "---" or "---" not in lines[1:]:
        raise BuildError(f"Incomplete Skill header: {name}")
    end = lines.index("---", 1)
    header = lines[1:end]
    if (f"name: {name.split('/')[0]}" not in header or not any(
            line.startswith("description: ") and line[13:].strip() for line in header)
            or not any(line.strip() for line in lines[end + 1:])):
        raise BuildError(f"Missing Skill metadata or body: {name}")
    versions = re.findall(r'^  version: "([0-9]+\.[0-9]+\.[0-9]+(?:-dev\.[0-9]+)?)"$',
                          "\n".join(header), re.MULTILINE)
    if len(versions) != 1:
        raise BuildError(f"Missing Skill version: {name}")
    return versions[0]


def _collect_skill_files(root: Path) -> list[tuple[Path, str]]:
    """Explicit allowlist. Do not traverse client settings or locally installed skills."""
    names = ["ankiforge", "ankiforge-concept", "ankiforge-formula", "ankiforge-language", "ankiforge-visual"]
    files = [(root / "skills" / name / "SKILL.md", f"{name}/SKILL.md") for name in names]
    files += [(root / "LICENSE", f"{name}/LICENSE") for name in names]
    for guide in ("projects.md", "notes.md", "revision.md", "variation.md"):
        ref = f"ankiforge/references/{guide}"
        files.append((root / "skills" / ref, ref))
    for script in ("forge.py", "forge_mcp.py", "mcp-requirements.txt"):
        client = f"ankiforge/scripts/{script}"
        files.append((root / "skills" / client, client))
    for path, name in files:
        if path.is_symlink() or not path.resolve().is_relative_to(root):
            raise BuildError(f"Unsafe skill path: {name}")
        data = path.read_bytes()
        if any(pattern.search(data) for pattern in SECRET_PATTERNS.values()):
            raise BuildError(f"Possible credential in skill: {name}")
    return files


def build_skills() -> Path:
    root = Path(__file__).resolve().parents[1]
    files = _collect_skill_files(root)
    dest = root / SKILLS_PATH
    temp = dest.with_suffix(".zip.tmp")
    try:
        _write_archive(temp, files)
        with zipfile.ZipFile(temp) as archive:
            if archive.testzip() or archive.namelist() != [name for _, name in files]:
                raise BuildError("Invalid skill bundle")
            versions = {_validate_skill_header(name, archive.read(name))
                        for _, name in files if name.endswith("/SKILL.md")}
            if len(versions) != 1:
                raise BuildError("Mixed Skill versions")
            for _, name in files:
                if name.endswith(".py"):
                    _validate_python_member(name, archive.read(name))
                if name.endswith(".md"):
                    # Verify references as shipped, including cross-Skill relative links.
                    for link in re.findall(r"\]\(([^)\s]+)\)", archive.read(name).decode("utf-8")):
                        if link.startswith(("https://", "#")):
                            continue
                        ref = posixpath.join(posixpath.dirname(name), link.split("#")[0])
                        if posixpath.normpath(ref) not in archive.namelist():
                            raise BuildError(f"Broken bundled reference: {name} -> {link}")
        temp.replace(dest)
    finally:
        temp.unlink(missing_ok=True)
    return dest.relative_to(root)


def _checksums() -> bytes:
    return "".join(
        f"{hashlib.sha256(path.read_bytes()).hexdigest()}  {path.name}\n"
        for path in (OUTPUT_PATH, SKILLS_PATH, BUILD_PIN)
    ).encode("ascii")


def verify_distribution() -> None:
    """Read-only verification, including from a GitHub source ZIP without .git."""
    root = Path(__file__).resolve().parents[1]
    if Path.cwd().resolve() != root:
        raise BuildError("Run this check from the repository root.")
    if CHECKSUM_PATH.read_bytes() != _checksums():
        raise BuildError("Distribution checksum mismatch")
    runtime = _collect_runtime_files(root / SOURCE_DIRECTORY)
    _validate_archive(OUTPUT_PATH, {name for _, name in runtime} | {"build_info.json"})
    for path, files in ((OUTPUT_PATH, runtime), (SKILLS_PATH, _collect_skill_files(root))):
        with zipfile.ZipFile(path) as archive:
            names = [name for _, name in files]
            if path == OUTPUT_PATH:
                names.append("build_info.json")
                marker = _build_info(archive)
                if (json.loads(marker)["state"] != "committed" or marker != BUILD_PIN.read_bytes()
                        or marker != archive.read("build_info.json")):
                    raise BuildError("Add-on build marker does not match the committed runtime")
            if archive.namelist() != names:
                raise BuildError(f"Unexpected file list in {path}")
            for source, name in files:
                if archive.read(name) != _member_bytes(source, name):
                    raise BuildError(f"Source differs from {path.name} in {name}")


def main() -> int:
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--freeze", action="store_true", help="Pin a committed add-on for reproducible builds")
    mode.add_argument("--check", action="store_true", help="Verify source, packages and checksums without writing files")
    args = parser.parse_args()
    try:
        if args.check:
            verify_distribution()
            print("Verified add-on and Skills against source, build marker and SHA-256 checksums.")
            return 0
        output_path, file_count, size_bytes = build(freeze=args.freeze)
        skills = build_skills()
        if args.freeze:
            CHECKSUM_PATH.write_bytes(_checksums())
    except (BuildError, OSError, ValueError, zipfile.BadZipFile) as error:
        print(f"Build failed: {error}", file=sys.stderr)
        return 1

    print(f"Built: {output_path.as_posix()}")
    print(f"Files: {file_count}")
    print(f"Size: {size_bytes} bytes")
    print(f"Skills: {skills.as_posix()}")
    print("Validation: passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
