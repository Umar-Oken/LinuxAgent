#!/bin/sh
set -eu
umask 077

root=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
application_dir=${XDG_DATA_HOME:-"$HOME/.local/share"}/applications
icon_dir=${XDG_DATA_HOME:-"$HOME/.local/share"}/icons/hicolor/scalable/apps
agent_binary=$(command -v agent-desktop || true)

if [ -z "$agent_binary" ]; then
    printf '%s\n' "agent-desktop is not installed. Install with: python3 -m pip install -e '.[desktop]'" >&2
    exit 1
fi
mkdir -p "$application_dir" "$icon_dir"
escaped_binary=$(printf '%s' "$agent_binary" | sed 's/[\\`"$]/\\&/g')
temporary_entry="$application_dir/.linux-agent.desktop.$$"
while IFS= read -r line; do
    case "$line" in
        Exec=*) printf 'Exec="%s"\n' "$escaped_binary" ;;
        *) printf '%s\n' "$line" ;;
    esac
done < "$root/packaging/linux-agent.desktop" > "$temporary_entry"
install -m 0644 "$temporary_entry" "$application_dir/linux-agent.desktop"
rm "$temporary_entry"
install -m 0644 "$root/packaging/linux-agent.svg" "$icon_dir/linux-agent.svg"
if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database "$application_dir"
fi
printf 'Installed Linux Agent application menu entry in %s\n' "$application_dir"
