# d4rthv4der Linux - system-wide fish configuration
# Applies to the live user (root) and to every normal user on the
# installed system, because the installer copies this file to /etc/fish/conf.d/.

# ---------------------------------------------------------------------------
# Rust "boring stock tool" replacements
# ---------------------------------------------------------------------------
alias ls='eza --icons --group-directories-first'
alias ll='eza -l --icons --group-directories-first --git'
alias la='eza -la --icons --group-directories-first --git'
alias lt='eza --tree --level=2 --icons --group-directories-first'
alias cat='bat --paging=never --style=plain'

# quick access to the other d4rthv4der tools
alias top='btop'
alias fm='yazi'
alias upd='paru -Syu'

# ---------------------------------------------------------------------------
# Utilities
# ---------------------------------------------------------------------------
# Firefox on Wayland, no X11 fallback needed
set -gx MOZ_ENABLE_WAYLAND 1
# Use niri's own screenshot/session naming
set -gx XDG_CURRENT_DESKTOP niri
set -gx TERMINAL alacritty

set -g fish_greeting "d4rthv4der Linux  ::  Mod+Return terminal  ::  Mod+D launcher"

if status is-interactive
    # zoxide: smart cd, use `z <part of path>` or `zi`
    zoxide init fish | source
end

# ---------------------------------------------------------------------------
# Autostart (no display manager, no login screen)
#   tty1 + installer kernel parameter -> guided installer
#   tty1 otherwise                     -> niri desktop
# ---------------------------------------------------------------------------
if status is-login; and not set -q WAYLAND_DISPLAY; and test (tty) = /dev/tty1
    if string match -q '*d4rthv4der.installer=1*' -- (cat /proc/cmdline)
        exec /usr/local/bin/d4rthv4der-install
    else
        exec niri-session
    end
end
