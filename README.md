<div align="center" width="100%">
    <img src="./frontend/public/icon.png" width="128" alt="CommonRiff" />
</div>

# CommonRiff

A self-hosted guitar/bass tab player and practice tool that **syncs tabs to real recordings**. Import a Guitar Pro, MusicXML, or Capx tab, attach your own local audio file, let CommonRiff work out the
timing, and play both together in the browser — or export a single Guitar Pro file with the audio embedded and synced. You can also link a YouTube video for playback.

CommonRiff is an independent, open-source project built on top of **[It's MyTabs](https://github.com/louislam/its-mytabs)** by **[louislam](https://github.com/louislam)** (MIT). The tab rendering,
player, synth, source separation, and original web UI are his work. CommonRiff adds local audio upload, the sync engine, export, practice mode, synth tone controls, and UI improvements. See
[Credits](#credits).

> **Local address:** CommonRiff runs on **http://localhost:47800** by default (separate from other local tab apps). See [ROADMAP.md](./ROADMAP.md) for the path to the server-hosted community site.

---

## Features

- **Import local tab files** — `.gp`, `.gpx`, `.gp3`–`.gp5`, `.musicxml`, `.capx` via file picker or drag-and-drop.
- **Local audio upload** — attach your own `.mp3`, `.ogg`, or `.flac` recording (no audio/video downloading).
- **Automatic sync engine** — aligns a tab’s timeline against a real recording:
  - **Simple Sync** — a single offset (best for the majority of tabs, whose tempo is correct).
  - **Advanced Sync** — tempo-scale correction + bounded per-bar drift correction (for tabs whose BPM is rounded/off).
  - Multi-band drum matching, downbeat phase tie-break, held-out simple-vs-advanced selection, and self-scored confidence (`good` / `fair` / `poor`).
  - Per-bar review flags and reference-bar / start-time / structure-only overrides for rescuing tricky tabs.
- **Guitar Pro export** — download a single `.gp` with audio embedded as a backing track and sync points baked in; opens in Guitar Pro 8.
- **Synth tone controls** — built-in **MuseScore General** SoundFont (MIT) with a per-song **Synth: Original / Acoustic / Electric** selector, plus optional drop-in `.sf2` / `.sf3` SoundFonts.
- **Practice mode** — slow audio + tab down together, loop a highlighted section with count-in, and use a progressive speed builder (e.g. start 50%, +5% every loop, up to a max).
- **Stem separation** — Demucs ONNX bass / drums / guitar stems and muting.
- **Playback** — alphaTab rendering, per-track mute / solo / volume, MIDI synth, YouTube and audio playback, follow/auto-scroll/bar-highlight cursor modes, dark/light score colors.
- **Library** — group by tuning or artist, search, tuning filter chips, favorites, recent tabs, tuning detection, sticky header, and responsive UI.
- **Desktop app** — single-file Windows executable (`CommonRiff.exe`) with tray icon.

---

## Requirements

| Purpose                    | Needs                                                                                                                                                                 |
| -------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| App (always)               | **[Deno](https://deno.land/) 2.4+**                                                                                                                                   |
| Local audio conversion     | **`ffmpeg`** (optional; used for local audio tools)                                                                                                                   |
| Auto-sync engine           | **Python 3.10+** with the worker’s deps — run `deno task setup-sync` to create `sync/worker/.venv` and install `librosa`, `numpy`, `scipy`, `soundfile`, `matplotlib` |
| Stem separation (optional) | Demucs ONNX model (downloaded on demand)                                                                                                                              |

---

## Quick start (Windows)

```bat
:: from the repo root
start.bat
```

`start.bat` builds the frontend on first run (`deno task setup`) and launches the app at **http://localhost:47800**.

### Manual

```bash
# install deps + build the frontend
deno task setup

# set up the auto-sync worker's Python venv (one time)
deno task setup-sync

# run
deno task start
```

Then open http://localhost:47800.

> **No login / register:** this build has login disabled. There is a single implicit local user, so the app opens straight to your tabs — no account needed.
>
> **Tool auto-detection:** `ffmpeg` and `python` are located automatically even when they are not on `PATH` (per-user Python `Scripts`, winget links, scoop shims, bundled ffmpeg, …). Override either
> with `FFMPEG_PATH` or `PYTHON_PATH`.

### Desktop app (`CommonRiff.exe`)

Prefer a single double-clickable app? Build the Windows executable:

```bash
deno task build-binary
```

This builds the frontend and compiles everything into **`CommonRiff.exe`** — one file, no Deno install required. Double-click it: it starts the server, opens your browser, and keeps `data/` next to
the executable. Launching it again while it is already running just re-opens the app instead of starting a second server.

- Data lives in `data/` beside the `.exe` (override with `DATA_DIR`).
- A tray icon lets you reopen the app or quit it (right-click → _Quit CommonRiff_).
- Startup errors are written to `data/commonriff-error.log` and shown in a dialog.
- Set `COMMONRIFF_CONSOLE=1` to keep the console window for debugging.
- `start.bat` still works for running from source.

---

## How to use

1. **Import a tab** — on the Home page, drop a local tab file or click **Choose files**.
2. **Get the audio** — open the tab → _Youtube & Audio files_ → upload your own local audio file, or paste a YouTube link to use the linked video for playback.
3. **Sync it** — local audio: use **Auto Sync**, **Simple Sync**, or **Advanced Sync**. The UI reports confidence and flags bars for review.
4. **Play it** — back on the tab, select the audio (or **Synth**) and press play. Use **Practice** for slowed/looped/progressive-speed practice.
5. **(Optional) Guitar Pro** — click **Export .gp** in the audio view, then open it in Guitar Pro 8.

---

## Where files live

Everything is stored under `data/` (git-ignored):

```
data/
├─ tabs/<id>/            one folder per song
│  ├─ tab.gp             the tab
│  ├─ <name>.mp3         the audio (and separated stems *.{bass,guitar,drums}.ogg)
│  └─ config.json        title, artist, audio list + sync points
├─ config.db             app database
├─ config.json           app auth secret
└─ soundfonts/           optional user .sf2 / .sf3 SoundFonts
```

---

## How the sync engine works

`sync/worker/analyze.py` (Python + librosa) aligns a tab’s timeline to the audio:

1. **Simple** — assume the tab tempo is correct (scale = 1.0); find the single offset that puts tab onsets onto audio peaks. Uses multi-band drum matching and a downbeat tie-break.
2. **Advanced** — search tempo scale near 1.0 and add a bounded, smoothed per-bar drift correction.
3. **Choosing** — auto mode uses a held-out hit-rate test so advanced’s extra parameters only win if they generalise to unseen onsets.
4. **Confidence & review** — each result is scored and flagged per bar (`uncertain` / `suspicious`) for manual review, with overrides for start time, reference bar, and structure-only alignment.

Design notes:

- Drums are preferred as the reference; note onsets and bar starts are fallbacks.
- Without an isolated drums stem, percussive content is emphasised before onset detection.
- Per-bar drift is bounded to ±½ beat (and ≤ 600 ms) per window.
- The engine returns diagnostics so a sync can be audited.

---

## Project layout

```
backend/            Deno/Hono server
  main.ts           routes, static serving, Socket.IO
  tab.ts            tab + audio CRUD, per-tab config queue
  db.ts             node:sqlite + Deno KV
  sync/auto-sync.ts orchestrates the Python sync worker
  export-gp.ts      unified .gp export (audio + sync points)
  timeline.ts       alphaTab timeline extractor (bars, onsets, tuning)
frontend/           Vue 3 + alphaTab UI
sync/worker/        Python: analyze.py (sync engine), validate.py
extra/              build/dev scripts, desktop executable builder
```

---

## Credits

- **[It's MyTabs](https://github.com/louislam/its-mytabs)** by **louislam** — the original project CommonRiff is built on (MIT). The app, player, UI, synth, and separation are his work.
- **[alphaTab](https://github.com/CoderLine/alphaTab)** by Daniel Kuschny — tab rendering/parsing; also the `.gp` writer and backing-track/sync-point model used by the export.
- **[MuseScore General](https://ftp.osuosl.org/pub/musescore/soundfont/MuseScore_General/)** SoundFont (MIT) — default built-in synth bank, derived from Frank Wen's FluidR3 and adapted by S. Christian
  Collins; license and readme are included in `frontend/public/soundfont/`.
- **[Bravura](https://github.com/steinbergmedia/bravura)** music font (SIL Open Font License) — notation glyphs.
- **[ffmpeg](https://ffmpeg.org/)**, **[librosa](https://librosa.org/)**, and **[Demucs / HTDemucs](https://github.com/facebookresearch/demucs)** power the local audio side.

## License

MIT License. See [LICENSE](./LICENSE).

---

> CommonRiff is an independent open-source project, not affiliated with or endorsed by Songsterr, Ultimate Guitar, Guitar Pro (Arobas Music) or any other company. All trademarks belong to their
> owners.
