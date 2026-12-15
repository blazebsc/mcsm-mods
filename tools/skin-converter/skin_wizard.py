#!/usr/bin/env python3
"""Interactive skin-converter wizard: run it, answer questions, done.

    python skin_wizard.py          (or double-click skin-wizard.bat)

Asks for: your skin PNG(s), your game folder, which appearance slot
each skin goes on (as many as you like), whether to also map the
head/face, a mod name, and whether to install straight into the
game's mods/ folder or just save the mod folder.
"""
import importlib.util
import shutil
import sys
from pathlib import Path

_here = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("skin_conv", _here / "convert_java_skin.py")
conv = importlib.util.module_from_spec(spec)
spec.loader.exec_module(conv)

SLOTS = list(conv.TARGETS.items())  # (target, (texture, sex, portrait))


def ask(prompt, default=None):
    suffix = f" [{default}]" if default else ""
    while True:
        try:
            ans = input(f"{prompt}{suffix}: ").strip().strip('"')
        except EOFError:
            print("\nCancelled.")
            raise SystemExit(130)
        if ans:
            return ans
        if default is not None:
            return default
        print("  (please type something)")


def ask_yes_no(prompt, default=True):
    d = "y" if default else "n"
    while True:
        ans = ask(prompt, d).lower()
        if ans in ("y", "yes"):
            return True
        if ans in ("n", "no"):
            return False
        print("  please answer y or n")


def ask_skin():
    while True:
        p = Path(ask("Path to your Minecraft Java skin PNG (64x64)"))
        if not p.exists():
            print(f"  not found: {p} — try again")
            continue
        try:
            _px, w, h = conv.read_png_rgba(p)
        except SystemExit as e:
            print(f"  {e}")
            continue
        if (w, h) != (64, 64):
            print(f"  that image is {w}x{h} — Java skins are 64x64. Try again.")
            continue
        return p


def ask_game_dir():
    while True:
        p = Path(ask("Path to your Minecraft Story Mode game folder "
                     "(the one with MinecraftStoryMode.exe)"))
        if (p / "archives" / conv.ARCHIVES[0]).exists():
            return p
        print(f"  no archives/{conv.ARCHIVES[0]} there — is that the game folder? Try again.")


def main() -> int:
    print("=" * 62)
    print(" Minecraft (Java) skin -> Minecraft: Story Mode, the easy way")
    print("=" * 62)
    print("You'll be asked a few questions, then done. Ctrl+C quits anytime.\n")

    game = ask_game_dir()
    print(f"  game folder: {game}\n")

    jobs = []
    taken = set()
    while True:
        skin_path = ask_skin()
        while True:
            print("\nWhich appearance slot should this skin wear?")
            for i, (tgt, (_tex, _sex, portrait)) in enumerate(SLOTS, 1):
                mark = "  (already chosen)" if tgt in taken else ""
                print(f"  {i}. {tgt:<12} {portrait}{mark}")
            raw = ask(f"Slot number [1-{len(SLOTS)}]", "1")
            try:
                idx = int(raw) - 1
                assert 0 <= idx < len(SLOTS)
            except (ValueError, AssertionError):
                print("  pick a number from the list")
                continue
            tgt = SLOTS[idx][0]
            if tgt in taken:
                print(f"  {tgt} already has a skin — pick another slot")
                continue
            break
        jobs.append((tgt, skin_path))
        taken.add(tgt)
        print(f"  -> {skin_path.name} goes on {tgt} ({conv.TARGETS[tgt][2]})")
        if len(jobs) >= len(SLOTS):
            break
        if not ask_yes_no("\nAdd another skin for a different slot?", default=False):
            break

    print()
    head = ask_yes_no("Also put your skin on the head/face/hair?\n"
                      "  (No = Jesse keeps his own face and hair, only the body changes)", default=True)
    words = [w for w in jobs[0][1].stem.replace("-", " ").replace("_", " ").split()
             if not w.isdigit() and len(w) < 12]
    first_stem = " ".join(words).title()
    name = ask("Name for the mod (shown in the Mods menu)", first_stem or "My Java Skin")

    print()
    print("Install it straight into the game (mods/skin-import), or just")
    print("save the mod folder here to copy yourself later?")
    install = ask_yes_no("Install into the game now?", default=True)

    out_dir = game / "mods" / "skin-import" if install else Path("skin-import")
    if out_dir.exists() and any(out_dir.iterdir()):
        if not ask_yes_no(f"{out_dir} already exists — replace it?", default=True):
            out_dir = Path("skin-import")
            print(f"  saving to ./{out_dir.name} instead")

    print(f"\nConverting {len(jobs)} skin(s)...")
    slot_lines, _files = conv.build_mod(jobs, game, out_dir, name, no_head=not head)
    print()
    print("Done!" if install else f"Done — mod folder: {out_dir.resolve()}")
    for tgt, _skin in jobs:
        print(f"  {tgt}: pick the {conv.TARGETS[tgt][2]}")
    print("Launch the game and check character select. Delete the mod folder anytime to undo.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
