export const YOUTUBE_VIDEO_ID_REGEX = /^[A-Za-z0-9_-]{11}$/;

/** Numeric state values emitted by the official YouTube IFrame Player API. */
export const YOUTUBE_PLAYER_STATE = {
    ENDED: 0,
    PLAYING: 1,
    PAUSED: 2,
    BUFFERING: 3,
    CUED: 5,
} as const;

const YOUTUBE_HOSTS = new Set([
    "youtube.com",
    "www.youtube.com",
    "m.youtube.com",
    "music.youtube.com",
    "youtube-nocookie.com",
    "www.youtube-nocookie.com",
]);

const YOUTU_BE_HOSTS = new Set(["youtu.be", "www.youtu.be"]);

const YOUTUBE_ERROR_MESSAGES: Record<number, string> = {
    2: "Invalid YouTube video ID. Check the link and try again.",
    5: "This video can't be played in an HTML5 player.",
    100: "This YouTube video is unavailable. It may have been removed or made private.",
    101: "The video owner doesn't allow this video to be played in embedded players.",
    150: "The video owner doesn't allow this video to be played in embedded players.",
    153: "YouTube couldn't verify this page as an embedded player. Try opening CommonRiff via localhost instead of a private IP address.",
};

export function isYouTubeVideoId(value: unknown): boolean {
    return typeof value === "string" && YOUTUBE_VIDEO_ID_REGEX.test(value);
}

/**
 * Extract an 11-character video ID from a supported YouTube link, or from a
 * bare video ID. Returns null for unsupported hosts, malformed URLs and
 * malformed IDs. Only youtube.com / music.youtube.com / youtu.be /
 * youtube-nocookie.com link forms are accepted; arbitrary URLs are rejected.
 */
export function parseYouTubeVideoId(input: string): string | null {
    if (typeof input !== "string") {
        return null;
    }

    const trimmed = input.trim();
    if (!trimmed) {
        return null;
    }

    if (isYouTubeVideoId(trimmed)) {
        return trimmed;
    }

    let url: URL;
    try {
        url = new URL(trimmed.includes("://") ? trimmed : `https://${trimmed}`);
    } catch {
        return null;
    }

    if (url.protocol !== "http:" && url.protocol !== "https:") {
        return null;
    }
    if (url.username || url.password || url.port) {
        return null;
    }

    const host = url.hostname.toLowerCase();
    const segments = url.pathname.split("/").filter(Boolean);

    if (YOUTU_BE_HOSTS.has(host)) {
        const candidate = segments[0];
        return candidate && isYouTubeVideoId(candidate) ? candidate : null;
    }

    if (!YOUTUBE_HOSTS.has(host) || segments.length === 0) {
        return null;
    }

    const first = segments[0].toLowerCase();

    if (first === "watch") {
        const candidate = url.searchParams.get("v");
        return candidate && isYouTubeVideoId(candidate) ? candidate : null;
    }

    if (first === "shorts" || first === "embed" || first === "live") {
        const candidate = segments[1];
        return candidate && isYouTubeVideoId(candidate) ? candidate : null;
    }

    return null;
}

export function youtubeEmbedUrl(videoID: string): string {
    if (!isYouTubeVideoId(videoID)) {
        return "";
    }
    return `https://www.youtube-nocookie.com/embed/${videoID}?rel=0`;
}

export function youtubeErrorMessage(code: number): string {
    return YOUTUBE_ERROR_MESSAGES[code] ?? `YouTube playback error (code ${code}).`;
}
