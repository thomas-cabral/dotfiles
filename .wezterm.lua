-- Pull in the wezterm API
local wezterm = require("wezterm")

-- This will hold the configuration.
local config = wezterm.config_builder()

-- This is where you actually apply your config choices.

-- For example, changing the initial geometry for new windows:
config.initial_cols = 120
config.initial_rows = 28
config.window_background_opacity = 0.80

-- Font size - base size that works on 1440p
config.font_size = 10

if wezterm.target_triple:find("darwin") then
  config.font_size = 12
  config.alternate_buffer_wheel_scroll_speed = 0
end

-- Enable Wayland for native scaling support
config.enable_wayland = true

-- Let WezTerm detect DPI automatically for proper Wayland scaling
config.dpi = nil

config.color_scheme = "catppuccin-macchiato"

-- Finally, return the configuration to wezterm:
return config
