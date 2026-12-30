# Personal fork notes

This is a personal fork of [DEEIX-AI/Winc](https://github.com/DEEIX-AI/Winc).
`dev` mirrors upstream; local changes live on the `gowxx` branch, which is
updated weekly from `dev`.

## Local changes on `gowxx`

1. **Telemetry removed.** Upstream's anonymous telemetry (the `使用体验改进` /
   `Help Improve Winc` setting, `crates/winc-app/src/telemetry.rs`) is deleted
   rather than switched off: the module, its start call, the setting, the
   config field and the locale strings are gone. No endpoint is compiled in.
2. **Search result preview aligned with VS Code and made configurable.**
   Defaults: at most 250 characters per result line (the match counts) with at
   most 26 characters kept before the match - the same values as VS Code's
   search view (`MAX_PREVIEW_CHARS = 250`, `lcut(fullBefore, 26, '…')`).
   New settings: `editor.searchPreviewChars` (0 = no truncation, 10,000
   character safety cap per line) and `editor.searchPreviewBefore`. Both the
   local engine and the SSH remote search server honour the settings.
3. **Egress audit tooling** (`tools/egress-audit.py`, `tools/egress-baseline.json`).
   Every upstream sync runs the audit over the incoming diff before merging.
   Any added external host, upload-style request, network dependency or
   spawn of a network program is reported and the merge waits for a human
   look; if something unwanted was added upstream, it is removed or switched
   off in a follow-up commit on `gowxx` before merging the rest.
4. **Fork build workflow** (`.github/workflows/fork-windows.yml`) - builds
   `winc.exe` / `winc-pty.exe` for Windows x64 and `winc-server-Linux-x86_64`
   (the remote search server, static musl) as artifacts. No signing, no
   release, no secrets.

## Sync

Weekly, Mondays (Asia/Shanghai): `gowxx` is merged with upstream `dev` after
the egress audit passes; the build workflow runs on the resulting commit.

## Installing a fork build on Windows

Replace `winc.exe` in the install directory with the built `winc.exe`, and
`winc-server-Linux-x86_64` beside it with the built server (both are in the
artifacts). The settings live in the same places as upstream.
