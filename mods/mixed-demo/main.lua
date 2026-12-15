-- mixed-demo: calls the native plugin's registered binding from Lua.
local sum = ttmod.native["mixed.demo"].add(20, 22)
ttmod.log.info('mixed-demo add(20,22)=' .. sum)
