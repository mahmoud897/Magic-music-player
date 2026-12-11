export function formatDuration(seconds: number | null | undefined): string {
  if (seconds == null || !Number.isFinite(seconds) || seconds < 0) return "--:--";
  const total = Math.floor(seconds);
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  const s = total % 60;
  if (h > 0) {
    return `${h}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
  }
  return `${m}:${String(s).padStart(2, "0")}`;
}

export function formatViews(views: number | null | undefined): string | null {
  if (views == null || views <= 0) return null;
  if (views >= 1_000_000_000) return `${(views / 1_000_000_000).toFixed(1)}B`;
  if (views >= 1_000_000) return `${(views / 1_000_000).toFixed(1)}M`;
  if (views >= 1_000) return `${(views / 1_000).toFixed(1)}K`;
  return String(views);
}

export function sourceBadgeMeta(source: string): { label: string; color: string } {
  const s = (source || "").toLowerCase();
  if (s.includes("youtube music") || s === "ytmusic") {
    return { label: "YT Music", color: "#ff4e45" };
  }
  if (s.includes("youtube")) {
    return { label: "YouTube", color: "#ff0033" };
  }
  if (s.includes("soundcloud")) {
    return { label: "SoundCloud", color: "#ff5500" };
  }
  if (s.includes("spotify")) {
    return { label: "Spotify", color: "#1db954" };
  }
  if (s.includes("deezer")) {
    return { label: "Deezer", color: "#a238ff" };
  }
  if (s.includes("apple")) {
    return { label: "Apple", color: "#fa243c" };
  }
  if (s.includes("local")) {
    return { label: "Local", color: "#23a559" };
  }
  return { label: source || "Web", color: "#5865f2" };
}

export function looksLikePlaylistUrl(text: string): boolean {
  const t = text.trim();
  return (
    /spotify\.com\/.*(playlist|album|track)/i.test(t) ||
    /spotify\.link\//i.test(t) ||
    /deezer\.com\/.*(playlist|album|track)/i.test(t) ||
    /music\.apple\.com\/.*(playlist|album)/i.test(t) ||
    (/(youtube\.com|youtu\.be|music\.youtube\.com)/i.test(t) && /list=|\/playlist/i.test(t)) ||
    (/soundcloud\.com/i.test(t) && /\/sets\/|\/playlists\//i.test(t))
  );
}
