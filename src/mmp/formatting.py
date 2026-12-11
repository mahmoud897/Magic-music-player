from __future__ import annotations


def format_time(seconds: float) -> str:
    """Format a duration in seconds as M:SS or H:MM:SS."""
    minutes, secs = divmod(int(max(0, seconds)), 60)
    hours, minutes = divmod(minutes, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes}:{secs:02d}"


def table_text(text: str, max_chars: int) -> str:
    """Collapse whitespace and truncate to max_chars."""
    clean = " ".join(text.split())
    if len(clean) > max_chars:
        return f"{clean[: max_chars - 3]}..."
    return clean
