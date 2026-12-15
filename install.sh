#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# 240mp-splash-screen installer entry point.
#
#   sudo ./install.sh                 install or update, from this folder
#   sudo ./install.sh --uninstall     remove everything
#   sudo ./install.sh --help          all options
#
# The work is done by bin/240mp-splash-install (Python 3, standard library).
# Downloading a release (bash <(curl ...)) comes later, once the repository is
# public and releases exist (docs/PLAN.md section 6.6).
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
installer="$here/bin/240mp-splash-install"

if [[ ! -f "$installer" ]]; then
    echo "install.sh: run this from a copy of the 240mp-splash-screen repository" >&2
    echo "  (installing straight from a download isn't available yet)." >&2
    exit 1
fi
if ! command -v python3 >/dev/null 2>&1; then
    echo "install.sh: python3 is required (sudo apt install python3)" >&2
    exit 1
fi
if [[ $EUID -ne 0 ]]; then
    exec sudo "$0" "$@"
fi
exec python3 -I "$installer" "$@"
