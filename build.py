#!/usr/bin/env python3
"""Freeze the Flask blog into static files under dist/ for GitHub Pages."""

from __future__ import annotations

import shutil
from pathlib import Path

from app import ROOT, app, collect_tags, load_posts

STATIC_DIR = ROOT / "static"
OUT = ROOT / "dist"


def write_route(client, route: str, out_path: Path) -> None:
    resp = client.get(route)
    if resp.status_code != 200:
        raise RuntimeError(f"Route {route} returned HTTP {resp.status_code}")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(resp.data)


def build() -> None:
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / ".nojekyll").write_text("", encoding="utf-8")

    if STATIC_DIR.exists():
        shutil.copytree(STATIC_DIR, OUT / "static")

    posts = load_posts()
    tags = collect_tags(posts)
    client = app.test_client()

    write_route(client, "/", OUT / "index.html")
    write_route(client, "/archive.html", OUT / "archive.html")
    write_route(client, "/tags/", OUT / "tags" / "index.html")
    write_route(client, "/about.html", OUT / "about.html")
    write_route(client, "/404.html", OUT / "404.html")
    write_route(client, "/feed.xml", OUT / "feed.xml")
    write_route(client, "/sitemap.xml", OUT / "sitemap.xml")

    for p in posts:
        write_route(client, p["url"], OUT / "posts" / f"{p['slug']}.html")

    for slug in tags:
        write_route(client, f"/tags/{slug}.html", OUT / "tags" / f"{slug}.html")

    print(f"Froze Flask site: {len(posts)} post(s), {len(tags)} tag(s) -> {OUT}")


if __name__ == "__main__":
    build()
