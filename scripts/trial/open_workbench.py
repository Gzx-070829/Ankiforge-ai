"""Dedicated Windows test profile. Does not start an assistant or grant access."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path, PurePosixPath
import sys
import tempfile
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import open_saved_course as retained

brief = retained.brief
SPACE = retained.Space("AnkiForge-Lab-0261", "独立体验 0.26.1", "lab-0261.json", "AnkiForge-0261-lab-1")
TITLE = "AnkiForge AI  ·  独立体验 0.26.1  ·  本机独立库"


def consent(root):
    import ctypes
    message = ("创建独立的本机学习库？\n\n主入口和 03 共用这里的课程、草稿与卡片，"
               "保留到手动删除。助手连接默认关闭，不同步。\n\n" + str(root))
    return ctypes.windll.user32.MessageBoxW(None, message, TITLE, 0x4 | 0x20 | 0x100 | 0x10000) == 6


def client(args):
    """Materialize verified tools in this run's private scratch folder only."""
    import io
    folder = Path(tempfile.gettempdir()).resolve()
    if not folder.name.startswith("forge-course-tmp-"):
        raise ValueError("缺少本次工具的临时目录。")
    raw = args.skills.read_bytes()
    if hashlib.sha256(raw).hexdigest() != args.skills_sha.lower():
        raise ValueError("Skills 已变化。请重新解压完整体验包。")
    with zipfile.ZipFile(io.BytesIO(raw)) as source:
        for member in source.infolist():
            if member.is_dir():
                continue
            path = PurePosixPath(member.filename)
            if (path.is_absolute() or ".." in path.parts or "\\" in member.filename
                    or ":" in member.filename or not path.parts[0].startswith("ankiforge")):
                raise ValueError("Skills 路径不符合预期。")
            dest = folder / path
            dest.parent.mkdir(parents=True, exist_ok=True)
            with dest.open("xb") as file:
                file.write(source.read(member))
    return folder / "ankiforge" / "scripts" / "forge.py", folder / "connection" / "link.json"


class Lab(brief.Offline):
    profile_name, title_text, space = SPACE.profile, TITLE, SPACE

    def begin(self, first, data):
        from ankiforge_ai.agent import templates
        from ankiforge_ai.ui import studio_appearance
        self.cli, self.link = client(self.args)
        self.controller.link = self.link
        self.controller.isolated_cli = self.cli
        if first:
            def seed(col):
                assert not col.note_count() and not col.card_count()
                deck = col.decks.id("我的练习")
                col.decks.select(deck)
                return deck, templates.create_basic(col, study=True, study_version=8)["id"]
            deck, model = self.query(seed)
            data = dict(location=str(self.base.parent), format=SPACE.format, deck=deck,
                        model=model, course="", addon=self.args.addon_sha.lower(),
                        skills=self.args.skills_sha.lower())
            assert studio_appearance.change(self.mw, mode="light", hero="pine")
        self.meta = data
        self.controller.practice_model = data["model"]
        self.service(lambda s: s.workspace())
        if first:
            with (self.base.parent / SPACE.flag).open("x", encoding="utf8") as f:
                json.dump(data, f, ensure_ascii=False)
        self.mw.reset()
        w = self.home()
        w.setWindowTitle(self.title_text)
        w.windowTitleChanged.connect(lambda title: w.setWindowTitle(self.title_text)
                                     if title != self.title_text else None)
        self.wait(lambda: w.learning.loaded and not w.learning.busy, "独立学习库")
        assert not self.controller.bridge and not self.controller.allowed_deck and not self.link.exists()
        self.report.update(visit="first" if first else "return", access_at_start=False,
                           external_model=False, automated_check=self.args.smoke)
        return w, None

    def visit(self, number, window, dialog):
        from check_workbench import visit
        visit(self, number, window, dialog)


def main():
    args = brief.parse_args()
    brief.announce(args, '正在打开独立工作台…')
    try:
        root = retained.retained_root(args, SPACE)
        marker = brief.verify_bundle(args)
        brief.check_runtime()
        if args.native_window or args.interactive:
            brief.ensure_closed()
        if args.smoke:
            args.out.mkdir(parents=True, exist_ok=False)
            with tempfile.TemporaryDirectory(prefix="forge-lab-test-") as tmp:
                root = Path(tmp).resolve() / SPACE.folder
                for n in (1, 2):
                    retained.launch(args, marker, root, n, allow_create=n == 1, runner_class=Lab)
            assert not Path(tmp).exists()
            (args.out / "report.json").write_text(json.dumps(dict(
                result="pass", temporary_profile_removed=True, processes=2,
                real_elapsed_night=False, human=False, model_calls=0, packaged_cli=True,
                package_sha256=args.addon_sha.lower(), skills_sha256=args.skills_sha.lower()), indent=2), encoding="utf8")
        else:
            create = not root.exists()
            if create and not consent(root):
                print("已取消，没有创建学习库。")
                return 0
            retained.launch(args, marker, root, allow_create=create, runner_class=Lab)
        return 0
    except Exception as exc:
        if args.smoke:
            raise
        brief.finish_opening(args)
        print("未能打开独立学习库。" + str(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
