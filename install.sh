#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Christian Quante
#
# Richtet den GEM-RSC-Anzeiger für den angemeldeten Benutzer ein (KDE und andere
# XDG-Desktops), ohne Root-Rechte und ohne Dateien zu kopieren: alles verweist auf
# das Verzeichnis, in dem dieses Skript liegt.
#
#   ./install.sh                 einrichten (mehrfach aufrufbar)
#   ./install.sh --set-default   dabei als Standardprogramm für .rsc eintragen, auch
#                                wenn schon ein anderes Programm dafür zuständig ist
#   ./install.sh --uninstall     alles wieder entfernen
#
# Angelegt werden:
#   ~/.local/bin/gem-resource-viewer                        Startbefehl
#   ~/.local/share/applications/gem-resource-viewer.desktop Startmenü (Grafik), Doppelklick auf .rsc
#   ~/.local/share/mime/packages/gem-resource-viewer.xml    MIME-Typ für *.rsc, nur falls keiner bekannt ist
#   ~/.local/share/icons/hicolor/scalable/apps/gem-resource-viewer.svg   Programm-Icon (Verweis)
# und in ~/.config/mimeapps.list der Viewer als Standardprogramm für .rsc, sofern
# dort noch keines eingetragen ist.

set -euo pipefail

APP_ID=gem-resource-viewer
APP_NAME='GEM RSC Viewer'
APP_NAME_DE='GEM-RSC-Anzeiger'
OWN_MIME=application/x-gem-rsc

ROOT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
VIEWER=$ROOT_DIR/src/viewer.py
DATA_HOME=${XDG_DATA_HOME:-$HOME/.local/share}
CONFIG_HOME=${XDG_CONFIG_HOME:-$HOME/.config}
BIN_DIR=$HOME/.local/bin
LAUNCHER=$BIN_DIR/$APP_ID
DESKTOP_FILE=$DATA_HOME/applications/$APP_ID.desktop
MIME_PACKAGE=$DATA_HOME/mime/packages/$APP_ID.xml
ICON_SOURCE=$ROOT_DIR/src/$APP_ID.svg
ICON_LINK=$DATA_HOME/icons/hicolor/scalable/apps/$APP_ID.svg
MIMEAPPS=$CONFIG_HOME/mimeapps.list
STATE_DIR=$DATA_HOME/$APP_ID
PREVIOUS=$STATE_DIR/previous-default          # ersetztes Standardprogramm, für --uninstall

say()  { printf '%s\n' "$*"; }
have() { command -v "$1" >/dev/null 2>&1; }

refresh() {
    # Datenbanken erneuern; fehlende Werkzeuge sind kein Fehler
    if have update-mime-database && [ -d "$DATA_HOME/mime/packages" ]; then
        update-mime-database "$DATA_HOME/mime" >/dev/null 2>&1 || true
    fi
    if have update-desktop-database; then
        update-desktop-database "$DATA_HOME/applications" >/dev/null 2>&1 || true
    fi
    if have gtk-update-icon-cache && [ -f "$DATA_HOME/icons/hicolor/index.theme" ]; then
        gtk-update-icon-cache -q "$DATA_HOME/icons/hicolor" >/dev/null 2>&1 || true
    fi
    for k in kbuildsycoca6 kbuildsycoca5; do
        if have "$k"; then
            "$k" >/dev/null 2>&1 || true
            break
        fi
    done
}

notify_icons() {
    # Laufende KDE-Programme merken sich, wenn sie ein Icon nicht gefunden haben, und suchen
    # es nicht erneut. Ohne dieses Signal (wie KIconLoader::emitChange) fehlt das Icon im
    # Startmenü womöglich bis zur nächsten Anmeldung.
    if have dbus-send && [ -n "${DBUS_SESSION_BUS_ADDRESS:-}" ]; then
        dbus-send --session --type=signal /KIconLoader \
            org.kde.KIconLoader.iconChanged int32:0 >/dev/null 2>&1 || true
    fi
}

rsc_mime_type() {
    # MIME-Typ, den das System für *.rsc kennt (leer, wenn keiner oder nur ein allgemeiner)
    local probe mime
    probe=$(mktemp -d)/probe.rsc
    printf '\000\000\000\044RSC-Probe' > "$probe"   # nicht leer, sonst application/x-zerosize
    mime=$(xdg-mime query filetype "$probe" 2>/dev/null || true)
    rm -rf "$(dirname "$probe")"
    case "$mime" in
        ''|application/octet-stream|application/x-zerosize|text/plain|inode/*) echo '' ;;
        *) echo "$mime" ;;
    esac
}

current_default() {
    xdg-mime query default "$1" 2>/dev/null || true
}

remove_default() {
    # Unseren Eintrag aus mimeapps.list entfernen, andere Programme bleiben stehen
    [ -f "$MIMEAPPS" ] || return 0
    sed -i -E \
        -e "s#^([^=]+)=$APP_ID\.desktop;?\$#\1=#" \
        -e "s#(=|;)$APP_ID\.desktop;#\1#g" \
        -e "s#;$APP_ID\.desktop\$##" \
        -e '/^[^=[]+=$/d' \
        "$MIMEAPPS"
}

uninstall() {
    say "Entferne $APP_NAME_DE …"
    remove_default
    if [ -f "$PREVIOUS" ]; then                  # vorheriges Standardprogramm wiederherstellen
        local mime old
        read -r mime old < "$PREVIOUS" || true
        if [ -n "${old:-}" ]; then
            xdg-mime default "$old" "$mime" 2>/dev/null || true
            say "  Standard für .rsc wieder: $old"
        fi
        rm -rf "$STATE_DIR"
    fi
    rm -f "$DESKTOP_FILE" "$LAUNCHER"
    if [ -L "$ICON_LINK" ]; then                 # nur unseren Verweis entfernen
        rm -f "$ICON_LINK"
    fi
    if [ -f "$MIME_PACKAGE" ]; then
        rm -f "$MIME_PACKAGE"
    fi
    refresh
    notify_icons
    say "Fertig. Das Programmverzeichnis $ROOT_DIR bleibt unverändert."
}

install() {
    local set_default=$1

    # Voraussetzungen
    if ! have python3; then
        say "Fehler: python3 fehlt. Unter Debian/Ubuntu/Kubuntu: sudo apt install python3"
        exit 1
    fi
    local python
    python=$(command -v python3)
    if ! "$python" -c 'import PyQt6.QtWidgets' >/dev/null 2>&1; then
        say "Fehler: PyQt6 fehlt für $python."
        say "  Debian/Ubuntu/Kubuntu: sudo apt install python3-pyqt6"
        say "  Fedora:                sudo dnf install python3-pyqt6"
        say "  openSUSE:              sudo zypper install python3-PyQt6"
        say "  Arch:                  sudo pacman -S python-pyqt6"
        exit 1
    fi
    if [ ! -f "$VIEWER" ]; then
        say "Fehler: $VIEWER nicht gefunden"
        exit 1
    fi
    if ! have xdg-mime; then
        say "Fehler: xdg-mime fehlt (Paket xdg-utils)."
        exit 1
    fi

    say "Richte $APP_NAME_DE ein aus $ROOT_DIR"

    # Startbefehl
    mkdir -p "$BIN_DIR"
    cat > "$LAUNCHER" <<EOF
#!/bin/sh
# Startet den $APP_NAME_DE (angelegt von $ROOT_DIR/install.sh)
exec "$python" "$VIEWER" "\$@"
EOF
    chmod +x "$LAUNCHER"
    say "  Startbefehl:    $LAUNCHER"

    # MIME-Typ für *.rsc: einen vorhandenen nehmen, sonst einen eigenen anlegen
    local mime
    mime=$(rsc_mime_type)
    if [ -z "$mime" ] || [ "$mime" = "$OWN_MIME" ]; then
        local how='neu angelegt'
        [ "$mime" = "$OWN_MIME" ] && how='eigener, aktualisiert'
        mkdir -p "$(dirname "$MIME_PACKAGE")"
        cat > "$MIME_PACKAGE" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<mime-info xmlns="http://www.freedesktop.org/standards/shared-mime-info">
  <mime-type type="$OWN_MIME">
    <comment>GEM resource file</comment>
    <comment xml:lang="de">GEM-Resource-Datei</comment>
    <glob pattern="*.rsc"/>
  </mime-type>
</mime-info>
EOF
        mime=$OWN_MIME
        say "  MIME-Typ:       $mime ($how)"
    else
        say "  MIME-Typ:       $mime (schon vorhanden)"
    fi

    # Programm-Icon als Verweis ins Programmverzeichnis
    local icon=image-x-generic
    if [ -f "$ICON_SOURCE" ]; then
        mkdir -p "$(dirname "$ICON_LINK")"
        ln -sfn "$ICON_SOURCE" "$ICON_LINK"
        icon=$APP_ID
        say "  Icon:           $ICON_LINK"
    fi

    # Desktop-Datei; der Name passt zu app.setDesktopFileName() in src/viewer.py
    mkdir -p "$(dirname "$DESKTOP_FILE")"
    cat > "$DESKTOP_FILE" <<EOF
[Desktop Entry]
Type=Application
Name=$APP_NAME
Name[de]=$APP_NAME_DE
GenericName=Resource viewer
GenericName[de]=Resource-Anzeiger
Comment=Show GEM resource files (Atari, EmuTOS): trees, dialogs, menus, icons, mouse cursors
Comment[de]=GEM-Resource-Dateien (Atari, EmuTOS) anzeigen: Bäume, Dialoge, Menüs, Icons, Mauszeiger
Exec="$LAUNCHER" %F
Path=$ROOT_DIR
Icon=$icon
Terminal=false
Categories=Graphics;Viewer;
MimeType=$mime;
StartupNotify=true
EOF
    say "  Startmenü:      $DESKTOP_FILE"

    refresh

    # Standardprogramm für .rsc
    local old
    old=$(current_default "$mime")
    if [ -z "$old" ] || [ "$old" = "$APP_ID.desktop" ] || [ "$set_default" = yes ]; then
        xdg-mime default "$APP_ID.desktop" "$mime" 2>/dev/null || true
        if [ -n "$old" ] && [ "$old" != "$APP_ID.desktop" ]; then
            mkdir -p "$STATE_DIR"
            printf '%s %s\n' "$mime" "$old" > "$PREVIOUS"
            say "  Standard für .rsc: $APP_ID.desktop (vorher: $old, wird bei --uninstall wiederhergestellt)"
        else
            say "  Standard für .rsc: $APP_ID.desktop"
        fi
    else
        say "  Standard für .rsc bleibt $old; mit --set-default wird der Viewer eingetragen."
    fi
    refresh
    notify_icons

    case ":$PATH:" in
        *":$BIN_DIR:"*) ;;
        *) say "Hinweis: $BIN_DIR steht nicht im PATH; im Startmenü und per Doppelklick geht es trotzdem." ;;
    esac
    say "Fertig."
}

case "${1:-}" in
    '')            install no ;;
    --set-default) install yes ;;
    --uninstall)   uninstall ;;
    -h|--help)     sed -n '2,18p' "$0" | sed 's/^# \{0,1\}//' ;;
    *)             say "Unbekannte Option: $1 (siehe --help)"; exit 2 ;;
esac
