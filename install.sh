#!/bin/bash
# Wire eml2md up to one or more folders.
#
#   ./install.sh --watch "/path/to/Communication"          # launchd (recommended)
#   ./install.sh --folder-action "/path/to/Communication"  # classic Folder Action
#   ./install.sh --config                                  # write a starter config
#   ./install.sh --uninstall
#
# Both modes run the checkout in place -- nothing is copied anywhere. Move the
# checkout and you will need to run this again.

set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BIN="$HERE/bin/eml2md"
WATCHER="$HERE/bin/eml2md-watch"
LABEL="engineer.north.eml2md"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
SCRIPT_DIR="$HOME/Library/Scripts/Folder Action Scripts"
SCPT="$SCRIPT_DIR/eml2md.scpt"
CONFIG="$HOME/.config/eml2md/config.json"
LOG_DIR="$HOME/Library/Logs/eml2md"

die() { echo "install.sh: $*" >&2; exit 1; }
note() { echo "  $*"; }

usage() {
    awk 'NR > 1 && /^#/ { sub(/^# ?/, ""); print; next } NR > 1 { exit }' \
        "${BASH_SOURCE[0]}"
    exit "${1:-0}"
}

require_dir() {
    [ -d "$1" ] || die "not a directory: $1"
}

# ---------------------------------------------------------------- launchd ---

install_watch() {
    local dirs=("$@")
    mkdir -p "$(dirname "$PLIST")" "$LOG_DIR"

    local args="" watches=""
    for dir in "${dirs[@]}"; do
        args+="        <string>$(xml_escape "$dir")</string>"$'\n'
        watches+="        <string>$(xml_escape "$dir")</string>"$'\n'
    done

    cat > "$PLIST" <<PLIST_EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN"
  "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>$LABEL</string>
    <key>ProgramArguments</key>
    <array>
        <string>$(xml_escape "$WATCHER")</string>
$args    </array>
    <key>WatchPaths</key>
    <array>
$watches    </array>
    <key>RunAtLoad</key>
    <true/>
    <key>ThrottleInterval</key>
    <integer>10</integer>
    <key>StandardOutPath</key>
    <string>$(xml_escape "$LOG_DIR/eml2md.log")</string>
    <key>StandardErrorPath</key>
    <string>$(xml_escape "$LOG_DIR/eml2md.log")</string>
</dict>
</plist>
PLIST_EOF

    launchctl bootout "gui/$UID/$LABEL" 2>/dev/null || true
    launchctl bootstrap "gui/$UID" "$PLIST"
    echo "Watching:"
    for dir in "${dirs[@]}"; do note "$dir"; done
    note "log: $LOG_DIR/eml2md.log"
    note "stop with: ./install.sh --uninstall"
}

xml_escape() {
    printf '%s' "$1" | sed -e 's/&/\&amp;/g' -e 's/</\&lt;/g' -e 's/>/\&gt;/g'
}

# ---------------------------------------------------------- folder action ---

install_folder_action() {
    local dirs=("$@")
    mkdir -p "$SCRIPT_DIR"
    local source="$HERE/folder-action/eml2md.applescript"
    [ -f "$source" ] || die "missing $source"

    local tmpdir tmp escaped
    tmpdir="$(mktemp -d)"
    tmp="$tmpdir/eml2md.applescript"
    escaped="$(printf '%s' "$BIN" | sed -e 's/[&|\\]/\\&/g')"
    sed "s|__EML2MD_BIN__|$escaped|" "$source" > "$tmp"
    osacompile -o "$SCPT" "$tmp"
    rm -rf "$tmpdir"
    note "compiled $SCPT"

    for dir in "${dirs[@]}"; do
        osascript - "$dir" "$(basename "$dir")" <<'OSA'
on run argv
    set targetPath to item 1 of argv
    set actionName to item 2 of argv
    tell application "System Events"
        set folder actions enabled to true
        if not (exists folder action actionName) then
            make new folder action at end of folder actions ¬
                with properties {path:targetPath, name:actionName}
        end if
        tell folder action actionName
            try
                set enabled to true
            end try
            if not (exists script "eml2md.scpt") then
                make new script at end of scripts ¬
                    with properties {name:"eml2md.scpt"}
            end if
        end tell
    end tell
end run
OSA
        note "attached to $dir"
    done
    note "If nothing happens, grant your terminal Automation access to"
    note "System Events in System Settings > Privacy & Security."
}

# ----------------------------------------------------------------- config ---

write_config() {
    mkdir -p "$(dirname "$CONFIG")"
    if [ -f "$CONFIG" ]; then
        note "$CONFIG already exists, leaving it alone"
        return
    fi
    cat > "$CONFIG" <<'JSON'
{
    "timezone": null,
    "body": "auto",
    "tag_style": "dot",
    "tag_position": "footer",
    "exclude_domains": [],
    "me": [],
    "keep_original": false
}
JSON
    note "wrote $CONFIG"
}

# -------------------------------------------------------------- uninstall ---

uninstall() {
    if [ -f "$PLIST" ]; then
        launchctl bootout "gui/$UID/$LABEL" 2>/dev/null || true
        rm -f "$PLIST"
        note "removed $PLIST"
    fi
    if [ -f "$SCPT" ]; then
        rm -f "$SCPT"
        note "removed $SCPT"
        note "detach the folder action itself in Finder: right-click the folder"
        note "> Services > Folder Actions Setup."
    fi
}

# ------------------------------------------------------------------- main ---

MODE=""
DIRS=()

set_mode() {
    [ -z "$MODE" ] || [ "$MODE" = "$1" ] || \
        die "--watch and --folder-action cannot be combined"
    MODE="$1"
}

[ $# -gt 0 ] || usage 0
while [ $# -gt 0 ]; do
    case "$1" in
        --watch)          set_mode watch; shift; require_dir "${1:-}"; DIRS+=("$(cd "$1" && pwd)"); shift ;;
        --folder-action)  set_mode folder-action; shift; require_dir "${1:-}"; DIRS+=("$(cd "$1" && pwd)"); shift ;;
        --config)         MODE="${MODE:-config}"; write_config; shift ;;
        --uninstall)      MODE="uninstall"; shift ;;
        -h|--help)        usage 0 ;;
        *)                die "unexpected argument: $1 (try --help)" ;;
    esac
done

chmod +x "$BIN" "$WATCHER"

case "$MODE" in
    watch)         install_watch "${DIRS[@]}" ;;
    folder-action) install_folder_action "${DIRS[@]}" ;;
    uninstall)     uninstall ;;
    config)        ;;
    *)             usage 2 ;;
esac
