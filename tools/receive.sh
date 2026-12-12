#!/bin/sh
# SPDX-License-Identifier: GPL-3.0-or-later
# Runs on the web server as the site's deploy account, as the only command its SSH key may run.
# Copied from Heidrun's tools/site/receive.sh. Reads the built site as a tar on standard input,
# unpacks it beside the one being served, and switches to it at once, so nobody is served half of
# it; the old one is then removed. It writes nowhere but HEIMDALL_SITE_BASE, and the web server
# serves its "current" link. Setting up the account and the web server is the server's own
# business, not this repository's.
set -eu
umask 022

base=${HEIMDALL_SITE_BASE:?HEIMDALL_SITE_BASE must name the folder the site is kept in}
new="$base/site.$(date +%Y%m%d%H%M%S).$$"

mkdir "$new"
# No owners, permissions or links from the archive: only plain files and folders, readable by all.
if ! tar -C "$new" --no-same-owner --no-same-permissions -xf -; then
    rm -rf "$new"
    echo "The site didn't arrive whole; the one being served is unchanged." >&2
    exit 1
fi
find "$new" -type l -exec rm -f {} +
if [ ! -f "$new/index.html" ]; then
    rm -rf "$new"
    echo "The site has no index.html; the one being served is unchanged." >&2
    exit 1
fi

ln -sfn "$new" "$base/current.next"
mv -T "$base/current.next" "$base/current"

# Every older copy goes, now nothing serves it.
for old in "$base"/site.*; do
    [ "$old" = "$new" ] || rm -rf "$old"
done
echo "Published $(find "$new" -name index.html | wc -l) pages."
