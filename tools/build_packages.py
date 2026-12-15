#!/usr/bin/env python3
"""Build distributable zips for every mod in mods/.

Outputs (dist/, gitignored):
  dist/<id>-<version>.zip                  TTMod package (drop in mods/)
  dist/thunderstore/<id>-<version>.zip     Thunderstore package

Native plugin mods need their DLL staged from a ttmod win32 build
(--dll-dir); Lua/script mods need nothing. Uses the ttmod CLI for the
TTMod zip when available (--ttmod-cli), else plain zipfile.

Usage:
  python3 tools/build_packages.py [--ttmod-cli ../ttmod/build/ttmod]
                                  [--dll-dir ../ttmod/build-win32/example-plugins]
"""
import argparse
import binascii
import json
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
AUTHOR = "blazebsc"


def slugify(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return s or "mod"


def make_icon_png(seed: str) -> bytes:
    """Solid 256x256 PNG, colour derived from the mod id (placeholder;
    drop a real icon.png in the mod folder to override)."""
    h = binascii.crc32(seed.encode()) & 0xFFFFFF
    r, g, b = (h >> 16) & 0xFF, (h >> 8) & 0xFF, h & 0xFF
    row = b"\x00" + bytes([r, g, b]) * 256
    raw = row * 256

    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", binascii.crc32(tag + data) & 0xFFFFFFFF)

    png = b"\x89PNG\r\n\x1a\n"
    png += chunk(b"IHDR", struct.pack(">IIBBBBB", 256, 256, 8, 2, 0, 0, 0))
    png += chunk(b"IDAT", zlib.compress(raw))
    png += chunk(b"IEND", b"")
    return png


def stage_mod(mod_dir: Path, dll_dir: Path | None, stage: Path) -> dict:
    manifest = json.loads((mod_dir / "manifest.json").read_text())
    shutil.copytree(mod_dir, stage, ignore=shutil.ignore_patterns("build", "__pycache__", "ttmod", "ttmod.exe"))
    plugin = manifest.get("plugin")
    if plugin:
        dll_name = Path(plugin).name
        src = (dll_dir / mod_dir.name / dll_name) if dll_dir else None
        if not src or not src.exists():
            raise SystemExit(f"error: {manifest['id']}: plugin DLL not found at {src} "
                             "(build ttmod win32 first, or pass --dll-dir)")
        dst = stage / plugin
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dst)
    return manifest


def thunderstore_deps(manifest: dict, by_slug: dict) -> list[str]:
    deps = []
    for d in manifest.get("depends", []):
        if isinstance(d, dict) and d.get("optional"):
            continue
        dep_id = d["id"] if isinstance(d, dict) else d
        ver = (d.get("version") or "").strip() if isinstance(d, dict) else ""
        m = re.fullmatch(r">=?\s*([0-9][0-9A-Za-z.\-]*)", ver)
        if dep_id in by_slug and m:
            deps.append(f"{AUTHOR}-{by_slug[dep_id]}-{m.group(1)}")
    return deps


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ttmod-cli", default=str(ROOT.parent / "ttmod" / "build" / "ttmod"))
    ap.add_argument("--dll-dir", default=str(ROOT.parent / "ttmod" / "build-win32" / "example-plugins"))
    args = ap.parse_args()
    dll_dir = Path(args.dll_dir)
    cli = Path(args.ttmod_cli)
    dist = ROOT / "dist"
    ts_dir = dist / "thunderstore"
    ts_dir.mkdir(parents=True, exist_ok=True)

    mod_dirs = sorted(p for p in (ROOT / "mods").glob("*/manifest.json"))
    manifests = {json.loads(p.read_text())["id"]: json.loads(p.read_text()) for p in mod_dirs}
    by_slug = {mid: slugify(m.get("name", mid)) for mid, m in manifests.items()}
    # depends reference ids; map id -> slug for thunderstore dep strings
    id_to_slug = by_slug

    for mpath in mod_dirs:
        mod_dir = mpath.parent
        with tempfile.TemporaryDirectory(prefix="pkg-") as td:
            stage = Path(td) / "mod"
            manifest = stage_mod(mod_dir, dll_dir, stage)
            mod_id, version = manifest["id"], manifest["version"]
            name_slug = slugify(manifest.get("name", mod_id))

            # TTMod zip
            ttmod_zip = dist / f"{mod_dir.name}-{version}.zip"
            if cli.exists():
                subprocess.run([str(cli), "package", "create", str(stage), str(ttmod_zip)], check=True,
                               capture_output=True)
                subprocess.run([str(cli), "package", "validate", str(ttmod_zip)], check=True, capture_output=True)
            else:
                import zipfile
                with zipfile.ZipFile(ttmod_zip, "w", zipfile.ZIP_DEFLATED) as z:
                    for p in sorted(stage.rglob("*")):
                        if p.is_file():
                            z.write(p, p.relative_to(stage).as_posix())

            # Thunderstore zip
            readme = (stage / "README.md").read_text(encoding="utf-8", errors="replace") \
                if (stage / "README.md").exists() else f"# {manifest.get('name', mod_id)}\n\n{manifest.get('description', '')}\n"
            ts_manifest = {
                "name": name_slug,
                "full_name": f"{AUTHOR}-{name_slug}",
                "author": AUTHOR,
                "version_number": version,
                "website_url": manifest.get("homepage") or f"https://github.com/blazebsc/mcsm-mods/tree/master/mods/{mod_dir.name}",
                "description": manifest.get("description", "")[:250],
                "dependencies": thunderstore_deps(manifest, id_to_slug),
            }
            icon = (stage / "icon.png").read_bytes() if (stage / "icon.png").exists() else make_icon_png(mod_id)
            ts_zip = ts_dir / f"{mod_dir.name}-{version}-thunderstore.zip"
            import zipfile
            with zipfile.ZipFile(ts_zip, "w", zipfile.ZIP_DEFLATED) as z:
                z.writestr("manifest.json", json.dumps(ts_manifest, indent=2) + "\n")
                z.writestr("icon.png", icon)
                z.writestr("README.md", readme)
                for p in sorted(stage.rglob("*")):
                    if p.is_file() and p.name != "icon.png":
                        z.write(p, f"{mod_id}/{p.relative_to(stage).as_posix()}")
            print(f"{mod_id} {version}: {ttmod_zip.name} + thunderstore/{ts_zip.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
