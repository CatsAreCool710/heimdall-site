# Notes for AI coding agents: Hermod documentation site

Read [README.md](README.md) first. This repository only builds and
publishes the site; the guides themselves live in each repository's
`docs/` folder, so change them there.

- `tools/build.py` builds a section or the home page; `tools/deploy.sh`
  builds the whole site into `build/site`. Python 3 and git only: add no
  dependencies.
- Preview unpushed guides with `SITE_SOURCES` pointing at local checkouts.
- Check a build before committing: every page builds, and no link points
  to a page that does not exist.
- The site is read with screen readers: real headings in order, link text
  that says where it goes, and no information in color or images alone.
- Names in examples: `example.org`, `hermod.test` and other reserved names.
  Never real domains, personal details or local paths. Do not name other
  push-to-talk, voice or chat products.
- Never put hosts, keys or other publishing secrets in the repository; the
  workflow takes them from repository secrets.
- Conventional Commits; never bypass the hooks (`--no-verify`). Commit on
  `dev`; do not push unless the maintainer asks.
