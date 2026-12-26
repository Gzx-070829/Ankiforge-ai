"""Build the stand-alone offline exercise from the files in one source snapshot."""
from base64 import b64encode


def render(files) -> bytes:
    page = files["scripts/release/offline_guide.html"].replace(b"\r\n", b"\n")
    cover = files["ankiforge_ai/ui/art/moon.png"]
    placeholder = b"__MOON_PNG__"
    if page.count(placeholder) != 1 or not cover.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError("Expected one moon cover in the offline exercise")
    return page.replace(placeholder, b64encode(cover))
