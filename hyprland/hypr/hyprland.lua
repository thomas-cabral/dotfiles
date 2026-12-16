-- ┏━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┓
-- ┃                 CachyOS Hyprland Configuration              ┃
-- ┗━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┛

-- ┏━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┓
-- ┃                          Modules                            ┃
-- ┗━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┛

-- config/colors.lua and config/defaults.lua return plain tables and are
-- required by the modules below rather than loaded here.

require("config.environment")
require("config.monitor")
require("config.variables")
require("config.decorations")
require("config.animations")
require("config.input")
require("config.keybinds")
require("config.windowrules")
require("config.autostart")

-- Modifying these configs can be done by creating a user defined config in the home directory, e.g.
-- ~/.config/hypr/config/user-config.lua
-- require("config.user-config")
