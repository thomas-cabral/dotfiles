-- ┏━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┓
-- ┃                         Keybinds                            ┃
-- ┗━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┛

local defaults = require("config.defaults")

local mainMod = "SUPER"

-- https://wiki.hypr.land/Configuring/Core/Binds/
hl.bind(mainMod .. " + RETURN", hl.dsp.exec_cmd(defaults.terminal),
    { description = "Opens your preferred terminal emulator (" .. defaults.terminal .. ")" })
hl.bind(mainMod .. " + E", hl.dsp.exec_cmd(defaults.filemanager),
    { description = "Opens your preferred filemanager (" .. defaults.filemanager .. ")" })
hl.bind(mainMod .. " + Q", hl.dsp.window.close(),
    { description = "Closes (not kill) current window" })
hl.bind(mainMod .. " + SHIFT + M", hl.dsp.exec_cmd([[loginctl terminate-user ""]]),
    { description = "Exits Hyprland by terminating the user sessions" })
hl.bind(mainMod .. " + V", hl.dsp.window.float(),
    { description = "Switches current window between floating and tiling mode" })
hl.bind(mainMod .. " + SPACE", hl.dsp.exec_cmd(defaults.applauncher),
    { description = "Runs your application launcher" })
hl.bind(mainMod .. " + F", hl.dsp.window.fullscreen(),
    { description = "Toggles current window fullscreen mode" })
hl.bind(mainMod .. " + Y", hl.dsp.window.pin(),
    { description = "Pin current window (shows on all workspaces)" })
hl.bind(mainMod .. " + J", hl.dsp.layout("togglesplit"),
    { description = "Toggles current window split mode" }) -- dwindle

hl.bind("Print", hl.dsp.exec_cmd(defaults.shot_region),
    { description = "Creates a screenshot of an area" })
hl.bind("CTRL + Print", hl.dsp.exec_cmd(defaults.shot_window),
    { description = "Creates a screenshot of the active window" })
hl.bind("ALT + Print", hl.dsp.exec_cmd(defaults.shot_screen),
    { description = "Creates a screenshot of the active display" })

-- ======= Grouping Windows =======

hl.bind(mainMod .. " + K", hl.dsp.group.toggle(),
    { description = "Toggles current window group mode (ungroup all related)" })
hl.bind(mainMod .. " + Tab", hl.dsp.group.next(),
    { description = "Switches to the next window in the group" })

-- ======= Toggle Gaps =======

hl.bind(mainMod .. " + SHIFT + G", function()
    hl.config({ general = { gaps_out = 5, gaps_in = 3 } })
end, { description = "Set CachyOS default gaps" })
hl.bind(mainMod .. " + G", function()
    hl.config({ general = { gaps_out = 0, gaps_in = 0 } })
end, { description = "Remove gaps between window" })

-- ======= Volume Control =======

hl.bind("XF86AudioRaiseVolume", hl.dsp.exec_cmd(
    [[pactl set-sink-volume @DEFAULT_SINK@ +5% && pactl get-sink-volume @DEFAULT_SINK@ | grep -oP '\d+(?=%)' | awk '{if($1>100) system("pactl set-sink-volume @DEFAULT_SINK@ 100%")}' && pactl get-sink-volume @DEFAULT_SINK@ | grep -oP '\d+(?=%)' | awk '{print $1}' | head -1 > /tmp/$HYPRLAND_INSTANCE_SIGNATURE.wob]]),
    { repeating = true, locked = true, description = "Raise Volume" })
hl.bind("XF86AudioLowerVolume", hl.dsp.exec_cmd(
    [[pactl set-sink-volume @DEFAULT_SINK@ -5% && pactl get-sink-volume @DEFAULT_SINK@ | grep -oP '\d+(?=%)' | awk '{print $1}' | head -1 > /tmp/$HYPRLAND_INSTANCE_SIGNATURE.wob]]),
    { repeating = true, locked = true, description = "Lower Volume" })
hl.bind("XF86AudioMute", hl.dsp.exec_cmd(
    [[amixer sset Master toggle | sed -En '/\[on\]/ s/.*\[([0-9]+)%\].*/\1/ p; /\[off\]/ s/.*/0/p' | head -1 > /tmp/$HYPRLAND_INSTANCE_SIGNATURE.wob]]),
    { repeating = true, locked = true, description = "Mutes player audio" })

-- ======= Playback Control =======

hl.bind("XF86AudioPlay", hl.dsp.exec_cmd("playerctl -p chromium play-pause"))
hl.bind("XF86AudioNext", hl.dsp.exec_cmd("playerctl -p chromium next"))
hl.bind("XF86AudioPrev", hl.dsp.exec_cmd("playerctl -p chromium previous"))

-- ======= Screen Brightness =======

hl.bind("XF86MonBrightnessUp", hl.dsp.exec_cmd("brightnessctl s +5%"),
    { repeating = true, locked = true, description = "Increases brightness 5%" })
hl.bind("XF86MonBrightnessDown", hl.dsp.exec_cmd("brightnessctl s 5%-"),
    { repeating = true, locked = true, description = "Decreases brightness 5%" })
hl.bind(mainMod .. " + L", hl.dsp.exec_cmd("swaylock-fancy -e -K -p 10 -f Hack-Regular"),
    { description = "Lock the screen" })
hl.bind(mainMod .. " + O", hl.dsp.exec_cmd("killall -SIGUSR2 waybar"),
    { description = "Reload/restarts Waybar" })

-- ======= Window Actions =======

-- Move/resize window with mainMod + LMB/RMB and dragging
-- NOTE: as of 0.56.2 hl.bind ignores the `mouse` flag (window.drag()/window.resize()
-- set releasePending themselves, so the drag still ends on button release).
-- Kept to match the upstream example config in /usr/share/hypr/hyprland.lua.
hl.bind(mainMod .. " + mouse:272", hl.dsp.window.drag(),
    { mouse = true, description = "Drag window" })
hl.bind(mainMod .. " + mouse:273", hl.dsp.window.resize(),
    { mouse = true, description = "Resize the window towards a direction" })

-- Move window towards a direction
hl.bind(mainMod .. " + SHIFT + left",  hl.dsp.window.move({ direction = "left" }),
    { description = "Move active window to the left" })
hl.bind(mainMod .. " + SHIFT + right", hl.dsp.window.move({ direction = "right" }),
    { description = "Move active window to the right" })
hl.bind(mainMod .. " + SHIFT + up",    hl.dsp.window.move({ direction = "up" }),
    { description = "Move active window upwards" })
hl.bind(mainMod .. " + SHIFT + down",  hl.dsp.window.move({ direction = "down" }),
    { description = "Move active window downwards" })

-- Move focus with mainMod + arrow keys
hl.bind(mainMod .. " + left",  hl.dsp.focus({ direction = "left" }),
    { description = "Move focus to the left" })
hl.bind(mainMod .. " + right", hl.dsp.focus({ direction = "right" }),
    { description = "Move focus to the right" })
hl.bind(mainMod .. " + up",    hl.dsp.focus({ direction = "up" }),
    { description = "Move focus upwards" })
hl.bind(mainMod .. " + down",  hl.dsp.focus({ direction = "down" }),
    { description = "Move focus downwards" })

-- ======= Resizing Windows =======

-- Activate keyboard window resize mode
-- https://wiki.hypr.land/Configuring/Core/Binds/Submaps/
hl.bind(mainMod .. " + R", hl.dsp.submap("resize"),
    { description = "Activates window resizing mode" })

hl.define_submap("resize", function()
    hl.bind("right", hl.dsp.window.resize({ x = 15,  y = 0,   relative = true }),
        { description = "Resize to the right (resizing mode)" })
    hl.bind("left",  hl.dsp.window.resize({ x = -15, y = 0,   relative = true }),
        { description = "Resize to the left (resizing mode)" })
    hl.bind("up",    hl.dsp.window.resize({ x = 0,   y = -15, relative = true }),
        { description = "Resize upwards (resizing mode)" })
    hl.bind("down",  hl.dsp.window.resize({ x = 0,   y = 15,  relative = true }),
        { description = "Resize downwards (resizing mode)" })
    hl.bind("l",     hl.dsp.window.resize({ x = 15,  y = 0,   relative = true }),
        { description = "Resize to the right (resizing mode)" })
    hl.bind("h",     hl.dsp.window.resize({ x = -15, y = 0,   relative = true }),
        { description = "Resize to the left (resizing mode)" })
    hl.bind("k",     hl.dsp.window.resize({ x = 0,   y = -15, relative = true }),
        { description = "Resize upwards (resizing mode)" })
    hl.bind("j",     hl.dsp.window.resize({ x = 0,   y = 15,  relative = true }),
        { description = "Resize downwards (resizing mode)" })

    hl.bind("escape", hl.dsp.submap("reset"),
        { description = "Ends window resizing mode" })
end)

-- Quick resize window with keyboard
-- !!! added mainMod here because CTRL + SHIFT is used for word selection in various text editors
hl.bind(mainMod .. " + CTRL + SHIFT + right", hl.dsp.window.resize({ x = 15,  y = 0,   relative = true }),
    { description = "Resize to the right" })
hl.bind(mainMod .. " + CTRL + SHIFT + left",  hl.dsp.window.resize({ x = -15, y = 0,   relative = true }),
    { description = "Resize to the left" })
hl.bind(mainMod .. " + CTRL + SHIFT + up",    hl.dsp.window.resize({ x = 0,   y = -15, relative = true }),
    { description = "Resize upwards" })
hl.bind(mainMod .. " + CTRL + SHIFT + down",  hl.dsp.window.resize({ x = 0,   y = 15,  relative = true }),
    { description = "Resize downwards" })
hl.bind(mainMod .. " + CTRL + SHIFT + l",     hl.dsp.window.resize({ x = 15,  y = 0,   relative = true }),
    { description = "Resize to the right" })
hl.bind(mainMod .. " + CTRL + SHIFT + h",     hl.dsp.window.resize({ x = -15, y = 0,   relative = true }),
    { description = "Resize to the left" })
hl.bind(mainMod .. " + CTRL + SHIFT + k",     hl.dsp.window.resize({ x = 0,   y = -15, relative = true }),
    { description = "Resize upwards" })
hl.bind(mainMod .. " + CTRL + SHIFT + j",     hl.dsp.window.resize({ x = 0,   y = 15,  relative = true }),
    { description = "Resize downwards" })

-- ======= Workspace Actions =======

-- Switch workspaces with mainMod + [0-9]
-- Move active window to a workspace with mainMod + CTRL + [0-9]
-- Same, but without following, with mainMod + SHIFT + [0-9]
for i = 1, 10 do
    local key = i % 10 -- 10 maps to key 0

    hl.bind(mainMod .. " + " .. key, hl.dsp.focus({ workspace = i }),
        { description = "Switch to workspace " .. i })
    hl.bind(mainMod .. " + CTRL + " .. key, hl.dsp.window.move({ workspace = i, follow = true }),
        { description = "Move window and switch to workspace " .. i })
    hl.bind(mainMod .. " + SHIFT + " .. key, hl.dsp.window.move({ workspace = i, follow = false }),
        { description = "Move window silently to workspace " .. i })
end

hl.bind(mainMod .. " + CTRL + left",  hl.dsp.window.move({ workspace = "-1", follow = true }),
    { description = "Move window and switch to the previous workspace" })
hl.bind(mainMod .. " + CTRL + right", hl.dsp.window.move({ workspace = "+1", follow = true }),
    { description = "Move window and switch to the next workspace" })

-- Scroll through existing workspaces with mainMod + , or .
hl.bind(mainMod .. " + PERIOD", hl.dsp.focus({ workspace = "e+1" }),
    { description = "Scroll through workspaces incrementally" })
hl.bind(mainMod .. " + COMMA",  hl.dsp.focus({ workspace = "e-1" }),
    { description = "Scroll through workspaces decrementally" })
-- With mainMod + scroll
hl.bind(mainMod .. " + mouse_down", hl.dsp.focus({ workspace = "e+1" }),
    { description = "Scroll through workspaces incrementally" })
hl.bind(mainMod .. " + mouse_up",   hl.dsp.focus({ workspace = "e-1" }),
    { description = "Scroll through workspaces decrementally" })
hl.bind(mainMod .. " + slash", hl.dsp.focus({ workspace = "previous" }),
    { description = "Switch to the previous workspace" })

-- Special workspaces (scratchpads)
hl.bind(mainMod .. " + minus", hl.dsp.window.move({ workspace = "special:special" }),
    { description = "Move active window to Special workspace" })
hl.bind(mainMod .. " + equal", hl.dsp.workspace.toggle_special("special"),
    { description = "Toggles the Special workspace" })
hl.bind(mainMod .. " + F1", hl.dsp.workspace.toggle_special("scratchpad"),
    { description = "Call special workspace scratchpad" })
hl.bind(mainMod .. " + ALT + SHIFT + F1", hl.dsp.window.move({ workspace = "special:scratchpad", follow = false }),
    { description = "Move active window to special workspace scratchpad" })

-- ======= Additional Settings =======

-- https://wiki.hypr.land/Configuring/Core/Config-options/
hl.config({
    binds = {
        allow_workspace_cycles            = true,
        workspace_back_and_forth          = true,
        workspace_center_on               = 1,
        movefocus_cycles_fullscreen       = true,
        window_direction_monitor_fallback = true,
    },
})
