-- ┏━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┓
-- ┃                    Environment Configuration                ┃
-- ┗━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┛

hl.env("HYPRCURSOR_SIZE", "24")
hl.env("XCURSOR_SIZE", "24")
hl.env("QT_CURSOR_SIZE", "24")
hl.env("HYPRCURSOR_THEME", "rose-pine-hyprcursor")
hl.env("XDG_DATA_DIRS", "/home/cabralt/.local/share/flatpak/exports/share:/var/lib/flatpak/exports/share:/usr/local/share:/usr/share")

-- Vulkan: put the 4080 SUPER first so games/emulators never land on the 3090 (reserved for LLMs)
hl.env("VK_LOADER_DEVICE_SELECT", "0x10de:0x2702")

-- Dark mode settings for GTK applications
hl.env("GTK_THEME", "Adwaita:dark")
hl.env("GTK2_RC_FILES", "/usr/share/themes/Adwaita-dark/gtk-2.0/gtkrc")

-- Dark mode for Qt applications
hl.env("QT_QPA_PLATFORMTHEME", "qt6ct")
hl.env("QT_STYLE_OVERRIDE", "Adwaita-Dark")

-- Electron/Chromium apps dark mode
hl.env("GTK_USE_PORTAL", "1")

-- GNOME/GTK4 dark preference
-- hl.env("GSETTINGS_BACKEND", "keyfile") -- Commented out - interferes with color-scheme setting
