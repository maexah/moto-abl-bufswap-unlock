#!/bin/sh
# Build source archives for a GitHub release from a clean committed tree.
set -eu

VERSION="${1:-1.0.0}"
ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
cd "$ROOT"

if [ -n "$(git status --porcelain)" ]; then
    echo "error: working tree is not clean; commit changes before packaging" >&2
    exit 1
fi

rm -rf dist
mkdir -p dist

PREFIX="moto-abl-bufswap-unlock-$VERSION"
git archive --format=tar.gz --prefix="$PREFIX/" \
    -o "dist/$PREFIX.tar.gz" HEAD
git archive --format=zip --prefix="$PREFIX/" \
    -o "dist/$PREFIX.zip" HEAD

(
    cd dist
    sha256sum "$PREFIX.tar.gz" "$PREFIX.zip" > SHA256SUMS
    cat SHA256SUMS
)
