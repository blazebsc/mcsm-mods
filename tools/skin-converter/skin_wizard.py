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
            print("\nWhich appearance slot(s) should this skin wear?")
            print("  (comma-separated numbers = same skin on several slots, e.g. 1,4)")
            for i, (tgt, (_tex, _sex, portrait)) in enumerate(SLOTS, 1):
                mark = "  (already chosen)" if tgt in taken else ""
                print(f"  {i}. {tgt:<12} {portrait}{mark}")
            raw = ask(f"Slot number(s) [1-{len(SLOTS)}]", "1")
            try:
                picks = []
                for piece in raw.split(","):
                    piece = piece.strip()
                    if not piece:
                        continue
                    idx = int(piece) - 1
                    assert 0 <= idx < len(SLOTS)
                    picks.append(SLOTS[idx][0])
                assert picks
            except (ValueError, AssertionError):
                print("  pick number(s) from the list, comma-separated")
                continue
            clash = [tgt for tgt in picks if tgt in taken]
            if clash:
                print(f"  {', '.join(clash)} already has a skin — pick other slot(s)")
                continue
            break
        for tgt in picks:
            jobs.append((tgt, skin_path))
            taken.add(tgt)
            print(f"  -> {skin_path.name} goes on {tgt} ({conv.TARGETS[tgt][2]})")
        if len(jobs) >= len(SLOTS):
            break
        if not ask_yes_no("\nAdd another skin for a different slot?", default=False):
            break

    print()
    print("\nWarning: putting a skin on the head can cause graphical glitches -")
    print("Jesse's face geometry differs from a Minecraft head, so eyes, mouth")
    print("and hair may stretch or look misplaced with head mapping on.")
    print("(Say No to keep Jesse's default face/hair; body is unaffected.)")
    head = ask_yes_no("Also put your skin on the head/face/hair?", default=True)
    words = [w for w in jobs[0][1].stem.replace("-", " ").replace("_", " ").split()
             if not w.isdigit() and len(w) < 12]
    first_stem = " ".join(words).title()
    name = ask("Name for the mod (shown in the Mods menu)", first_stem or "My Java Skin")

    print()
    print("Install it straight into the game (mods/skin-import), or just")
    print("save the mod folder here to copy yourself later?")
    install = ask_yes_no("Install into the game now?", default=True)

    out_dir = game / "mods" / "skin-import" if install else Path("skin-import")
    base_mod_dir = None
    if out_dir.exists() and any(out_dir.iterdir()):
        print(f"\n{out_dir} already exists (a previous conversion).")
        print("  [1] Merge: keep its other slots, overwrite only the ones you picked")
        print("  [2] Replace it entirely with this conversion")
        print("  [3] Save as ./skin-import next to the wizard instead")
        while True:
            choice = ask("Choose 1/2/3", "1")
            if choice == "1":
                base_mod_dir = out_dir
                break
            if choice == "2":
                break
            if choice == "3":
                out_dir = Path("skin-import")
                print(f"  saving to ./{out_dir.name} instead")
                break
            print("  pick 1, 2 or 3")

    print(f"\nConverting {len(jobs)} skin(s)...")
    slot_lines, _files = conv.build_mod(jobs, game, out_dir, name, no_head=not head,
                                        base_mod_dir=base_mod_dir)
    print()
    print("Done!" if install else f"Done — mod folder: {out_dir.resolve()}")
    for tgt, _skin in jobs:
        print(f"  {tgt}: pick the {conv.TARGETS[tgt][2]}")
    print("Launch the game and check character select. Delete the mod folder anytime to undo.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
