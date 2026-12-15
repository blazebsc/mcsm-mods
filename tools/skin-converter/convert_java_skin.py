#!/usr/bin/env python3
"""Convert a Minecraft Java skin (64x64 PNG) into a TTMod skin mod.

Reads Jesse's Male A texture from your own game archives, maps the
Java skin's torso/arms/legs onto the matching regions of Jesse's
texture atlas, rebuilds the eight archives that carry the skin, and
writes a ready-to-use TTMod mod folder (manifest.json + files/).

Usage:
    python convert_java_skin.py MY_SKIN.png "PATH\\TO\\Minecraft - Story Mode"
    python convert_java_skin.py MY_SKIN.png GAME_DIR --out ./skin-import --name "My Skin"

Requirements: Python 3.10+ standard library only (the .ttarch2
reader/writer is vendored next to this script: mcsm-sdk, MIT).

Known limits (v1): Male A appearance only; body regions only - the
head/hair/face keep Jesse's original texture (head UV mapping is
future work); Java "overlay" layer pixels are ignored.
"""
import argparse
import json
import struct
import sys
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "mcsm-sdk"))
from mcsm import Archive  # noqa: E402  (vendored, MIT)

TEXTURE = "skM1_jesseMaleA.d3dtx"
HDR = 270  # .d3dtx header bytes before raw 128x128 BGRA pixels
ATLAS = 128
FILL = (101, 96, 92)  # semantic RGB of the atlas background filler

# The eight archives that carry the skin (base + patch sets).
# Swapping only the base copy silently does nothing: patch archives
# shadow it. All eight must serve the converted texture.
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

# Proven atlas-component -> Java-skin mapping (verified in-game).
# ((atlas component origin x,y), (java rect x,y,w,h), flip)
JOBS = [
    ((1, 107), (12, 16, 20, 16), False),   # torso block
    ((30, 102), (32, 48, 16, 16), False),  # left leg strip
    ((47, 102), (16, 48, 16, 16), False),  # right leg strip
    ((25, 91), (40, 16, 16, 16), True),    # left arm (mirrored right arm)
    ((47, 87), (40, 16, 16, 16), False),   # right arm
]


# ---------------------------------------------------------------- PNG decode
def read_png_rgba(path: Path) -> tuple[bytes, int, int]:
    """Decode an 8/16-bit PNG to RGBA bytes. No interlace support."""
    data = path.read_bytes()
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise SystemExit(f"error: {path} is not a PNG file")
    pos = 8
    idat = bytearray()
    plte = []
    trns = None
    w = h = depth = ctype = interlace = None
    while pos < len(data):
        if pos + 8 > len(data):
            break
        length = struct.unpack(">I", data[pos:pos + 4])[0]
        kind = data[pos + 4:pos + 8]
        chunk = data[pos + 8:pos + 8 + length]
        if kind == b"IHDR":
            w, h, depth, ctype, _comp, _filt, interlace = struct.unpack(">IIBBBBB", chunk)
        elif kind == b"PLTE":
            plte = [tuple(chunk[i:i + 3]) for i in range(0, len(chunk), 3)]
        elif kind == b"tRNS":
            trns = chunk
        elif kind == b"IDAT":
            idat += chunk
        elif kind == b"IEND":
            break
        pos += 12 + length
    if interlace:
        raise SystemExit("error: interlaced PNG not supported - re-export the skin "
                         "(most skin sites/editors can save non-interlaced PNG)")
    channels = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}.get(ctype)
    if channels is None or depth not in (8, 16):
        raise SystemExit(f"error: unsupported PNG (color type {ctype}, bit depth {depth})")
    raw = zlib.decompress(bytes(idat))
    bdepth = depth // 8
    stride = w * channels * bdepth
    bpp = channels * bdepth
    out = bytearray(w * h * 4)
    prev = bytearray(stride)
    p = 0
    for y in range(h):
        filt = raw[p]
        line = bytearray(raw[p + 1:p + 1 + stride])
        p += 1 + stride
        if filt == 1:
            for i in range(bpp, stride):
                line[i] = (line[i] + line[i - bpp]) & 0xFF
        elif filt == 2:
            for i in range(stride):
                line[i] = (line[i] + prev[i]) & 0xFF
        elif filt == 3:
            for i in range(stride):
                a = line[i - bpp] if i >= bpp else 0
                line[i] = (line[i] + ((a + prev[i]) >> 1)) & 0xFF
        elif filt == 4:
            for i in range(stride):
                a = line[i - bpp] if i >= bpp else 0
                b = prev[i]
                c = prev[i - bpp] if i >= bpp else 0
                pa, pb, pc = abs(b - c), abs(a - c), abs(a + b - 2 * c)
                pr = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
                line[i] = (line[i] + pr) & 0xFF
        elif filt != 0:
            raise SystemExit(f"error: bad PNG filter {filt}")
        prev = line
        for x in range(w):
            o = (y * w + x)
            s = x * channels * bdepth
            d = o * 4
            if ctype == 6:      # RGBA
                out[d:d + 4] = (line[s], line[s + bdepth], line[s + 2 * bdepth], line[s + 3 * bdepth])
            elif ctype == 2:    # RGB
                out[d:d + 3] = (line[s], line[s + bdepth], line[s + 2 * bdepth])
                out[d + 3] = 255
            elif ctype == 4:    # gray+alpha
                g = line[s]
                out[d:d + 3] = (g, g, g)
                out[d + 3] = line[s + bdepth]
            elif ctype == 0:    # gray
                g = line[s]
                out[d:d + 3] = (g, g, g)
                out[d + 3] = 255
            elif ctype == 3:    # palette
                idx = line[s]
                r, g, b = plte[idx]
                out[d:d + 3] = (r, g, b)
                out[d + 3] = trns[idx] if trns and idx < len(trns) else 255
    return bytes(out), w, h


# ---------------------------------------------------------------- conversion
def semantic_pixels(tex: bytes) -> list[tuple[int, int, int]]:
    """BGRA bytes -> semantic RGB tuples (original alpha kept aside)."""
    px = tex[HDR:]
    return [(px[i + 2], px[i + 1], px[i]) for i in range(0, len(px), 4)]


def find_components(sem: list[tuple[int, int, int]]):
    """Flood-fill connected non-filler regions of the atlas."""
    seen = bytearray(ATLAS * ATLAS)
    comps = []
    for y0 in range(ATLAS):
        for x0 in range(ATLAS):
            i = y0 * ATLAS + x0
            if seen[i] or sem[i] == FILL:
                continue
            stack = [(x0, y0)]
            seen[i] = 1
            pts = []
            while stack:
                x, y = stack.pop()
                pts.append((x, y))
                for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                    if 0 <= nx < ATLAS and 0 <= ny < ATLAS:
                        j = ny * ATLAS + nx
                        if not seen[j] and sem[j] != FILL:
                            seen[j] = 1
                            stack.append((nx, ny))
            xs = [q[0] for q in pts]
            ys = [q[1] for q in pts]
            comps.append((pts, min(xs), min(ys), max(xs), max(ys)))
    return comps


def convert(tex: bytes, skin: bytes, sw: int) -> bytes:
    sem = semantic_pixels(tex)
    comps = find_components(sem)

    def find(ox, oy):
        for pts, ax, ay, bx, by in comps:
            if ax == ox and ay == oy:
                return pts, ax, ay, bx, by
        raise SystemExit(f"error: atlas region at ({ox},{oy}) not found - "
                         "is this the Male A texture from an unmodified game archive?")

    out = list(sem)
    for (ox, oy), (sx, sy, swd, sh), flip in JOBS:
        pts, ax, ay, bx, by = find(ox, oy)
        bw, bh = bx - ax + 1, by - ay + 1
        for (x, y) in pts:
            u = min(swd - 1, ((x - ax) * 2 + 1) * swd // (2 * bw))  # center-aligned NN
            v = min(sh - 1, ((y - ay) * 2 + 1) * sh // (2 * bh))
            if flip:
                u = swd - 1 - u
            si = ((sy + v) * sw + (sx + u)) * 4
            if skin[si + 3] < 128:  # transparent in the Java skin: keep Jesse's pixel
                continue
            out[y * ATLAS + x] = (skin[si], skin[si + 1], skin[si + 2])

    px = tex[HDR:]
    bgra = bytearray(len(px))
    for n, (r, g, b) in enumerate(out):
        o = n * 4
        bgra[o], bgra[o + 1], bgra[o + 2], bgra[o + 3] = b, g, r, px[o + 3]
    return tex[:HDR] + bytes(bgra)


# ---------------------------------------------------------------- main
def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("skin", help="your Minecraft Java skin PNG (64x64)")
    ap.add_argument("game_dir", help="your Minecraft Story Mode game folder "
                                     "(the one containing archives/ and MinecraftStoryMode.exe)")
    ap.add_argument("--out", default=None, help="output mod folder (default: ./skin-import)")
    ap.add_argument("--name", default="My Java Skin", help="display name in the Mods menu")
    args = ap.parse_args()

    skin_path, game = Path(args.skin), Path(args.game_dir)
    skin, w, h = read_png_rgba(skin_path)
    if (w, h) != (64, 64):
        raise SystemExit(f"error: expected a 64x64 modern Java skin, got {w}x{h}. "
                         "Old 64x32 skins are not supported yet - download the 64x64 version "
                         "from your skin site.")
    archives_dir = game / "archives"
    base_archive = archives_dir / ARCHIVES[0]
    if not base_archive.exists():
        raise SystemExit(f"error: {base_archive} not found - is that the game folder?")

    with Archive.open(base_archive) as a:
        template = a.read(TEXTURE)
    converted = convert(template, skin, w)

    out_dir = Path(args.out) if args.out else Path("skin-import")
    files_dir = out_dir / "files" / "archives"
    files_dir.mkdir(parents=True, exist_ok=True)
    files = {}
    for name in ARCHIVES:
        src = archives_dir / name
        if not src.exists():
            raise SystemExit(f"error: {src} missing from your game archives")
        with Archive.open(src) as a:
            settings = a.settings()
            entries = [(n, converted if n == TEXTURE else a.read(n)) for n in a.names()]
        dst = files_dir / name
        Archive.create(dst, entries, **settings)
        with Archive.open(dst) as a:
            assert a.read(TEXTURE) == converted, name
        files[f"archives/{name}"] = f"files/archives/{name}"
        print(f"  rebuilt {name}")

    manifest = {
        "id": "skin.java-import",
        "name": args.name,
        "version": "1.0.0",
        "description": "Your Minecraft Java skin (torso/arms/legs) worn by Jesse "
                       "(Male A). Generated locally from your own game files; "
                       "head/face keep Jesse's original texture.",
        "api": 1,
        "games": ["minecraft-story-mode:s1"],
        "files": files,
    }
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=4) + "\n")
    print(f"\nDone: mod folder written to {out_dir.resolve()}")
    print(f"Next: move the '{out_dir.name}' folder into your game's mods/ folder, "
          "launch the game, and pick the bottom-middle portrait (Male A).")
    print("Note: head/hair/face stay Jesse's in v1 - body regions come from your skin.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
