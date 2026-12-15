#!/usr/bin/env python3
"""Convert a uMod/TexMod texture pack into a permanent TTMod mod.

uMod packs (the Nexus/GameBanana Jesse skin packs) are hash-named
128x128 PNGs that uMod swaps in at runtime via a D3D9 hook. This tool
matches each PNG to the stock texture it edits (perceptual nearest
match over the Jesse/Petra skin textures, greedy by confidence),
rebuilds those entries (base level from the PNG, mip chain
regenerated) into the eight Menu archives that carry them, and
writes a ready TTMod mod folder. No uMod, no admin, no DX9 dance —
and it stays installed until you delete the mod folder.

The output mod contains edited game textures: use it locally, do not
redistribute converted packs you did not author.

Usage:
  python3 tools/umod_to_ttmod.py PACK.zip "PATH/TO/Minecraft - Story Mode"
      [--out DIR] [--name "My Pack"] [--id my.pack]
      [--max-mad 25]   (confidence threshold; higher = looser matching)

Requires only the standard library plus the vendored mcsm-sdk in
tools/skin-converter/mcsm-sdk (same as the skin converter).
"""
import argparse
import json
import struct
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "skin-converter" / "mcsm-sdk"))
from mcsm import Archive  # noqa: E402

ARCHIVES = [
    "MCSM_pc_Menu_txmesh.ttarch2",
    "MCSM_pc_PC_P_Menu_compressed.ttarch2",
    "MCSM_pc_PC_103_Menu_compressed.ttarch2",
    "MCSM_pc_PC_104_Menu_compressed.ttarch2",
    "MCSM_pc_PC_105_Menu_compressed.ttarch2",
    "MCSM_pc_PC_106_Menu_compressed.ttarch2",
    "MCSM_pc_PC_107_Menu_compressed.ttarch2",
    "MCSM_pc_PC_D102_Menu_compressed.ttarch2",
]
CANDIDATE_HINTS = ("jesse", "petra")


def pixel_offset(tex: bytes) -> int:
    return struct.unpack_from("<I", tex, 4)[0] + 92


def downsample_bgra(level: bytes, w: int, h: int) -> bytes:
    nw, nh = max(1, w // 2), max(1, h // 2)
    out = bytearray(nw * nh * 4)
    for y in range(nh):
        for x in range(nw):
            r = g = b = a = 0
            for dy in (0, 1):
                for dx in (0, 1):
                    sx = min(w - 1, x * 2 + dx)
                    sy = min(h - 1, y * 2 + dy)
                    o = (sy * w + sx) * 4
                    b += level[o]
                    g += level[o + 1]
                    r += level[o + 2]
                    a += level[o + 3]
            o = (y * nw + x) * 4
            out[o:o + 4] = bytes([b // 4, g // 4, r // 4, a // 4])
    return bytes(out)


def build_entry(orig: bytes, png_rgba: bytes) -> bytes:
    """Original header + PNG base level (BGRA) + regenerated mips,
    same mip count as the original entry."""
    off = pixel_offset(orig)
    total = len(orig) - off
    levels = []
    w = h = 128
    remaining = total
    while remaining > 0 and w >= 1:
        size = w * h * 4
        if size > remaining:
            break
        levels.append(size)
        remaining -= size
        w //= 2
        h //= 2
    if not levels:
        raise ValueError("original texture has no recognizable mip chain")
    bgra = bytearray(128 * 128 * 4)
    for i in range(0, len(bgra), 4):
        bgra[i], bgra[i + 1], bgra[i + 2], bgra[i + 3] = (
            png_rgba[i + 2], png_rgba[i + 1], png_rgba[i], png_rgba[i + 3])
    out = bytearray(orig[:off])
    out += bgra
    w = 128
    level = bytes(bgra)
    for _ in levels[1:]:
        level = downsample_bgra(level, w, w)
        w //= 2
        out += level
    return bytes(out)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("pack", help="uMod pack .zip")
    ap.add_argument("game_dir", help="game folder containing archives/")
    ap.add_argument("--out", default=None, help="output mod folder (default: ./umod-converted)")
    ap.add_argument("--name", default="Converted uMod Pack", help="display name")
    ap.add_argument("--id", default="umod.converted", help="mod id")
    ap.add_argument("--max-mad", type=float, default=25.0, help="max mean-abs-diff to accept a match")
    args = ap.parse_args()

    # Reuse the skin converter's stdlib PNG decoder (no Pillow needed).
    import importlib.util
    import tempfile
    spec = importlib.util.spec_from_file_location(
        "skin_conv", Path(__file__).resolve().parent / "skin-converter" / "convert_java_skin.py")
    skin_conv = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(skin_conv)

    game = Path(args.game_dir)
    archives_dir = game / "archives"
    base_archive = archives_dir / ARCHIVES[0]

    candidates = {}
    with Archive.open(base_archive) as a:
        for name in a.names():
            if name.endswith(".d3dtx") and any(h in name.lower() for h in CANDIDATE_HINTS):
                tex = a.read(name)
                off = pixel_offset(tex)
                if len(tex) - off < 65536:
                    continue
                px = tex[off:off + 65536]
                # stock pixels to semantic RGB for matching
                rgb = bytearray(128 * 128 * 3)
                for i in range(0, 65536, 4):
                    o = i // 4 * 3
                    rgb[o:o + 3] = px[i + 2:i + 3] + px[i + 1:i + 2] + px[i:i + 1]
                candidates[name] = (tex, bytes(rgb))
    if not candidates:
        print("error: no candidate Jesse/Petra textures found in base archive", file=sys.stderr)
        return 1

    def mad(rgb_a: bytes, rgb_b: bytes) -> float:
        return sum(abs(x - y) for x, y in zip(rgb_a, rgb_b)) / len(rgb_a)

    zf = zipfile.ZipFile(args.pack)
    pngs = []
    for name in zf.namelist():
        if not name.lower().endswith(".png") or name.endswith("/"):
            continue
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tf:
            tf.write(zf.read(name))
            tmp = tf.name
        try:
            rgba, w, h = skin_conv.read_png_rgba(Path(tmp))
        finally:
            Path(tmp).unlink(missing_ok=True)
        if (w, h) != (128, 128):
            print(f"skip {name}: {w}x{h} (only 128x128 skin textures convert)")
            continue
        rgb = bytes(c for i in range(0, len(rgba), 4) for c in rgba[i:i + 3])
        scores = sorted((mad(rgb, tex_rgb), entry) for entry, (_t, tex_rgb) in candidates.items())
        pngs.append((scores[0][0], name, rgba, scores))

    # Greedy assignment by confidence: each stock entry taken once.
    pngs.sort(key=lambda t: t[0])
    taken = {}
    replacements = {}
    for score, name, rgba, ranked in pngs:
        # Best-match only: a second-choice assignment silently puts the
        # wrong skin on a slot. Duplicates (pack alternates for one
        # texture) are reported unmatched for manual review instead.
        chosen = ranked[0][1] if ranked and ranked[0][0] <= args.max_mad and ranked[0][1] not in taken else None
        if chosen is None:
            print(f"UNMATCHED {name}: best={ranked[0][1]} mad={ranked[0][0]:.1f} (taken or over threshold {args.max_mad})")
            continue
        taken[chosen] = name
        replacements[chosen] = rgba
        print(f"match mad={score:5.1f}  {name.split('/')[-1][:46]:46s} -> {chosen}")

    if not replacements:
        print("error: no textures matched — nothing converted", file=sys.stderr)
        return 1

    out_dir = Path(args.out) if args.out else Path("umod-converted")
    files_dir = out_dir / "files" / "archives"
    files_dir.mkdir(parents=True, exist_ok=True)
    files = {}
    for arc_name in ARCHIVES:
        src = archives_dir / arc_name
        if not src.exists():
            print(f"error: {src} missing", file=sys.stderr)
            return 1
        with Archive.open(src) as a:
            present = [e for e in replacements if e in a.names()]
            if not present:
                continue
            settings = a.settings()
            entries = []
            rebuilt = {}
            for n in a.names():
                if n in replacements:
                    rebuilt[n] = build_entry(a.read(n), replacements[n])
                    entries.append((n, rebuilt[n]))
                else:
                    entries.append((n, a.read(n)))
        dst = files_dir / arc_name
        Archive.create(dst, entries, **settings)
        with Archive.open(dst) as a:
            for e in present:
                assert a.read(e) == rebuilt[e], (arc_name, e)
        files[f"archives/{arc_name}"] = f"files/archives/{arc_name}"
        print(f"rebuilt {arc_name} ({len(present)} entries)")

    manifest = {
        "id": args.id,
        "name": args.name,
        "version": "1.0.0",
        "description": "Converted from a uMod texture pack: edited Jesse/Petra "
                       "skin textures served permanently via TTMod overrides "
                       "(no uMod needed). Generated locally from your game files.",
        "api": 1,
        "games": ["minecraft-story-mode:s1"],
        "files": files,
    }
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=4) + "\n")
    print(f"\nDone: {len(replacements)} textures converted -> {out_dir.resolve()}")
    print("Next: move it into the game mods/ folder, launch, and check character select.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
