"""Install a local add-on and drive a fresh, temporary Anki desktop."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import time
from types import SimpleNamespace
import zipfile

ROOT = Path(__file__).resolve().parents[2]
PROFILE = "ForgeDesktopTest"
TASK = "desktop_formula"
ANSWER = r"路程 \(s=vt\)，单位是米。"


def install(package, base, *, profile=PROFILE):
    from anki.lang import set_lang
    from aqt.addons import AddonManager, InstallOk
    from aqt.profiles import ProfileManager
    set_lang("zh_CN")
    pm = ProfileManager(base)
    pm.setupMeta()
    pm.setLang("zh_CN")
    pm.create(profile)
    if profile == PROFILE:
        pm.create("OtherTest")
    pm.load(profile)
    pm.set_update_check(False)
    pm.set_check_for_addon_updates(False)
    pm.save()
    manager = AddonManager.__new__(AddonManager)
    manager.mw = SimpleNamespace(pm=pm)
    assert Path(manager.addonsFolder()).resolve() == base / "addons21"
    res = manager.install(str(package))
    assert isinstance(res, InstallOk) and res.compatible, res
    pm.db.close()


def verify(package, base, report):
    folder = base / "addons21" / "ankiforge_ai"
    with zipfile.ZipFile(package) as z:
        payload = hashlib.sha256()
        for name in sorted(z.namelist()):
            data = z.read(name)
            if name != "manifest.json":  # consumed by AddonManager
                assert data == (folder / name).read_bytes(), name
            if name != "build_info.json":
                payload.update(name.encode() + b"\0" + hashlib.sha256(data).digest())
        marker = json.loads(z.read("build_info.json"))
        assert marker["runtime_sha256"] == payload.hexdigest()
        report.update(package_sha256=hashlib.sha256(package.read_bytes()).hexdigest(),
                      build=marker, files=len(z.namelist()), installed=True)
    modules = [k for k in sys.modules if k == "ankiforge_ai" or k.startswith("ankiforge_ai.")]
    for name in modules:
        assert Path(sys.modules[name].__file__).resolve().is_relative_to(folder), name
    assert "ankiforge_ai.ui.agent_controller" in modules and "ankiforge_ai.agent.service" in modules
    report["loaded_modules"] = len(modules)


class Desktop:
    def __init__(self, base, out, report, args):
        self.base, self.out, self.report, self.args = base, out, report, args
        self.link = base / "test-link.json"
        self.pool = ThreadPoolExecutor(max_workers=5)
        self.session = None

    def wait(self, condition, label, timeout=25):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            self.app.processEvents()
            value = condition()
            if value:
                return value
            time.sleep(0.015)
        raise TimeoutError(label + " · " + repr(
            [(type(w).__name__, w.windowTitle()[:100]) for w in
             self.app.topLevelWidgets() if w.isVisible()]))

    def query(self, func):
        from aqt.operations import QueryOp
        data, errors = [], []
        QueryOp(parent=self.mw, op=func, success=data.append).failure(errors.append).run_in_background()
        self.wait(lambda: data or errors, "query")
        if errors:
            raise errors[0]
        return data[0]

    def wire(self, request):
        script = getattr(self, "cli", ROOT / "skills" / "ankiforge" / "scripts" / "forge.py")
        argv = [sys.executable, "-B", "-s", str(script), "--link", str(self.link)]
        if hasattr(self, "images"):
            argv += ["--images", str(self.images)]
        result = subprocess.run(argv,
                                capture_output=True, input=json.dumps(request).encode(), timeout=22)
        return json.loads(result.stdout)

    def send(self, op, **data):
        if op != "capabilities":
            data.update(session=self.session)
        future = self.pool.submit(self.wire, dict(data, op=op))
        self.wait(future.done, op)
        reply = future.result()
        assert "error" not in reply, reply
        return reply

    def settle(self, duration=0.7):
        until = time.monotonic() + duration
        self.wait(lambda: time.monotonic() >= until, "screen repaint")

    def capture(self, widget, name):
        self.settle()
        assert widget.grab().save(str(self.out / (name + ".png")))

    def ready(self, d):
        self.wait(lambda: d._error or d._ready, "preview")
        assert not d._error, d._error
        if d.mode != "keep":
            assert not d.approve.isEnabled()

    def review_ready(self, d, *, actual=False):
        self.ready(d)
        d.set_mode("review")
        self.ready(d)
        if actual:
            d.tabs.setCurrentIndex(0)
            if not d.actual.isChecked():
                d.actual.click()
            self.wait(lambda: d.actual.isChecked() and d._ready, "actual card faces")
