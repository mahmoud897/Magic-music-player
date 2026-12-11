from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class Track:
    id: str
    title: str
    artist: str
    duration: int | None
    source: str
    webpage_url: str
    thumbnail_url: str | None = None
    album: str | None = None
    views: int | None = None
    is_preview: bool = False
    external_id: str | None = None

    @property
    def duration_label(self) -> str:
        if self.duration is None:
            return "--:--"
        minutes, seconds = divmod(int(max(0, self.duration)), 60)
        hours, minutes = divmod(minutes, 60)
        if hours:
            return f"{hours}:{minutes:02d}:{seconds:02d}"
        return f"{minutes}:{seconds:02d}"

    @property
    def is_unresolved_external(self) -> bool:
        return self.webpage_url.startswith(("spotify:", "deezer:", "apple:"))

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "title": self.title,
            "artist": self.artist,
            "duration": self.duration,
            "duration_label": self.duration_label,
            "source": self.source,
            "webpage_url": self.webpage_url,
            "thumbnail_url": self.thumbnail_url,
            "album": self.album,
            "views": self.views,
            "is_preview": self.is_preview,
            "external_id": self.external_id,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Track":
        raw_dur = data.get("duration")
        dur: int | None
        if raw_dur is None or raw_dur == "":
            dur = None
        else:
            try:
                dur = int(raw_dur)
            except (TypeError, ValueError):
                dur = None
        raw_views = data.get("views")
        views: int | None = None
        if raw_views is not None:
            try:
                views = int(raw_views)
            except (TypeError, ValueError):
                views = None
        return cls(
            id=str(data.get("id") or data.get("webpage_url") or ""),
            title=str(data.get("title") or "Unknown title"),
            artist=str(data.get("artist") or "Unknown"),
            duration=dur,
            source=str(data.get("source") or ""),
            webpage_url=str(data.get("webpage_url") or ""),
            thumbnail_url=data.get("thumbnail_url"),
            album=data.get("album"),
            views=views,
            is_preview=bool(data.get("is_preview", False)),
            external_id=data.get("external_id"),
        )
