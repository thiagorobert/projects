#!/usr/bin/env python3
"""Generate the redirect stubs that GitHub Pages serves at blog.thiago.pub/projects/.

The site itself lives on thiago.pub (see README.md). The old URLs keep working
as redirects, generated here from the repo tree (no copies are committed):

  /projects/                  -> https://thiago.pub/
  /projects/<page>/           -> https://thiago.pub/projects/<page>/   (each projects/<page>/index.html)
  /projects/<file>            -> https://thiago.pub/projects/<file>    (404.html; e.g. assets/*.webp)
  anything else under it      -> https://thiago.pub/                   (404.html)

Each stub has location.replace() (keeps the query and the #hash), a meta refresh
for clients without JavaScript, rel=canonical and noindex.

Usage: python3 scripts/redirects.py OUT_DIR   (OUT_DIR must not exist or be empty)
"""

import html
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
SITE = "https://thiago.pub/"
# The GitHub Pages path of this repo (blog.thiago.pub/projects/), which 404.html strips.
OLD_BASE = "/projects/"

STUB = """<!doctype html>
<html lang="en">
  <head>
    <meta charset="utf-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1.0" />
    <meta name="robots" content="noindex" />
    <title>Moved to {display}</title>
    <link rel="canonical" href="{href}" />
    <script>
      location.replace({js} + location.search + location.hash);
    </script>
    <!-- Only without JavaScript: a refresh can't keep the #hash, and it could override location.replace(). -->
    <noscript><meta http-equiv="refresh" content="0; url={href}" /></noscript>
  </head>
  <body>
    <p>This page has moved to <a href="{href}">{display}</a>.</p>
  </body>
</html>
"""

NOT_FOUND = """<!doctype html>
<html lang="en">
  <head>
    <meta charset="utf-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1.0" />
    <meta name="robots" content="noindex" />
    <title>Moved to thiago.pub</title>
    <script>
      (function () {{
        // Files that moved to thiago.pub/projects/, from the repo tree; other paths go to the home page.
        var moved = {moved};
        var base = {base};
        var path = location.pathname;
        var rest = path.indexOf(base) === 0 ? path.slice(base.length) : "";
        var target = moved.indexOf(rest) >= 0 ? {site} + "projects/" + rest : {site};
        location.replace(target + location.search + location.hash);
      }})();
    </script>
    <noscript><meta http-equiv="refresh" content="0; url={site_href}" /></noscript>
  </head>
  <body>
    <p>This page has moved to <a href="{site_href}">thiago.pub</a>.</p>
  </body>
</html>
"""


def stub(target: str) -> str:
    return STUB.format(
        href=html.escape(target),
        js=json.dumps(target),
        display=html.escape(target.removeprefix("https://").rstrip("/")),
    )


def plan():
    """Return ({stub path: target URL}, [moved non-page files]) from the repo tree."""
    stubs = {"index.html": SITE}
    moved = []
    for f in sorted((ROOT / "projects").rglob("*")):
        if not f.is_file():
            continue
        rel = f.relative_to(ROOT / "projects").as_posix()
        if f.name == "index.html":
            page = rel.removesuffix("index.html")  # "colobot-wasm/"
            stubs[rel] = SITE + "projects/" + page
        elif not f.name.endswith(".html"):
            moved.append(rel)
        else:
            sys.exit(f"unexpected page {f}: pages are <dir>/index.html")
    return stubs, moved


def main() -> None:
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    out = pathlib.Path(sys.argv[1])
    if out.exists() and any(out.iterdir()):
        sys.exit(f"{out} is not empty")
    stubs, moved = plan()
    for rel, target in stubs.items():
        path = out / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(stub(target))
        print(f"{OLD_BASE}{rel.removesuffix('index.html')} -> {target}")
    (out / "404.html").write_text(
        NOT_FOUND.format(
            moved=json.dumps(moved),
            base=json.dumps(OLD_BASE),
            site=json.dumps(SITE),
            site_href=html.escape(SITE),
        )
    )
    for rel in moved:
        print(f"{OLD_BASE}{rel} -> {SITE}projects/{rel} (404.html)")


if __name__ == "__main__":
    main()
