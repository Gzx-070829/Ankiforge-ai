"""Short source labels shared by local and remote card generators."""


def format_source_display(path, heading) -> str:
    """Return a short source label such as `filename.md > Heading`."""
    path_text = str(path or "").strip()
    heading_text = str(heading or "").strip() or "Untitled"

    normalized_path = path_text.replace("\\", "/").rstrip("/")
    filename = normalized_path.rsplit("/", 1)[-1] if normalized_path else ""
    filename = filename or path_text or "Unknown source"
    return f"{filename} > {heading_text}"
