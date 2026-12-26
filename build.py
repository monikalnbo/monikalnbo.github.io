#!/usr/bin/env python3
"""Freeze the Flask blog into static files under dist/ for GitHub Pages."""

from __future__ import annotations

import shutil
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlparse

from app import DOCX_MIMETYPE, ROOT, app, collect_tags, load_posts

STATIC_DIR = ROOT / "static"
OUT = (ROOT / "dist").resolve()


def route_to_path(route: str) -> Path:
    """Map a Flask URL route to its static file path inside OUT safely."""
    if not route.startswith("/"):
        raise ValueError(f"Route must start with '/': {route!r}")
    rel = route.lstrip("/")
    if route.endswith("/") or rel == "":
        target = (OUT / rel / "index.html").resolve()
    else:
        target = (OUT / rel).resolve()
    if not target.is_relative_to(OUT):
        raise ValueError(f"Route escapes output directory: {route!r}")
    return target


def write_route(client, route: str, expected_mimetype: str) -> Path:
    resp = client.get(route)
    if resp.status_code != 200:
        raise RuntimeError(f"Route {route} returned HTTP {resp.status_code}")
    if resp.mimetype != expected_mimetype:
        raise RuntimeError(
            f"Route {route} returned unexpected mimetype {resp.mimetype!r} (expected {expected_mimetype!r})"
        )
    out_path = route_to_path(route)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(resp.get_data())
    return out_path


class _LinkExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.refs: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr_map = dict(attrs)
        if tag in ("a", "link") and attr_map.get("href"):
            self.refs.append(attr_map["href"] or "")
        if tag in ("img", "script") and attr_map.get("src"):
            self.refs.append(attr_map["src"] or "")


def check_internal_links(dist_root: Path) -> None:
    """Verify every internal href/src in generated HTML points to an existing file."""
    broken: list[str] = []
    for html_file in sorted(dist_root.rglob("*.html")):
        parser = _LinkExtractor()
        parser.feed(html_file.read_text(encoding="utf-8"))
        for ref in parser.refs:
            parsed = urlparse(ref)
            if parsed.scheme or parsed.netloc or not parsed.path or parsed.path.startswith("#"):
                continue
            path_part = parsed.path
            if path_part.startswith("/"):
                rel = path_part.lstrip("/")
                candidate = (dist_root / rel).resolve()
            else:
                candidate = (html_file.parent / path_part).resolve()
            if not candidate.is_relative_to(dist_root):
                broken.append(f"{html_file.relative_to(dist_root)} -> {ref} (escapes dist)")
                continue
            if path_part.endswith("/") or candidate.is_dir():
                target = candidate / "index.html"
            else:
                target = candidate
            if not target.is_file():
                broken.append(f"{html_file.relative_to(dist_root)} -> {ref}")
    if broken:
        details = "\n  ".join(broken)
        raise RuntimeError(f"Broken internal links found:\n  {details}")


def build() -> None:
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / ".nojekyll").write_text("", encoding="utf-8")

    static_out = OUT / "static"
    assert not static_out.exists(), f"{static_out} should not exist before copy"
    if STATIC_DIR.exists():
        shutil.copytree(STATIC_DIR, static_out)

    posts = load_posts()
    tags = collect_tags(posts)
    client = app.test_client()

    # Core pages (trailing-slash clean URLs) + 404.html (GitHub Pages convention)
    write_route(client, "/", "text/html")
    write_route(client, "/archive/", "text/html")
    write_route(client, "/tags/", "text/html")
    write_route(client, "/about/", "text/html")
    write_route(client, "/404.html", "text/html")
    write_route(client, "/feed.xml", "application/rss+xml")
    write_route(client, "/sitemap.xml", "application/xml")

    for p in posts:
        write_route(client, p["url"], "text/html")
        write_route(client, p["docx_url"], DOCX_MIMETYPE)

    for slug in tags:
        write_route(client, f"/tags/{slug}/", "text/html")

    check_internal_links(OUT)
    print(
        f"Froze Flask site: {len(posts)} post(s), {len(posts)} docx, {len(tags)} tag(s), all links OK -> {OUT.resolve()}"
    )


if __name__ == "__main__":
    build()
