"""Install the two trusted archives under AnkiWeb's numeric package ID.

Use -IB and a Python interpreter with a matching aqt. The optional --packages
directory is for Anki's bundled modules. No user profile or connection is read.
The previous build comes from the public 0.16 source tree, not a user backup.
"""
from __future__ import annotations

import argparse
from hashlib import sha256
from importlib import import_module
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile
import time
from types import SimpleNamespace
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[2]
ADDON_ID = "1227582295"
PROFILE = "UpgradeTest"
PREVIOUS_SHA = "e124c990e64f7eb42680c031d8ba6d13131faf75761c362ad62a5ec593f4da7a"
sys.path.insert(0, str(ROOT / "scripts" / "trial"))
from anki_desktop import Desktop
from open_sample_lesson import ensure_closed, local_only


def study_one(runner, window, controller, previous):
    """Exercise a normal draft, confirmation and undo in the verified test base."""
    assert Path(runner.mw.col.path).resolve() == runner.base / PROFILE / "collection.anki2"
    assert runner.base.name.startswith("forge-upgrade-")
    assert runner.app.platformName() == "offscreen" and controller.bridge is None
    runner.wait(lambda: window.learning.loaded and not window.learning.busy, "course options")
    target = import_module(ADDON_ID + ".agent.collection").Target
    editor = import_module(ADDON_ID + ".ui.write_one").WriteOne
    caps = runner.query(lambda col: target(col).capabilities())
    dialog = editor(window.learning, caps, window.learning.source.toPlainText())
    dialog.show()
    dialog.front_input.setPlainText("采样频率为 200 Hz，相邻采样点相隔多久？")
    dialog.back_input.setPlainText("5 ms。\n每秒均匀采样 200 次，一个间隔是 1/200 秒，即 5 毫秒。")
    runner.wait(dialog.done_btn.isEnabled, "write a card")
    dialog.done_btn.click()
    review = runner.wait(lambda: next(iter(controller.windows.values()), None), "draft review")
    runner.ready(review)
    runner.wait(lambda: review.mode == "trial" and review.trial.advance.isEnabled(), "trial")
    assert not review.approve.isEnabled()
    runner.capture(review, "question")
    review.trial.advance.click()
    runner.wait(lambda: review.progress.back and review.trial.advance.isEnabled(), "flip")
    runner.capture(review, "answer")
    review.trial.advance.click()
    runner.wait(lambda: review.mode == "keep" and review.approve.isVisible()
                and review.approve.isEnabled(), "review selection")
    assert review.panel.summary.values["cards"] == 1
    assert runner.query(snapshot) == previous
    runner.capture(review, "selection")
    review.approve.click()
    runner.wait(lambda: review.receipt and review._ready and review.task["state"] == "done", "receipt")
    written = runner.query(snapshot)
    assert len(written[0]) == len(written[1]) == 2 and written[2] == 0
    assert any("5 ms" in fields for _, fields in written[0])
    review.close()
    runner.wait(lambda: not controller.windows, "close temporary review")
    runner.mw.onUndo()
    runner.wait(lambda: runner.query(snapshot) == previous, "Anki undo")
    return True


def snapshot(col):
    return (col.db.all("select id, flds from notes order by id"),
            col.db.all("select id, nid, did, due, reps, lapses, ivl from cards order by id"),
            col.db.scalar("select count(*) from revlog"))


def seed_original(base):
    from anki.collection import Collection

    folder = base / PROFILE
    folder.mkdir(exist_ok=True)
    path = folder / "collection.anki2"
    assert not path.exists() and path.resolve().is_relative_to(base)
    col = Collection(str(path))
    try:
        assert col.note_count() == 0
        note = col.new_note(col.models.current())
        note.fields[:2] = ["旧笔记", "保留原内容"]
        col.add_note(note, col.decks.id("示例课"))
        return snapshot(col)
    finally:
        col.close()


def install_archives(base, previous, candidate):
    from anki.lang import set_lang
    from aqt.addons import AddonManager, InstallOk
    from aqt.profiles import ProfileManager

    set_lang("zh_CN")
    pm = ProfileManager(str(base))
    pm.setupMeta()
    pm.setLang("zh_CN")
    pm.create(PROFILE)
    pm.load(PROFILE)
    for setter in ("set_update_check", "set_check_for_addon_updates"):
        if hasattr(pm, setter):
            getattr(pm, setter)(False)
    if hasattr(pm, "set_last_addon_update_check"):
        pm.set_last_addon_update_check(int(time.time()))
    pm.save()

    manager = AddonManager.__new__(AddonManager)
    manager.mw = SimpleNamespace(pm=pm)
    folder = base / "addons21" / ADDON_ID
    assert Path(manager.addonsFolder()).resolve() == folder.parent
    sentinel = folder / "user_files" / "synthetic.txt"
    for archive in (previous, candidate):
        with ZipFile(archive) as package:
            manifest = json.loads(package.read("manifest.json"))
            assert manifest["package"] == "ankiforge_ai" and not package.testzip()
            result = manager.install(str(archive), manifest={"package": ADDON_ID})
            assert isinstance(result, InstallOk) and result.compatible, result
            for member in package.namelist():
                assert (folder / member).read_bytes() == package.read(member), member
        if archive == previous:
            sentinel.parent.mkdir(exist_ok=True)
            sentinel.write_bytes(b"preserve")
            previous_rows = seed_original(base)
        else:
            assert sentinel.read_bytes() == b"preserve"
    assert not (folder.parent / "ankiforge_ai").exists()
    pm.db.close()
    return manifest["version"], previous_rows


def exercise(base, args):
    import aqt
    from aqt import update
    # Older Anki releases lack a preference for disabling application updates.
    update.check_for_update = lambda *a, **kw: None
    aqt.AnkiApp.KEY = "ForgeUpgrade-" + secrets.token_hex(12)
    version, old_rows = install_archives(base, args.previous, args.package)
    report = {"version": version, "anki": aqt.appVersion, "id": ADDON_ID,
              "addon_sha256": sha256(args.package.read_bytes()).hexdigest()}
    runner = Desktop(base, args.out, report, args)
    try:
        runner.app = aqt._run(["anki", "-b", str(base), "-p", PROFILE, "-l", "zh_CN"], exec=False)
        runner.mw = aqt.mw
        assert runner.app and runner.app.platformName() == "offscreen"
        if sys.platform == "win32":
            # Qt's offscreen backend does not discover Windows fonts automatically.
            from aqt.qt import QFont, QFontDatabase, QFontMetrics
            fonts = Path(os.environ["SystemRoot"]) / "Fonts"
            for name in ("msyh.ttc", "msyhbd.ttc", "segoeui.ttf", "segoeuib.ttf"):
                if (fonts / name).is_file():
                    QFontDatabase.addApplicationFont(str(fonts / name))
            app_font = QFont("Microsoft YaHei", 10)
            runner.app.setFont(app_font)
            if not QFontMetrics(app_font).inFont("课"):
                raise RuntimeError("The test desktop needs a Chinese font.")
        runner.wait(lambda: runner.mw.col and runner.mw.isVisible(), "isolated profile")
        assert Path(runner.mw.col.path).resolve() == base / PROFILE / "collection.anki2"
        assert ADDON_ID in sys.modules and "ankiforge_ai" not in sys.modules
        addon = sys.modules[ADDON_ID]
        assert Path(addon.__file__).parent.resolve() == base / "addons21" / ADDON_ID
        assert addon.__version__ == version
        actions = runner.mw.form.menuTools.actions()
        assert actions.count(addon._menu_action) == actions.count(addon._task_action) == 1
        controller = import_module(ADDON_ID + ".ui.agent_controller").active()
        assert controller.bridge is None and controller.path.parent == base / PROFILE
        assert controller.link.is_relative_to(base) and not controller.link.exists()
        addon._menu_action.trigger()
        window = runner.wait(lambda: addon._dialog_instance, "Tools menu")
        runner.wait(lambda: window.isVisible() and window.learning.isVisible(), "workbench")
        assert addon._open_from_anki() is window
        runner.settle(1)
        runner.capture(window, "workbench")
        window.learning.source.setPlainText("采样频率为 200 Hz。")
        runner.settle(1)
        window.close()
        runner.wait(lambda: addon._dialog_instance is None, "close workbench")
        window = addon._open_from_anki()
        runner.wait(lambda: window.learning.source.toPlainText() == "采样频率为 200 Hz。", "reopen input")
        assert runner.query(snapshot) == old_rows
        study_one(runner, window, controller, old_rows)
        window.close()
        addon._task_action.trigger()
        runner.wait(lambda: controller.manager and controller.manager.isVisible(), "settings")
        runner.capture(controller.manager, "settings")
        controller.manager.close()
        assert not controller.link.exists() and controller.bridge is None
        assert runner.query(snapshot) == old_rows
        runner.mw.close()
        runner.wait(lambda: not runner.mw.col, "profile shutdown")
        report.update(previous="0.16.0", preserved_user_files=True, restored_input=True,
                      menu_actions=2, manual_write=1, native_undo=True, old_note_and_scheduling_preserved=True, agent_enabled=False)
        (args.out / "upgrade.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf8")
        print(json.dumps(report), flush=True)
    finally:
        runner.pool.shutdown()


def worker(args):
    if args.packages:
        sys.path.extend(str(args.packages / sub) for sub in
                        ("", "win32", "win32/lib", "Pythonwin", "pywin32_system32"))
        os.environ["PATH"] = str(args.packages / "pywin32_system32") + os.pathsep + os.environ["PATH"]
    base = Path(os.environ["USERPROFILE"]).resolve()
    assert base == Path.cwd().resolve() and base.name.startswith("forge-upgrade-")
    assert not any(base.iterdir())
    sys.addaudithook(local_only)
    exercise(base, args)


def main():
    if not (__debug__ and sys.flags.isolated and sys.dont_write_bytecode):
        raise SystemExit("Run with -IB and assertions enabled.")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("previous", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--package", type=Path, default=ROOT / "dist/ankiforge_ai.ankiaddon")
    parser.add_argument("--packages", type=Path)
    parser.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if sha256(args.previous.read_bytes()).hexdigest() != PREVIOUS_SHA:
        parser.error("Use the public 0.16.0 .ankiaddon from 1bea886.")
    if args.worker:
        worker(args)
        return
    if sys.platform == "win32":
        ensure_closed()
    args.out.mkdir(parents=True, exist_ok=False)
    command = [sys.executable, "-IB", "-X", "utf8", str(Path(__file__).resolve()),
               str(args.previous.resolve()), str(args.out.resolve()), "--package",
               str(args.package.resolve()), "--worker"]
    if args.packages:
        command.extend(["--packages", str(args.packages.resolve())])
    with tempfile.TemporaryDirectory(prefix="forge-upgrade-") as temp:
        env = dict(os.environ, APPDATA=temp, LOCALAPPDATA=temp, HOME=temp, USERPROFILE=temp,
                   ANKI_API_HOST="127.0.0.1", ANKI_API_PORT="0", QT_QPA_PLATFORM="offscreen",
                   QTWEBENGINE_CHROMIUM_FLAGS="--disable-gpu --disable-background-networking")
        subprocess.run(command, cwd=temp, env=env, check=True, timeout=85)


if __name__ == "__main__":
    main()
