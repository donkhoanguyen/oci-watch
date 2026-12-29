#!/usr/bin/env bash
# Local install for the invoking Linux user. Keep any existing measurements.
set -euo pipefail
umask 077
cd "$(dirname "$0")"
dir="$HOME/.local/share/oci-watch"
bin="$HOME/.local/bin"
units="$HOME/.config/systemd/user"
mkdir -p "$dir" "$bin" "$units"
if [[ -e "$bin/oci-watch" || -L "$bin/oci-watch" ]]; then
    [[ "$(readlink "$bin/oci-watch" || true)" == "$dir/watch.py" ]] || {
        echo "Refusing to replace an unrelated $bin/oci-watch" >&2
        exit 1
    }
fi
python3 -m venv "$dir/venv"
"$dir/venv/bin/python" -m pip install --disable-pip-version-check -r requirements.txt
install -m 700 watch.py "$dir/"
install -m 600 billing.py page.html "$dir/"
install -m 600 systemd/oci-watch.{service,timer} "$units/"
ln -sfn "$dir/watch.py" "$bin/oci-watch"
systemctl --user daemon-reload
systemctl --user enable --now oci-watch.timer
"$bin/oci-watch"
