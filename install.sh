#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# 240mp-splash-screen installer entry point.
#
# From a release (downloads, verifies and runs that release):
#   bash <(curl -fsSL https://github.com/TheDotEater/240mp-splash-screen/releases/latest/download/install.sh)
# A release's install.sh fetches its own release (tools/make_release.py writes
# the tag into RELEASE_TAG below), so a beta's install.sh installs that beta.
#
# From a copy of the repository (with the images built in dist/splash):
#   sudo ./install.sh                 install or update
#   sudo ./install.sh --uninstall     remove everything
#   sudo ./install.sh --help          all options
#
# Options are passed on to the installer, bin/240mp-splash-install (Python 3,
# standard library only). Settings for the download:
#   SPLASH_VERSION=v1.0.0       install that release instead of this script's own
#   SPLASH_RELEASE_URL=...      download from here instead of GitHub
#                               (any curl URL, e.g. file:///path/to/release)
#   SPLASH_INSTALL_PRINT=1      print the installer command instead of running it
set -euo pipefail

REPO_URL="https://github.com/TheDotEater/240mp-splash-screen"
TARBALL="240mp-splash-screen.tar.gz"
# The release this script belongs to. Empty in the repository; the published
# install.sh has it filled in by tools/make_release.py.
RELEASE_TAG=""

die() { echo "install.sh: $*" >&2; exit 1; }

command -v python3 >/dev/null 2>&1 || die "python3 is required (sudo apt install python3)"

run_installer() {
    local cmd=(python3 -I "$1/bin/240mp-splash-install" --source "$1")
    shift
    cmd+=("$@")
    if [[ -n "${SPLASH_INSTALL_PRINT:-}" ]]; then
        echo "would run: ${cmd[*]}"
        return 0
    fi
    if [[ $EUID -ne 0 ]]; then
        sudo "${cmd[@]}"
    else
        "${cmd[@]}"
    fi
}

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" 2>/dev/null && pwd || true)"
if [[ -n "$here" && -f "$here/bin/240mp-splash-install" ]]; then
    # A repository copy or an unpacked release: install from it.
    run_installer "$here" "$@"
    exit $?
fi

# Run from a download (bash <(curl ...)): fetch the release and verify it.
for tool in curl sha256sum tar; do
    command -v "$tool" >/dev/null 2>&1 || die "$tool is required"
done
if [[ -n "${SPLASH_RELEASE_URL:-}" ]]; then
    base="${SPLASH_RELEASE_URL%/}"
elif [[ -n "${SPLASH_VERSION:-}" ]]; then
    base="$REPO_URL/releases/download/$SPLASH_VERSION"
elif [[ -n "$RELEASE_TAG" ]]; then
    base="$REPO_URL/releases/download/$RELEASE_TAG"
else
    base="$REPO_URL/releases/latest/download"
fi

work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
echo "Downloading 240mp-splash-screen from $base"
curl -fsSL "$base/$TARBALL" -o "$work/$TARBALL" || die "couldn't download $base/$TARBALL"
curl -fsSL "$base/SHA256SUMS" -o "$work/SHA256SUMS" || die "couldn't download $base/SHA256SUMS"
grep -E "[[:space:]][*]?$TARBALL\$" "$work/SHA256SUMS" > "$work/check" \
    || die "SHA256SUMS has no entry for $TARBALL"
(cd "$work" && sha256sum -c --status check) \
    || die "$TARBALL doesn't match SHA256SUMS; not installing (try again, or report it)"
echo "Verified $TARBALL"
mkdir "$work/src"
tar -xzf "$work/$TARBALL" -C "$work/src" --strip-components=1 --no-same-owner
[[ -f "$work/src/bin/240mp-splash-install" ]] || die "the download doesn't look like a release"
echo "Version $(cat "$work/src/VERSION" 2>/dev/null || echo unknown)"
run_installer "$work/src" "$@"
