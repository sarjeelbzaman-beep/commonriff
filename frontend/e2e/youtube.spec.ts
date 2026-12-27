import { expect, test } from "./fixtures.ts";
import { TAB_ID, waitForDemoTab } from "./helpers.ts";

// "Me at the zoo" - the official, reliably embeddable YouTube test video added
// to the demo tab by the e2e server helper.
const YOUTUBE_VIDEO_ID = "M7lc1UVf-VE";

// YouTube tests depend on external network + YouTube's player. Set
// MYTABS_SKIP_YOUTUBE=1 to skip them (e.g. CI without internet). They are NOT
// skipped by default.
const skipYoutube = ["1", "true"].includes(process.env.MYTABS_SKIP_YOUTUBE ?? "");

test.describe("youtube source", () => {
    test.skip(skipYoutube, "YouTube tests skipped via MYTABS_SKIP_YOUTUBE=1");

    test("user loads the docked nocookie player and playback starts", async ({ page, request }) => {
        await waitForDemoTab(request);
        await page.goto(`/tab/${TAB_ID}?audio=youtube-${YOUTUBE_VIDEO_ID}`);

        // A restored/query-provided YouTube source must not load the iframe
        // until the user explicitly asks for it (no autoplay/preload).
        const dock = page.locator(".youtube-dock");
        await expect(dock).toBeVisible({ timeout: 30_000 });
        await expect(dock.locator("iframe")).toHaveCount(0);
        const loadButton = dock.getByRole("button", { name: "Load YouTube player" });
        await expect(loadButton).toBeVisible();

        // Referrer policy is kept at the default strict-origin-when-cross-origin.
        const referrer = await page.locator('meta[name="referrer"]').getAttribute("content");
        expect(referrer).toBe("strict-origin-when-cross-origin");

        // The dock is a visible 16:9 desktop player (at least 480x270) and does
        // not cover the fixed bottom toolbar.
        const dockBox = await dock.boundingBox();
        expect(dockBox).not.toBeNull();
        expect(dockBox!.width).toBeGreaterThanOrEqual(480);
        expect(dockBox!.height).toBeGreaterThanOrEqual(270);

        const frameBox = await dock.locator(".youtube-frame").boundingBox();
        expect(frameBox).not.toBeNull();
        expect(Math.abs(frameBox!.width / frameBox!.height - 16 / 9)).toBeLessThan(0.05);

        const toolbarBox = await page.locator(".main > .toolbar").boundingBox();
        expect(toolbarBox).not.toBeNull();
        expect(dockBox!.y + dockBox!.height).toBeLessThanOrEqual(toolbarBox!.y);

        // User-initiated load only.
        await loadButton.click();

        // Wait until the embed is created with the privacy-enhanced host and
        // the player is switched to external media mode.
        await page.waitForFunction(
            (id) => {
                const api = window.api;
                const iframe = document.querySelector(".youtube-dock iframe");
                return (
                    !!iframe &&
                    (iframe.getAttribute("src") ?? "").includes("youtube-nocookie.com/embed/" + id) &&
                    !document.querySelector(".youtube-dock .youtube-gate") &&
                    api?.settings?.player?.playerMode === 4
                );
            },
            YOUTUBE_VIDEO_ID,
            { timeout: 60_000 },
        );

        const iframeSrc = await dock.locator("iframe").getAttribute("src");
        expect(iframeSrc).toContain(`youtube-nocookie.com/embed/${YOUTUBE_VIDEO_ID}`);
        expect(iframeSrc).toContain("playsinline=1");
        expect(iframeSrc).toContain("rel=0");
        expect(iframeSrc).toContain("autoplay=0");
        expect(iframeSrc).toContain("origin=");

        // Mobile layout keeps the dock visible at >=200x200 and 16:9, above the toolbar.
        await page.setViewportSize({ width: 390, height: 844 });
        const mobileDockBox = await dock.boundingBox();
        expect(mobileDockBox).not.toBeNull();
        expect(mobileDockBox!.width).toBeGreaterThanOrEqual(200);
        expect(mobileDockBox!.height).toBeGreaterThanOrEqual(200);
        const mobileFrameBox = await dock.locator(".youtube-frame").boundingBox();
        expect(mobileFrameBox).not.toBeNull();
        expect(Math.abs(mobileFrameBox!.width / mobileFrameBox!.height - 16 / 9)).toBeLessThan(0.05);
        const mobileToolbarBox = await page.locator(".main > .toolbar").boundingBox();
        expect(mobileToolbarBox).not.toBeNull();
        expect(mobileDockBox!.y + mobileDockBox!.height).toBeLessThanOrEqual(mobileToolbarBox!.y);
        await page.setViewportSize({ width: 1280, height: 720 });

        // The youtube source is the active one in the audio list
        await page.click(".audio-selector .button");
        await expect(
            page.locator(".audio-list .audio.item", { hasText: `YouTube: ${YOUTUBE_VIDEO_ID}` }),
        ).toHaveClass(/active/);
        await page.click(".audio-selector .button");

        // Playback actually starts and advances through the video
        await page.getByRole("button", { name: "Play" }).click();
        await expect
            .poll(() => page.evaluate(() => window.api.playerState), { timeout: 30_000 })
            .toBe(1);
        await expect
            .poll(() => page.evaluate(() => window.api.timePosition ?? 0), { timeout: 30_000 })
            .toBeGreaterThan(200);
    });
});
