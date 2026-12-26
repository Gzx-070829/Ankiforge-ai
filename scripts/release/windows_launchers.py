"""Build the standalone Windows trial from a fixed, explicit set of inputs."""
from __future__ import annotations

from hashlib import sha256
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[2]
TOOLS = "资料/桌面安装"
START = "01 练一道示例.cmd"
NIGHT = "02 明天继续这门课.cmd"
CHAT = "03 用我和助手讨论的材料.cmd"
MODES = {
    START: ("open_sample_lesson", "lesson"),
    NIGHT: ("open_saved_course", "overnight"),
    CHAT: ("open_workbench", "lab"),
}
RUNTIME_MODULES = (
    "start_desktop", "anki_desktop", "sample_lesson", "course_questions",
    "course_window", "check_workbench", "check_saved_course",
    *(module for module, _ in MODES.values()),
)


class LocalFiles:
    """Read only repository paths. A Windows checkout must package as LF."""

    def __getitem__(self, name: str) -> bytes:
        path = (ROOT / name).resolve(strict=True)
        if not path.is_relative_to(ROOT):
            raise ValueError("Input outside the source tree")
        data = path.read_bytes()
        if name.endswith((".json", ".py", ".command", ".html", ".md", ".txt")):
            return data.replace(b"\r\n", b"\n")
        return data


MAIN = "开始使用 AnkiForge.cmd"
MORE = "其他入口"
GUIDE = MORE + "/离线试答.html"
ENTRIES = {MAIN: CHAT, **{f"{MORE}/{name}": name for name in MODES}}
MAC = "Mac"
PHONE = "iPhone 与 iPad"
SAMPLE = "AnkiForge-Pocket-RC1.apkg"


def batch(entry, addon, skills, digest):
    script, mode = MODES[ENTRIES[entry]]
    home = r"%~dp0.." if entry != MAIN else "%~dp0."
    body = rf'''@echo off
setlocal DisableDelayedExpansion
chcp 65001 >nul
set "AF={home}"
for /f "usebackq skip=@LINES@ tokens=1,* delims=|" %%R in ("%~f0") do set "AF_%%R=%%S"
set "B=%AF%\%AF_DIR%"
if not exist "%B%\run\start_desktop.py" goto missing
if not exist "%B%\run\{script}.py" goto missing
if not exist "%B%\ankiforge_ai.ankiaddon" goto missing
if not exist "%B%\ankiforge-skills.zip" goto missing
set "PY=%ANKIFORGE_PYTHON%"
if defined PY goto runtime
set "PY=%APPDATA%\uv\python\cpython-3.13.5-windows-x86_64-none\python.exe"
if not exist "%PY%" set "PY=%LOCALAPPDATA%\Programs\Python\Python313\python.exe"
if not exist "%PY%" set "PY=%ProgramFiles%\Python313\python.exe"
if not exist "%PY%" (
 for /d %%P in ("%APPDATA%\uv\python\cpython-3.13.*-windows-x86_64-none") do if exist "%%~fP\python.exe" set "PY=%%~fP\python.exe"
)
:runtime
if not exist "%PY%" goto pickpython
"%PY%" -I -B -c "import sys;sys.exit(sys.version_info[:2] != (3,13) or sys.maxsize < 2**32 or sys.implementation.name != 'cpython')"
if not errorlevel 1 goto anki
:pickpython
echo %AF_PY%
if not "%~1"=="" exit /b 2
set "PY="
set /p "PY=%AF_PICK% "
if not defined PY exit /b 0
set "PY=%PY:"=%"
goto runtime
:anki
if not defined ANKIFORGE_ANKI set "ANKIFORGE_ANKI=%ProgramFiles%\Anki"
if not exist "%ANKIFORGE_ANKI%\app_packages\anki-26.11.dist-info\METADATA" goto pickanki
if exist "%ANKIFORGE_ANKI%\app_packages\aqt-26.11.dist-info\METADATA" goto start
:pickanki
echo %AF_APP%
if not "%~1"=="" exit /b 3
set "ANKIFORGE_ANKI="
set /p "ANKIFORGE_ANKI=%AF_PICK% "
if not defined ANKIFORGE_ANKI exit /b 0
set "ANKIFORGE_ANKI=%ANKIFORGE_ANKI:"=%"
goto anki
:start
if /I "%~1"=="--check" goto check
if /I "%~1"=="--native-check" goto check
if not "%~1"=="" exit /b 1
echo %AF_WAIT%
"%PY%" -I -B -X utf8 "%B%\run\start_desktop.py" open {mode} {digest} {addon} {skills}
if errorlevel 1 goto failed
exit /b 0
:check
set "MODE=--smoke"
if /I "%~1"=="--native-check" set "MODE=--smoke --native-window"
"%PY%" -I -B -X utf8 "%B%\run\{script}.py" %MODE% --out "%TEMP%\AnkiForge-check-{mode}-%RANDOM%-%RANDOM%" --package "%B%\ankiforge_ai.ankiaddon" --skills "%B%\ankiforge-skills.zip" --addon-sha {addon} --skills-sha {skills}
exit /b %errorlevel%
:missing
echo %AF_MISSING%
:failed
if "%~1"=="" pause
exit /b 1
'''
    assert body.isascii()
    directory = TOOLS.replace("/", "\\")
    labels = f'''DIR|{directory}
PY|需要 64 位 CPython 3.13。请把本机 python.exe 拖到这里，或填入完整路径。
APP|需要 Windows Anki 26.11。请拖入含 app_packages 的安装文件夹，或填入该文件夹路径。
PICK|按回车重试，留空退出。
WAIT|正在打开 AnkiForge…
MISSING|找不到启动文件。请先完整解压体验包，保留「资料」和「其他入口」。
'''
    return (body.replace("@LINES@", str(body.count("\n"))) + labels).replace("\n", "\r\n").encode()


def launcher(files):
    if __package__:
        from ..trial.sample_lesson import ART
    else:
        from sample_lesson import ART

    rows = {f"{TOOLS}/{name}": files["dist/" + name]
            for name in ("ankiforge_ai.ankiaddon", "ankiforge-skills.zip", "runtime-source.json")}
    run = f"{TOOLS}/run/"
    for module in RUNTIME_MODULES:
        rows[run + module + ".py"] = files[f"scripts/trial/{module}.py"]
    for name, expected in ART.items():
        data = files[f"examples/figures/{name}"]
        if sha256(data).hexdigest() != expected:
            raise ValueError(f"Changed exercise image {name}")
        rows[run + "lesson/" + name] = data
    with ZipFile(BytesIO(rows[TOOLS + "/ankiforge-skills.zip"])) as archive:
        for name in archive.namelist():
            rows[f"{TOOLS}/skills/{name}"] = archive.read(name)
    digest = sha256()
    for n, b in sorted(rows.items()):
        if n.startswith(run):
            digest.update(n[len(run):].encode() + b"\0" + sha256(b).digest())
    addon, skills = (sha256(rows[f"{TOOLS}/{name}"]).hexdigest()
                     for name in ("ankiforge_ai.ankiaddon", "ankiforge-skills.zip"))
    for path in ENTRIES:
        rows[path] = batch(path, addon, skills, digest.hexdigest())
    return rows
