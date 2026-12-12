#!/usr/bin/env python3
"""Check that every link in the site and in the redirect stubs resolves.

  python3 scripts/check_links.py [--pages DIR] [--external]

The site is what deploy.yml publishes to thiago.pub: index.html and projects/.
Every href, src and URL-valued meta tag that points into it (relative, root-relative
or https://thiago.pub/... under / or /projects/) must name a file in the tree;
a directory URL needs its index.html. Nothing may link to the old
blog.thiago.pub/projects/ URLs.

Each page's canonical and og:url must be its own thiago.pub URL.

--pages DIR checks the redirect stubs from scripts/redirects.py, as served at
blog.thiago.pub/projects/: each page of the site has one; its meta refresh and
canonical name that page, and its script, run in node with a fake location,
redirects there keeping the query and #hash. 404.html, run the same way, sends
each moved file to its thiago.pub URL and anything else to the home page.

--external also fetches every outside URL (read-only GETs) and lists the ones
that don't answer 200; those are warnings, not failures.
"""

import argparse
import html.parser
import json
import pathlib
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
SITE = "https://thiago.pub/"
OLD = "https://blog.thiago.pub/projects/"
OLD_PATH = urllib.parse.urlsplit(OLD).path

errors: list[str] = []


def error(msg: str) -> None:
    errors.append(msg)


class Refs(html.parser.HTMLParser):
    """Collects URL-valued attributes, meta tags and inline scripts."""

    URL_META = {"og:url", "og:image", "twitter:image"}

    def __init__(self):
        super().__init__()
        self.refs: list[tuple[str, str]] = []  # (what, url)
        self.meta: dict[str, str] = {}
        self.canonical: str | None = None
        self.refresh: str | None = None
        self.refresh_outside_noscript = False
        self.scripts: list[str] = []
        self._in_script = False
        self._in_noscript = False

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "noscript":
            self._in_noscript = True
        if tag == "script":
            self._in_script = True
            if a.get("src"):
                self.refs.append(("script src", a["src"]))
        for attr in ("href", "src"):
            if tag != "script" and a.get(attr):
                self.refs.append((f"{tag} {attr}", a[attr]))
        if tag == "img" and a.get("srcset"):
            for part in a["srcset"].split(","):
                self.refs.append(("img srcset", part.split()[0]))
        if tag == "link" and "canonical" in (a.get("rel") or "").split():
            self.canonical = a.get("href")
        if tag == "meta":
            key = a.get("property") or a.get("name")
            if key:
                self.meta[key] = a.get("content", "")
                if key in self.URL_META:
                    self.refs.append((f"meta {key}", a.get("content", "")))
            if (a.get("http-equiv") or "").lower() == "refresh":
                m = re.fullmatch(r"\s*\d+\s*;\s*url=(.+)", a.get("content", ""), re.I)
                if not m:
                    error(f"bad meta refresh: {a.get('content')!r}")
                else:
                    self.refresh = m.group(1).strip()
                    self.refs.append(("meta refresh", self.refresh))
                if not self._in_noscript:
                    self.refresh_outside_noscript = True

    def handle_endtag(self, tag):
        if tag == "script":
            self._in_script = False
        if tag == "noscript":
            self._in_noscript = False

    def handle_data(self, data):
        if self._in_script:
            self.scripts.append(data)


def served_url(origin: str, rel: str) -> str:
    """The URL a file is served at: x/index.html at x/."""
    return origin + rel.removesuffix("index.html")


def site_files(root: pathlib.Path) -> dict[str, pathlib.Path]:
    files = {"index.html": root / "index.html"}
    for f in sorted((root / "projects").rglob("*")):
        if f.is_file():
            files[f.relative_to(root).as_posix()] = f
    return files


def resolve(url: str, origin: str, files: dict[str, pathlib.Path]) -> str | None:
    """The file in `files` that `url` (under `origin`) names, or None."""
    path = urllib.parse.unquote(urllib.parse.urlsplit(url).path)
    rel = path[len(urllib.parse.urlsplit(origin).path):]
    if rel == "" or rel.endswith("/"):
        rel += "index.html"
    return rel if rel in files else None


def is_old(url: str) -> bool:
    """Does this URL point at the old blog.thiago.pub/projects site (any scheme, with or without the slash)?"""
    u = urllib.parse.urlsplit(url)
    return u.netloc.lower() == "blog.thiago.pub" and (u.path == "/projects" or u.path.startswith("/projects/"))


# Runs a page's inline scripts with a fake `location` and prints the URLs passed to location.replace().
NODE = r"""
const { code, cases } = JSON.parse(require("fs").readFileSync(0, "utf8"));
const out = cases.map(([pathname, search, hash]) => {
  const calls = [];
  const location = { pathname, search, hash, replace: (u) => calls.push(String(u)) };
  new Function("location", code)(location);
  return calls;
});
console.log(JSON.stringify(out));
"""


def run_scripts(where: str, scripts: list[str], cases: list[tuple[str, str]]) -> None:
    """Assert that running `scripts` at each (path, expected URL) calls location.replace(expected) once."""
    node = shutil.which("node")
    if not node:
        error(f"{where}: node is needed to run the redirect scripts")
        return
    search, hash_ = "?q=1", "#h"
    payload = json.dumps({"code": "\n".join(scripts), "cases": [[path, search, hash_] for path, _ in cases]})
    r = subprocess.run([node, "-e", NODE], input=payload, capture_output=True, text=True, timeout=60)
    if r.returncode:
        error(f"{where}: script failed in node: {r.stderr.strip()[:300]}")
        return
    for (path, want), calls in zip(cases, json.loads(r.stdout)):
        if calls != [want + search + hash_]:
            error(f"{where}: at {path}{search}{hash_} it calls location.replace with {calls}, want {[want + search + hash_]}")


def owned(url: str) -> bool:
    """Is this thiago.pub URL one of this repo's (/, /index.html, /projects/...)?"""
    if not url.startswith(SITE):
        return False
    rest = url[len(SITE):].split("?")[0].split("#")[0]
    return rest in ("", "index.html") or rest == "projects" or rest.startswith("projects/")


def check_tree(name, origin, files, other=None):
    """Check every reference in the HTML files of one tree; return outside URLs."""
    outside = set()
    parsed = {}
    for rel, f in files.items():
        if not rel.endswith(".html"):
            continue
        p = Refs()
        p.feed(f.read_text(encoding="utf-8"))
        parsed[rel] = p
        base = served_url(origin, rel)
        for what, ref in p.refs:
            if ref.startswith(("mailto:", "tel:", "data:", "#")):
                continue
            url = urllib.parse.urljoin(base, ref)
            where = f"{name}/{rel}: {what} {ref!r}"
            if is_old(url) and origin == SITE:
                error(f"{where}: links to the old {OLD} site")
            elif url.startswith(origin) and (origin != SITE or owned(url) or not urllib.parse.urlsplit(ref).scheme):
                # Relative and root-relative links must stay in the tree; absolute ones may
                # name other thiago.pub paths (the résumé, autocolobot/).
                if not resolve(url, origin, files):
                    error(f"{where}: {url} is not in the tree")
            elif other and url.startswith(other[0]) and owned(url):
                if not resolve(url, other[0], other[1]):
                    error(f"{where}: {url} is not in the site tree")
            elif url.startswith(("http://", "https://")):
                outside.add(url.split("#")[0])
            else:
                error(f"{where}: unexpected URL {url}")
    return parsed, outside


def check_stubs(pages_root: pathlib.Path, site: dict[str, pathlib.Path]) -> set[str]:
    files = {f.relative_to(pages_root).as_posix(): f for f in sorted(pages_root.rglob("*")) if f.is_file()}
    parsed, outside = check_tree("pages", OLD, files, other=(SITE, site))
    pages = [rel for rel in site if rel.endswith("index.html")]
    expected = {"index.html": SITE}
    for rel in pages:
        if rel.startswith("projects/"):
            expected[rel.removeprefix("projects/")] = served_url(SITE, rel)
    for rel in files:
        if rel not in expected and rel != "404.html":
            error(f"pages/{rel}: not a stub for a page of the site")
    for rel, target in expected.items():
        p = parsed.get(rel)
        if not p:
            error(f"pages/{rel}: missing stub for {target}")
            continue
        where = f"pages/{rel}"
        if "noindex" not in p.meta.get("robots", ""):
            error(f"{where}: no robots noindex")
        if p.canonical != target:
            error(f"{where}: canonical {p.canonical!r} != {target}")
        if p.refresh != target:
            error(f"{where}: meta refresh {p.refresh!r} != {target}")
        if p.refresh_outside_noscript:
            error(f"{where}: meta refresh outside <noscript>")
        run_scripts(where, p.scripts, [(OLD_PATH + rel.removesuffix("index.html"), target), (OLD_PATH + rel, target)])
    nf = parsed.get("404.html")
    if not nf:
        error("pages/404.html: missing")
    else:
        if "noindex" not in nf.meta.get("robots", ""):
            error("pages/404.html: no robots noindex")
        m = re.search(r"var moved = (\[.*?\]);", "".join(nf.scripts))
        moved = json.loads(m.group(1)) if m else []
        want = sorted(r.removeprefix("projects/") for r in site if r.startswith("projects/") and not r.endswith(".html"))
        if sorted(moved) != want:
            error(f"pages/404.html: moved files {moved} != the site's {want}")
        if nf.refresh != SITE or nf.refresh_outside_noscript:
            error(f"pages/404.html: want a <noscript> meta refresh to {SITE}, got {nf.refresh!r}")
        cases = [(OLD_PATH + rel, SITE + "projects/" + rel) for rel in want]
        cases += [(OLD_PATH + p, SITE) for p in ("nope", "nope/", "assets/nope.webp", "assets/", "")]
        cases += [("/elsewhere/assets/" + want[0], SITE)] if want else []
        run_scripts("pages/404.html", nf.scripts, cases)
    print(f"pages: {len(files)} files ({len(expected)} stubs + 404.html), redirects checked")
    return outside


def fetch(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": "link-check"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return str(r.status)
    except urllib.error.HTTPError as e:
        return str(e.code)
    except Exception as e:  # noqa: BLE001 - report any network failure
        return type(e).__name__


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--site", type=pathlib.Path, default=ROOT, help="the tree with index.html and projects/ (default: the repo)")
    ap.add_argument("--pages", type=pathlib.Path, help="the redirect stubs from scripts/redirects.py")
    ap.add_argument("--external", action="store_true", help="also fetch outside URLs")
    args = ap.parse_args()

    site = site_files(args.site)
    if not site["index.html"].is_file():
        error("index.html: missing")
        site.pop("index.html")
    parsed, outside = check_tree("site", SITE, site)
    for rel, p in parsed.items():
        url = served_url(SITE, rel)
        if p.canonical != url:
            error(f"site/{rel}: canonical {p.canonical!r} != {url}")
        if p.meta.get("og:url") != url:
            error(f"site/{rel}: og:url {p.meta.get('og:url')!r} != {url}")
    print(f"site: {len(site)} files, {sum(r.endswith('.html') for r in site)} pages checked")
    if args.pages:
        outside |= check_stubs(args.pages, site)
    if args.external:
        for url in sorted(outside):
            status = fetch(url)
            print(f"  {status:>4} {url}" + ("" if status == "200" else "   <- warning"))

    for e in errors:
        print(f"ERROR {e}", file=sys.stderr)
    print("OK" if not errors else f"{len(errors)} error(s)")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
