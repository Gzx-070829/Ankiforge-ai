"""An explicit, desktop-only pixel cut. The source never enters the card's media."""
from __future__ import annotations

import base64
from copy import deepcopy
from fractions import Fraction
from math import ceil, floor

from .collection import Problem, digest
from .images import ImageError, normalize_image, png_bytes
from .occlusion import OcclusionError, validate

_SELECT = "请框选题图，保留必要的坐标、单位和图例。"


def selection(canvas, start, end, width, height):
    """Map logical Qt edges once. Only fully enclosed source pixels survive."""
    x0, y0, x1, y1 = canvas
    if not (x0 <= start[0] <= x1 and y0 <= start[1] <= y1):
        return None

    def edges(a, b, lo, hi, size):
        # Keep the actual floating-point Qt coordinates exact through the
        # subtraction and scale, even one ULP away from a pixel boundary.
        a, b = sorted((Fraction(a), Fraction(b)))
        lo, hi = Fraction(lo), Fraction(hi)
        a, b = max(lo, a), min(hi, b)
        if b - a < 3:
            return 0, 0
        return ceil((a - lo) * size / (hi - lo)), floor((b - lo) * size / (hi - lo))

    left, right = edges(start[0], end[0], x0, x1, width)
    top, bottom = edges(start[1], end[1], y0, y1, height)
    box = dict(left=left, top=top, right=right, bottom=bottom, width=width, height=height)
    try:
        bounds(box, width, height)
    except Problem:
        return None
    return box


def bounds(rect, width, height):
    """Strict half-open source box, or an older integer thousandths request."""
    if not isinstance(rect, dict):
        raise Problem(_SELECT)
    if set(rect) == {"left", "top", "right", "bottom", "width", "height"}:
        if (not all(type(value) is int for value in rect.values())
                or (rect["width"], rect["height"]) != (width, height)):
            raise Problem(_SELECT)
        left, top, right, bottom = (rect[k] for k in ("left", "top", "right", "bottom"))
    else:
        try:
            box, = validate([rect])
        except OcclusionError:
            raise Problem(_SELECT) from None
        left, top = (width * box["x"] + 999) // 1000, (height * box["y"] + 999) // 1000
        right = width * (box["x"] + box["w"]) // 1000
        bottom = height * (box["y"] + box["h"]) // 1000
    if (not (0 <= left <= right - 2 and right <= width and 0 <= top <= bottom - 2 and bottom <= height)
            or (right - left, bottom - top) == (width, height)):
        raise Problem(_SELECT)
    return left, top, right, bottom


def cut_pixels(png, rect):
    """Round inward. Never interpolate or include the pixel across the boundary."""
    from PyQt6.QtCore import QBuffer, QIODevice
    from PyQt6.QtGui import QImage

    try:
        img = QImage.fromData(png_bytes(png), "PNG")
        left, top, right, bottom = bounds(rect, img.width(), img.height())
        cropped = img.copy(left, top, right - left, bottom - top)
        target = QBuffer()
        target.open(QIODevice.OpenModeFlag.WriteOnly)
        if cropped.isNull() or not cropped.save(target, "PNG"):
            raise Problem("无法生成题图，请重新选择。")
        return normalize_image(base64.b64encode(bytes(target.data())).decode("ascii"))
    except ImageError as exc:
        raise Problem(str(exc)) from None


def prepare(db, task, req):
    """Only an editor holding the exact displayed task may request a physical cut."""
    from .edits import _editor_ref
    changes = req.get("changes")
    if not isinstance(changes, list) or not any(isinstance(c, dict) and "cut" in c for c in changes):
        return req, None
    if len(changes) != 1 or set(changes[0]) != {"id", "cut"} or task.get("feedback"):
        raise Problem("请先保存其他修改，再单独裁出题图。")
    cmd, = changes
    row = next((i for i in task["items"] if i["id"] == cmd["id"]), None)
    if not row or not row.get("png") or row.get("occlusions") or row.get("edit_target"):
        raise Problem("请在新增的普通图题上操作。")
    image = cut_pixels(row["png"], cmd["cut"])
    prior = row.get("_cut_from", {})
    root = prior.get("source") if not row.get("_cut_reference") and prior.get("result") == digest(row["png"]) else None
    if root:
        raw = db.execute("SELECT png FROM picture_originals WHERE task=? AND item=?",
                         (task["id"], row["id"])).fetchone()
        if not raw or not from_original(row, raw[0]):
            raise Problem("本版已更换题图，无法打开原证据。")
    else:
        db.execute("INSERT OR REPLACE INTO picture_originals VALUES(?,?,?)",
                   (task["id"], row["id"], row["png"]))
    proof = dict(source=root or digest(row["png"]), result=digest(image))
    patch = dict(id=row["id"], image=image, caption="", selected=False)
    if any(ref["kind"] == "image" for ref in row.get("evidence", ())):
        refs = deepcopy(row["evidence"])
        for ref in refs:
            ref.pop("roi", None)
            ref.pop("practice_crop", None)
        patch["evidence"] = [_editor_ref(ref) for ref in refs]
    return dict(req, changes=[patch]), (row, proof)


def from_original(item, original):
    proof = item.get("_cut_from", {})
    return (proof.get("source") == digest(original)
            and proof.get("result") == digest(item.get("png")))


def read_original(service, shown, key):
    """User-initiated local viewer only. No remote operation accepts this action."""
    with service._transaction() as db:
        task = service._load(db, shown["id"])
        if (task["collection"] != service.target.identity or task["collection"] != shown.get("collection")
                or task["version"] != shown["version"]):
            raise Problem("请先返回原学习库核对最新草稿。")
        row = next((i for i in task["items"] if i["id"] == key), None)
        visible = next((i for i in shown.get("items", ()) if i["id"] == key), None)
        if (not row or not visible or row.get("_cut_reference") or visible.get("png") != row.get("png")
                or visible.get("_cut_from") != row.get("_cut_from")):
            raise Problem("本版已更换题图，无法打开原证据。")
        raw = db.execute("SELECT png FROM picture_originals WHERE task=? AND item=?",
                         (task["id"], key)).fetchone()
        if not raw or not from_original(row, raw[0]):
            raise Problem("本版已更换题图，无法打开原证据。")
        return raw[0]
