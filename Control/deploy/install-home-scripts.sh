#!/bin/sh
# Put the panel-*.sh scripts in the home folder as links to the repo copies, so they stay current
# when the code is updated. Safe to run again.

BIN="$(dirname "$(readlink -f "$0")")/bin"
chmod +x "$BIN"/*.sh "$(dirname "$BIN")"/*.sh

for script in "$BIN"/panel-*.sh; do
    name=$(basename "$script")
    [ "$name" = "panel-common.sh" ] && continue
    ln -sfn "$script" "$HOME/$name"
    echo "  ~/$name"
done
