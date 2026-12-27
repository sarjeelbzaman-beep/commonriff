// Tests for YouTube URL parsing, ID validation and player error messages.
import { assertEquals } from "jsr:@std/assert@^1.0.17";
import { isYouTubeVideoId, parseYouTubeVideoId, youtubeEmbedUrl, youtubeErrorMessage } from "../frontend/src/youtube.ts";

const ID = "dQw4w9WgXcQ";

Deno.test("parses supported YouTube URL forms", () => {
    const links = [
        `https://www.youtube.com/watch?v=${ID}`,
        `https://youtube.com/watch?v=${ID}&t=42s`,
        `https://m.youtube.com/watch?v=${ID}`,
        `https://music.youtube.com/watch?v=${ID}`,
        `https://youtu.be/${ID}`,
        `https://youtu.be/${ID}?si=abc`,
        `https://www.youtube.com/shorts/${ID}`,
        `https://www.youtube.com/embed/${ID}`,
        `https://www.youtube-nocookie.com/embed/${ID}`,
        `https://www.youtube.com/live/${ID}?feature=share`,
        `youtube.com/watch?v=${ID}`,
        `youtu.be/${ID}`,
        `  https://youtu.be/${ID}  `,
        ID,
    ];

    for (const link of links) {
        assertEquals(parseYouTubeVideoId(link), ID, `expected ${link} to parse`);
    }
});

Deno.test("rejects unsupported URLs and malformed IDs", () => {
    const invalid = [
        "",
        "not a url",
        "https://example.com/watch?v=" + ID,
        "https://youtube.com.evil.example/watch?v=" + ID,
        "https://notyoutube.com/watch?v=" + ID,
        "https://www.youtube.com/watch?v=short",
        "https://www.youtube.com/watch?v=" + ID + "x",
        "https://www.youtube.com/watch",
        "https://www.youtube.com/shorts/",
        "https://www.youtube.com/shorts/bad",
        "https://youtu.be/",
        "https://youtu.be/" + ID + "x",
        "https://www.youtube.com/playlist?list=PL123",
        "javascript:alert('x')",
        `https://user:pass@www.youtube.com/watch?v=${ID}`,
        `https://www.youtube.com:8443/watch?v=${ID}`,
        "VuKSlOT__9", // 10 characters: too short
    ];

    for (const link of invalid) {
        assertEquals(parseYouTubeVideoId(link), null, `expected ${link} to be rejected`);
    }
});

Deno.test("validates 11-character video IDs", () => {
    assertEquals(isYouTubeVideoId(ID), true);
    assertEquals(isYouTubeVideoId("M7lc1UVf-VE"), true);
    assertEquals(isYouTubeVideoId("VuKSlOT__9"), false);
    assertEquals(isYouTubeVideoId("abcdefghijkl"), false);
    assertEquals(isYouTubeVideoId("bad/id/here"), false);
    assertEquals(isYouTubeVideoId(123), false);
});

Deno.test("builds youtube-nocookie embed URLs for valid IDs only", () => {
    assertEquals(
        youtubeEmbedUrl(ID),
        `https://www.youtube-nocookie.com/embed/${ID}?rel=0`,
    );
    assertEquals(youtubeEmbedUrl("bad"), "");
});

Deno.test("maps YouTube player error codes to clear messages", () => {
    for (const code of [2, 5, 100, 101, 150, 153]) {
        const message = youtubeErrorMessage(code);
        assertEquals(message.includes("error (code"), false, `code ${code} should have a specific message`);
        assertEquals(message.length > 10, true);
    }
    assertEquals(youtubeErrorMessage(999).includes("999"), true);
});
