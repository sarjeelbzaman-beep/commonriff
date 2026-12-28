# CommonRiff Roadmap

CommonRiff is an independent, free, open-source guitar/bass tab player, practice tool, and (eventually) community tab platform. This roadmap tracks the path from the current local-first app to a
public server-hosted site.

---

## Current build handoff

Last updated: 2026-12-27.

- **Public repo / branch:** https://github.com/sarjeelbzaman-beep/commonriff (`main`).
- **Completed:** Phase 0 foundation; Phase Y1 downloader removal; Phase Y2 docked official YouTube IFrame player (`youtube-nocookie.com`, URL parsing, server-side video-ID validation, error states,
  desktop + mobile Playwright checks); original synthetic demo fixture (`extra/demo-tab.gp`); Phase Y3 prerequisite speed-timing verification at 200% and 50% (`frontend/e2e/speed-timing.spec.ts`).
- **Next work:** finish Phase Y3 manual YouTube sync editor (remaining unchecked items below), then Phase Y4 loop/playback speed, then remaining Phase 1 legal pages + CI checks, then Phase 2+.
- **Checks:** `deno task check`, `deno task test` (41 passing at last run), `deno task build-frontend`.
- **E2E setup:** on a fresh device run `deno task install-deps` and `cd frontend && deno run -A npm:@playwright/test install chromium`; then `deno task e2e` for all Chromium specs, or
  `deno task e2e youtube.spec.ts` / `deno task e2e speed-timing.spec.ts`. YouTube specs use external network (`MYTABS_SKIP_YOUTUBE=1` skips them); separation completion skips without the Demucs model.
  One `audio-sources.spec.ts` audio-file play/pause test was flaky on the first full run and passed on retry.
- **Local-only files (not in public repo by design):** `CONTEXT.md` and `commonriff_compliance_lite (1).md` are untracked/excluded locally; transfer them privately if needed on the new device.
  `data/`, `dist/`, `frontend/node_modules`, and `frontend/test-results` are ignored runtime/build directories.
- **Fresh-device notes:** run `deno task setup` to install frontend deps + build, `deno task setup-sync` for the Python sync worker if using local audio sync. YouTube iframe loading is user-initiated
  only; local audio upload + DSP auto-sync is the only automatic sync path.

---

## Phase 0 — Clean independent foundation (done)

- Independent repo with fresh git history and CommonRiff branding.
- No third-party tab-site integrations, scrapers, cookies, or derived data.
- Local Guitar Pro / MusicXML / Capx import.
- Local audio upload + manual/DSP sync (audio/video downloaders removed; see YouTube sync plan below).
- DSP sync engine: Simple + Advanced sync, per-bar review flags, start-time / reference-bar / structure-only overrides.
- Practice mode (loop, count-in, progressive speed), stem separation, `.gp` export with embedded audio + sync.
- MuseScore General SoundFont (MIT) + per-song Original / Acoustic / Electric synth tone + custom SoundFont support.
- Redesigned responsive UI with sticky header and import hub.
- Dedicated local address: CommonRiff runs on **http://localhost:47800** (separate from other local tab apps).

---

## Phase 1 — Public repo, legal pages, and release hygiene

- [x] Push CommonRiff to a new public GitHub repository: https://github.com/sarjeelbzaman-beep/commonriff.
- [x] Rewrote git history to a single root commit containing Phase A / Y1 / Y2 / demo-fixture cleanup; old downloader and third-party link material purged from history.
- [x] Add/verify third-party license notices and asset credits:
  - It's MyTabs (MIT) attribution
  - MuseScore General SoundFont (MIT) license/readme
  - Bravura (SIL OFL), Sonivox (Apache-2.0)
- Draft legal pages before community uploads:
  - Terms of Service
  - Privacy Policy
  - Copyright / DMCA takedown process and designated agent
  - Repeat-infringer policy
  - Uploader ownership/permission attestation
  - Clear “not affiliated with any third-party tab site” statement
- Define hosted content rules:
  - Community **tab files** only; no public hosting of copyrighted recordings or audio/video downloads.
  - Downloader code and UI removed; no public audio/video downloads (see YouTube sync plan below).
- [x] Replace the seeded third-party demo tab with an original synthetic fixture (`extra/demo-tab.gp`: 4 tracks, 96 bars, original patterns) and remove the seeded third-party video link.
- Add CI checks: tests, lint/typecheck, build, secret scan, forbidden-reference guard.

---

## Phase 2 — Accounts, personal library, and database

Goal: replace the single implicit local user with real multi-user accounts and a proper data layer.

- Enable `better-auth` multi-user auth:
  - email/password, email verification, password reset
  - optional OAuth (GitHub/Google/Discord)
  - session management
  - roles: `user`, `moderator`, `admin`
  - account export + deletion
- Keep optional self-hosted **single-user/local mode**.
- Database migration:
  - PostgreSQL for hosted deployment (SQLite option for self-hosters)
  - repository/data-access layer with migrations
- Object storage:
  - S3-compatible storage (Cloudflare R2 / Backblaze B2 / MinIO) or local disk for self-hosters
- Core schema:
  - `users`, auth/session tables
  - `tabs`, `tab_versions`
  - `votes`, `favorites`, `tags`, `comments`, `reports`
  - `sync_profiles`, `notifications`, `audit_logs`
- Visibility split:
  - **Private/personal tabs** — local-style import, default private, never auto-shared.
  - **Community tabs** — explicit publish action only.

---

## Phase 3 — Community tabs MVP

Goal: users can upload, find, rate, and maintain tabs.

- Upload flow: validate with alphaTab, extract metadata (title, artist, tuning, capo, tracks, difficulty), checksum/dedupe, preview, ownership attestation, moderation queue.
- Browse/search: title/artist/album, instrument, tuning, difficulty, versions, top/new/trending sorting.
- Song pages + artist pages; multiple tab versions per song.
- Voting/ranking: one vote per user, Wilson/Bayesian score with time decay, anti-abuse limits.
- Versioning: new version, history, rollback, corrections.
- Moderation tools: pending queue, reports, user restrictions, duplicate merging, audit log, DMCA queue.
- Trust signals: “verified” tabs, sync-verified hints, contributor reputation.

---

## Phase 4 — Sync engine, practice, and product polish

- Surface per-bar uncertain/suspicious flags in the player/config UI.
- Add reference-bar resync (“keep bars before N, resync after N”).
- Add explicit start-time override for intros.
- Add structure-only / note-tolerant fallback mode.
- Auto-sync applies to user-supplied local audio files only; YouTube sync is manual/per-video-ID.
- Optional sync-profile sharing tied to an audio fingerprint/recording ID (timing metadata only).
- Mobile/PWA improvements, accessibility, keyboard shortcuts, print/export polish.
- Local audio workflow remains first-class and private.

---

## YouTube playback & sync plan (official IFrame Player API)

Goal: replace all YouTube/Spotify downloading with playback through the official YouTube IFrame Player, keeping the video visible and synced to the tab cursor. No downloading, audio extraction, ad
blocking, or background-play workarounds. No third-party tab-site code, APIs, or sync data.

Planning references: alphaTab Audio & Video Sync / Media Sync Editor docs; YouTube API Services Terms, Developer Policies, and Required Minimum Functionality.

### Phase Y1 — Remove audio downloaders (done)

- [x] Delete `backend/audio-import.ts` (YouTube/Spotify search + download).
- [x] Delete `sync/worker/spotify_search.py`.
- [x] Change `backend/main.ts`: remove audio-import import and `/api/import/audio/search` + `/api/import/audio` routes.
- [x] Change `backend/tools.ts`: remove downloader resolvers and downloader env/comments; keep Python/ffmpeg for local audio + sync worker.
- [x] Change `backend/util.ts` and `extra/build-binary.ts`: remove the Spotify search helper from worker includes.
- [x] Change `frontend/src/pages/TabConfig.vue`: remove Spotify/YouTube search/download state, methods, and UI; keep local audio upload/list and existing YouTube link/sync section.
- [x] Update `README.md` and `ROADMAP.md`: remove downloader features, requirements, and credits.
- [x] Remove third-party tab-site resource links from `frontend/src/pages/TabNew.vue`.
- [x] Keep local audio upload + DSP auto-sync (local files only).

### Phase Y2 — Visible docked player, URL parsing, error states (done)

- [x] Use the official YouTube IFrame Player API with the **`youtube-nocookie.com` host**.
- [x] Parse `youtube.com/watch`, `music.youtube.com`, `youtu.be`, `/shorts/`, `/embed/`, `/live/` links; extract and validate the 11-char video ID.
- [x] Validate video IDs **server-side** in `backend/zod.ts` / `backend/main.ts` (reject malformed IDs, do not accept arbitrary URLs).
- [x] Replace the 320×180 fixed bottom overlay with a **visible docked/sticky player** (16:9, min 480×270 desktop; at least 200×200 mobile); never cover or overlay player controls/branding.
- [x] User-initiated load only; no autoplay; preserve Referer (`strict-origin-when-cross-origin`), include `origin`; `playsinline: 1`, `rel: 0`.
- [x] Add YouTube error states for codes 2, 5, 100, 101, 150, 153 with clear user messages.
- [x] Files: `frontend/src/pages/Tab.vue` (extract player logic into a component), `frontend/src/pages/TabConfig.vue` (existing add-video UI), `backend/main.ts`, `backend/zod.ts`, `backend/tab.ts`,
      `frontend/e2e/youtube.spec.ts`, new tests.
- [x] Respect YouTube embedded-player rules: no overlays/frames, no control/branding changes, no background-play hacks.
- [x] Verify with Playwright Chromium (`deno task e2e youtube.spec.ts`): explicit load gate, `youtube-nocookie.com` embed, no autoplay, desktop 480×270 and mobile ≥200×200 checks, playback advances.

### Phase Y3 — Sync editor

- [x] Verify alphaTab cursor timing at **non-1× playback speeds** before building this phase (updatePosition/seekTo scaling at rate ≠ 1); verified by `frontend/e2e/speed-timing.spec.ts` at 200% and
      50% playback with external audio.
- [ ] Store per-video-ID sync using existing `youtube` config fields: `syncMethod`, `simpleSync`, `advancedSync` (`\sync <bar> <occurrence> <ms>`).
- [ ] Paste/select video → pause/seek video → **tap bar positions** in the tab to record current video time as sync points.
- [ ] Add **tap-along sync with the Space key** (toggle sync mode: pressing Space while video plays records the current bar/cursor position + video time as an anchor; normal Space remains play/pause
      when not in sync mode).
- [ ] Support bar-0 start anchor, bar/occurrence anchors, nudge offset buttons (e.g. ±10/±50/±100 ms), edit ms, delete point, and clear.
- [ ] **Explicit Save button** (plus dirty/unsaved indicator); saving uses existing per-video-ID endpoint.
- [ ] **Undo last edit only** (no full undo history required).
- [ ] Handle repeat occurrences when mapping tapped bars; fallback to notated bar when needed.
- [ ] Manual sync only: auto-sync remains local-audio-only; local audio offsets do **not** automatically carry over to a YouTube video (different recording/cuts/start).
- [ ] Files: new YouTube sync editor component, `frontend/src/pages/Tab.vue`, `frontend/src/pages/TabConfig.vue`, `frontend/src/components/SyncOptions.vue` (or shared parser/editor), backend config
      routes unchanged or extended for validation, `frontend/e2e/youtube.spec.ts`.

### Phase Y4 — Loop and playback speed

- [ ] Implement highlighted-bar-range looping for YouTube via time polling + `seekTo`, coordinated with alphaTab playback range / count-in.
- [ ] Full-song loop restarts at video start on ended.
- [ ] Use `getAvailablePlaybackRates()` / `setPlaybackRate()`; snap requested speeds to supported rates and display the actual rate.
- [ ] Update alphaTab `playbackSpeed` from `onPlaybackRateChange`; verify cursor sync at every supported rate.
- [ ] Ensure progressive speed practice respects YouTube-supported rates.
- [ ] Files: `frontend/src/pages/Tab.vue`, new player component, `frontend/e2e/youtube.spec.ts`.

---

## Phase 5 — Production infrastructure prep (before public hosting)

Goal: make the app deployable and operable on a server.

- Docker production image + `docker-compose` stack:
  - app container
  - PostgreSQL container or managed Postgres
  - object storage (S3-compatible / MinIO) or local volume
  - reverse proxy with TLS (Caddy or Traefik recommended; Nginx alternative)
- Environment configuration:
  - `.env.example` with `COMMONRIFF_*` / app settings
  - secrets injected from GitHub Actions / server env, never committed
- Database migrations + seed scripts.
- GitHub Actions CI/CD:
  - CI on PR: check, test, build
  - CD on main/tag: build image → push to registry (GHCR) → deploy via SSH/runner
- Staging + production environments (or at minimum a staging branch/URL).
- Backups and restore drill (database dump + object storage sync).
- Monitoring/logging/error tracking (e.g. Sentry, Uptime Kuma/healthchecks) and uptime alerts.
- Security hardening: HTTPS, secure cookies, rate limiting, upload validation/size limits, spam protection, admin audit logs.

---

## Phase 6 — Final step: server-hosted production launch

Goal: move from “runs from GitHub/local” to a live public website.

### Hosting choices (for a first-time deployer)

| Option                                                                       | Pros                                                            | Cons                                                                    | Rough cost  |
| ---------------------------------------------------------------------------- | --------------------------------------------------------------- | ----------------------------------------------------------------------- | ----------- |
| **Single VPS + Docker Compose** (Hetzner / DigitalOcean / Linode) with Caddy | Cheapest, full control, simple mental model, easy Docker deploy | You manage OS updates, backups, monitoring                              | ~$6–20/mo   |
| **PaaS** (Fly.io / Railway / Render) + managed Postgres + S3                 | Easiest deploys, managed TLS/DB, less server admin              | Can cost more as usage grows; some limits on persistent storage/workers | ~$10–40+/mo |
| **Managed app + managed DB + object storage** (split services)               | Scales cleanly, fewer backups to manage                         | More services/accounts to wire up                                       | higher      |

**Recommended first launch:** one small VPS with Docker Compose + Caddy + managed/volume Postgres, or a PaaS if you want the least server maintenance. Start on a single instance; scale out only if
needed.

### Launch checklist

1. Buy/configure domain (e.g. `commonriff.com`) and point DNS `A`/`AAAA` records to the server (or PaaS).
2. Provision server (Ubuntu LTS), create non-root deploy user, SSH keys, firewall (22/80/443).
3. Install Docker + Docker Compose plugin; configure reverse proxy with automatic HTTPS (Caddy is simplest).
4. Set production environment variables/secrets; disable demo mode; create first admin via secure setup flow.
5. Deploy app + Postgres + object storage; run migrations.
6. Configure automated backups (daily Postgres dumps + offsite copy + storage backup) and test restore.
7. Configure monitoring, uptime checks, error tracking, log rotation.
8. Configure GitHub Actions deploy pipeline from `main`/release tags; verify rollback procedure.
9. Set up moderation/admin accounts, DMCA contact, and legal pages.
10. Smoke-test: register/login, upload private tab, publish community tab, search, vote, report, practice player, export `.gp`, mobile layout.
11. Announce/launch; monitor errors and resource usage; iterate.

### Post-launch operational rhythm

- Weekly dependency/security updates and backups verification.
- Moderation queue/DMCA response workflow.
- Monthly cost review and donation transparency page.
- Release notes + migrations; staging test before production deploy.

---

## Ongoing / community

- Donations only (no paywalls/ads): GitHub Sponsors, Open Collective, Ko-fi, or Liberapay; configurable donate link + transparent hosting-cost page.
- Open-source governance: `CONTRIBUTING.md`, `CODE_OF_CONDUCT.md`, `SECURITY.md`, issue/PR templates, self-hosting docs.
- Optional: public API/export, mobile app/PWA, advanced practice analytics, community sync sharing.
