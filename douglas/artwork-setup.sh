#!/usr/bin/env bash
# Vector artwork on Douglas (docs/agent/artwork.md): the renderer, the library
# that says what is and is not a drawing, the recovery script, and the setting
# that gives him the tool.
#
#   sudo ./douglas/artwork-setup.sh          install, and turn the tool on
#   sudo ./douglas/artwork-setup.sh off      take the tool away (nothing kept is touched)
#   sudo ./douglas/artwork-setup.sh status   what is there
#
# The gallery, the pipeline and the switch must already be the versions that
# know vector artwork (douglas-gallery.py, douglas-voice.py, douglas-switch.py):
# on a machine whose files are merges of several branches those are put in
# place by hand, and this says so rather than overwrite them.
#
# Nothing here uses a graphics card or an image model, and nothing is fetched
# but one package from the distribution's own archive (librsvg2-bin).
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
OPT="${DOUGLAS_OPT:-/opt/douglas}"
UNITS="${ARTWORK_UNITS:-douglas-voice douglas-agent}"
SYSTEMD="${ARTWORK_SYSTEMD:-/etc/systemd/system}"
what="${1:-install}"

say() { printf '%s\n' "$*"; }

knows() {   # file, the words that show it knows vector artwork
    [ -f "$1" ] && grep -q "$2" "$1"
}

status() {
    command -v rsvg-convert >/dev/null && say "renderer: $(rsvg-convert --version)" || say "renderer: NOT installed"
    [ -f "$OPT/douglas_svg.py" ] && say "library: there" || say "library: NOT there"
    knows "$OPT/douglas-gallery.py" "def op_vector" && say "gallery: knows vector artwork" || say "gallery: does NOT know vector artwork"
    knows "$OPT/douglas-voice.py" "def tool_artwork" && say "pipeline: has the tool" || say "pipeline: does NOT have the tool"
    knows "$OPT/douglas-switch.py" '"artwork"' && say "switch: can switch it" || say "switch: can NOT switch it"
    for u in $UNITS; do
        [ -f "$SYSTEMD/$u.service.d/artwork.conf" ] && say "$u: tool on" || say "$u: tool off"
    done
}

case "$what" in
status)
    status
    ;;
off)
    [ "$(id -u)" = 0 ] || { say "run this with sudo"; exit 1; }
    for u in $UNITS; do rm -f "$SYSTEMD/$u.service.d/artwork.conf"; done
    systemctl daemon-reload
    say "The tool is off after the next restart of: $UNITS. Artwork already kept stays in the gallery."
    ;;
install)
    [ "$(id -u)" = 0 ] || { say "run this with sudo"; exit 1; }
    if ! command -v rsvg-convert >/dev/null; then
        # needrestart would restart his services in the middle of whatever they are doing.
        NEEDRESTART_SUSPEND=1 DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends librsvg2-bin
    fi
    install -m 644 "$HERE/douglas_svg.py" "$OPT/douglas_svg.py"
    install -m 755 "$HERE/artwork-recover.py" "$OPT/artwork-recover.py"
    missing=0
    knows "$OPT/douglas-gallery.py" "def op_vector" || { say "NOT DONE: $OPT/douglas-gallery.py does not know vector artwork yet. Put this branch's version in place (or merge it), then run this again."; missing=1; }
    knows "$OPT/douglas-voice.py" "def tool_artwork" || { say "NOT DONE: $OPT/douglas-voice.py does not have the artwork tool yet. Merge this branch's version in, then run this again."; missing=1; }
    knows "$OPT/douglas-switch.py" '"artwork"' || { say "NOT DONE: $OPT/douglas-switch.py cannot switch the artwork tool yet. Merge this branch's version in, then run this again."; missing=1; }
    [ "$missing" = 0 ] || exit 1
    for u in $UNITS; do
        mkdir -p "$SYSTEMD/$u.service.d"
        printf '# Vector artwork (docs/agent/artwork.md): the drawing-board tool. Remove this file to take it away.\n[Service]\nEnvironment=ARTWORK=1\n' \
            > "$SYSTEMD/$u.service.d/artwork.conf"
    done
    systemctl daemon-reload
    status
    say "Now restart, when nobody is talking to him: douglas-gallery (it brings its database to the version that keeps sources), douglas-switch, and $UNITS."
    ;;
*)
    say "usage: $0 [install|off|status]"; exit 1
    ;;
esac
