<script>
import { defineComponent } from "vue";
import { isYouTubeVideoId, YOUTUBE_PLAYER_STATE, youtubeErrorMessage } from "../youtube.ts";

let youtubeApiPromise = null;

/**
 * Load the official YouTube IFrame Player API script on demand. Nothing is
 * requested from YouTube until a user explicitly loads a video.
 */
function loadYouTubeApi() {
    if (typeof window.YT !== "undefined" && typeof window.YT.Player === "function") {
        return Promise.resolve(window.YT);
    }

    if (youtubeApiPromise) {
        return youtubeApiPromise;
    }

    youtubeApiPromise = new Promise((resolve, reject) => {
        const previousReady = window.onYouTubePlayerAPIReady;
        window.onYouTubePlayerAPIReady = () => {
            if (typeof previousReady === "function") {
                previousReady();
            }
            resolve(window.YT);
        };

        let script = document.querySelector("script[data-commonriff-youtube-api]");
        if (!script) {
            script = document.createElement("script");
            script.src = "https://www.youtube.com/iframe_api";
            script.async = true;
            script.dataset.commonriffYoutubeApi = "true";
            script.onerror = () => {
                youtubeApiPromise = null;
                reject(new Error("Failed to load the YouTube IFrame Player API."));
            };
            document.head.appendChild(script);
        }
    });

    return youtubeApiPromise;
}

export default defineComponent({
    name: "YouTubePlayerDock",
    props: {
        videoId: {
            type: String,
            default: "",
        },
        active: {
            type: Boolean,
            default: false,
        },
    },
    emits: ["request-load", "ready", "state-change", "playback-rate-change", "error"],
    data() {
        return {
            isLoaded: false,
            isLoading: false,
            errorCode: null,
            errorMessage: "",
        };
    },
    watch: {
        active(isActive) {
            if (!isActive) {
                this.unload();
            }
        },
    },
    created() {
        // Non-reactive YT.Player instance and load bookkeeping.
        this.player = null;
        this.loadGeneration = 0;
        this.pendingSeek = -1;
    },
    beforeUnmount() {
        this.unload();
    },
    methods: {
        async loadVideo(videoId) {
            if (!isYouTubeVideoId(videoId)) {
                this.errorCode = 2;
                this.errorMessage = youtubeErrorMessage(2);
                this.$emit("error", 2);
                return false;
            }
            if (!this.active) {
                return false;
            }

            this.errorCode = null;
            this.errorMessage = "";
            this.isLoading = true;
            this.pendingSeek = -1;
            const generation = ++this.loadGeneration;

            try {
                const YT = await loadYouTubeApi();
                if (generation !== this.loadGeneration || !this.active) {
                    return false;
                }

                if (this.player && this.isLoaded) {
                    this.player.cueVideoById(videoId);
                    this.isLoading = false;
                    return true;
                }

                const host = this.$refs.playerHost;
                if (!host) {
                    this.isLoading = false;
                    return false;
                }
                host.innerHTML = "";
                const playerElement = document.createElement("div");
                host.appendChild(playerElement);

                const ready = Promise.withResolvers();
                let settled = false;
                let player = null;

                player = new YT.Player(playerElement, {
                    host: "https://www.youtube-nocookie.com",
                    width: "100%",
                    height: "100%",
                    videoId,
                    playerVars: {
                        autoplay: 0,
                        playsinline: 1,
                        rel: 0,
                        enablejsapi: 1,
                        origin: window.location.origin,
                    },
                    events: {
                        onReady: () => {
                            if (settled) {
                                return;
                            }
                            settled = true;
                            if (generation !== this.loadGeneration || !this.active) {
                                try {
                                    player?.destroy?.();
                                } catch {
                                    // ignore
                                }
                                ready.resolve(false);
                                return;
                            }
                            this.player = player;
                            this.isLoaded = true;
                            this.isLoading = false;
                            this.$emit("ready");
                            ready.resolve(true);
                        },
                        onStateChange: (event) => {
                            if (generation !== this.loadGeneration) {
                                return;
                            }
                            this.$emit("state-change", event.data);
                        },
                        onPlaybackRateChange: (event) => {
                            if (generation !== this.loadGeneration) {
                                return;
                            }
                            this.$emit("playback-rate-change", event.data);
                        },
                        onError: (event) => {
                            if (generation !== this.loadGeneration) {
                                return;
                            }
                            this.handleError(event.data);
                            if (!settled) {
                                settled = true;
                                this.isLoading = false;
                                // Do not leave a failed embed underneath the message.
                                try {
                                    player?.destroy?.();
                                } catch {
                                    // ignore
                                }
                                if (this.$refs.playerHost) {
                                    this.$refs.playerHost.innerHTML = "";
                                }
                                ready.reject(new Error(this.errorMessage));
                            }
                        },
                    },
                });

                return await ready.promise;
            } catch (e) {
                if (generation === this.loadGeneration) {
                    this.isLoading = false;
                    if (!this.errorMessage) {
                        this.errorMessage = e?.message || "Failed to load the YouTube player.";
                    }
                }
                return false;
            }
        },

        handleError(code) {
            this.errorCode = code;
            this.errorMessage = youtubeErrorMessage(code);
            this.$emit("error", code);
        },

        destroyPlayer() {
            if (this.player) {
                try {
                    this.player.destroy();
                } catch {
                    // ignore
                }
            }
            this.player = null;
            this.pendingSeek = -1;
            if (this.$refs.playerHost) {
                this.$refs.playerHost.innerHTML = "";
            }
        },

        unload() {
            ++this.loadGeneration;
            this.destroyPlayer();
            this.isLoaded = false;
            this.isLoading = false;
            this.errorCode = null;
            this.errorMessage = "";
        },

        isPlayerReady() {
            return !!this.player && this.isLoaded;
        },

        getPlayerState() {
            if (!this.isPlayerReady()) {
                return -1;
            }
            return this.player.getPlayerState?.() ?? -1;
        },

        getDuration() {
            if (!this.isPlayerReady()) {
                return 0;
            }
            const duration = this.player.getDuration?.();
            return Number.isFinite(duration) ? duration : 0;
        },

        getCurrentTime() {
            if (!this.isPlayerReady()) {
                return 0;
            }
            const time = this.player.getCurrentTime?.();
            return Number.isFinite(time) ? time : 0;
        },

        getPlaybackRate() {
            if (!this.isPlayerReady()) {
                return 1;
            }
            return this.player.getPlaybackRate?.() ?? 1;
        },

        setPlaybackRate(value) {
            if (!this.isPlayerReady()) {
                return;
            }
            this.player.setPlaybackRate?.(value);
        },

        getVolume() {
            if (!this.isPlayerReady()) {
                return 100;
            }
            return this.player.getVolume?.() ?? 100;
        },

        setVolume(value) {
            if (!this.isPlayerReady()) {
                return;
            }
            const clamped = Math.max(0, Math.min(100, value));
            this.player.setVolume?.(clamped);
        },

        seekTo(seconds) {
            if (!this.isPlayerReady()) {
                return;
            }
            const state = this.getPlayerState();
            if (
                state !== YOUTUBE_PLAYER_STATE.PAUSED &&
                state !== YOUTUBE_PLAYER_STATE.PLAYING
            ) {
                this.pendingSeek = seconds;
            } else {
                this.player.seekTo?.(seconds, true);
            }
        },

        playVideo() {
            if (!this.isPlayerReady()) {
                return;
            }
            this.player.playVideo?.();
            if (this.pendingSeek >= 0) {
                this.player.seekTo?.(this.pendingSeek, true);
                this.pendingSeek = -1;
            }
        },

        pauseVideo() {
            if (!this.isPlayerReady()) {
                return;
            }
            this.player.pauseVideo?.();
        },
    },
});
</script>

<template>
    <div class="youtube-dock" role="region" aria-label="YouTube player">
        <div class="youtube-frame">
            <div ref="playerHost" class="player-host"></div>

            <!-- Only shown while no iframe exists, so it never covers player controls/branding. -->
            <div v-if="!isLoaded" class="youtube-gate">
                <span v-if="isLoading" class="youtube-status">Loading YouTube player...</span>
                <template v-else>
                    <button type="button" class="btn btn-primary btn-sm" @click="$emit('request-load')">
                        {{ errorMessage ? "Retry" : "Load YouTube player" }}
                    </button>
                    <p v-if="errorMessage" class="youtube-error" role="alert">{{ errorMessage }}</p>
                    <p v-else class="youtube-hint">Video ID: {{ videoId }}</p>
                </template>
            </div>
        </div>

        <!-- Displayed below the iframe, never overlaid on the player. -->
        <p v-if="errorMessage && isLoaded" class="youtube-error youtube-error-below" role="alert">
            {{ errorMessage }}
        </p>
    </div>
</template>

<style scoped lang="scss">
.youtube-dock {
    position: fixed;
    right: 16px;
    bottom: 76px;
    z-index: 950;
    box-sizing: content-box;
    width: 480px;
    min-width: 480px;
    min-height: 270px;
    background: #1f2328;
    border: 1px solid #3c3b40;
    border-radius: 8px;
    box-shadow: 0 8px 24px rgba(0, 0, 0, 0.45);
    overflow: hidden;
}

.youtube-frame {
    position: relative;
    width: 100%;
    aspect-ratio: 16 / 9;
    min-height: 270px;
    background: #000;
}

.player-host {
    position: absolute;
    inset: 0;
    width: 100%;
    height: 100%;

    :deep(iframe) {
        display: block;
        width: 100%;
        height: 100%;
        border: 0;
    }
}

.youtube-gate {
    position: absolute;
    inset: 0;
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    gap: 10px;
    padding: 12px;
    text-align: center;
    color: #d6d6d6;
    background: #1f2328;
}

.youtube-status,
.youtube-hint {
    margin: 0;
    color: #aab3c0;
    font-size: 0.9rem;
}

.youtube-error {
    margin: 0;
    color: #ffb4b4;
    font-size: 0.9rem;
}

.youtube-error-below {
    padding: 10px 12px;
    background: #2b1b1b;
    border-top: 1px solid #5a2a2a;
}

@media (max-width: 768px) {
    .youtube-dock {
        right: 8px;
        left: 8px;
        bottom: 68px;
        box-sizing: border-box;
        width: auto;
        max-width: 480px;
        min-width: 200px;
        min-height: 200px;
        margin: 0 auto;
    }

    .youtube-frame {
        min-height: 0;
    }
}
</style>
