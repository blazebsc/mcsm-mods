# Vortex extension: Minecraft: Story Mode (TTMod)

Adds Minecraft: Story Mode (Steam app 104754) as a supported game in
[Vortex](https://www.nexusmods.com/about/vortex), with a custom
installer for TTMod mod zips.

## Install

1. Copy this whole folder into Vortex's extensions directory:
   `%APPDATA%\Vortex\extensions\minecraftstorymode-ttmod\`
   (create the `extensions` folder if needed), **or** zip the folder
   and install it from Vortex's Mods page like a mod.
2. Restart Vortex. *Minecraft: Story Mode* appears in the Games tab
   (Steam discovery via app 104754; pick the folder manually if your
   install lives elsewhere — the folder containing
   `MinecraftStoryMode.exe`).
3. Install TTMod itself first (the 2 DLLs next to the exe — Vortex
   manages *mods*, TTMod is the loader they run on).
4. Download a mod zip from this repo's releases and install it in
   Vortex like any other mod. The extension deploys it into
   `<game>\mods\<mod-id>\`, which is the layout TTMod scans.

## Notes

- Mods deploy to `mods/`; enable/disable/config still happen in the
  game's own Mods menu (Vortex's enable state and TTMod's are
  separate switches — changing one needs a redeploy/restart for the
  other to catch up).
- **Linux/Proton:** Vortex is a Windows app; Linux players should use
  [Amethyst](https://github.com/ChrisDKN/Amethyst-Mod-Manager)
  instead (custom-game JSON ships in the ttmod repo,
  `tools/amethyst/`). If you run Vortex under Wine, deployed mods
  land in the same `mods/` folder, but the game's Proton launch
  option (`WINEDLLOVERRIDES="dinput8.dll=n,b" %command%`) is still
  yours to set in Steam.
- Nexus hosting: this extension works with manually downloaded zips
  today; if/when the game lands on Nexus, the same extension picks
  up NXM downloads unchanged.
