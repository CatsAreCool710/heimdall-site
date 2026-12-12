# Heimdall documentation site

Builds and publishes the website for Heimdall's documentation: a home page,
and a section for each repository's guides, built from its `docs/` folder.

| Section | Repository | For |
| --- | --- | --- |
| `android/` | heimdall-android | The Android app |
| `desktop/` | heimdall-client | The desktop app, terminal client and terminal UI |
| `server/` | heimdall-server | Running a server |
| `protocol/` | heimdall-protocol | Developers: the protocol, encryption and privacy |

Each section is built from its repository's `main` branch, for the stable
release, and from `dev`, under `dev/`. A repository whose `main` has no
guides yet has only its dev guides, and its section's stable addresses send
readers to them.

The guides themselves live in each repository; change them there.

## Building it

Python 3 and git, nothing else:

```
sh tools/deploy.sh
```

builds the site from GitHub into `build/site`. To preview guides not pushed
yet, point `SITE_SOURCES` at a folder of checkouts named like the
repositories:

```
SITE_SOURCES=~/src sh tools/deploy.sh
```

`tools/build.py` builds one section, the home page, or redirects; its
opening comment says how.

## Publishing

`.github/workflows/site.yml` publishes on a push here, once a day for the
other repositories' guides, and when asked. It sends the built site over SSH
to a deploy account on the web server whose key may run nothing but
`tools/receive.sh`, which unpacks it and swaps it in at once. The server is
named only in the repository's secrets, never in its files:

- `SITE_HOST`: the deploy account and host, as `user@host`;
- `SITE_DEPLOY_KEY`: its private key;
- `SITE_KNOWN_HOSTS`: the server's host key.

Setting up the account and the web server is done on the server.

## How it's made

Adapted from Heidrun's site tools, and, like the rest of Heimdall, written
with AI coding tools, mainly Claude, directed by Heimdall's maintainer, a
programmer who uses a screen reader every day.

## License

GNU General Public License, version 3 or later ([LICENSE](LICENSE)), as
Heidrun's site tools, which it's adapted from, are. The guides it builds keep
their own repositories' licenses.
