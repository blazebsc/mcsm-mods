#!/usr/bin/env python3
"""Generate catalog.json from mods/*/manifest.json (+ optional dist/*.zip).

Usage: python tools/make_catalog.py [--base-url URL]
Each mod's zip is looked up at dist/<id>-<version>.zip; when present its
sha256 and a download URL (<base-url>/<id>-<version>.zip, or a GitHub
releases URL when --repo owner/repo is given) are recorded. Mods without
a built zip get url/sha256 = null (source-only).
"""
import argparse
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", default="", help="prefix for direct zip URLs")
    ap.add_argument("--repo", default="", help="owner/repo for GitHub release URLs")
    ap.add_argument("--tag-prefix", default="", help="release tag prefix, e.g. 'skip-intro/'")
    args = ap.parse_args()

    entries = []
    for manifest_path in sorted(ROOT.glob("mods/*/manifest.json")):
        m = json.loads(manifest_path.read_text())
        mod_id, version = m["id"], m.get("version", "0.0.0")
        zip_name = f"{manifest_path.parent.name}-{version}.zip"
        zip_path = ROOT / "dist" / zip_name
        url = sha = None
        if zip_path.exists():
            sha = hashlib.sha256(zip_path.read_bytes()).hexdigest()
            if args.repo:
                tag = f"{mod_id}-v{version}"
                url = (f"https://github.com/{args.repo}/releases/download/"
                       f"{tag}/{zip_name}")
            elif args.base_url:
                url = f"{args.base_url.rstrip('/')}/{zip_name}"
        ts_zip = ROOT / "dist" / "thunderstore" / zip_name.replace(".zip", "-thunderstore.zip")
        entries.append({
            "id": mod_id,
            "name": m.get("name", mod_id),
            "version": version,
            "description": m.get("description", ""),
            "license": m.get("license"),
            "authors": m.get("authors", []),
            "homepage": m.get("homepage"),
            "games": m.get("games", []),
            "permissions": m.get("permissions", []),
            "source": f"mods/{manifest_path.parent.name}/",
            "zip": zip_name if zip_path.exists() else None,
            "thunderstore_zip": ts_zip.name if ts_zip.exists() else None,
            "url": url,
            "thunderstore_url": (f"https://github.com/{args.repo}/releases/download/{mod_id}-v{version}/{ts_zip.name}"
                                 if args.repo and ts_zip.exists() else None),
            "sha256": sha,
        })
    out = ROOT / "catalog.json"
    out.write_text(json.dumps({"mods": entries}, indent=2) + "\n")
    print(f"wrote {out} ({len(entries)} mods)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
