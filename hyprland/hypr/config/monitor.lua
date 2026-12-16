-- ┏━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┓
-- ┃                     Monitor Configuration                   ┃
-- ┗━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┛

-- Monitor wiki https://wiki.hypr.land/Configuring/Core/Monitors/

-- Monitor configuration
-- Matched by description (make/model/serial) rather than DP port, so swapping
-- cables between ports does not shuffle modes or workspaces.
local primary   = "desc:Samsung Electric Company Odyssey G81SF HNBY300055" -- 4K240, left
local secondary = "desc:LG Electronics 27GL850 910NTSU7A646"              -- 1440p144, right

hl.monitor({ output = primary,   mode = "3840x2160@240", position = "0x0",    scale = 1.5 })
hl.monitor({ output = secondary, mode = "2560x1440@144", position = "2560x0", scale = 1 })

-- Workspace assignments
hl.workspace_rule({ workspace = "1", monitor = primary, default = true })
hl.workspace_rule({ workspace = "2", monitor = primary })
hl.workspace_rule({ workspace = "3", monitor = primary })
-- Workspace 4 is the AI models page: it starts whenever the workspace is opened empty.
hl.workspace_rule({ workspace = "4", monitor = primary,
    on_created_empty = "wezterm start --class modelboard -- $HOME/.config/waybar/scripts/modelboard.py" })
hl.workspace_rule({ workspace = "5", monitor = primary })
hl.workspace_rule({ workspace = "6", monitor = secondary, default = true })
hl.workspace_rule({ workspace = "7", monitor = secondary })
hl.workspace_rule({ workspace = "8", monitor = secondary })
hl.workspace_rule({ workspace = "9", monitor = secondary })

-- If you need to scale things like steam etc, please uncomment these lines.
-- hl.config({
--     xwayland = {
--         force_zero_scaling = true, -- Unscale XWayland
--     },
-- })

-- Adjust GDK_SCALE accordingly to your liking.
-- hl.env("GDK_SCALE", "2")            -- GDK Scaling Factor (no fractional scaling)

-- Electron based apps use X11 as default, auto should detect wayland
hl.env("ELECTRON_OZONE_PLATFORM_HINT", "auto")
