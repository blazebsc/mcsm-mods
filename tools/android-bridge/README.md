# PC Mod Bridge (work in progress) — convert PC mods on-device

Goal: drop a PC zip (TTMod package or GameBanana loose pack, renamed
`.mod`) into the patched Android game's `Mods/` folder; on next
launch the bridge converts it in place and prompts a restart, after
which it behaves as a native Android mod. The PC-side equivalent is
TTMod's foreign auto-import + `ttmod_to_android.py`; this is the
on-device version for users without a PC.

## Why a bridge mod can work at all

- The patched loader's Java side (`ConfigApplication`, decompiled
  2026-12-17) already unzips any `*.mod` in `Mods/` into a folder
  (preserving `settings.json`/`disabled`), scans folders with
  `mod.json`, and hands the core Lua a tab-separated record list.
- A TTMod zip renamed `.mod` therefore arrives as a folder holding
  `manifest.json` (TTMod shape) + `files/` payloads — registered as
  a mod but inert (no `lua/`, no Android `mod.json`).
- The bridge is an ordinary Android Lua mod. It runs at every core
  check (every scene load), inspects `MCSM.Mods`, and translates
  TTMod-shaped folders in place:
  - entrypoint Lua → `lua/<name>.lua` with the ttmod.*→MCSM shim
    prepended (config backed by `MCSM.ReadSettings/WriteSettings`),
  - `files{}` ttarch2 payloads → `resources/` + generated
    `_resdesc_50_*.lua` (same template as `ttmod_to_android.py`),
  - `manifest.json` → Android `mod.json`
    (`game: "mcsm-season1"`), original kept as `manifest.ttmod.json`,
  - `.pcbridge-done` marker makes it one-shot; `MCSM.AskRestart`
    prompts when anything converted.

## The blocker that forces a native helper (Phase 2)

Sandbox Lua here has no `mkdir`/`os.execute`/`io.popen` (verified in
the loader core strings), and TTMod folders don't contain `lua/`,
`resources/`, or `lang/` — so pure Lua can't create the target
layout. Phase 2 is a small native mod (loader supports them:
`native/<abi>/*.so` with a `NativeTranslation` descriptor struct —
magic `NTR1`, version qword, vtable + translation entries, cf.
Pillarbox's `libpillarbox.so` (60 KB, exported struct only; NDK r29
available). The loader dlopens it and consumes the descriptor;
replicating the exact struct layout needs disassembly of the
loader's consumer code (parked: native loading is also gated by
the same MCSM_MODS env handoff that returns empty on the test
emulator — Pillarbox's .so is counted by Java but never loaded
there). With listing + unzip, the bridge also handles GameBanana
zips directly: unpack payloads into `Archives/` (the loader's Java
side auto-converts loose PC `.d3dtx`/`.d3dmesh` there — proven
working on-device 2026-12-17) or build a `resources/` ttarch2 set
via splice.

## Status

- `lua/bridge.lua`: Phase-1 draft (syntax-checked with lua5.1/5.4).
  Works only if the target folders already contain `lua/` etc.;
  otherwise conversion logs and skips — the native helper removes
  that limitation.
- Not yet packaged/tested on-device: on the test emulator the
  loader's `MCSM_MODS` env handoff returns empty (even official
  Config doesn't run there), so script execution can't be verified
  until that's resolved (real-device test or loader-order fix).
  Install-level acceptance of `.mod` packages is proven.
