import * as z from "zod";

export const SignUpSchema = z.object({
    email: z.email(),
    name: z.string().min(1),
    password: z.string().min(8),
});
export type SignUpData = z.infer<typeof SignUpSchema>;

const title = z.string().min(1);
const artist = z.string().min(0);
const isPublic = z.boolean();
const isFav = z.boolean();

export const TabInfoSchema = z.object({
    id: z.string().default("-1"),
    title: title.default("Unknown"),
    artist: artist.default(""),
    filename: z.string().default("tab.gp"),
    originalFilename: z.string().default("Unknown"),
    createdAt: z.iso.datetime().default(() => new Date().toISOString()),
    public: isPublic.default(false),
    fav: isFav.default(false),
    // When the tab was last opened (ISO date). Not required so existing
    // config.json files parse fine.
    lastAccessAt: z.iso.datetime().optional(),
    // Detected tuning name (e.g. "Standard", "Drop C", "Drop C#"). Optional so
    // older config.json files parse; the backend backfills it on first listing.
    tuning: z.string().optional(),
});
export type TabInfo = z.infer<typeof TabInfoSchema>;

export const UpdateTabInfoSchema = z.object({
    title,
    artist,
    public: isPublic,
});
export type UpdateTabInfo = z.infer<typeof UpdateTabInfoSchema>;

export const UpdateTabFavSchema = z.object({
    fav: isFav,
});
export type UpdateTabFav = z.infer<typeof UpdateTabFavSchema>;

export const YOUTUBE_VIDEO_ID_REGEX = /^[A-Za-z0-9_-]{11}$/;
export const YoutubeVideoIdSchema = z.string().regex(YOUTUBE_VIDEO_ID_REGEX, "Invalid YouTube video ID: expected an 11-character video ID");
const videoID = YoutubeVideoIdSchema;
const syncMethod = z.enum(["simple", "advanced"]);
const simpleSync = z.number();
const advancedSync = z.string();

export const YoutubeSchema = z.object({
    videoID,
    syncMethod: syncMethod.default("simple"),
    simpleSync: simpleSync.default(0),
    advancedSync: advancedSync.default(""),
});
export type Youtube = z.infer<typeof YoutubeSchema>;

export const YoutubeAddDataSchema = z.object({
    videoID,
});
export type YoutubeData = z.infer<typeof YoutubeAddDataSchema>;

export const FlaggedPointSchema = z.object({
    index: z.number(),
    bar: z.number(),
    occurrence: z.number().default(0),
    support: z.number().optional(),
    hitRate: z.number().optional(),
    bestShiftMs: z.number().optional(),
    bestHitRate: z.number().optional(),
    uncertain: z.boolean().default(false),
    suspicious: z.boolean().default(false),
});

export const SyncReviewSchema = z.object({
    isSyncVerified: z.boolean().default(false),
    pointsUncertain: z.array(z.number()).default([]),
    pointsSuspicious: z.array(z.number()).default([]),
    flagged: z.array(FlaggedPointSchema).default([]),
});
export type SyncReview = z.infer<typeof SyncReviewSchema>;

export const SyncRequestSchema = z.object({
    syncMethod,
    simpleSync,
    advancedSync,
    syncReview: SyncReviewSchema.optional(),
});
export type SyncRequest = z.infer<typeof SyncRequestSchema>;

export const AudioDataSchema = z.object({
    filename: z.string().min(1),
    syncMethod: syncMethod.default("simple"),
    simpleSync: simpleSync.default(0),
    advancedSync: advancedSync.default(""),
    syncReview: SyncReviewSchema.optional(),
});

export type AudioData = z.infer<typeof AudioDataSchema>;

export const ConfigJSONSchema = z.object({
    tab: TabInfoSchema,
    audio: z.array(AudioDataSchema).default([]),
    youtube: z.array(YoutubeSchema).default([]),
});
export type ConfigJSON = z.infer<typeof ConfigJSONSchema>;
