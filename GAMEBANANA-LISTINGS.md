# GameBanana listings (drafts — upload manually)

Category for all: Minecraft: Story Mode (game 6415) → Mods.
Install note on EVERY listing (copy verbatim):

> **TTMod mod** — requires the TTMod framework (2 DLLs next to the exe).
> Install: drop the downloaded zip into the game's `mods/` folder, launch,
> enable in the in-game Mods menu. NOT a uMod pack, NOT an Archives overwrite:
> your game files are never modified; delete the zip to uninstall.

## Config Showcase (config.showcase v1.0.0)

- Suggested category: Mods → Misc
- Tags: ttmod, config-showcase
- Licence: MIT

Every config type (bool/int/float/string/enum/color) read back via ttmod.config.get_all().

Download: https://github.com/blazebsc/mcsm-mods/releases/tag/config.showcase-v1.0.0

## Launch Counter (Lua) (counter.lua v1.0.0)

- Suggested category: Mods → Misc
- Tags: ttmod, counter-lua
- Licence: MIT

Increments a persisted config counter every launch: proves ttmod.config get/set across restarts.

Download: https://github.com/blazebsc/mcsm-mods/releases/tag/counter.lua-v1.0.0

## Hello TTMod Lua (hello.lua v1.0.0)

- Suggested category: Mods → Misc
- Tags: ttmod, hello-lua
- Licence: MIT

PR 30 wiring proof: a main.lua that runs on the TTMod-owned Lua VM at init.

Download: https://github.com/blazebsc/mcsm-mods/releases/tag/hello.lua-v1.0.0

## Text Recolour (menu.theme v1.0.0)

- Suggested category: Mods → Misc
- Tags: ttmod, menu-theme
- Licence: MIT

Tints the native Mods menu from config/menu.theme.json.

Download: https://github.com/blazebsc/mcsm-mods/releases/tag/menu.theme-v1.0.0

## Mixed Runtime Demo (mixed.demo v1.0.0)

- Suggested category: Mods → Misc
- Tags: ttmod, mixed-demo
- Licence: MIT

Native plugin registers ttmod.native["mixed.demo"].add; the Lua entrypoint calls it.

Download: https://github.com/blazebsc/mcsm-mods/releases/tag/mixed.demo-v1.0.0

## Skip Intro (skip.title v4.1.0)

- Suggested category: Mods → Misc
- Tags: ttmod, skip-intro
- Licence: MIT

No intro screens: a small plugin regenerates the six patched Boot archives from your own game files at load time (patched bootTitle: hide the boot scene, jump straight to quick-boot). ~1s black, then the main menu. No game content ships in the mod.

Download: https://github.com/blazebsc/mcsm-mods/releases/tag/skip.title-v4.1.0
