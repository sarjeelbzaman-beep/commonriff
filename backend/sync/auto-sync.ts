import * as path from "@std/path";
import { getConfigJSON, getTab, getTabFilePath, updateAudio } from "../tab.ts";
import { dataDir, getSourceDir, getWorkerScriptDir, tabDir } from "../util.ts";
import { extractTimeline } from "../timeline.ts";
import { resolvePython } from "../tools.ts";
import type { SyncReview } from "../zod.ts";

interface SyncPointResult {
    bar: number;
    occurrence?: number;
    ms: number;
}

interface FlaggedPointResult {
    index: number;
    bar: number;
    occurrence?: number;
    support?: number;
    hitRate?: number;
    bestShiftMs?: number;
    bestHitRate?: number;
    uncertain?: boolean;
    suspicious?: boolean;
}

export interface AutoSyncOptions {
    /** Force bar 0 to start at this audio time (ms). */
    startTimeMs?: number;
    /** Master bar index (0-based) whose existing sync time anchors a suffix resync. */
    referenceBar?: number;
    referenceOccurrence?: number;
    /** Optional explicit audio time (ms) for the reference bar. */
    referenceTimeMs?: number;
    /** Note-tolerant fallback: match performed bar structure instead of notes/drums. */
    structureOnly?: boolean;
}

export interface AutoSyncResult {
    syncMethod: "simple" | "advanced";
    simpleSync: number;
    tabBpm: number;
    audioBpm: number;
    scale: number;
    offsetMs: number;
    syncPoints: SyncPointResult[];
    advancedSync: string;
    hasRepeats: boolean;
    confidenceZ: number;
    confidenceLevel: string;
    simpleConfidenceZ: number;
    advancedConfidenceZ: number;
    isSyncVerified: boolean;
    pointsUncertain: number[];
    pointsSuspicious: number[];
    flaggedPoints: FlaggedPointResult[];
    review: SyncReview;
    startTimeMs: number | null;
    referenceBar: number | null;
    structureOnly: boolean;
}

async function workerScriptPath(): Promise<string> {
    return path.join(await getWorkerScriptDir(), "analyze.py");
}

/**
 * Prefer the isolated worker virtualenv, but fall back to a system Python so the
 * app still runs if the venv has not been created (the worker deps must then be
 * installed in that interpreter).
 */
async function resolveWorkerPython(): Promise<string> {
    const ext = Deno.build.os === "windows" ? "Scripts/python.exe" : "bin/python";
    const candidates: string[] = [];
    if (Deno.build.standalone) {
        // A venv shipped next to the .exe (real files on disk).
        candidates.push(path.join(path.dirname(Deno.execPath()), "sync", "worker", ".venv", ext));
        candidates.push(path.join(dataDir, "worker", ".venv", ext));
    }
    candidates.push(path.join(getSourceDir(), "sync", "worker", ".venv", ext));
    for (const candidate of candidates) {
        try {
            await Deno.stat(candidate);
            return candidate;
        } catch {
            // keep looking
        }
    }
    return await resolvePython();
}

function toAdvancedSync(syncPoints: SyncPointResult[]): string {
    return syncPoints.map((p) => `\\sync ${p.bar} ${p.occurrence ?? 0} ${p.ms}`).join("\n");
}

function parseAdvancedSyncPoints(text: string): SyncPointResult[] {
    const points: SyncPointResult[] = [];
    for (const line of text.split("\n")) {
        const m = line.trim().match(/^\\sync\s+(\d+)\s+(\d+)\s+(-?\d+)/);
        if (m) {
            points.push({
                bar: parseInt(m[1], 10),
                occurrence: parseInt(m[2], 10),
                ms: parseInt(m[3], 10),
            });
        }
    }
    return points;
}

/**
 * Automatically compute sync points that lock a tab's audio backing track to
 * the tab timeline, and persist them as `advancedSync` on the audio entry.
 */
export async function autoSyncAudio(
    tabId: string,
    filename: string,
    method: "auto" | "simple" | "advanced" = "auto",
    options: AutoSyncOptions = {},
): Promise<AutoSyncResult> {
    const tab = await getTab(tabId);

    const tabPath = getTabFilePath(tab);
    const tabBytes = await Deno.readFile(tabPath);
    const timeline = extractTimeline(tabBytes);

    const audioPath = path.join(tabDir, tabId, filename);
    try {
        await Deno.stat(audioPath);
    } catch {
        throw new Error("Audio file not found");
    }

    // Optional "reference bar" partial resync: keep points before the chosen
    // performed bar, re-align from that bar onward anchored to its existing time.
    let runTimeline: typeof timeline = timeline;
    let runMethod: "auto" | "simple" | "advanced" = method;
    let startTimeMs: number | undefined = options.startTimeMs;
    let referenceBarIndex = -1;
    let prefixPoints: SyncPointResult[] = [];
    let previousReview: SyncReview | undefined;

    if (options.referenceBar !== undefined) {
        const performed = timeline.performedBars && timeline.performedBars.length ? timeline.performedBars : timeline.bars.map((b) => ({
            barIndex: b.index,
            occurrence: 0,
            startMs: b.startMs,
            endMs: b.endMs,
        }));
        const occurrence = options.referenceOccurrence ?? 0;
        referenceBarIndex = performed.findIndex((b) => b.barIndex === options.referenceBar && (b.occurrence ?? 0) === occurrence);
        if (referenceBarIndex < 0) {
            throw new Error(
                `Reference bar ${options.referenceBar}${occurrence ? ` (occurrence ${occurrence})` : ""} was not found in this tab`,
            );
        }

        const config = await getConfigJSON(tabId);
        const audioEntry = config?.audio.find((a) => a.filename === filename);
        if (!audioEntry) {
            throw new Error("Audio file not found in tab config");
        }
        const existing = parseAdvancedSyncPoints(audioEntry.advancedSync ?? "");
        const existingPoint = existing.find((p) => p.bar === options.referenceBar && (p.occurrence ?? 0) === occurrence);
        const anchorMs = options.referenceTimeMs ?? existingPoint?.ms;
        if (anchorMs === undefined || !Number.isFinite(anchorMs)) {
            throw new Error(
                "The reference bar has no existing sync time; run Auto Sync first or provide referenceTimeMs",
            );
        }
        const performedIndexOf = (p: SyncPointResult) => performed.findIndex((b) => b.barIndex === p.bar && (b.occurrence ?? 0) === (p.occurrence ?? 0));
        prefixPoints = existing
            .filter((p) => {
                const idx = performedIndexOf(p);
                return idx >= 0 && idx < referenceBarIndex;
            })
            .map((p) => ({ bar: p.bar, occurrence: p.occurrence ?? 0, ms: p.ms }))
            .sort((a, b) => performedIndexOf(a) - performedIndexOf(b));
        previousReview = audioEntry.syncReview;

        const baseTabMs = performed[referenceBarIndex].startMs;
        const shiftOnset = <T extends { timeMs: number }>(o: T): T => (
            { ...o, timeMs: o.timeMs - baseTabMs }
        );
        runTimeline = {
            ...timeline,
            performedBars: performed.slice(referenceBarIndex).map((b) => ({
                ...b,
                startMs: b.startMs - baseTabMs,
                endMs: b.endMs - baseTabMs,
            })),
            drumOnsets: (timeline.drumOnsets || []).filter((o) => o.timeMs >= baseTabMs).map(shiftOnset),
            noteOnsets: (timeline.noteOnsets || []).filter((o) => o.timeMs >= baseTabMs).map(shiftOnset),
        };
        startTimeMs = anchorMs;
        // A suffix resync must emit per-bar points; never degrade to one offset.
        runMethod = "advanced";
    }

    const tmpTimeline = await Deno.makeTempFile({ suffix: ".json" });
    await Deno.writeTextFile(tmpTimeline, JSON.stringify(runTimeline));

    // Prefer an isolated drums stem (produced by the app's Demucs separator) for
    // onset/beat detection when it exists.
    const drumsStemPath = path.join(
        tabDir,
        tabId,
        `${path.parse(filename).name}_drums.ogg`,
    );
    let drumsArg: string | null = null;
    try {
        await Deno.stat(drumsStemPath);
        drumsArg = drumsStemPath;
    } catch {
        // No drums stem yet - use the full mix.
    }

    const workerOptions: Record<string, unknown> = {};
    if (startTimeMs !== undefined && Number.isFinite(startTimeMs)) {
        workerOptions.startTimeMs = startTimeMs;
    }
    if (options.structureOnly) {
        workerOptions.structureOnly = true;
    }

    const workerArgs = [await workerScriptPath(), tmpTimeline, audioPath, drumsArg ?? "-", runMethod];
    if (Object.keys(workerOptions).length) {
        workerArgs.push(JSON.stringify(workerOptions));
    }

    let result: {
        syncMethod?: string;
        simpleSync?: number;
        tabBpm: number;
        audioBpm: number;
        scale: number;
        offsetMs: number;
        syncPoints: SyncPointResult[];
        confidenceZ?: number;
        confidenceLevel?: string;
        simpleConfidenceZ?: number;
        advancedConfidenceZ?: number;
        isSyncVerified?: boolean;
        pointsUncertain?: number[];
        pointsSuspicious?: number[];
        flaggedPoints?: FlaggedPointResult[];
    };
    try {
        const python = await resolveWorkerPython();
        const command = new Deno.Command(python, {
            args: workerArgs,
            stdout: "piped",
            stderr: "piped",
        });
        const { code, stdout, stderr } = await command.output();
        const stdoutText = new TextDecoder().decode(stdout);
        const stderrText = new TextDecoder().decode(stderr);

        if (code !== 0) {
            if (/ModuleNotFoundError|No module named/i.test(stderrText)) {
                throw new Error(
                    "The sync engine's Python dependencies are missing. Install them with:\n" +
                        `  "${python}" -m pip install -r sync/worker/requirements.txt`,
                );
            }
            throw new Error(
                `auto-sync worker failed (${code}): ${stderrText.trim() || stdoutText.trim()}`,
            );
        }

        result = JSON.parse(stdoutText);
    } finally {
        await Deno.remove(tmpTimeline).catch(() => {});
    }

    // Prefer the simple (offset-only) sync unless the worker found the drums
    // need a tempo-scale correction (advanced).
    const useSimple = result.syncMethod === "simple" &&
        typeof result.simpleSync === "number" && referenceBarIndex < 0;

    let finalPoints: SyncPointResult[] = (result.syncPoints ?? []).map((p) => ({
        bar: p.bar,
        occurrence: p.occurrence ?? 0,
        ms: p.ms,
    }));

    let review: SyncReview = {
        isSyncVerified: result.isSyncVerified === true,
        pointsUncertain: [...(result.pointsUncertain ?? [])],
        pointsSuspicious: [...(result.pointsSuspicious ?? [])],
        flagged: (result.flaggedPoints ?? []).map((f) => ({
            ...f,
            occurrence: f.occurrence ?? 0,
            uncertain: f.uncertain === true,
            suspicious: f.suspicious === true,
        })),
    };

    if (referenceBarIndex >= 0) {
        finalPoints = [...prefixPoints, ...finalPoints];
        for (let i = 1; i < finalPoints.length; i++) {
            if (finalPoints[i].ms < finalPoints[i - 1].ms) {
                finalPoints[i].ms = finalPoints[i - 1].ms;
            }
        }
        const prefixFlags = (previousReview?.flagged ?? []).filter((f) => f.index < referenceBarIndex);
        const prefixUncertain = (previousReview?.pointsUncertain ?? []).filter((i) => i < referenceBarIndex);
        const prefixSuspicious = (previousReview?.pointsSuspicious ?? []).filter((i) => i < referenceBarIndex);
        review = {
            isSyncVerified: result.isSyncVerified === true &&
                prefixSuspicious.length === 0 && prefixUncertain.length === 0,
            pointsUncertain: [
                ...prefixUncertain,
                ...(result.pointsUncertain ?? []).map((i) => referenceBarIndex + i),
            ],
            pointsSuspicious: [
                ...prefixSuspicious,
                ...(result.pointsSuspicious ?? []).map((i) => referenceBarIndex + i),
            ],
            flagged: [
                ...prefixFlags,
                ...(result.flaggedPoints ?? []).map((f) => ({
                    ...f,
                    index: referenceBarIndex + f.index,
                    occurrence: f.occurrence ?? 0,
                    uncertain: f.uncertain === true,
                    suspicious: f.suspicious === true,
                })),
            ],
        };
    }

    const advancedSync = useSimple ? "" : toAdvancedSync(finalPoints);

    await updateAudio(tab, filename, {
        syncMethod: useSimple ? "simple" : "advanced",
        simpleSync: useSimple ? result.simpleSync! : 0,
        advancedSync,
        syncReview: review,
    });

    return {
        syncMethod: useSimple ? "simple" : "advanced",
        simpleSync: useSimple ? result.simpleSync! : 0,
        tabBpm: result.tabBpm,
        audioBpm: result.audioBpm,
        scale: result.scale,
        offsetMs: result.offsetMs,
        syncPoints: finalPoints,
        advancedSync,
        hasRepeats: timeline.hasRepeats,
        confidenceZ: result.confidenceZ ?? 0,
        confidenceLevel: result.confidenceLevel ?? "unknown",
        simpleConfidenceZ: result.simpleConfidenceZ ?? 0,
        advancedConfidenceZ: result.advancedConfidenceZ ?? 0,
        isSyncVerified: review.isSyncVerified,
        pointsUncertain: review.pointsUncertain,
        pointsSuspicious: review.pointsSuspicious,
        flaggedPoints: review.flagged,
        review,
        startTimeMs: startTimeMs ?? null,
        referenceBar: options.referenceBar ?? null,
        structureOnly: options.structureOnly === true,
    };
}
