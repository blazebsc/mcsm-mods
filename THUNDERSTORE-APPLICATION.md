# Thunderstore game request — Minecraft: Story Mode (Season 1)

Draft for the #game-requests channel (post verbatim; adjust links as needed).

---

**Game:** Minecraft: Story Mode — Season One (Telltale Games, 2015)
Season Two exists as a separate title; requesting Season One first.

- Steam (delisted 2019-07-25, still the reference store page):
  https://store.steampowered.com/app/104754/Minecraft_Story_Mode_A_Telltale_Games_Series/
- Wikipedia: https://en.wikipedia.org/wiki/Minecraft:_Story_Mode

**Mod authors interested in uploading?** Yes.

- TTMod (our loader, below) is actively developed on GitHub, and
  player mods built on it are ready to package for Thunderstore:
  skip-intro (generator plugin), menu-theme (Mods-menu recolours),
  and generated mods from our Java-skin converter.
  Source collection: https://github.com/blazebsc/mcsm-mods
- The wider community already ships mods: ~99 mods on the
  GameBanana MCSM hub (Eveep23's Texture Update / Advanced
  Animations / Advanced Audio, Jesse skin packs, etc.):
  https://gamebanana.com/games/6415
- Crowd Play Respawned (browser-voting mod for both seasons) has
  its own GitHub releases: https://github.com/xM4KRO/Story-Mode-Crowd-Play-Respawned

**Community Discord:** https://discord.gg/S8GZCebfQp
(MCSM Megathread community server — modding help + releases)

**Modding resources:**
- TTMod docs (install, mod authoring, manifest format):
  https://github.com/blazebsc/ttmod/tree/master/docs
- Community megathread (installs, mods and extras per platform):
  https://www.mcsmmegathread.org/mods-and-extras

**Engine:** Telltale ToolKit — Telltale's proprietary engine
(Lua 5.2 game scripts in Blowfish-encrypted `.ttarch2` archives).
Not Unity; the IL2CPP question doesn't apply.

**Mod loader:** TTMod — a native Win32 framework we wrote for this
game. Install is two DLLs beside the exe (`dinput8.dll` proxy +
`ttmod_framework.dll`); mods are `.zip` packages (or folders) dropped
into a `mods/` folder, managed from an in-game Mods menu built into
the framework (enable/disable, typed config, dependency/conflict
reporting). Mods are zip archives with a `manifest.json`; resource
mods ship regenerated archive payloads (no game content redistributed).
We can produce Thunderstore-format packages (manifest + icon + payload
folder) from the same sources, and Amethyst already has a custom-game
definition for us on Linux; r2modman/Gale would need the community
added, which is what we're requesting.

Note: the game is delisted but widely owned/preserved by the
community; the Steam build (app 104754) is the supported target.
