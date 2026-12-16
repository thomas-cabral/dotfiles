-- ┏━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┓
-- ┃                     Defaults Configuration                  ┃
-- ┗━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┛

return {
    -- General
    filemanager = "dolphin",
    applauncher = "wofi",
    terminal    = "wezterm",
    idlehandler = "swayidle -w timeout 600 'swaylock -f -c 000000' before-sleep 'swaylock -f -c 000000'",

    -- Screenshots
    shot_region = "grimblast copy area",
    shot_window = "grimblast copy active",
    shot_screen = "grimblast copy output",
}
