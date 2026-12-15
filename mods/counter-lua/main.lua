-- counter-lua: ttmod.config persistence proof. Each launch reads the
-- persisted count, increments it, writes it back, and logs it.
local n = ttmod.config.get('launches') or 0
n = n + 1
ttmod.config.set('launches', n)
ttmod.log.info('counter-lua: launch #' .. n)
