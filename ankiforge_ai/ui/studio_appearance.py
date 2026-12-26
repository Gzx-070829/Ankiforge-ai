"""Per-library decoration. Never expose a photo, path or preference through the Agent."""
from __future__ import annotations

from .ui_locale import ui
from contextlib import closing
from functools import lru_cache
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import weakref

from aqt import mw
from aqt.qt import QByteArray, QBuffer, QIODevice, QPixmap, QImageReader, QSize, Qt, sip

from .learning_theme import host_dark
from ..agent.collection import digest

SCENES = ("pine", "moon", "planet")
COVERS = ("brain", "waves", "flight", "planet")
ART = Path(__file__).with_name("art")
_observers = {}
_current = None
_cache = {}
_custom = {}
_badge = {}


def _location():
    """Use precisely the same collection boundary as CollectionTarget."""
    global _current, _cache
    col = getattr(mw, "col", None)
    if not col:
        return None
    if _current and _current[0] is col:
        return _current[1]
    try:
        path = os.path.normcase(os.path.realpath(col.path))
        uid = digest([path, os.stat(path).st_ino, col.crt])
        folder = Path(mw.pm.profileFolder()) / "ankiforge-appearance" / uid
    except (AttributeError, OSError, RuntimeError, TypeError):
        return None
    reset_cache()
    _current = col, folder
    try:
        file = folder / "style.json"
        if file.is_file() and file.stat().st_size <= 256 * 1024:
            data = json.loads(file.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                _cache = data
    except (ValueError, OSError):
        pass
    return folder


def reset_cache():
    global _current, _cache
    _current, _cache = None, {}
    _observers.clear()
    _custom.clear()
    _badge.clear()
    _bindings.cache_clear()


def is_dark():
    if not _location():
        return host_dark()
    value = _cache.get("mode")
    return value == "dark" if value in ("light", "dark") else host_dark()


def options():
    _location()
    dark = is_dark()
    hero = _cache.get("hero")
    if hero not in (*SCENES, "none"):
        hero = "moon" if dark else "pine"
    mode = _cache.get("mode")
    return dict(dark=dark, hero=hero, mode=mode if mode in ("light", "dark") else "host",
                review=_cache.get("review") is not False, decks=_cache.get("decks") is not False,
                grid=_cache.get("grid") is not False)


def native_options():
    return {k: v for k, v in options().items() if k in ("dark", "hero", "decks", "review")}


def watch(parent, callback):
    """Callbacks live exactly as long as their owning Qt widget, per collection."""
    folder = _location()
    if not folder:
        return
    key = object()
    parent.destroyed.connect(lambda *_: _observers.pop(key, None))
    _observers[key] = (weakref.ref(parent), callback)


def refresh(*_, native=True):
    dark = is_dark()
    for ref, update in tuple(_observers.values()):
        widget = ref()
        if widget is not None and not sip.isdeleted(widget):
            update(dark)
    if native and getattr(mw, "col", None):
        from . import native as integration
        integration.refresh()


def follow_host(*_):
    if _current and _current[0] is getattr(mw, "col", None) and options()["mode"] == "host":
        # Anki itself redraws the active native screen during a theme switch.
        refresh(native=False)


def change(parent, **values):
    folder = _location()
    if not folder:
        return False
    # The first explicit brightness change pins the currently displayed scene.
    # Later switching host mode will never change a deliberately selected scene.
    state = dict(_cache, hero=options()["hero"])
    state.update(values)
    try:
        folder.mkdir(exist_ok=True, parents=True)
        temp = folder / "style.tmp"
        temp.write_text(json.dumps(state, ensure_ascii=True), encoding="utf-8")
        temp.replace(folder / "style.json")
    except OSError:
        from aqt.qt import QMessageBox
        QMessageBox.warning(parent, ui("保存外观", "Save appearance"), ui("无法保存到本机，请检查用户配置目录的权限和可用空间。",
            "Could not save. Check available space and permissions for your profile folder."))
        return False
    _cache.update(state)
    if "covers" in values:
        _custom.clear()
        _badge.clear()
    refresh(native=set(values) != {"grid"})
    return True


@lru_cache(maxsize=6)
def art_bytes(name):
    if name in SCENES or name in COVERS:
        try:
            return (ART / (name + ".png")).read_bytes()
        except OSError:
            pass
    return b""


@lru_cache(maxsize=6)
def art(name):
    image = QPixmap()
    image.loadFromData(art_bytes(name), "PNG")
    return image


def _key(course):
    return hashlib.sha256(course.encode("utf-8")).hexdigest()[:32]


def _cover_settings():
    data = _cache.get("covers", {})
    return data if isinstance(data, dict) else {}


def cover_kind(course, title):
    _location()
    chosen = _cover_settings().get(_key(course))
    if chosen in (*COVERS, "plain", "custom"):
        return chosen
    # Decorative hints only. No course, teaching method or permission is inferred.
    name = title.casefold()
    for key, hints in (("brain", ("脑", "神经", "eeg", "认知", "neuro")),
                       ("planet", ("概率", "随机", "统计", "数据分析", "probability", "statistic", "data analysis")),
                       ("waves", ("信号", "系统", "电路", "波形", "数学", "signal")),
                       ("flight", ("语", "写作", "论文", "english", "writing"))):
        if any(word in name for word in hints):
            return key
    return ("brain", "waves", "flight", "plain")[int(_key(course)[:3], 16) % 4]


def cover_pixmap(course, title):
    name = cover_kind(course, title)
    if name == "planet":
        pix = art(name)
        return pix.copy(int(pix.width()*.743 - pix.height()*.85), 0, int(pix.height()*1.7), pix.height())
    if name in COVERS:
        return art(name)
    if name == "custom" and _location():
        key = _key(course)
        if key not in _custom:
            path = _location() / (key + ".png")
            pix = QPixmap()
            try:
                if path.is_file() and path.stat().st_size < 6_000_000:
                    reader = QImageReader(str(path), b"png")
                    size = reader.size()
                    if size.isValid() and max(size.width(), size.height()) <= 1024:
                        pix = QPixmap.fromImage(reader.read())
            except OSError:
                pass
            if len(_custom) >= 12:
                _custom.pop(next(iter(_custom)))
            _custom[key] = pix
        return _custom[key]
    return QPixmap()


def _thumbnail(path):
    if not path.is_file() or path.stat().st_size > 16 * 1024 * 1024:
        raise ValueError
    reader = QImageReader(str(path))
    reader.setDecideFormatFromContent(True)
    size = reader.size()
    if (bytes(reader.format()).lower() not in (b"png", b"jpeg", b"jpg", b"webp")
            or not size.isValid() or min(size.width(), size.height()) < 32
            or size.width() * size.height() > 24_000_000 or max(size.width(), size.height()) > 10000
            or reader.imageCount() > 1):
        raise ValueError
    reader.setAutoTransform(True)
    if max(size.width(), size.height()) > 960:
        reader.setScaledSize(size.scaled(QSize(960, 960), Qt.AspectRatioMode.KeepAspectRatio))
    image = reader.read()
    if image.isNull():
        raise ValueError
    # Strip source metadata and file names by copying pixels to a new surface.
    from aqt.qt import QImage, QPainter
    clean = QImage(image.size(), QImage.Format.Format_RGB32)
    clean.fill(Qt.GlobalColor.white)
    painter = QPainter(clean)
    painter.drawImage(0, 0, image)
    painter.end()
    return clean


def choose_cover(parent, course, name):
    from aqt.qt import QFileDialog, QMessageBox
    folder = _location()
    if not folder or not course:
        return
    key = _key(course)
    path = folder / (key + ".png")
    if name == "custom":
        chosen = QFileDialog.getOpenFileName(parent, ui("选择本地封面", "Choose a local cover"), "", ui("图片 (*.jpg *.jpeg *.png *.webp)", "Images (*.jpg *.jpeg *.png *.webp)"))[0]
        if not chosen or _location() != folder:
            return
        try:
            thumb = _thumbnail(Path(chosen))
            folder.mkdir(exist_ok=True, parents=True)
            temp = folder / (key + ".tmp")
            if not thumb.save(str(temp), "PNG"):
                raise OSError
            temp.replace(path)
        except (ValueError, OSError):
            QMessageBox.warning(parent, ui("无法使用这张封面", "Unsupported cover"),
                                ui("请选择本机的静态 PNG、JPEG 或 WebP。文件不超过 16 MB，图片不超过 2400 万像素。",
                                    "Choose a still PNG, JPEG or WebP up to 16 MB and 24 megapixels."))
            return
    elif name not in (*COVERS, "plain", "default"):
        return
    data = dict(_cover_settings())
    if name == "default":
        data.pop(key, None)
    else:
        data[key] = name
    if change(parent, covers=data) and name != "custom":
        try:
            path.unlink(missing_ok=True)
        except OSError:
            QMessageBox.warning(parent, ui("清理封面", "Remove cover"), ui("已更换封面，旧缩略图暂未能从本机删除。", "The new cover is in use. The old thumbnail could not be removed."))


@lru_cache(maxsize=1)
def _bindings(path, identity, modified):
    # Local projection only. Never open Anki's database or fetch cards here.
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=0.05)) as db:
        rows = db.execute("SELECT b.deck,p.id,p.name FROM course_decks b JOIN learning_profiles p "
                          "ON p.library=b.library AND p.id=b.course WHERE b.library=? "
                          "AND b.enabled AND p.enabled", (identity,))
        return {d: (k, name) for d, k, name in rows}


def deck_art(deck_id):
    folder = _location()
    if not folder:
        return None
    source = folder.parent.parent / "ankiforge-review.sqlite3"
    try:
        course = _bindings(source, folder.name, source.stat().st_mtime_ns).get(deck_id)
    except (OSError, sqlite3.Error):
        return None
    if not course:
        return None
    if course not in _badge:
        cover = cover_pixmap(*course)
        if cover.isNull():
            return None
        picture = cover.scaled(172, 126, Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                               Qt.TransformationMode.SmoothTransformation)
        picture = picture.copy((picture.width() - 172) // 2, (picture.height() - 126) // 2, 172, 126)
        data = QByteArray()
        buffer = QBuffer(data)
        buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        picture.save(buffer, "PNG")
        buffer.close()
        if len(_badge) >= 32:
            _badge.pop(next(iter(_badge)))
        _badge[course] = bytes(data)
    return _badge[course]
