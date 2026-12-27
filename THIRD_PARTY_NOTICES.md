# Third-Party Notices

CommonRiff is licensed under the MIT License (see `LICENSE`). This file lists third-party components and bundled assets, with licenses checked against the installed package metadata and the files in
this repository.

## Bundled assets and upstream project

- **It's MyTabs** — MIT License, Copyright (c) 2025 Louis Lam. Source: https://github.com/louislam/its-mytabs
- **alphaTab** `1.8.4` (`@coderline/alphatab`, `@coderline/alphatab-vite`) — MPL-2.0, Copyright 2025 Daniel Kuschny and Contributors. Source: https://github.com/CoderLine/alphaTab License copies:
  `licenses/alphaTab-LICENSE.txt` and `licenses/alphaTab-LICENSE.header.txt` (includes licenses for alphaTab's integrated libraries).
- **Bravura** music font — SIL Open Font License 1.1. License and documentation: `frontend/public/font/Bravura-OFL.txt`, `frontend/public/font/Bravura-FONTLOG.txt`,
  `frontend/public/font/Bravura-OFL-FAQ.txt`.
- **MuseScore General** SoundFont v0.2 (`MuseScore_General.sf3`) — MIT License. License and readme: `frontend/public/soundfont/MuseScore_General_LICENSE.md`,
  `frontend/public/soundfont/MuseScore_General_README.md`.
- **Sonivox EAS** SoundFont (`sonivox.sf2`, `sonivox.sf3`) — Apache License 2.0. License: `frontend/public/soundfont/LICENSE`.

## Frontend dependencies

Versions and licenses verified from installed packages in `frontend/node_modules`.

- `@coderline/alphatab` 1.8.4 — MPL-2.0
- `@coderline/alphatab-vite` 1.8.4 — MPL-2.0
- `@foleyjs/core` 2.7.0 — MIT
- `@fortawesome/fontawesome-svg-core` 7.0.1 — MIT
- `@fortawesome/free-solid-svg-icons` 7.0.1 — CC-BY-4.0 AND MIT
- `@fortawesome/free-regular-svg-icons` 7.0.1 — CC-BY-4.0 AND MIT
- `@fortawesome/vue-fontawesome` 3.1.2 — MIT
- `@jaxtheprime/vue3-dropzone` 3.4.5 — MIT
- `@kyvg/vue3-notification` 3.4.2 — MIT
- `@playwright/test` 1.62.1 — Apache-2.0
- `@types/node` 24.19.2 — MIT
- `@vitejs/plugin-vue` 6.0.10 — MIT
- `@vue/tsconfig` 0.8.1 — MIT
- `better-auth` 1.4.22 — MIT
- `bootstrap` 5.3.8 — MIT
- `bootstrap-vue-next` 0.40.9 — MIT
- `private-ip` 3.0.2 — MIT
- `rollup-plugin-visualizer` 6.0.11 — MIT
- `sass-embedded` 1.78.0 — MIT
- `socket.io-client` 4.8.4 — MIT (from package LICENSE; package.json has no license field)
- `typescript` 5.8.3 — Apache-2.0
- `vite` 7.3.7 — MIT
- `vite-plugin-compression` 0.5.1 — MIT
- `vue` 3.5.44 — MIT
- `vue-i18n` 11.1.12 — MIT
- `vue-router` 4.5.1 — MIT
- `wasm-media-encoders` 0.7.0 — MIT
- `zod` 4.1.13 / 4.6.7 — MIT

## Backend / Deno dependencies

Versions and licenses verified from installed package metadata where available.

- `@foleyjs/core` 2.7.0 — MIT
- `@hono/hono` 4.9.12 — MIT
- `@hono/node-server` 1.19.17 — MIT
- `@std/dotenv` 0.225.6 — MIT
- `@std/fs` 1.0.23 — MIT
- `@std/jsonc` 1.0.2 — MIT
- `@std/path` 1.1.4 — MIT
- `@std/tar` 0.1.10 — MIT
- `@types/sanitize-filename` 1.6.3 — MIT
- `@wasm-audio-decoders/flac` 0.2.11 — MIT
- `@wasm-audio-decoders/ogg-vorbis` 0.1.20 — MIT
- `better-auth` 1.4.22 — MIT
- `cheerio` 1.1.2 — MIT
- `mpg123-decoder` 1.0.3 — MIT
- `piscina` 4.9.4 — MIT
- `sanitize-filename` 1.6.4 — WTFPL OR ISC
- `socket.io` 4.8.4 — MIT
- `wasm-media-encoders` 0.7.0 — MIT
- `wave-resampler` 1.0.0 — MIT
- `wav-decoder` 1.3.0 — MIT
- `zod` 4.6.7 — MIT

## Python worker dependencies

Declared in `sync/worker/requirements.txt`; licenses verified from installed package metadata in the worker environment.

- `librosa` 1.0.0 — ISC
- `numpy` 2.5.4 — BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0
- `scipy` 1.18.1 — BSD-3-Clause
- `soundfile` 0.14.0 — BSD-3-Clause
- `matplotlib` 3.11.2 — PSF-based Matplotlib license

No lockfile is committed in this repository (`deno.jsonc` has lock disabled and the frontend has no lockfile); the versions above reflect the installed packages and manifest constraints.
