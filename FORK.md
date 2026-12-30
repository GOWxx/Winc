# Personal fork notes

This is a personal fork of [DEEIX-AI/Winc](https://github.com/DEEIX-AI/Winc).
`dev` mirrors upstream; local changes live on the `gowxx` branch, which is
updated weekly from `dev`.

## Local changes on `gowxx`

1. **Telemetry removed.** Upstream's anonymous telemetry (the `使用体验改进` /
   `Help Improve Winc` setting, `crates/winc-app/src/telemetry.rs`) is deleted
   rather than switched off: the module, its start call, the setting, the
   config field and the locale strings are gone. No endpoint is compiled in.
2. **Egress audit tooling** (`tools/egress-audit.py`, `tools/egress-baseline.json`).
   Every upstream sync runs the audit over the incoming diff before merging.
   Any added external host, upload-style request, network dependency or
   telemetry-like keyword is reported and the merge waits for a human look;
   if something unwanted was added upstream, it is removed or switched off in
   a follow-up commit on `gowxx` before merging the rest.
3. **Fork build workflow** (`.github/workflows/fork-windows.yml`) - builds
   `winc.exe` / `winc-pty.exe` for Windows x64 and uploads them as artifacts.
   No signing, no release, no secrets.

## Sync

Weekly, Mondays (Asia/Shanghai): `gowxx` is merged with upstream `dev` after
the egress audit passes; the build workflow runs on the resulting commit.
