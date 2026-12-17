-- PC Mod Bridge (Phase 1): convert TTMod packages dropped into the
-- Android Mods folder into native Android .mod layout, in place.
--
-- How it fits the loader: ConfigApplication (Java) unpacks any .mod
-- zip in Mods/ into a folder and lists folders with mod.json in
-- MCSM.Mods. A TTMod zip renamed to .mod therefore arrives here as a
-- folder holding a TTMod manifest.json (games[] plural, entrypoints,
-- files{}) and no lua/ — registered as a mod, but inert. This script
-- runs at every core check (every scene load); on first sight of such
-- a folder it translates it and asks for a restart:
--   entrypoint lua  -> lua/<name>.lua with the ttmod.* shim prepended
--   files{} ttarch2 -> resources/<archive> + generated _resdesc set
--   manifest.json   -> rewritten in Android mod.json shape
-- A ".pcbridge-done" marker in the folder makes it one-shot.
-- GameBanana loose zips are NOT handled here (Phase 2, native helper):
-- unpack those by hand into Archives/ — the loader auto-converts
-- loose PC .d3dtx/.d3dmesh files found there at launch.

local MCSM, _self = ...

local function log(msg)
  if MCSM and MCSM.Log then pcall(MCSM.Log, "pcbridge: " .. msg) end
end

local function readAll(path)
  local f = io.open(path, "rb")
  if not f then return nil end
  local data = f:read("*a")
  f:close()
  return data
end

local function writeAll(path, data)
  local f = io.open(path, "wb")
  if not f then return false end
  f:write(data)
  f:close()
  return true
end

local function fileExists(path)
  local f = io.open(path, "rb")
  if f then f:close() return true end
  return false
end

local function hasDirMarker(dir)
  return fileExists(dir .. ".pcbridge-done")
end

-- Chunked binary copy (archives run to ~100 MB; io strings are fine
-- in 64 KB slices).
local function copyFile(dst, src)
  local fi = io.open(src, "rb")
  if not fi then return false end
  local fo = io.open(dst, "wb")
  if not fo then fi:close() return false end
  while true do
    local chunk = fi:read(65536)
    if not chunk then break end
    fo:write(chunk)
  end
  fi:close()
  fo:close()
  return true
end

local function manifestField(text, key)
  return text:match('"' .. key .. '"%s*:%s*"([^"]*)"')
end

-- Does this manifest look like a TTMod one (games[] plural) rather
-- than an Android mod.json ("game": "mcsm-season1")?
local function isTTModManifest(text)
  if not text then return false end
  if text:find('"game"%s*:%s*"') then return false end
  return text:find('"games"') ~= nil or text:find('"entrypoints"') ~= nil
end

local SHIM = [==[
-- ttmod compat shim (written by PC Mod Bridge on Android).
-- Maps the TTMod script API onto the Android loader's MCSM API.
local MCSM, _mod = ...
local ttmod = { log = {}, config = {}, mods = {}, game = {}, ui = {}, fs = {}, version = {}, native = {} }
local function _log(level, msg)
  if MCSM and MCSM.Log then pcall(MCSM.Log, level .. ": " .. tostring(msg)) end
end
ttmod.log.info = function(m) _log("info", m) end
ttmod.log.warn = function(m) _log("warn", m) end
ttmod.log.error = function(m) _log("error", m) end
ttmod.version.string = function() return (MCSM and MCSM.Version) or "" end
local function _row(m)
  return { id = m.id, name = m.name, version = m.version, enabled = m.enabled,
           has_plugin = false, packaged = true, recommend = "", license = "",
           authors = "", homepage = "", update_url = "", apis = {} }
end
ttmod.mods.list = function() local o = {} for _, m in ipairs((MCSM and MCSM.Mods) or {}) do o[#o + 1] = _row(m) end return o end
ttmod.mods.get = function(id) for _, m in ipairs((MCSM and MCSM.Mods) or {}) do if m.id == id then return _row(m) end end return nil end
local _cfg = nil
local function _cfgTable()
  if _cfg == nil and MCSM and MCSM.ReadSettings then _cfg = MCSM.ReadSettings(_mod) or {} end
  if _cfg == nil then _cfg = {} end
  return _cfg
end
ttmod.config.get = function(k) return _cfgTable()[k] end
ttmod.config.get_all = function() return _cfgTable() end
ttmod.config.set = function(k, v)
  _cfgTable()[k] = v
  if MCSM and MCSM.WriteSettings then MCSM.WriteSettings(_mod, _cfg) end
end
ttmod.game.state = function() return { archives = 0, resdesc = 0, saves = 0, others = 0, save_dir = "" } end
local function _unsupported(what) return function() error(what .. " is not available on Android (ttmod_to_android shim)") end end
ttmod.ui = setmetatable({}, { __index = function() return _unsupported("ttmod.ui") end })
ttmod.fs = setmetatable({}, { __index = function() return _unsupported("ttmod.fs") end })
ttmod.native = setmetatable({}, { __index = function() return _unsupported("ttmod.native") end })
-- ---- original TTMod script below ----
]==]

local RESDESC = [==[-- %s (converted from a TTMod mod by PC Mod Bridge).
local set = {}
set.name = "%s"
set.setName = "%s"
set.descriptionFilenameOverride = ""
set.logicalName = "<%s>"
set.logicalDestination = "<>"
set.priority = %d
set.localDir = _currentDirectory
set.enableMode = "constant"
set.version = "dummydata"
set.descriptionPriority = 0
set.gameDataName = "%s Game Data"
set.gameDataPriority = 0
set.gameDataEnableMode = "constant"
set.localDirIncludeBase = true
set.localDirRecurse = false
set.localDirIncludeOnly = nil
set.localDirExclude =
{
    "_dev/"
}
set.gameDataArchives =
{
%s}
RegisterSetDescription(set)
]==]

local function entrypointOf(text, dir)
  local cand = text:match('"lua"%s*:%s*"([^"]+)"')
    or text:match('"telltale%-lua"%s*:%s*"([^"]+)"')
  if cand and fileExists(dir .. cand) then return cand end
  for _, p in ipairs({ "main.lua", "scripts/main.lua", "game.lua", "scripts/game.lua" }) do
    if fileExists(dir .. p) then return p end
  end
  return cand
end

local function archivesOf(text)
  local out = {}
  for name in text:gmatch('"archives/([^"]+%.ttarch2)"%s*:') do
    out[#out + 1] = name
  end
  return out
end

local function esc(s)
  return (tostring(s or ""):gsub('[%z\1-\31\\"]', function(c)
    if c == '"' then return '\\"' end
    if c == '\\' then return '\\\\' end
    return string.format('\\u%04x', c:byte())
  end))
end

local function convert(dir)
  local manifestText = readAll(dir .. "manifest.json")
  if not isTTModManifest(manifestText) then return false end
  local id = manifestField(manifestText, "id") or "converted"
  local name = manifestField(manifestText, "name") or id
  local version = manifestField(manifestText, "version") or "1.0.0"
  local description = manifestField(manifestText, "description") or ""

  -- lua entrypoint -> lua/<base>.lua with shim
  local entry = entrypointOf(manifestText, dir)
  local wroteLua = false
  if entry then
    local src = readAll(dir .. entry)
    if src then
      local base = entry:match("([^/]+)$") or "main.lua"
      -- io has no mkdir in the sandbox; loader-created mod folders
      -- from .mod unpack already contain lua/ only if the zip had
      -- it. Try lua/, fall back to entrypoint path itself rewritten.
      if writeAll(dir .. "lua/" .. base, SHIM .. src) then
        wroteLua = true
      elseif entry ~= base then
        -- rewrite in place at the original path (no subdir needed)
        if writeAll(dir .. entry, SHIM .. src) then wroteLua = true end
      end
    end
  end

  -- files{} archives -> resources/<archive> + resdesc
  local archives = archivesOf(manifestText)
  local copied = 0
  local archLines = {}
  for _, arc in ipairs(archives) do
    local base = arc:match("([^/]+)$")
    if copyFile(dir .. "resources/" .. base, dir .. "files/archives/" .. arc) then
      copied = copied + 1
      archLines[#archLines + 1] = '    _currentDirectory .. "' .. base .. '",'
    end
  end
  if copied > 0 then
    local folder = dir:match("([^/]+)/?$") or id
    local resdescName = folder:gsub("[^%w_]", "_")
    local body = string.format(RESDESC, folder, resdescName, resdescName,
                               resdescName, 101, resdescName,
                               table.concat(archLines, "\n") .. "\n")
    writeAll(dir .. "resources/_resdesc_50_" .. resdescName .. ".lua", body)
  end

  -- Android mod.json (game singular); keep the TTMod original as
  -- manifest.ttmod.json for reference.
  writeAll(dir .. "manifest.ttmod.json", manifestText)
  local modjson = '{\n  "id": "' .. esc(id) .. '",\n  "name": "' .. esc(name) ..
    '",\n  "version": "' .. esc(version) .. '",\n  "game": "mcsm-season1",' ..
    '\n  "description": "' .. esc(description) .. '"\n}\n'
  if not writeAll(dir .. "mod.json", modjson) then return false end
  writeAll(dir .. "lang/english.json", "{}\n")
  writeAll(dir .. ".pcbridge-done", "converted by pcbridge\n")
  log("converted TTMod mod '" .. id .. "' (lua=" .. tostring(wroteLua) ..
      ", archives=" .. copied .. ") - restart to activate")
  return true
end

local function main()
  if _G._PCBRIDGE_RAN then return end
  _G._PCBRIDGE_RAN = true
  if not (MCSM and MCSM.Mods) then return end
  local anyConverted = false
  for _, mod in ipairs(MCSM.Mods) do
    if mod.dir and mod.id ~= "pcbridge" and not hasDirMarker(mod.dir) then
      local ok, converted = pcall(convert, mod.dir)
      if ok and converted then anyConverted = true end
      if not ok then log("convert failed for " .. tostring(mod.id) .. ": " .. tostring(converted)) end
    end
  end
  if anyConverted and MCSM.AskRestart then pcall(MCSM.AskRestart) end
end

main()
