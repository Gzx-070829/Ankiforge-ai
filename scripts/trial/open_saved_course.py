"""A separate opt-in Windows course. No regular Anki path is accepted.

The interactive launcher never deletes the course. Smoke tests are always sent
to a new TemporaryDirectory, with a separate Python and Anki for each visit.
"""
from __future__ import annotations

import contextlib
import hashlib
import json
import multiprocessing
import os
from pathlib import Path
import sys
import tempfile
import traceback
from typing import NamedTuple
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import open_sample_lesson as brief
import course_questions as night


FOLDER = "AnkiForge-Night-0261"
PROFILE = "明天继续这门课"
TITLE = "AnkiForge AI  ·  明天继续这门课  ·  独立保留  ·  本机出题"
FLAG = "overnight-0261.json"


class Space(NamedTuple):
    folder: str
    profile: str
    flag: str
    format: str


COURSE = Space(FOLDER, PROFILE, FLAG, "AnkiForge-0261-overnight-1")


def fixed_root(space=COURSE):
    local = Path(os.environ["LOCALAPPDATA"])
    if not local.is_absolute() or str(local).startswith("\\\\") or local.resolve(strict=True) != local:
        raise ValueError("请使用本机的 LocalAppData，暂不支持重定向目录。")
    return local / space.folder


def consent(root):
    import ctypes
    message = ("创建一门独立的信号与系统练习课？\n\n"
               "只让随包的本机出题器读取本课启用的问法。不连接模型，不同步。\n\n"
               "关闭后会保留草稿、方法与本课学习库，直到你手动删除这个文件夹。\n\n" + str(root))
    return ctypes.windll.user32.MessageBoxW(None, message, TITLE, 0x4 | 0x20 | 0x100 | 0x10000) == 6


def plain(path):
    import stat
    if path.is_symlink() or path.is_junction() or path.resolve() != path:
        return False
    if path.exists():
        info = path.lstat()
        if getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            return False
        if path.is_file() and info.st_nlink != 1:
            return False
    return True


@contextlib.contextmanager
def lease(root, *, allow_create=False, space=COURSE):
    """A one-byte lock survives no process. Never reuse an unknown directory."""
    import msvcrt
    if not plain(root) or root.name != space.folder:
        raise ValueError("保存位置已变化，未打开。")
    first = not root.exists()
    if first:
        if not allow_create:
            raise ValueError("目录已变化，请重新打开并核对是否创建课程。")
        root.mkdir(mode=0o700)
    elif (not root.is_dir() or not plain(root/space.flag) or not (root/space.flag).is_file()
          or not plain(root/"active.lock") or not (root/"active.lock").is_file()):
        raise ValueError("此目录不是完整的隔离课程，未打开或覆盖。请先备份并另存该目录。")
    with (root/"active.lock").open("x+b" if first else "r+b") as lock:
        if first:
            lock.write(b"1")
            lock.flush()
        lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as error:
            raise ValueError("这门课已经打开。请回到原窗口。") from error
        try:
            yield first
        finally:
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)


def validate(root, args, space=COURSE):
    """Fail before importing aqt if the install or collection was substituted."""
    if not all(plain(p) for p in (root, root/space.flag, root/"profile", root/"profile"/space.profile)):
        raise ValueError("隔离课程目录已变化，未打开。")
    data = json.loads((root/space.flag).read_bytes())
    if (data.get("format") != space.format or data.get("location") != str(root)
            or data.get("addon") != args.addon_sha.lower() or data.get("skills") != args.skills_sha.lower()
            or not isinstance(data.get("deck"), int) or not isinstance(data.get("model"), int)
            or not isinstance(data.get("course"), str)):
        raise ValueError("隔离课程标记或软件版本不同。请保留原目录并用创建它的体验包打开。")
    base = root/"profile"
    # Walk top down. Do not follow an unexpected junction into another tree.
    for folder, dirs, files in os.walk(base, topdown=True, onerror=fail_walk):
        if any(not plain(Path(folder)/name) for name in dirs+files):
            raise ValueError("隔离课中出现了链接，已停止打开。")
    for path in (base/"prefs21.db", base/space.profile/"collection.anki2", base/space.profile/"ankiforge-review.sqlite3"):
        if not path.is_file() or path.stat().st_size < 100:
            raise ValueError("缺少上次的学习库或草稿。为保留原数据，没有新建覆盖。")
    addons, folder = base/"addons21", base/"addons21"/"ankiforge_ai"
    if any(p.is_dir() and p != folder for p in addons.iterdir()):
        raise ValueError("独立练习只加载随包插件。发现其他插件，已停止打开。")
    with zipfile.ZipFile(args.package) as bundle:
        names = set(bundle.namelist()) - {"manifest.json"}
        if any((folder/name).read_bytes() != bundle.read(name) for name in names):
            raise ValueError("上次安装的插件已变化，未打开。")
        for path in addons.rglob("*"):
            if path.is_file() and path.suffix.lower() in (".py", ".pyc", ".pyd", ".pyw", ".dll", ".pth"):
                if not path.is_relative_to(folder) or path.relative_to(folder).as_posix() not in names:
                    raise ValueError("隔离课内有额外的插件文件，已停止打开。")
    return data


def fail_walk(error):
    raise error


class SavedCourse(brief.Offline):
    space = COURSE
    profile_name, title_text = PROFILE, TITLE

    def begin(self, first, data):
        from ankiforge_ai.agent import templates
        from ankiforge_ai.ui import studio_appearance
        import course_window
        if first:
            def seed(col):
                assert not col.note_count() and not col.card_count()
                deck = col.decks.id(night.COURSE)
                col.decks.select(deck)
                return deck, templates.create_basic(col, study=True, study_version=8)["id"]
            deck, model = self.query(seed)
            course = self.service(lambda s: night.init(s, deck))
            data = dict(location=str(self.base.parent), format=self.space.format,
                        deck=deck, model=model, course=course, addon=self.args.addon_sha.lower(),
                        skills=self.args.skills_sha.lower())
            assert studio_appearance.change(self.mw, mode="light", hero="moon")
        # A deleted course never transfers to another profile by title. Only a
        # confirmed repair, stored with this lesson's SQLite journal, follows it.
        self.meta = data if first else self.service(lambda s: night.routed(s, data))
        course_window.install(self)
        task = self.service(lambda s: night.create(s, self.meta) if first else night.repeat(s, self.meta))
        if first:
            with (self.base.parent/FLAG).open("x", encoding="utf8") as output:
                json.dump(data, output, ensure_ascii=False)
        self.mw.reset()
        w = self.home()
        self.wait(lambda: w.learning.loaded and not w.learning.busy, "课程")
        if task and first:
            self.controller.present(task)
        self.report.update(visit="first" if first else "return", fixed_replay=False,
                           engine="local arithmetic", has_resume=bool(task), armed=False)
        return w, task


    def visit(self, number, window, task):
        from check_saved_course import visit
        visit(self, number, window, task)


def child(args, marker, root, scratch, first, number, runner_class):
    space = runner_class.space
    base = root/"profile"
    data = None
    if first:
        base.mkdir()
    else:
        data = validate(root, args, space)
    brief.isolate_process(args, base, scratch)
    status = {"result": "starting"}
    log = args.out / f"visit-{number}" if args.smoke else None
    if log:
        log.mkdir()
    runner = runner_class(base, log, status, args)
    try:
        if first:
            bundle = args.package.read_bytes()
            if hashlib.sha256(bundle).hexdigest() != args.addon_sha.lower():
                raise ValueError("插件已变化，停止安装。")
            path = base/"starter.ankiaddon"
            path.write_bytes(bundle)
            brief.install(path, base, profile=space.profile)
        runner.start_isolated(marker)
        w, task = runner.begin(first, data)
        if args.smoke:
            runner.visit(number, w, task)
            runner.wait(lambda: not runner.mw.col, "正常关闭")
        else:
            print("关闭独立 Anki 后，课程仍保留在\n" + str(root), flush=True)
            if runner.app.exec():
                raise RuntimeError("隔离课程异常退出。请保留原目录再试。")
        status.update(result="closed")
    except Exception:
        status.update(result="failed")
        if log:
            (log/"failure.txt").write_text(traceback.format_exc(), encoding="utf8")
        if (getattr(runner, "mw", None) is not None and runner.mw.col and
                Path(runner.mw.col.path).resolve() == base/space.profile/"collection.anki2"):
            runner.mw.close()
            runner.wait(lambda: not runner.mw.col, "关闭本次课程", timeout=20)
        raise
    finally:
        runner.pool.shutdown()
        if log:
            (log/"report.json").write_text(json.dumps(status, indent=2, ensure_ascii=False), encoding="utf8")


def retained_root(args, space=COURSE):
    if not args.interactive:
        return None
    root = fixed_root(space)
    if not plain(root):
        raise ValueError("保存位置已变化，未打开。")
    if root.exists():
        brief.begin_opening(args)
    return root


def launch(args, marker, root, number=0, *, allow_create=False, runner_class=SavedCourse):
    brief.begin_opening(args)
    with lease(root, allow_create=allow_create, space=runner_class.space) as first:
        if not first:
            validate(root, args, runner_class.space)
        with tempfile.TemporaryDirectory(prefix="forge-course-tmp-") as scratch:
            proc = multiprocessing.get_context("spawn").Process(
                target=child, args=(args, marker, root, Path(scratch).resolve(), first, number, runner_class))
            proc.start()
            try:
                proc.join()
            except BaseException:
                if proc.is_alive():
                    proc.terminate()
                proc.join()
                raise
        if proc.exitcode:
            raise RuntimeError("本次打开未完成，请保留隔离目录和上次数据。\n" + str(root))
        validate(root, args, runner_class.space)


def main():
    args = brief.parse_args()
    brief.announce(args, '明天继续这门课。经同意保留课程，本机出题，未连接助手。')
    try:
        root = retained_root(args)
        marker = brief.verify_bundle(args)
        brief.check_runtime()
        if args.native_window or args.interactive:
            brief.ensure_closed()
        if args.smoke:
            args.out.mkdir(parents=True, exist_ok=False)
            with tempfile.TemporaryDirectory(prefix="forge-night-test-") as tmp:
                root = Path(tmp).resolve()/FOLDER
                for number in range(1, 4):
                    launch(args, marker, root, number, allow_create=number == 1)
                from check_saved_course import guards
                guards(root, args)
            assert not Path(tmp).exists()
            (args.out/"report.json").write_text(json.dumps(dict(
                result="pass", temporary_profile_removed=True, three_processes=True,
                guard_checks=True, real_elapsed_night=False, human=False, model_calls=0,
                package_sha256=args.addon_sha.lower(), skills_sha256=args.skills_sha.lower()), indent=2), encoding="utf8")
        else:
            create = not root.exists()
            if create and not consent(root):
                print("未创建隔离课程。")
                return 0
            launch(args, marker, root, allow_create=create)
        return 0
    except Exception as exc:
        if args.smoke:
            raise
        brief.finish_opening(args)
        print("未能打开隔离课。" + str(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
