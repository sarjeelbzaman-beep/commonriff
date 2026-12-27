<script>
import { defineComponent } from "vue";
import { notify } from "../notify.js";
import { baseURL, checkFetch, getSetting } from "../app.js";
import { isLoggedIn } from "../auth-client.js";
import { supportedFormatCommaString } from "../../../backend/common.js";
import TabItem from "../components/TabItem.vue";

/**
 * Which dimension the library is grouped by first. `tuning` means
 * "Tuning -> Artist", `artist` means "Artist -> Tuning". Stored so the choice
 * survives reloads; tuning-first is the default because it is the most useful
 * way to browse a guitar/metal library.
 */
const GROUP_ORDER_KEY = "homeGroupOrder";

export default defineComponent({
    components: {
        TabItem,
    },

    data() {
        return {
            tabList: [],
            ready: false,
            isLoggedIn: false,
            searchQuery: "",
            setting: {},
            recentLimit: 8,
            importing: false,
            dragActive: false,
            supportedFormatCommaString,
            tuningFilter: "",
            collapsedGroups: {},
            groupOrder: localStorage.getItem(GROUP_ORDER_KEY) === "artist" ? "artist" : "tuning",
        };
    },

    async mounted() {
        this.isLoggedIn = await isLoggedIn();
        this.setting = getSetting();
        await this.loadTabs();
        this.ready = true;

        await this.$nextTick();
        this.$refs.searchInput?.focus();
    },

    computed: {
        filteredTabList() {
            let list = this.tabList;

            const query = this.searchQuery.trim().toLowerCase();
            if (query) {
                list = list.filter((tab) => {
                    const title = (tab.title || "").toLowerCase();
                    const artist = (tab.artist || "").toLowerCase();
                    return title.includes(query) || artist.includes(query);
                });
            }

            if (this.tuningFilter) {
                list = list.filter((tab) => (tab.tuning || "") === this.tuningFilter);
            }

            return list;
        },

        isSearching() {
            return this.searchQuery.trim().length > 0;
        },

        // Distinct tuning names present in the library, in a sensible order.
        tuningOptions() {
            const set = new Set();
            for (const tab of this.tabList) {
                if (tab.tuning) {
                    set.add(tab.tuning);
                }
            }
            return [...set].sort((a, b) => this.tuningRank(a) - this.tuningRank(b) || a.localeCompare(b));
        },

        // How many tabs live in each tuning (for the filter chips).
        tuningCounts() {
            const counts = {};
            for (const tab of this.tabList) {
                const name = tab.tuning || "Unknown tuning";
                counts[name] = (counts[name] || 0) + 1;
            }
            return counts;
        },

        artistCount() {
            const set = new Set();
            for (const tab of this.tabList) {
                const artist = (tab.artist || "").trim().toLowerCase();
                if (artist) {
                    set.add(artist);
                }
            }
            return set.size;
        },

        favoritedTabs() {
            return this.tabList.filter((tab) => tab.fav);
        },

        // Tabs the user opened most recently (tracked via lastAccessAt in KV).
        recentTabs() {
            const opened = this.tabList
                .filter((tab) => tab.lastAccessAt)
                .sort((a, b) => new Date(b.lastAccessAt).getTime() - new Date(a.lastAccessAt).getTime());
            return opened.slice(0, this.recentLimit);
        },

        // The grouped library view: primary group -> artist subgroups.
        libraryGroups() {
            return this.buildGroups(this.filteredTabList, this.groupOrder);
        },
    },

    methods: {
        handleFavToggled() {
            // Force re-render by creating a new array reference
            this.tabList = [...this.tabList];
        },

        setGroupOrder(order) {
            if (this.groupOrder === order) {
                return;
            }
            this.groupOrder = order;
            localStorage.setItem(GROUP_ORDER_KEY, order);
            // Collapse keys are namespaced per grouping, so start fresh.
            this.collapsedGroups = {};
        },

        // Order for tuning groups (common guitar/metal tunings first).
        tuningRank(name) {
            const order = [
                "Standard",
                "D# Standard",
                "D Standard",
                "C# Standard",
                "C Standard",
                "B Standard",
                "A Standard",
                "Drop D",
                "Drop C#",
                "Drop C",
                "Drop B",
                "Drop A",
                "Drop E",
                "DADGAD",
            ];
            const i = order.indexOf(name);
            return i === -1 ? 999 : i;
        },

        /**
         * Accent hue for a tuning, so each tuning gets a distinct (but
         * consistent) colour in the headers and filter chips.
         */
        tuningHue(name) {
            const key = (name || "").toLowerCase().trim();
            const map = {
                "standard": 212,
                "e standard": 212,
                "d# standard": 200,
                "eb standard": 200,
                "d standard": 190,
                "c# standard": 178,
                "db standard": 178,
                "c standard": 166,
                "b standard": 154,
                "a standard": 142,
                "drop d": 38,
                "drop c#": 33,
                "drop db": 33,
                "drop c": 27,
                "drop b": 19,
                "drop a": 13,
                "drop e": 46,
                "dadgad": 285,
                "unknown tuning": 0,
            };
            if (key in map) {
                return map[key];
            }
            let h = 0;
            for (let i = 0; i < key.length; i++) {
                h = (h * 31 + key.charCodeAt(i)) % 360;
            }
            return h;
        },

        /**
         * Group `tabs` by `primary` ("tuning" or "artist"), then by the other
         * dimension into `subgroups`. Groups are ordered by tuning rank (for
         * tuning) or alphabetically (for artist); subgroups are always
         * alphabetical.
         */
        buildGroups(tabs, primary) {
            const nameOf = (tab) => {
                if (primary === "tuning") {
                    return tab.tuning || "Unknown tuning";
                }
                return (tab.artist || "").trim() || "Unknown Artist";
            };
            const secondaryOf = (tab) => {
                if (primary === "tuning") {
                    return (tab.artist || "").trim() || "Unknown Artist";
                }
                return tab.tuning || "Unknown tuning";
            };

            const order = primary === "tuning" ? this.tuningOrder : (a, b) => a.localeCompare(b);
            const byTitle = (a, b) => (a.title || "").localeCompare(b.title || "");

            const map = new Map();
            for (const tab of tabs) {
                const name = nameOf(tab);
                const key = `${primary}:${name.toLowerCase()}`;
                if (!map.has(key)) {
                    map.set(key, { key, title: name, tabs: [] });
                }
                map.get(key).tabs.push(tab);
            }

            const groups = [...map.values()].sort((a, b) => order(a.title, b.title));
            for (const group of groups) {
                group.tabs.sort(byTitle);
                group.count = group.tabs.length;
                group.hue = primary === "tuning" ? this.tuningHue(group.title) : 214;

                const subMap = new Map();
                for (const tab of group.tabs) {
                    const name = secondaryOf(tab);
                    const key = `${group.key}|${primary === "tuning" ? "artist" : "tuning"}:${name.toLowerCase()}`;
                    if (!subMap.has(key)) {
                        subMap.set(key, { key, title: name, tabs: [] });
                    }
                    subMap.get(key).tabs.push(tab);
                }

                group.subgroups = [...subMap.values()].sort((a, b) => a.title.localeCompare(b.title));
                for (const sub of group.subgroups) {
                    sub.tabs.sort(byTitle);
                    sub.count = sub.tabs.length;
                }
            }

            return groups;
        },

        // comparator: tuning rank first, then alphabetical
        tuningOrder(a, b) {
            return this.tuningRank(a) - this.tuningRank(b) || a.localeCompare(b);
        },

        toggleGroup(key) {
            this.collapsedGroups = { ...this.collapsedGroups, [key]: !this.collapsedGroups[key] };
        },

        isCollapsed(key) {
            return !!this.collapsedGroups[key];
        },

        collapseAll(collapsed) {
            const state = {};
            if (collapsed) {
                for (const group of this.libraryGroups) {
                    state[group.key] = true;
                    for (const sub of group.subgroups || []) {
                        state[sub.key] = true;
                    }
                }
            }
            this.collapsedGroups = state;
        },

        async loadTabs() {
            try {
                const res = await fetch(baseURL + "/api/tabs", { credentials: "include" });
                const data = await res.json();
                // The API can return { ok: false } without a tabs array (e.g. an
                // expired session), so guard against assigning undefined.
                this.tabList = Array.isArray(data.tabs) ? data.tabs : [];
            } catch (error) {
                notify({
                    text: error.message,
                    type: "error",
                });
            }
        },

        openFilePicker() {
            this.$refs.tabFileInput?.click();
        },

        onFilePicked(event) {
            const files = event.target?.files;
            this.importFromFiles(files);
            event.target.value = "";
        },

        onDrop(event) {
            this.dragActive = false;
            this.importFromFiles(event.dataTransfer?.files);
        },

        async importFromFiles(fileList) {
            const files = Array.from(fileList || []).filter((f) => /\.(gp|gpx|gp3|gp4|gp5|musicxml|capx)$/i.test(f.name));
            if (!files.length || this.importing) {
                return;
            }
            this.importing = true;
            try {
                let lastId = null;
                for (const file of files) {
                    const form = new FormData();
                    form.append("file", file, file.name);
                    const res = await fetch(baseURL + "/api/new-tab", {
                        method: "POST",
                        credentials: "include",
                        body: form,
                    });
                    await checkFetch(res);
                    const data = await res.json();
                    lastId = data.id;
                }
                notify({
                    text: files.length === 1 ? "Tab imported" : `Imported ${files.length} tabs`,
                    type: "success",
                });
                if (files.length === 1 && lastId) {
                    this.$router.push(`/tab/${lastId}`);
                } else {
                    await this.loadTabs();
                }
            } catch (e) {
                notify({
                    text: e.message || "Import failed",
                    type: "error",
                });
            } finally {
                this.importing = false;
            }
        },

        async deleteTab(id, title, artist) {
            if (!confirm(`Are you sure you want to delete ${artist} - ${title}?`)) return;

            try {
                const res = await fetch(baseURL + `/api/tab/${id}`, {
                    method: "DELETE",
                    credentials: "include",
                });

                if (res.status === 200) {
                    this.tabList = this.tabList.filter((tab) => tab.id !== id);

                    notify({
                        text: "Tab deleted successfully",
                        type: "success",
                    });
                } else {
                    const data = await res.json();
                    throw new Error(data.message || "Failed to delete tab");
                }
            } catch (error) {
                notify({
                    text: error.message,
                    type: "error",
                });
            }
        },
    },
});
</script>

<template>
    <div class="home">
        <div v-if="!ready" class="home-loading text-center py-5">
            <div class="spinner-border text-secondary" role="status" aria-label="Loading">
                <span class="visually-hidden">Loading...</span>
            </div>
        </div>

        <template v-else>
            <!-- Hero: library stats -->
            <header class="home-hero">
                <div class="hero-title">
                    <span class="hero-eyebrow">Library</span>
                    <h1>Your Tabs</h1>
                    <div class="hero-stats">
                        <span class="stat-pill" data-testid="tab-count"><b>{{ tabList.length }}</b> tabs</span>
                        <span class="stat-pill"><b>{{ artistCount }}</b> artists</span>
                        <span class="stat-pill"><b>{{ tuningOptions.length }}</b> tunings</span>
                    </div>
                </div>
            </header>

            <!-- Import hub -->
            <section class="import-hub" aria-label="Import tabs">
                <div
                    class="import-card file-import"
                    :class="{ dragging: dragActive }"
                    @dragover.prevent="dragActive = true"
                    @dragleave.prevent="dragActive = false"
                    @drop.prevent="onDrop"
                >
                    <input
                        ref="tabFileInput"
                        type="file"
                        :accept="supportedFormatCommaString"
                        multiple
                        hidden
                        @change="onFilePicked"
                    />
                    <div class="import-card-head">
                        <div class="import-icon">
                            <font-awesome-icon :icon='["fas", "file"]' />
                        </div>
                        <div>
                            <h2>Import a tab file</h2>
                            <p>Drag and drop a Guitar Pro, MusicXML or Capx file anywhere on this card.</p>
                        </div>
                    </div>
                    <div class="file-drop-area">
                        <font-awesome-icon :icon='["fas", "file"]' />
                        <span>Drop files here</span>
                    </div>
                    <div class="file-import-actions">
                        <button
                            class="btn btn-primary"
                            type="button"
                            :disabled="importing"
                            @click="openFilePicker"
                        >
                            {{ importing ? "Importing..." : "Choose files" }}
                        </button>
                        <span class="upload-hint">{{ supportedFormatCommaString }}</span>
                    </div>
                </div>
            </section>

            <!-- Toolbar: search + grouping controls -->
            <div class="home-toolbar">
                <div class="input-group search-group">
                    <span class="input-group-text">
                        <font-awesome-icon icon="magnifying-glass" />
                    </span>
                    <input
                        type="text"
                        class="form-control search-input"
                        v-model="searchQuery"
                        placeholder="Search by title or artist..."
                        ref="searchInput"
                        aria-label="Search tabs"
                    />
                    <button
                        v-if="searchQuery"
                        class="btn clear-btn"
                        type="button"
                        @click="searchQuery = ''"
                        aria-label="Clear search"
                    >
                        <font-awesome-icon icon="xmark" />
                    </button>
                </div>

                <div class="view-controls">
                    <div class="segmented" role="group" aria-label="Group library by">
                        <button
                            type="button"
                            :class="{ active: groupOrder === 'tuning' }"
                            @click="setGroupOrder('tuning')"
                            title="Group by tuning, then artist"
                        >
                            Tuning → Artist
                        </button>
                        <button
                            type="button"
                            :class="{ active: groupOrder === 'artist' }"
                            @click="setGroupOrder('artist')"
                            title="Group by artist, then tuning"
                        >
                            Artist → Tuning
                        </button>
                    </div>

                    <div class="collapse-controls">
                        <button class="btn btn-sm btn-outline-secondary" @click="collapseAll(true)">Collapse</button>
                        <button class="btn btn-sm btn-outline-secondary" @click="collapseAll(false)">Expand</button>
                    </div>
                </div>
            </div>

            <!-- Tuning filter chips -->
            <div class="tuning-chips" v-if="tuningOptions.length > 1">
                <button
                    class="chip"
                    :class="{ active: !tuningFilter }"
                    @click="tuningFilter = ''"
                >
                    All <span class="chip-count">{{ tabList.length }}</span>
                </button>
                <button
                    v-for="t in tuningOptions"
                    :key="t"
                    class="chip"
                    :class="{ active: tuningFilter === t }"
                    :style="{ '--chip-hue': tuningHue(t) }"
                    @click="tuningFilter = tuningFilter === t ? '' : t"
                >
                    {{ t }} <span class="chip-count">{{ tuningCounts[t] }}</span>
                </button>
            </div>

            <!-- Quick access: recent + favorites, kept out of the way -->
            <details class="quick-access" v-if="recentTabs.length || favoritedTabs.length">
                <summary>
                    <span class="qa-caret">▸</span>
                    <span class="qa-title">Quick access</span>
                    <span class="qa-meta">
                        <span v-if="favoritedTabs.length">★ {{ favoritedTabs.length }} favorites</span>
                        <span v-if="recentTabs.length">🕘 {{ recentTabs.length }} recent</span>
                    </span>
                </summary>

                <div class="qa-grid">
                    <section class="box box-right qa-panel" v-if="favoritedTabs.length">
                        <h4>Favorites</h4>
                        <TabItem
                            v-for="tab in favoritedTabs"
                            :key="`fav-${tab.id}`"
                            :tab="tab"
                            :show-artist="true"
                            @delete="deleteTab"
                            @favToggled="handleFavToggled"
                        />
                    </section>

                    <section class="box box-left qa-panel" v-if="recentTabs.length">
                        <h4>Recent</h4>
                        <TabItem
                            v-for="tab in recentTabs"
                            :key="`recent-${tab.id}`"
                            :tab="tab"
                            :show-artist="true"
                            @delete="deleteTab"
                            @favToggled="handleFavToggled"
                        />
                    </section>
                </div>
            </details>

            <!-- Library -->
            <main class="home-col-tablist home-library">
                <!-- Flat results while searching -->
                <template v-if="isSearching">
                    <div class="flat-head" v-if="filteredTabList.length">
                        {{ filteredTabList.length }} result{{ filteredTabList.length === 1 ? "" : "s" }} for
                        "{{ searchQuery }}"
                    </div>

                    <div class="flat-list">
                        <TabItem
                            v-for="tab in filteredTabList"
                            :key="tab.id"
                            :tab="tab"
                            :show-artist="true"
                            @delete="deleteTab"
                            @favToggled="handleFavToggled"
                        />
                    </div>

                    <div v-if="filteredTabList.length === 0" class="empty-state text-center">
                        <p class="text-muted">No tabs found for "{{ searchQuery }}"</p>
                        <button class="btn btn-sm btn-outline-secondary" @click="searchQuery = ''">
                            Clear search
                        </button>
                    </div>
                </template>

                <!-- Grouped library: tuning -> artist (or artist -> tuning) -->
                <template v-else>
                    <section
                        v-for="group in libraryGroups"
                        :key="group.key"
                        class="tuning-section"
                        :style="{ '--tuning-hue': group.hue }"
                    >
                        <header
                            class="tuning-header"
                            @click="toggleGroup(group.key)"
                            @keyup.enter="toggleGroup(group.key)"
                            role="button"
                            tabindex="0"
                        >
                            <span class="caret">{{ isCollapsed(group.key) ? "▸" : "▾" }}</span>
                            <span class="tuning-name">{{ group.title }}</span>
                            <span class="count-pill">{{ group.count }}</span>
                        </header>

                        <div v-show="!isCollapsed(group.key)" class="tuning-body">
                            <div v-for="sub in group.subgroups" :key="sub.key" class="artist-block">
                                <h5
                                    class="artist-header"
                                    @click="toggleGroup(sub.key)"
                                    @keyup.enter="toggleGroup(sub.key)"
                                    role="button"
                                    tabindex="0"
                                >
                                    <span class="caret">{{ isCollapsed(sub.key) ? "▸" : "▾" }}</span>
                                    <span class="artist-name">{{ sub.title }}</span>
                                    <span class="count-pill subtle">{{ sub.count }}</span>
                                </h5>

                                <div v-show="!isCollapsed(sub.key)" class="artist-body">
                                    <TabItem
                                        v-for="tab in sub.tabs"
                                        :key="tab.id"
                                        :tab="tab"
                                        :show-artist="false"
                                        :show-tuning="false"
                                        @delete="deleteTab"
                                        @favToggled="handleFavToggled"
                                    />
                                </div>
                            </div>
                        </div>
                    </section>

                    <div v-if="libraryGroups.length === 0" class="empty-state">
                        <p class="text-muted">No tabs yet. Import a tab file above to get started.</p>
                    </div>
                </template>
            </main>
        </template>
    </div>
</template>

<style scoped lang="scss">
@import "../styles/vars.scss";

.home {
    max-width: 1120px;
    margin: 0 auto;
    padding: 0 22px 96px;
}

.home-loading {
    color: $color2-dark;
}

/* ---------------- Hero ---------------- */
.home-hero {
    display: flex;
    flex-wrap: wrap;
    align-items: flex-end;
    justify-content: space-between;
    gap: 16px;
    padding: 34px 2px 22px;

    .hero-title {
        display: flex;
        flex-direction: column;
        align-items: flex-start;
        gap: 6px;
    }

    .hero-eyebrow {
        font-size: 0.72rem;
        font-weight: 600;
        letter-spacing: 0.14em;
        text-transform: uppercase;
        color: #818cf8;
    }

    h1 {
        margin: 0;
        font-size: 2.35rem;
        font-weight: 700;
        letter-spacing: -0.03em;
        line-height: 1.05;
    }

    .hero-stats {
        margin-top: 8px;
        display: flex;
        flex-wrap: wrap;
        align-items: center;
        gap: 8px;
        font-size: 0.84rem;

        .stat-pill {
            display: inline-flex;
            align-items: baseline;
            gap: 5px;
            padding: 5px 12px;
            border-radius: 999px;
            background: rgba(255, 255, 255, 0.045);
            border: 1px solid rgba(255, 255, 255, 0.08);
            color: $color2-dark;
            white-space: nowrap;

            b {
                color: #e5e7eb;
                font-weight: 650;
            }
        }
    }
}

/* ---------------- Import hub ---------------- */
.import-hub {
    display: grid;
    grid-template-columns: 1fr;
    gap: 16px;
    align-items: stretch;
    margin-bottom: 26px;
}

.import-card {
    padding: 18px;
    border-radius: 16px;
    border: 1px solid rgba(255, 255, 255, 0.08);
    background: linear-gradient(180deg, rgba(255, 255, 255, 0.05), rgba(255, 255, 255, 0.022));
    box-shadow: 0 10px 28px rgba(0, 0, 0, 0.14);
    transition: border-color 0.15s, background 0.15s, transform 0.15s;
}

.import-card-head {
    display: flex;
    align-items: flex-start;
    gap: 12px;
    margin-bottom: 14px;

    h2 {
        margin: 0 0 4px;
        font-size: 0.98rem;
        font-weight: 650;
        letter-spacing: -0.01em;
    }

    p {
        margin: 0;
        color: #8b95a5;
        font-size: 0.82rem;
        line-height: 1.4;
    }
}

.import-icon {
    width: 38px;
    height: 38px;
    flex-shrink: 0;
    border-radius: 10px;
    display: flex;
    align-items: center;
    justify-content: center;
    background: rgba(99, 102, 241, 0.16);
    color: #a5b4fc;
    font-size: 17px;
}

.file-import {
    display: flex;
    flex-direction: column;
    justify-content: space-between;

    &.dragging {
        border-color: rgba(129, 140, 248, 0.75);
        background: rgba(99, 102, 241, 0.1);
    }

    .file-drop-area {
        flex: 1;
        display: flex;
        flex-direction: column;
        align-items: center;
        justify-content: center;
        gap: 6px;
        min-height: 74px;
        margin-bottom: 12px;
        border: 1px dashed rgba(255, 255, 255, 0.16);
        border-radius: 10px;
        background: rgba(0, 0, 0, 0.13);
        color: #7f8a99;
        font-size: 0.8rem;

        svg {
            font-size: 18px;
            opacity: 0.7;
        }
    }

    &.dragging .file-drop-area {
        border-color: rgba(129, 140, 248, 0.65);
        color: #c7d2fe;
    }

    .file-import-actions {
        display: flex;
        flex-wrap: wrap;
        align-items: center;
        gap: 10px;
    }

    .upload-hint {
        color: #7b8595;
        font-size: 0.77rem;
        line-height: 1.35;
    }
}

/* ---------------- Toolbar ---------------- */
.home-toolbar {
    display: flex;
    flex-wrap: wrap;
    gap: 12px;
    align-items: center;
    padding: 10px 12px;
    margin-bottom: 14px;
    border: 1px solid rgba(255, 255, 255, 0.07);
    border-radius: 14px;
    background: rgba(255, 255, 255, 0.03);

    .search-group {
        flex: 1 1 320px;
        border: 1px solid rgba(255, 255, 255, 0.09);
        border-radius: 10px;
        overflow: hidden;
        background: rgba(0, 0, 0, 0.18);

        &:focus-within {
            border-color: rgba(129, 140, 248, 0.55);
            box-shadow: 0 0 0 3px rgba(99, 102, 241, 0.12);
        }

        .input-group-text {
            background: transparent;
            border: none;
            color: #7f8a99;
            padding-left: 12px;
            padding-right: 4px;
        }

        .form-control {
            background: transparent;
            border: none;
            color: #e5e7eb;
            font-size: 0.9rem;
            padding: 0.55rem 0.6rem;

            &::placeholder {
                color: #667080;
            }

            &:focus {
                background: transparent;
                box-shadow: none;
            }
        }

        .clear-btn {
            border: none;
            background: transparent;
            color: #7f8a99;

            &:hover {
                color: #e5e7eb;
            }
        }
    }

    .view-controls {
        display: flex;
        flex-wrap: wrap;
        gap: 8px;
        align-items: center;
    }

    .collapse-controls {
        display: flex;
        gap: 6px;

        .btn {
            border-color: rgba(255, 255, 255, 0.12);
            color: #9aa4b2;
            font-size: 0.78rem;
            padding: 5px 10px;
            border-radius: 8px;

            &:hover {
                background: rgba(255, 255, 255, 0.07);
                border-color: rgba(255, 255, 255, 0.2);
                color: #e5e7eb;
            }
        }
    }
}

.segmented {
    display: inline-flex;
    padding: 2px;
    border: 1px solid rgba(255, 255, 255, 0.08);
    border-radius: 999px;
    background: rgba(0, 0, 0, 0.16);
    overflow: hidden;

    button {
        background: transparent;
        border: none;
        color: #8b95a5;
        font-size: 0.78rem;
        padding: 5px 12px;
        border-radius: 999px;
        cursor: pointer;
        transition: background 0.15s, color 0.15s;

        &:hover:not(.active) {
            color: #e5e7eb;
        }

        &.active {
            background: rgba(99, 102, 241, 0.9);
            color: #fff;
            font-weight: 600;
        }
    }
}

/* ---------------- Tuning filter chips ---------------- */
.tuning-chips {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
    margin-bottom: 20px;

    .chip {
        --chip-hue: 230;
        display: inline-flex;
        align-items: center;
        gap: 7px;
        background: hsl(var(--chip-hue) 55% 55% / 0.1);
        border: 1px solid hsl(var(--chip-hue) 55% 65% / 0.24);
        color: hsl(var(--chip-hue) 65% 76%);
        border-radius: 999px;
        padding: 5px 13px;
        font-size: 0.8rem;
        cursor: pointer;
        transition: background 0.15s, border-color 0.15s, color 0.15s;

        &:hover {
            background: hsl(var(--chip-hue) 55% 55% / 0.2);
        }

        &.active {
            background: hsl(var(--chip-hue) 58% 50%);
            border-color: hsl(var(--chip-hue) 58% 50%);
            color: #fff;
        }

        .chip-count {
            font-size: 0.9em;
            opacity: 0.75;
        }
    }
}

/* ---------------- Quick access (recent / favorites) ---------------- */
.quick-access {
    border: 1px solid rgba(255, 255, 255, 0.08);
    border-radius: 14px;
    background: rgba(255, 255, 255, 0.03);
    margin-bottom: 20px;
    overflow: hidden;

    > summary {
        list-style: none;
        cursor: pointer;
        user-select: none;
        padding: 11px 16px;
        display: flex;
        align-items: center;
        gap: 10px;
        color: #9aa4b2;
        font-size: 0.84rem;
        transition: background 0.15s;

        &:hover {
            background: rgba(255, 255, 255, 0.035);
        }

        &::-webkit-details-marker {
            display: none;
        }

        .qa-caret {
            transition: transform 0.15s;
            font-size: 0.8em;
        }

        .qa-title {
            font-weight: 600;
            color: #cbd5e1;
        }

        .qa-meta {
            display: flex;
            gap: 14px;
            margin-left: auto;
            opacity: 0.9;
            font-size: 0.8rem;
        }
    }

    &[open] > summary {
        border-bottom: 1px solid rgba(255, 255, 255, 0.07);

        .qa-caret {
            transform: rotate(90deg);
        }
    }

    .qa-grid {
        display: grid;
        grid-template-columns: repeat(auto-fit, minmax(280px, 1fr));
        gap: 18px;
        padding: 14px 16px 18px;
    }

    .qa-panel {
        h4 {
            font-size: 0.7rem;
            text-transform: uppercase;
            letter-spacing: 0.1em;
            color: #7f8a99;
            margin: 0 0 6px 2px;
        }
    }
}

/* ---------------- Library ---------------- */
.home-library {
    min-height: 120px;
}

.tuning-section {
    --tuning-hue: 230;
    margin-bottom: 12px;
    border: 1px solid rgba(255, 255, 255, 0.075);
    border-left: 3px solid hsl(var(--tuning-hue) 65% 58%);
    border-radius: 14px;
    background: rgba(255, 255, 255, 0.028);
    overflow: hidden;
    transition: border-color 0.15s, background 0.15s;

    &:hover {
        background: rgba(255, 255, 255, 0.035);
    }

    .tuning-header {
        display: flex;
        align-items: center;
        gap: 10px;
        padding: 13px 16px;
        cursor: pointer;
        user-select: none;
        transition: background 0.15s;

        &:hover {
            background: rgba(255, 255, 255, 0.04);
        }

        .caret {
            width: 12px;
            font-size: 0.8em;
            color: hsl(var(--tuning-hue) 65% 68%);
        }

        .tuning-name {
            font-weight: 650;
            font-size: 1rem;
            color: hsl(var(--tuning-hue) 60% 78%);
        }

        .count-pill {
            margin-left: auto;
            font-size: 0.72rem;
            padding: 2px 10px;
            border-radius: 999px;
            background: hsl(var(--tuning-hue) 55% 55% / 0.14);
            border: 1px solid hsl(var(--tuning-hue) 55% 60% / 0.22);
            color: hsl(var(--tuning-hue) 60% 78%);
        }
    }

    .tuning-body {
        padding: 2px 10px 10px;
    }

    .artist-block {
        & + .artist-block {
            margin-top: 2px;
        }

        .artist-header {
            display: flex;
            align-items: center;
            gap: 8px;
            margin: 2px 4px;
            padding: 6px 10px;
            border-radius: 8px;
            font-size: 0.74rem;
            font-weight: 600;
            text-transform: uppercase;
            letter-spacing: 0.08em;
            color: #8b95a5;
            cursor: pointer;
            user-select: none;
            transition: background 0.15s, color 0.15s;

            &:hover {
                background: rgba(255, 255, 255, 0.05);
                color: #cbd5e1;
            }

            .caret {
                width: 10px;
                font-size: 0.9em;
                opacity: 0.7;
            }

            .count-pill.subtle {
                margin-left: 4px;
                font-size: 0.85em;
                padding: 0 8px;
                border-radius: 999px;
                border: 1px solid rgba(255, 255, 255, 0.14);
                opacity: 0.8;
                font-weight: 400;
                letter-spacing: 0;
            }
        }

        .artist-body {
            padding: 0 2px;
        }
    }
}

/* ---------------- Flat search results ---------------- */
.flat-head {
    color: #8b95a5;
    font-size: 0.84rem;
    margin: 0 2px 10px;
}

.flat-list {
    padding: 6px;
    border: 1px solid rgba(255, 255, 255, 0.075);
    border-radius: 14px;
    background: rgba(255, 255, 255, 0.028);
}

.empty-state {
    padding: 48px 20px;
    margin-top: 8px;
    border: 1px dashed rgba(255, 255, 255, 0.12);
    border-radius: 16px;
    background: rgba(255, 255, 255, 0.02);
    color: #8b95a5;

    p {
        margin-bottom: 12px;
    }
}

/* Rows inside the library read better with a rounded hover */
.home-library :deep(.tab-item) {
    border-radius: 9px;
    padding: 10px 12px;
    transition: background-color 0.12s;

    &:hover {
        background-color: rgba(255, 255, 255, 0.06);
    }
}

.quick-access :deep(.tab-item) {
    border-radius: 9px;

    &:hover {
        background-color: rgba(255, 255, 255, 0.06);
    }
}

@media (max-width: 820px) {
    .import-hub {
        grid-template-columns: 1fr;
    }
}

@media (max-width: 768px) {
    .home {
        padding: 0 14px 64px;
    }

    .home-hero {
        padding-top: 24px;

        h1 {
            font-size: 1.85rem;
        }
    }

    .home-toolbar {
        padding: 10px;

        .view-controls {
            width: 100%;
            justify-content: space-between;
        }
    }

    .import-card {
        padding: 15px;
    }
}
</style>
