import { expect, test } from "./fixtures.ts";
import { AUDIO_FILENAME2, barStartTick, openTab, waitForAudioReady, waitForDemoTab } from "./helpers.ts";

// The demo fixture is 4/4 at 120 BPM (960 ticks per quarter), so a normal
// playback second equals 1920 ticks of score content regardless of playback
// speed. External media (audio/YouTube) reports content time; alphaTab scales
// between wall time and content time using playbackSpeed.
const TICKS_PER_CONTENT_SECOND = 1920;

async function setSpeed(page, speedPercent: number, expectedRate: number): Promise<void> {
    const input = page.locator(".toolbar > .scroll .select-percentage input");
    await input.fill(String(speedPercent));
    await expect.poll(() => page.evaluate(() => window.api.playbackSpeed), { timeout: 10_000 }).toBe(expectedRate);
}

test.describe("cursor timing at non-1x playback speeds", () => {
    test("external media updatePosition and seekTo scale at 200% and 50%", async ({ page, request }) => {
        await waitForDemoTab(request);
        await openTab(page, `audio-${AUDIO_FILENAME2}`);
        await waitForAudioReady(page);

        // 200%: seeking by score tick must seek the media to the matching
        // content time (bar 2 at 120 BPM = 4 seconds, not 2 or 8 seconds).
        await setSpeed(page, 200, 2);
        const bar2Tick = await barStartTick(page, 2);
        await page.evaluate((tick) => {
            window.api.tickPosition = tick;
        }, bar2Tick);
        await expect
            .poll(() => page.evaluate(() => document.querySelector("audio")?.currentTime ?? -1))
            .toBeGreaterThan(3.5);
        const seekTimeAt200 = await page.evaluate(() => document.querySelector("audio")?.currentTime ?? -1);
        expect(seekTimeAt200).toBeLessThan(4.5);

        // Playing at 200% advances both the media content time and the score
        // cursor at the same 1:1 content ratio.
        await page.getByRole("button", { name: "Play" }).click();
        await expect
            .poll(() => page.evaluate(() => document.querySelector("audio")?.currentTime ?? 0))
            .toBeGreaterThan(5);
        await page.getByRole("button", { name: "Pause" }).click();
        const sample200 = await page.evaluate(() => {
            const audio = document.querySelector("audio");
            return { tick: window.api.tickPosition, time: audio?.currentTime ?? 0 };
        });
        expect(sample200.tick).toBeGreaterThan(0);
        expect(Math.abs(sample200.tick - sample200.time * TICKS_PER_CONTENT_SECOND)).toBeLessThan(600);

        // 50%: seekTo scaling still maps score ticks to content time (bar 4 = 8s).
        await setSpeed(page, 50, 0.5);
        const bar4Tick = await barStartTick(page, 4);
        await page.evaluate((tick) => {
            window.api.tickPosition = tick;
        }, bar4Tick);
        await expect
            .poll(() => page.evaluate(() => document.querySelector("audio")?.currentTime ?? -1))
            .toBeGreaterThan(7.5);
        const seekTimeAt50 = await page.evaluate(() => document.querySelector("audio")?.currentTime ?? -1);
        expect(seekTimeAt50).toBeLessThan(8.5);

        await page.getByRole("button", { name: "Play" }).click();
        await expect
            .poll(() => page.evaluate(() => document.querySelector("audio")?.currentTime ?? 0))
            .toBeGreaterThan(8.4);
        await page.getByRole("button", { name: "Pause" }).click();
        const sample50 = await page.evaluate(() => {
            const audio = document.querySelector("audio");
            return { tick: window.api.tickPosition, time: audio?.currentTime ?? 0 };
        });
        expect(sample50.tick).toBeGreaterThan(0);
        expect(Math.abs(sample50.tick - sample50.time * TICKS_PER_CONTENT_SECOND)).toBeLessThan(600);
    });
});
