from __future__ import annotations

import re
import unicodedata

ARABIC_CHAR_RANGES = (
    (0x0600, 0x06FF),
    (0x0750, 0x077F),
    (0x08A0, 0x08FF),
    (0xFB50, 0xFDFF),
    (0xFE70, 0xFEFF),
)

_ARABIC_RE = re.compile(r"[\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF\uFB50-\uFDFF\uFE70-\uFEFF]")

_AVAILABLE: bool | None = None
_reshape = None
_get_display = None


def _ensure_libs() -> bool:
    global _AVAILABLE, _reshape, _get_display
    if _AVAILABLE is not None:
        return _AVAILABLE
    try:
        import arabic_reshaper

        try:
            from bidi import get_display
        except ImportError:  # pragma: no cover
            from bidi.algorithm import get_display

        _reshape = arabic_reshaper.reshape
        _get_display = get_display
        _AVAILABLE = True
    except ImportError:  # pragma: no cover
        _AVAILABLE = False
    return _AVAILABLE


def is_arabic_char(char: str) -> bool:
    if not char:
        return False
    code = ord(char[0])
    return (
        0x0600 <= code <= 0x06FF
        or 0x0750 <= code <= 0x077F
        or 0x08A0 <= code <= 0x08FF
        or 0xFB50 <= code <= 0xFDFF
        or 0xFE70 <= code <= 0xFEFF
    )


def contains_arabic(text: str) -> bool:
    if not text or text.isascii():
        return False
    return _ARABIC_RE.search(text) is not None


def display_text(text: str) -> str:
    """Convert logical-order Arabic to shaped, visually-ordered text for Tk labels."""
    if not text or not contains_arabic(text) or not _ensure_libs():
        return text
    try:
        return _get_display(_reshape(text))
    except Exception:
        return text


def search_text(text: str) -> str:
    """Convert visually-ordered entry text back to logical order for queries.

    Entry text is typed/pasted in visual order (see the caret handling in the
    UI), so running the bidi algorithm once more restores logical order.
    NFKC then folds ligatures/presentation forms back to base letters — after
    reordering, so lam-alef expands in the correct position.
    """
    if not text or not contains_arabic(text) or not _ensure_libs():
        return text
    try:
        return unicodedata.normalize("NFKC", _get_display(text))
    except Exception:
        return text


def visual_caret_position(logical: str) -> int:
    """Caret index inside the shaped visual string for a logical caret at end.

    Arabic-ending text grows leftward, so the caret sits at index 0.
    A trailing LTR run (digits/Latin) after Arabic sits at the visual left,
    so the caret goes after that run. Pure LTR text ends at the right.
    """
    if not logical:
        return 0
    if is_arabic_char(logical[-1]):
        return 0
    index = len(logical)
    has_ltr = False
    while index > 0 and not is_arabic_char(logical[index - 1]):
        if logical[index - 1] not in " \t":
            has_ltr = True
        index -= 1
    if index == 0:
        return len(display_text(logical))
    if has_ltr:
        return len(display_text(logical[index:].replace(" ", "")))
    return 0
