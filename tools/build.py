# SPDX-License-Identifier: GPL-3.0-or-later
# Adapted from Heidrun's tools/site/build.py (Copyright (C) 2026 Heidrun contributors), under the
# GNU General Public License, version 3 or later.
"""Builds the Heimdall documentation site: a home page, and a section for each repository's guides.

Plain Python, no packages: it reads the Markdown the guides use (headings, paragraphs, lists,
tables, code, quotes, rules, links, bold, italics) and writes one page per guide, each at its own
address (docs/install.md at install/), so the site works on any static host without rewrite
rules. A section's pages share one navigation, in the order its docs/index.md lists them, and the
site shares one stylesheet, made to be read with a screen reader, a keyboard, or large text.

    python tools/build.py section <checkout> <out> <section> [--dev]
    python tools/build.py home <out>
    python tools/build.py redirect <from> <to>

section builds one repository's docs/ (and dev-docs/, under developers/) into <out>, a folder of
the site such as site/android or site/android/dev; <section> is a key of SECTIONS. With --dev,
the pages say they are for dev builds and link to the stable ones one folder up. home writes the
home page and the stylesheet. redirect writes, for every page under <from>, a page at the same
place under <to> that sends people on: a section with no stable release yet sends its readers to
its dev guides. tools/deploy.sh runs them all.

Links become links between pages: within a section, to another section (a heimdall-client guide's
../protocol/docs/encryption.md, or a GitHub address of another repository's docs/), and to GitHub
for any other file in the repository. Anchors keep GitHub's form.
"""
import html
import pathlib
import re
import shutil
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
GITHUB = "https://github.com/CatsAreCool710/"
SITE_NAME = "Heimdall"

# Each section: its folder on the site, the repository it comes from, its name and what it is for,
# and its license.
SECTIONS = {
    "android": dict(repo="heimdall-android", name="Heimdall for Android",
                    about="The Android app: installing it, logging in, talking, and every setting.",
                    license="GNU General Public License, version 3 or later"),
    "desktop": dict(repo="heimdall-client", name="Heimdall for desktop and terminal",
                    about="The desktop app for Windows and Linux, and the terminal client and terminal UI.",
                    license="GNU General Public License, version 3 or later"),
    "server": dict(repo="heimdall-server", name="Heimdall server",
                   about="Running a Heimdall server: installing, configuring, accounts and operating it.",
                   license="GNU Affero General Public License, version 3 or later"),
    "protocol": dict(repo="heimdall-protocol", name="Heimdall protocol",
                     about="How Heimdall works: the wire protocol, encryption, logging in and privacy, for developers.",
                     license="MIT license or the Apache License, version 2.0, at your choice"),
}
BY_REPO = {s["repo"]: key for key, s in SECTIONS.items()}

DOCS = None
DEV_DOCS = None
SITE_ROOT = "\x02"  # stands for the way back to the site's root until a page knows it
GUIDES_ROOT = "\x01"  # the same, for the section's root

# ---- inline text ---------------------------------------------------------------------------

def slug(text):
    """A heading's anchor, as GitHub makes it."""
    t = re.sub(r"<[^>]+>", "", text).strip().lower()
    t = re.sub(r"[^\w\- ]", "", t)
    return t.replace(" ", "-")


def link_target(url, depth):
    """A guide's address from a page [depth] folders deep: page.md#x becomes ../page/#x."""
    if re.match(r"^[a-z]+:", url) or url.startswith("#"):
        return url
    m = re.match(r"^([\w-]+)\.md(#.*)?$", url)
    if not m:
        return url
    name, anchor = m.group(1), m.group(2) or ""
    up = "../" * depth
    return (up or "./") + ("" if name == "index" else name + "/") + anchor


def inline(text, depth):
    """Markdown's inline marks to HTML. Code spans are set aside first, so nothing inside them
    is touched, and put back last, so bold or a link can still go round one."""
    codes = []

    def keep(m):
        s = m.group(2)
        codes.append("<code>" + html.escape(s.strip() if s.strip() else s, quote=False) + "</code>")
        return "\x00%d\x00" % (len(codes) - 1)

    s = re.sub(r"(`+)(.+?)\1", keep, text)
    s = html.escape(s, quote=False)
    s = re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)",
               lambda m: '<a href="%s">%s</a>' % (html.escape(link_target(html.unescape(m.group(2)), depth)), m.group(1)), s)
    s = re.sub(r"&lt;(https?://[^\s&]+)&gt;", r'<a href="\1">\1</a>', s)
    s = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", s)
    s = re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])", r"<em>\1</em>", s)
    return re.sub(r"\x00(\d+)\x00", lambda m: codes[int(m.group(1))], s)

# ---- blocks --------------------------------------------------------------------------------

def split_row(line):
    """A table row's cells, not splitting at a | inside code or escaped as \\|."""
    line = line.strip()
    if line.startswith("|"): line = line[1:]
    if line.endswith("|") and not line.endswith("\\|"): line = line[:-1]
    cells, cur, in_code = [], "", False
    i = 0
    while i < len(line):
        ch = line[i]
        if ch == "\\" and i + 1 < len(line) and line[i + 1] == "|":
            cur += "|"; i += 2; continue
        if ch == "`": in_code = not in_code
        if ch == "|" and not in_code:
            cells.append(cur.strip()); cur = ""
        else:
            cur += ch
        i += 1
    cells.append(cur.strip())
    return cells


def render(md, depth, title_out):
    lines = md.replace("\r\n", "\n").split("\n")
    out, i, n = [], 0, len(lines)
    tables = 0

    def para_until(j):
        buf = []
        while j < n and lines[j].strip() and not re.match(r"^(#{1,6} |```|\s*[-*] |\s*\d+\. |>|\||---\s*$)", lines[j]):
            buf.append(lines[j].strip()); j += 1
        return buf, j

    def parse_list(j, indent):
        """A list at [indent], with any nested under it; returns (html, next line)."""
        ordered = bool(re.match(r"^\s*\d+\. ", lines[j]))
        tag = "ol" if ordered else "ul"
        items = []
        while j < n:
            m = re.match(r"^(\s*)([-*]|\d+\.) (.*)$", lines[j])
            if not m or len(m.group(1)) != indent:
                if m and len(m.group(1)) > indent and items:
                    sub, j = parse_list(j, len(m.group(1)))
                    items[-1] += sub
                    continue
                if lines[j].strip() and not m and items and lines[j].startswith(" " * (indent + 2)):
                    items[-1] += " " + inline(lines[j].strip(), depth); j += 1; continue
                break
            if bool(re.match(r"\d+\.", m.group(2))) != ordered:
                break
            items.append(inline(m.group(3), depth))
            j += 1
            # continuation lines of the same item
            while j < n and lines[j].strip() and not re.match(r"^\s*([-*]|\d+\.) ", lines[j]) and lines[j].startswith(" "):
                items[-1] += " " + inline(lines[j].strip(), depth); j += 1
        return "<%s>%s</%s>" % (tag, "".join("<li>%s</li>" % it for it in items), tag), j

    while i < n:
        line = lines[i]
        if not line.strip():
            i += 1; continue
        m = re.match(r"^(#{1,6}) (.*)$", line)
        if m:
            level, text = len(m.group(1)), m.group(2).strip()
            if level == 1 and not title_out:
                title_out.append(re.sub(r"`", "", text))
            out.append('<h%d id="%s">%s</h%d>' % (level, slug(inline(text, depth)), inline(text, depth), level))
            i += 1; continue
        if line.lstrip().startswith("```"):
            fence_indent = len(line) - len(line.lstrip())
            j, code = i + 1, []
            while j < n and not lines[j].lstrip().startswith("```"):
                code.append(lines[j][fence_indent:] if lines[j][:fence_indent].strip() == "" else lines[j]); j += 1
            out.append("<pre><code>%s</code></pre>" % html.escape("\n".join(code), quote=False))
            i = j + 1; continue
        if re.match(r"^---\s*$", line):
            out.append("<hr>"); i += 1; continue
        if line.startswith(">"):
            buf = []
            while i < n and lines[i].startswith(">"):
                buf.append(lines[i][1:].lstrip()); i += 1
            out.append("<blockquote>%s</blockquote>" % render("\n".join(buf), depth, [True]))
            continue
        if line.lstrip().startswith("|") and i + 1 < n and re.match(r"^\s*\|?\s*:?-{2,}", lines[i + 1]):
            head = split_row(line)
            i += 2
            rows = []
            while i < n and lines[i].lstrip().startswith("|"):
                rows.append(split_row(lines[i])); i += 1
            tables += 1
            # Named by the heading above it, so a screen reader can tell one table from another.
            label = next((re.sub(r"<[^>]+>", "", h) for h in reversed(out) if re.match(r"<h[1-6]", h)), "Table")
            label = re.sub(r"<[^>]+>", "", re.sub(r"^<h\d[^>]*>|</h\d>$", "", label))
            thead = "".join('<th scope="col">%s</th>' % inline(c, depth) for c in head)
            body = "".join("<tr>%s</tr>" % "".join("<td>%s</td>" % inline(c, depth) for c in r) for r in rows)
            out.append('<div class="table" role="region" aria-label="%s" tabindex="0"><table><thead><tr>%s</tr></thead><tbody>%s</tbody></table></div>'
                       % (html.escape(label), thead, body))
            continue
        if re.match(r"^\s*([-*]|\d+\.) ", line):
            ind = len(re.match(r"^(\s*)", line).group(1))
            h, i = parse_list(i, ind)
            out.append(h); continue
        buf, j = para_until(i)
        if not buf:
            buf, j = [line.strip()], i + 1
        out.append("<p>%s</p>" % inline(" ".join(buf), depth))
        i = j
    return "\n".join(out)

# ---- pages ---------------------------------------------------------------------------------

CSS = """:root { color-scheme: light dark; --bg: #ffffff; --fg: #111111; --muted: #3d3d3d; --link: #0b4fa8;
  --visited: #5b2a86; --rule: #6b6b6b; --code-bg: #f1f1f1; --focus: #0b4fa8; --nav-bg: #f6f6f6; }
@media (prefers-color-scheme: dark) { :root { --bg: #121212; --fg: #f2f2f2; --muted: #d0d0d0;
  --link: #8fc1ff; --visited: #d3a8ff; --rule: #9a9a9a; --code-bg: #262626; --focus: #ffd34d; --nav-bg: #1c1c1c; } }
* { box-sizing: border-box; }
html { font-size: 100%; }
body { margin: 0; background: var(--bg); color: var(--fg); font: 1.125rem/1.6 system-ui, -apple-system, "Segoe UI", Roboto, sans-serif; }
a { color: var(--link); text-decoration-thickness: 0.08em; text-underline-offset: 0.15em; }
a:visited { color: var(--visited); }
:focus-visible { outline: 3px solid var(--focus); outline-offset: 2px; }
.skip { position: absolute; left: -999px; top: 0; background: var(--bg); color: var(--fg); padding: 0.75rem 1rem; z-index: 1; }
.skip:focus { left: 0.5rem; top: 0.5rem; }
header, main, footer { max-width: 48rem; margin: 0 auto; padding: 0 1rem; }
header { padding-top: 1.25rem; }
.site { font-size: 1.5rem; font-weight: 700; text-decoration: none; color: var(--fg); }
nav { background: var(--nav-bg); border: 1px solid var(--rule); border-radius: 6px; margin: 1rem 0 1.5rem; padding: 0.5rem 1rem; }
nav ul { list-style: none; margin: 0; padding: 0; display: flex; flex-wrap: wrap; gap: 0.25rem 1.25rem; }
nav a { display: inline-block; padding: 0.4rem 0; min-height: 44px; line-height: 1.8; }
nav a[aria-current="page"] { font-weight: 700; text-decoration: none; color: var(--fg); }
h1 { font-size: 2rem; line-height: 1.25; margin: 0.5rem 0 1rem; }
h2 { font-size: 1.5rem; margin: 2rem 0 0.75rem; border-top: 1px solid var(--rule); padding-top: 1.25rem; }
h3 { font-size: 1.25rem; margin: 1.5rem 0 0.5rem; }
h4 { font-size: 1.125rem; margin: 1.25rem 0 0.5rem; }
p, ul, ol, blockquote, pre, .table { margin: 0 0 1rem; }
li { margin: 0.25rem 0; }
code { font-family: ui-monospace, "Cascadia Mono", Consolas, monospace; font-size: 0.95em; background: var(--code-bg); padding: 0.1em 0.3em; border-radius: 3px; }
pre { background: var(--code-bg); padding: 0.75rem 1rem; overflow-x: auto; border-radius: 6px; }
pre code { background: none; padding: 0; }
blockquote { border-left: 4px solid var(--rule); margin-left: 0; padding-left: 1rem; color: var(--muted); }
.table { overflow-x: auto; }
table { border-collapse: collapse; width: 100%; }
th, td { border: 1px solid var(--rule); padding: 0.5rem 0.6rem; text-align: left; vertical-align: top; }
th { background: var(--nav-bg); }
hr { border: 0; border-top: 1px solid var(--rule); margin: 2rem 0; }
footer { border-top: 1px solid var(--rule); margin-top: 3rem; padding: 1rem; color: var(--muted); font-size: 1rem; }
.logo img { display: block; max-width: 100%; height: auto; }
.channel { border: 2px solid var(--focus); border-radius: 6px; padding: 0.75rem 1rem; margin: 0 0 1.5rem; }
@media (prefers-reduced-motion: reduce) { * { scroll-behavior: auto !important; transition: none !important; } }
"""

PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<meta name="description" content="{desc}">
<link rel="stylesheet" href="{root}style.css">
</head>
<body>
<a class="skip" href="#content">Skip to content</a>
<header>
<a class="site" href="{home}">{site}</a>
<nav aria-label="Guides">
<ul>
{nav}
</ul>
</nav>
</header>
<main id="content" tabindex="-1">
{notice}{body}
</main>
<footer>
<p>Copyright 2026 Jeremiah Ticket and the Heimdall contributors. This documentation is under the <a href="https://creativecommons.org/licenses/by/4.0/">Creative Commons Attribution 4.0 International license</a> (CC BY 4.0). {site} is free software under the {license}. <a href="{source}">Its source on GitHub</a>. {other} <a href="{root}">All of Heimdall's documentation</a>.</p>
</footer>
</body>
</html>
"""


def order():
    """The guides in the order docs/index.md links them, then any it doesn't."""
    idx = (DOCS / "index.md").read_text(encoding="utf-8")
    seen = ["index"]
    for name in re.findall(r"\]\(([\w-]+)\.md\)", idx):
        if name not in seen and (DOCS / (name + ".md")).exists():
            seen.append(name)
    for p in sorted(DOCS.glob("*.md")):
        if p.stem not in seen:
            seen.append(p.stem)
    return seen


def description(md):
    """The first paragraph, as plain text, for the page's description."""
    for block in md.replace("\r\n", "\n").split("\n\n"):
        b = block.strip()
        if b and not b.startswith(("#", "-", "|", "```", ">")):
            t = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", b)
            return re.sub(r"[`*]", "", " ".join(t.split()))[:200]
    return SITE_NAME


DEV_NOTICE = ("<p class=\"channel\" role=\"note\">These guides are for {name}'s dev builds, and may describe "
              "what isn't in a release yet. <a href=\"{stable}\">Guides for the stable release</a>.</p>\n")
TO_DEV = '<a href="{dev}">Guides for dev builds</a>.'
TO_STABLE = '<a href="{stable}">Guides for the stable release</a>.'


def dev_order():
    """The developer docs: README, the developers/ page, first, then the rest by name."""
    if not DEV_DOCS.exists():
        return []
    rest = [p.stem for p in sorted(DEV_DOCS.glob("*.md")) if p.stem != "README"]
    return (["README"] if (DEV_DOCS / "README.md").exists() else []) + rest


def section_link(key, name, anchor, dev):
    """A link to guide [name] of section [key], in the same channel, from anywhere on the site."""
    return "%s%s/%s%s%s" % (SITE_ROOT, key, "dev/" if dev else "", "" if name == "index" else name + "/", anchor or "")


def site_links(md, repo, branch, dev, in_docs):
    """A page's links to other repositories' guides and to other files, ready to render."""
    # Another repository's guide on GitHub: its section here.
    def github(m):
        key = BY_REPO.get(m.group(1))
        if key is None:
            return m.group(0)
        return "](%s)" % section_link(key, m.group(2), m.group(3), dev)
    md = re.sub(r"\]\(https://github\.com/CatsAreCool710/([\w-]+)/blob/[\w.-]+/docs/([\w-]+)\.md(#[^)]*)?\)", github, md)
    # The protocol, a submodule of the client and server: ../protocol/docs/x.md from docs/.
    up = "../" if in_docs else ""
    md = re.sub(r"\]\(" + re.escape(up) + r"protocol/docs/([\w-]+)\.md(#[^)]*)?\)",
                lambda m: "](%s)" % section_link("protocol", m.group(1), m.group(2), dev), md)
    if in_docs:
        # A link into the developer docs, and to any other file in the repository: on GitHub.
        md = re.sub(r"\]\(\.\./dev-docs/([\w-]+)\.md(#[^)]*)?\)", lambda m: "](%sdevelopers/%s%s)" % (
            GUIDES_ROOT, "" if m.group(1) == "README" else m.group(1) + "/", m.group(2) or ""), md)
        md = re.sub(r"\]\(\.\./([^)\s]+)\)", lambda m: "](%s%s/blob/%s/%s)" % (GITHUB, repo, branch, m.group(1)), md)
        # A file of docs/ that isn't a guide, such as its LICENSE, or one in a folder of it, such
        # as the protocol's proposals/, which the site doesn't publish: on GitHub.
        md = re.sub(r"\]\(([\w-]+(?:\.(?!md\b)\w+)?)\)", lambda m: "](%s%s/blob/%s/docs/%s)" % (
            GITHUB, repo, branch, m.group(1)), md)
        md = re.sub(r"\]\(((?:[\w-]+/)+[^)\s]*)\)", lambda m: "](%s%s/blob/%s/docs/%s)" % (
            GITHUB, repo, branch, m.group(1)), md)
    else:
        md = re.sub(r"\]\(README\.md(#[^)]*)?\)", lambda m: "](index.md%s)" % (m.group(1) or ""), md)
        md = re.sub(r"\]\(\.\./docs/([\w-]+)\.md(#[^)]*)?\)", lambda m: "](%s%s%s)" % (
            GUIDES_ROOT, "" if m.group(1) == "index" else m.group(1) + "/", m.group(2) or ""), md)
        md = re.sub(r"\]\(\.\./([^)\s]+)\)", lambda m: "](%s%s/blob/%s/%s)" % (
            GITHUB, repo, branch, m.group(1)), md)
    return md


def build_section(checkout, out, key, dev=False):
    global DOCS, DEV_DOCS
    section = SECTIONS[key]
    checkout = pathlib.Path(checkout)
    DOCS = checkout / "docs"
    DEV_DOCS = checkout / "dev-docs"
    if not (DOCS / "index.md").exists():
        sys.exit("%s has no docs/index.md." % checkout)
    branch = "dev" if dev else "main"
    out = pathlib.Path(out)
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    # From the section's root, the site's root: android/ is one below it, android/dev/ two.
    to_root = "../../" if dev else "../"
    name_of = section["name"]
    pages = order()
    devs = dev_order()
    titles = {}
    for name in pages:
        t = []
        render((DOCS / (name + ".md")).read_text(encoding="utf-8"), 0, t)
        titles[name] = t[0] if t else name

    def nav(up, current):
        items = [((up or "./") + ("" if p == "index" else p + "/"), p, "Guides" if p == "index" else titles[p]) for p in pages]
        if devs:
            items.append((up + "developers/", "developers", "Developers"))
        return "\n".join('<li><a href="%s"%s>%s</a></li>' % (
            href, ' aria-current="page"' if k == current else "", html.escape(label)) for href, k, label in items)

    def write(dest, md, body, title, up, current):
        root = up + to_root
        body = body.replace(SITE_ROOT, root).replace(GUIDES_ROOT, up)
        if dev:
            title += " (dev)"
        stable = up + "../"
        notice = DEV_NOTICE.format(name=html.escape(name_of), stable=stable) if dev else ""
        other = TO_STABLE.format(stable=stable) if dev else TO_DEV.format(dev=up + "dev/")
        page = PAGE.format(title=html.escape(title), desc=html.escape(description(md)), root=root,
                           home=up or "./", site=html.escape(name_of), nav=nav(up, current), body=body,
                           notice=notice, other=other, license=section["license"],
                           source=GITHUB + section["repo"])
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(page, encoding="utf-8")

    for name in pages:
        md = site_links((DOCS / (name + ".md")).read_text(encoding="utf-8"), section["repo"], branch, dev, True)
        depth = 0 if name == "index" else 1
        up = "../" * depth
        title = name_of + " documentation" if name == "index" else "%s - %s" % (titles[name], name_of)
        write(out / "index.html" if name == "index" else out / name / "index.html", md,
              render(md, depth, []), title, up, name)

    for name in devs:
        md = site_links((DEV_DOCS / (name + ".md")).read_text(encoding="utf-8"), section["repo"], branch, dev, False)
        inner = 0 if name == "README" else 1
        up = "../" * (inner + 1)
        t = []
        body = render(md, inner, t)
        title = "%s - %s" % (t[0] if t else name, name_of)
        dest = out / "developers" / "index.html" if name == "README" else out / "developers" / name / "index.html"
        write(dest, md, body, title, up, "developers")
    print("%s: %d pages." % (out, len(pages) + len(devs)))


HOME = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Heimdall documentation</title>
<meta name="description" content="Heimdall is a privacy-first push-to-talk app, made to be used all day with a screen reader.">
<link rel="stylesheet" href="style.css">
</head>
<body>
<a class="skip" href="#content">Skip to content</a>
<header>
<a class="site" href="./">Heimdall</a>
<nav aria-label="Sections">
<ul>
{nav}
</ul>
</nav>
</header>
<main id="content" tabindex="-1">
<h1>Heimdall</h1>
<p>Heimdall is a privacy-first push-to-talk app: channels and contacts, live voice with talk tones,
text messages and missed voice, all end-to-end encrypted, on a server you can host yourself that
cannot hear or read what is said. It is made to be used all day with a screen reader, and to be as
clear for sighted people.</p>
<p>Heimdall is very experimental. It has not been released, and its encryption and login code have
not had an independent security audit. Don't rely on it yet to keep anything private or to reach
anyone when it matters.</p>
<h2>Documentation</h2>
{sections}
<h2>Source code</h2>
<p>Heimdall is free software, on GitHub: <a href="{github}heimdall-android">the Android app</a>,
<a href="{github}heimdall-client">the desktop and terminal apps</a>,
<a href="{github}heimdall-server">the server</a> and
<a href="{github}heimdall-protocol">the protocol</a>.</p>
<p>Copyright 2026 Jeremiah Ticket and the Heimdall contributors. The documentation is under the
<a href="https://creativecommons.org/licenses/by/4.0/">Creative Commons Attribution 4.0 International
license</a> (CC BY 4.0).</p>
</main>
</body>
</html>
"""


def build_home(out):
    out = pathlib.Path(out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "style.css").write_text(CSS, encoding="utf-8")
    nav = "\n".join('<li><a href="%s/">%s</a></li>' % (k, html.escape(s["name"])) for k, s in SECTIONS.items())
    sections = "\n".join(
        '<h3><a href="%s/">%s</a></h3>\n<p>%s <a href="%s/dev/">Guides for dev builds</a>.</p>' % (
            k, html.escape(s["name"]), html.escape(s["about"]), k) for k, s in SECTIONS.items())
    (out / "index.html").write_text(HOME.format(nav=nav, sections=sections, github=GITHUB), encoding="utf-8")


REDIRECT = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Moved</title>
<meta http-equiv="refresh" content="0; url={to}">
<link rel="canonical" href="{to}">
</head>
<body>
<p>There is no stable release yet. <a href="{to}">These guides are for dev builds</a>.</p>
</body>
</html>
"""


def redirect(frm, to):
    """For every page under [frm], a page at the same place under [to] that sends people to it."""
    frm, to = pathlib.Path(frm), pathlib.Path(to)
    for page in sorted(frm.rglob("index.html")):
        rel = page.relative_to(frm)
        dest = to / rel
        if dest.exists():
            continue
        depth = len(rel.parts) - 1
        dest.parent.mkdir(parents=True, exist_ok=True)
        target = "../" * depth + frm.relative_to(to).as_posix() + "/" + rel.parent.as_posix() + "/"
        dest.write_text(REDIRECT.format(to=target.replace("/./", "/")), encoding="utf-8")


if __name__ == "__main__":
    argv = sys.argv[1:]
    if argv[:1] == ["section"] and len(argv) >= 4:
        build_section(argv[1], argv[2], argv[3], dev="--dev" in argv)
    elif argv[:1] == ["home"] and len(argv) == 2:
        build_home(argv[1])
    elif argv[:1] == ["redirect"] and len(argv) == 3:
        redirect(argv[1], argv[2])
    else:
        sys.exit(__doc__)
