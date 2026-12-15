#!/usr/bin/env python3
"""Wrap a loose-file mod (foreign format) as a TTMod mod.

Nexus/GameBanana character & texture swaps often ship as loose entry
files (`skM1_aiden_torso.d3dmesh`, `.d3dtx`, `.prop`, `.skl`, whole
`.ttarch2` replacements) that you drop into the game's `archives/`
folder. This tool finds every game archive containing those entry
names, rebuilds them with your files swapped in, and writes a TTMod
mod folder (manifest + rebuilt archives served as overrides).

Usage:
  python3 tools/loose_to_ttmod.py LOOSE.zip "PATH/TO/Minecraft - Story Mode"
      [--out DIR] [--name "My Mod"] [--id my.mod] [--dry-run]

The output contains edited game archives built from your own game
files: use locally, do not redistribute converted packs you did not
author (some source mods forbid redistribution entirely — check the
original listing).
"""
import argparse
import json
import re
import sys
import tempfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "skin-converter" / "mcsm-sdk"))
from mcsm import Archive  # noqa: E402

PAYLOAD_EXTS = {".ttarch2", ".d3dtx", ".d3dmesh", ".skl", ".prop", ".lua", ".lang"}


def sanitize_id(stem: str) -> str:
    s = re.sub(r"[^a-z0-9]+", ".", stem.lower()).strip(".")
    return s or "converted.mod"


def collect_loose(src: Path) -> dict[str, bytes]:
    """{entry basename: bytes} from a zip file or a folder (recursive)."""
    out = {}
    if src.is_file():
        with zipfile.ZipFile(src) as z:
            for info in z.infolist():
                if info.is_dir():
                    continue
                name = Path(info.filename).name
                if Path(name).suffix.lower() in PAYLOAD_EXTS:
                    out[name] = z.read(info.filename)
    else:
        for p in sorted(src.rglob("*")):
            if p.is_file() and p.suffix.lower() in PAYLOAD_EXTS:
                out[p.name] = p.read_bytes()
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("pack", help="loose-file mod .zip or folder")
    ap.add_argument("game_dir", help="game folder containing archives/")
    ap.add_argument("--out", default=None, help="output mod folder (default: ./loose-converted)")
    ap.add_argument("--name", default=None, help="display name (default: from pack name)")
    ap.add_argument("--id", default=None, help="mod id (default: sanitized pack name)")
    ap.add_argument("--dry-run", action="store_true", help="report matches without rebuilding")
    args = ap.parse_args()

    src = Path(args.pack)
    game = Path(args.game_dir)
    archives_dir = game / "archives"
    if not (archives_dir / "MCSM_pc_Menu_txmesh.ttarch2").exists():
        print(f"error: {archives_dir} looks wrong — is that the game folder?", file=sys.stderr)
        return 1

    loose = collect_loose(src)
    if not loose:
        print("error: no payload files (.ttarch2/.d3dtx/.d3dmesh/.skl/.prop/.lua) found in pack", file=sys.stderr)
        return 1
    print(f"{len(loose)} loose payload file(s):")
    for name in sorted(loose):
        print(f"  {name} ({len(loose[name])} bytes)")

    # Whole-archive payloads (.ttarch2) swap by filename; entry payloads
    # swap by entry name inside any archive that carries them.
    whole = {n: d for n, d in loose.items() if n.lower().endswith(".ttarch2")}
    entries = {n: d for n, d in loose.items() if not n.lower().endswith(".ttarch2")}

    out_dir = Path(args.out) if args.out else Path("loose-converted")
    files_dir = out_dir / "files" / "archives"
    files = {}
    hit_entries = set()
    for arc_path in sorted(archives_dir.glob("*.ttarch2")):
        arc_name = arc_path.name
        if arc_name in whole:
            hit_entries.update(whole)
            if args.dry_run:
                print(f"  [dry-run] {arc_name}: whole-archive replacement")
                continue
            files_dir.mkdir(parents=True, exist_ok=True)
            (files_dir / arc_name).write_bytes(whole[arc_name])
            files[f"archives/{arc_name}"] = f"files/archives/{arc_name}"
            print(f"  copied whole archive {arc_name}")
            continue
        if not entries:
            continue
        with Archive.open(arc_path) as a:
            # Entry names are case-insensitive in the engine (loose
            # drops work either way on Windows); match insensitively.
            by_lower = {n.lower(): n for n in entries}
            present = [n for n in a.names() if n.lower() in by_lower]
            if not present:
                continue
            hit_entries.update(by_lower[n.lower()] for n in present)
            if args.dry_run:
                print(f"  [dry-run] {arc_name}: entries {present}")
                continue
            settings = a.settings()
            swapped = [(n, entries[by_lower[n.lower()]] if n.lower() in by_lower else a.read(n))
                       for n in a.names()]
        files_dir.mkdir(parents=True, exist_ok=True)
        dst = files_dir / arc_name
        Archive.create(dst, swapped, **settings)
        with Archive.open(dst) as a:
            for n in present:
                assert a.read(n) == entries[by_lower[n.lower()]], (arc_name, n)
        files[f"archives/{arc_name}"] = f"files/archives/{arc_name}"
        print(f"  rebuilt {arc_name} ({len(present)} entries: {', '.join(present)})")

    missed = sorted(set(loose) - hit_entries)
    for n in missed:
        print(f"  UNMATCHED {n}: no game archive carries that entry name (skipped)")

    if args.dry_run:
        print(f"dry-run: {len(hit_entries)}/{len(loose)} payloads matched, nothing written")
        return 0
    if not files:
        print("error: nothing converted (no payload matched any game archive)", file=sys.stderr)
        return 1

    mod_id = args.id or sanitize_id(src.stem)
    manifest = {
        "id": mod_id,
        "name": args.name or src.stem,
        "version": "1.0.0",
        "description": "Converted from a loose-file mod pack: entry payloads "
                       "swapped into rebuilt archives, served via TTMod overrides. "
                       "Generated locally from your game files.",
        "api": 1,
        "games": ["minecraft-story-mode:s1"],
        "files": files,
    }
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=4) + "\n")
    print(f"\nDone: {out_dir.resolve()} ({len(files)} archive override(s))")
    print("Next: move it into the game mods/ folder and launch.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
