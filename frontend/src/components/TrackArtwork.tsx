import { Disc3, Music2 } from "lucide-react";
import { useEffect, useState } from "react";
import { thumbProxyUrl } from "../api/client";

interface TrackArtworkProps {
  url?: string | null;
  enabled?: boolean;
  icon?: "music" | "disc";
  iconClassName?: string;
  imgClassName?: string;
}

export function TrackArtwork({
  url,
  enabled = true,
  icon = "music",
  iconClassName = "h-4 w-4",
  imgClassName = "h-full w-full object-cover",
}: TrackArtworkProps) {
  const src = enabled ? thumbProxyUrl(url) : null;
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    setFailed(false);
  }, [src]);

  if (!src || failed) {
    const Icon = icon === "disc" ? Disc3 : Music2;
    return (
      <div className="flex h-full w-full items-center justify-center text-[var(--text-muted)]">
        <Icon className={iconClassName} />
      </div>
    );
  }

  return (
    <img
      src={src}
      alt=""
      loading="lazy"
      decoding="async"
      onError={() => setFailed(true)}
      className={imgClassName}
    />
  );
}
