"""Long-term defaults are edited only in Anki. A request cannot change them."""

from __future__ import annotations

from .collection import Problem

CHOICES = {"level": ("", "beginner", "familiar", "advanced"),
           "detail": ("", "short", "standard", "detailed"),
           "direction": ("", "recognition", "recall", "application", "expression")}
FREE_TEXT = ("known", "focus", "visual", "language")
LANG_ROLES = ("source", "question", "answer", "check")
LANG_CODES = ("zh", "en", "ja", "ko", "fr", "de", "es", "pt", "it", "ru", "ar")


def language_codes(data):
    """An explicit, partial learning contract. Never infer it from the UI locale."""
    if (not isinstance(data, dict) or type(data.get("v")) is not int or data["v"] != 1
            or not 1 < len(data) <= 5 or set(data) - {"v", *LANG_ROLES}
            or any(data[k] not in LANG_CODES for k in data if k != "v")):
        raise Problem("请为材料、题面、回答或自查指定支持的语言代码和版本 1。")
    return {k: data[k] for k in ("v", *LANG_ROLES) if k in data}


def overlay(*layers):
    """Resolve per role. An answer override never discards the source or check language."""
    result = {}
    for layer in layers:
        if "languages" in layer:
            layer = dict(layer, languages=result.get("languages", {}) | language_codes(layer["languages"]))
        result.update(layer)
    return result


def task_options(preferences):
    """Keep the structured choices that explain a draft, not copies of personal notes."""
    safe = {k: v for k, v in preferences.items() if k in CHOICES or k == "budget"}
    if "languages" in preferences:
        safe["languages"] = language_codes(preferences["languages"])
    return safe


def parse(data):
    if not isinstance(data, dict) or set(data) - set(CHOICES) - set(FREE_TEXT) - {"budget", "languages"}:
        raise Problem("请只填写基础、数量、详略、练习方向和已列出的学习偏好。")
    result = {}
    for key, value in data.items():
        if key == "budget":
            if value is not None and (type(value) is not int or not 1 <= value <= 30):
                raise Problem("每批偏好数量请填写 1 到 30 张，或留空。")
        elif key == "languages":
            value = language_codes(value)
        elif key in CHOICES:
            if value not in CHOICES[key]:
                raise Problem("学习偏好选项无效，请重新选择。")
        elif not isinstance(value, str) or len(value) > 160 or not all(
                ch.isprintable() or ch in "\n\t" for ch in value):
            raise Problem("每项学习偏好请用 160 字以内的普通文字。")
        else:
            value = value.strip()
        result[key] = value
    return result
