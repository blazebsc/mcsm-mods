-- config-showcase: one log line per config type, read via get_all().
local all = ttmod.config.get_all()
ttmod.log.info('showcase fancy=' .. tostring(all.fancy))
ttmod.log.info('showcase level=' .. all.level)
ttmod.log.info('showcase ratio=' .. all.ratio)
ttmod.log.info('showcase greeting=' .. all.greeting)
ttmod.log.info('showcase mode=' .. all.mode)
ttmod.log.info('showcase accent=' .. all.accent)
