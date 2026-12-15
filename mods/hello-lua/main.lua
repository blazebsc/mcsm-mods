-- hello-lua (PR 30 wiring proof): runs on the TTMod-owned Lua 5.4 VM at
-- framework init, in this mod's own environment (writes here are invisible
-- to other mods). Also proves the startup-order fix (review 2026-10-16):
-- ttmod.mods.list() must see the CURRENT plan, not an empty store, because
-- the menu store is populated before script entrypoints run.
ttmod.log.info('hello from TTMod Lua')
local mods = ttmod.mods.list()
ttmod.log.info('mods.list sees ' .. #mods .. ' mods at startup')
-- ttmod.config: own-config get/set, schema-validated, persisted to
-- config/hello.lua.json. First launch logs the manifest default (3),
-- sets 4, and logs 4; later launches start at 4.
ttmod.log.info('config level before=' .. ttmod.config.get('level'))
ttmod.config.set('level', 4)
ttmod.log.info('config level after=' .. ttmod.config.get('level'))
ttmod.log.info('config get_all level=' .. ttmod.config.get_all().level)
local me = ttmod.mods.get('hello.lua')
ttmod.log.info('mods.get self enabled=' .. tostring(me.enabled) .. ' packaged=' .. tostring(me.packaged))
local gs = ttmod.game.state()
ttmod.log.info('game.state archives=' .. gs.archives .. ' resdesc=' .. gs.resdesc)
ttmod.log.warn('hello-lua warn-level proof')
-- ttmod.ui.queue: run a chunk on the game's Lua states at the next
-- script load (needs the game.lua permission). The proof reports
-- whether Menu_Main_Play exists on the state that drains it.
ttmod.ui.queue("if ttmod_menu_log then ttmod_menu_log(Menu_Main_Play and 'ui.queue proof: Play fn present' or 'ui.queue proof: no Play fn') end")
-- ttmod.fs: own-mod-dir file write + read back (filesystem.* permissions).
ttmod.fs.write('data.txt', 'hello from hello-lua')
ttmod.log.info('fs readback=' .. ttmod.fs.read('data.txt'))
