#!/bin/sh
# SPDX-License-Identifier: GPL-3.0-or-later
# Builds the Heimdall documentation site and, with SITE_HOST set, publishes it. Shaped like
# Heidrun's tools/site/deploy.sh.
#
#     sh tools/deploy.sh            builds into build/site, to look at
#     SITE_HOST=<user>@<host> sh tools/deploy.sh
#
# Each repository's guides are built from its main branch, for the stable release, and from dev,
# under dev/: each from that branch as GitHub has it, so what's published matches what people have
# installed. A repository whose main has no guides yet has only its dev guides, and its section's
# stable addresses send people to them.
#
# SITE_HOST is the deploy account on the web server, whose SSH key may run nothing but
# tools/receive.sh there, which unpacks the site and swaps it in at once. The server and its
# folders are never named in this repository: they come from the workflow's secrets.
#
# SITE_SOURCES, a folder holding checkouts named like the repositories, builds from those instead
# of GitHub, to preview changes not pushed yet.
set -eu

root=$(cd "$(dirname "$0")/.." && pwd)
out=${SITE_OUT:-$root/build/site}
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT

# section repository
sections="android heimdall-android
desktop heimdall-client
server heimdall-server
protocol heimdall-protocol"

mkdir -p "$tmp/site"
python "$root/tools/build.py" home "$tmp/site" > /dev/null
echo "$sections" | while read -r key repo; do
    url=${SITE_SOURCES:+$SITE_SOURCES/$repo}
    url=${url:-https://github.com/CatsAreCool710/$repo}
    for branch in main dev; do
        if ! git clone -q --depth 1 --branch "$branch" "$url" "$tmp/src/$repo-$branch" 2> /dev/null; then
            echo "$repo has no $branch branch; skipped."
        elif [ ! -f "$tmp/src/$repo-$branch/docs/index.md" ]; then
            echo "$repo's $branch has no docs/index.md yet; skipped."
        else
            if [ "$branch" = main ]; then
                python "$root/tools/build.py" section "$tmp/src/$repo-$branch" "$tmp/site/$key" "$key"
            else
                python "$root/tools/build.py" section "$tmp/src/$repo-$branch" "$tmp/site/$key/dev" "$key" --dev
            fi
        fi
    done
    if [ ! -f "$tmp/site/$key/index.html" ] && [ -d "$tmp/site/$key/dev" ]; then
        python "$root/tools/build.py" redirect "$tmp/site/$key/dev" "$tmp/site/$key"
    fi
done
echo "Built $(find "$tmp/site" -name index.html | wc -l) pages."

if [ -z "${SITE_HOST:-}" ]; then
    rm -rf "$out"
    mkdir -p "$(dirname "$out")"
    cp -R "$tmp/site" "$out"
    echo "Written to $out; not published, as SITE_HOST is not set."
    exit 0
fi
tar -C "$tmp/site" -cf - . | ssh "$SITE_HOST"
echo "Sent to the web server, which publishes it."
