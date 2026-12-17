# Put your Minecraft skin on Jesse (Java skin → TTMod mod)

For Windows 11 players who want their own Minecraft (Java) skin in
Minecraft: Story Mode, without touching game files by hand.

## Before you start

- **TTMod installed**: copy `dinput8.dll` and `ttmod_framework.dll`
  into your game folder (see the TTMod install guide / release).
- **Python 3**: install from <https://www.python.org/downloads/> and
  tick **“Add python.exe to PATH”** during setup. Nothing else to
  install — the converter uses only the Python standard library.

## Easiest: the interactive wizard

Double-click **`skin-wizard.bat`** (or run `python skin_wizard.py`).
It asks you everything step by step: your skin file(s), game folder,
which appearance slot each skin goes on (add as many as you like),
head/face mapping on or off, mod name, and whether to install
straight into the game's `mods/` folder. No flags to remember.

## Convert your skin (2 minutes)


1. Download your skin as a **64×64 PNG** from your skin site
   (the modern format — old 64×32 skins are not supported yet).
2. **Drag the PNG file onto `convert-skin.bat`** in this folder.
3. When asked, paste your game folder path (the folder containing
   `archives\` and `MinecraftStoryMode.exe`), e.g.
   `C:\Games\Minecraft - Story Mode`, and press Enter.
4. The converter rebuilds Jesse's skin texture with your torso,
   arms and legs, and writes a mod folder called **`skin-import`**
   next to the converter.
5. Move the `skin-import` folder into your game's **`mods\`** folder.
6. Launch the game, go to character select, and pick the
   **bottom-middle portrait (Male A)** — that's your skin.
   (Portrait pictures stay the stock drawings; only the 3D model
   changes. You can enable/disable the skin in the in-game Mods menu.)

Multiple skins, one mod (one skin per appearance slot):

```sh
python convert_java_skin.py skin1.png "C:\Games\Minecraft - Story Mode" \
    --target male-a --also female-a=skin2.png --also male-b=skin3.png
```

Each `--also TARGET=SKIN.png` adds a slot; one folder toggles all of
them in the Mods menu. `--no-head` applies to every slot in the run.

Equivalent command-line use:

```sh
python convert_java_skin.py myskin.png "C:\Games\Minecraft - Story Mode"
```

## Honest limits (v1)

- **All six appearance slots** work via `--target` (male-a default;
  male-b, male-base, female-a, female-b, female-base). All six
  appearances verified in-game 2026-12-17 (body-only `--no-head`
  conversions read cleanest; head mapping is geometry-bound).
- **Head mapping may glitch**: Jesse's face geometry differs from a
  Minecraft head, so eyes/mouth/hair can stretch or look misplaced.
  Re-run with `--no-head` (or answer No in the wizard) to keep
  Jesse's default face/hair — body conversion is unaffected.
- **Hair comes from your skin's overlay layer** (the second head box
  in skin editors — the hat/hair layer). If your skin has no overlay
  hair, Jesse keeps his own hair colour there.
- Mouth-expression variants are mapped for Male A (default/scared/
  happy/none share the texel mapping); Female A maps the default mouth.
- Your own game files are read from your install; the generated mod
  contains rebuilt archives made from them. Nothing is uploaded.

## How it works (for the curious)

Jesse's appearances are texture swaps on one model
(`skM1_jesseMaleA.d3dtx`, a raw 128×128 texture). The converter maps
five regions of a Java skin — torso, both arms, both legs — onto the
matching regions of Jesse's texture atlas via per-part UV pixel maps
derived from the actual Jesse meshes (torso/arms/legs/hands + head/eyes/
mouth/brows/hair), so layers land where the Java skin puts them, then rebuilds **all eight**
archives that carry the skin (patch-set archives shadow the base
one, so all eight must carry the new skin or nothing changes).
The result is served by TTMod as a normal mod in `mods\` — your
game files are never replaced, and deleting the mod folder removes
the skin completely.

The archive reader/writer is vendored from
[mcsm-sdk](https://github.com/moonleaks/mcsm-sdk) (MIT, see
`mcsm-sdk/LICENSE`).
