#!/bin/bash

# Dotfiles Setup Script
# Creates symlinks from the dotfiles repo to ~/.config and ~
#
# Usage:
#   ./setup.sh        # full Linux setup (hyprland + everything)
#   ./setup.sh -mac   # mac setup (skips Linux-only configs)

DOTFILES_DIR="$HOME/dotfiles"
HYPRLAND_DIR="$DOTFILES_DIR/hyprland"
CONFIG_DIR="$HOME/.config"
TMUX_PLUGIN_DIR="$CONFIG_DIR/tmux/plugins"

MAC=false
for arg in "$@"; do
    case "$arg" in
        -mac|--mac) MAC=true ;;
        *) echo "Unknown option: $arg"; echo "Usage: $0 [-mac]"; exit 1 ;;
    esac
done

echo "Setting up dotfiles..."

# Backup existing configs if they exist and aren't symlinks
backup_if_exists() {
    if [ -e "$1" ] && [ ! -L "$1" ]; then
        echo "Backing up existing $1 to $1.backup"
        mv "$1" "$1.backup"
    fi
}

# Create symlinks
create_symlink() {
    local source="$1"
    local target="$2"

    # Remove existing symlink if it exists
    if [ -L "$target" ]; then
        rm "$target"
    fi

    # Backup existing directory/file
    backup_if_exists "$target"

    # Create the symlink
    ln -s "$source" "$target"
    echo "Created symlink: $target -> $source"
}

# Clone a tmux plugin if it isn't already there
clone_plugin() {
    local url="$1"
    local dest="$2"

    if [ -d "$dest" ]; then
        echo "tmux plugin already installed: $dest"
    else
        echo "Cloning tmux plugin: $url"
        git clone --depth 1 "$url" "$dest"
    fi
}

mkdir -p "$CONFIG_DIR"

# --- Linux-only configs ---
if [ "$MAC" = false ]; then
    create_symlink "$HYPRLAND_DIR/hypr" "$CONFIG_DIR/hypr"
    create_symlink "$HYPRLAND_DIR/waybar" "$CONFIG_DIR/waybar"
    create_symlink "$HYPRLAND_DIR/wlogout" "$CONFIG_DIR/wlogout"
    create_symlink "$HYPRLAND_DIR/wofi" "$CONFIG_DIR/wofi"
    create_symlink "$HYPRLAND_DIR/mako" "$CONFIG_DIR/mako"
else
    echo "Mac mode: skipping Linux-only configs (hyprland, waybar, wlogout, wofi, mako)"
fi

# --- Cross-platform configs ---

# Neovim config
create_symlink "$DOTFILES_DIR/nvim" "$CONFIG_DIR/nvim"

# WezTerm config (goes in home directory, not .config)
create_symlink "$DOTFILES_DIR/.wezterm.lua" "$HOME/.wezterm.lua"

# tmux config (goes in home directory, not .config)
create_symlink "$DOTFILES_DIR/.tmux.conf" "$HOME/.tmux.conf"

# tmux status bar scripts
mkdir -p "$CONFIG_DIR/tmux"
create_symlink "$DOTFILES_DIR/tmux/scripts" "$CONFIG_DIR/tmux/scripts"

# tmux plugins (external repos, cloned rather than vendored)
mkdir -p "$TMUX_PLUGIN_DIR"
clone_plugin "https://github.com/catppuccin/tmux" "$TMUX_PLUGIN_DIR/catppuccin/tmux"
clone_plugin "https://github.com/tmux-plugins/tmux-cpu" "$TMUX_PLUGIN_DIR/tmux-cpu"
clone_plugin "https://github.com/tmux-plugins/tmux-battery" "$TMUX_PLUGIN_DIR/tmux-battery"

echo "Dotfiles setup complete!"
echo ""
echo "To add more configs to the repo:"
echo "  1. Copy the config into ~/dotfiles/"
echo "  2. Add the symlink creation to this script"
echo "  3. Run this script again"
