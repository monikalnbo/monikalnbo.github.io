#!/usr/bin/env python3
"""Minimal Flask blog backed by Markdown files in posts/."""

from __future__ import annotations

import datetime as dt
import hashlib
import html
import json
import re
from collections import defaultdict
from email.utils import format_datetime
from pathlib import Path

from flask import Flask, Response, abort, render_template

from docx_export import build_post_docx_bytes

DOCX_MIMETYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"

ROOT = Path(__file__).resolve().parent
POSTS_DIR = ROOT / "posts"
CONFIG_PATH = ROOT / "config.json"

CJK_RE = re.compile(r"[\u4e00-\u9fff]")
WORD_RE = re.compile(r"[A-Za-z0-9_]+")
FRONTMATTER_RE = re.compile(r"^---\s*\r?\n(.*?)\r?\n---\s*\r?\n?(.*)$", re.DOTALL)
SAFE_SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")

app = Flask(__name__, template_folder="templates", static_folder="static", static_url_path="/static")


def load_config() -> dict:
    return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))


def parse_frontmatter(raw: str) -> tuple[dict, str]:
    match = FRONTMATTER_RE.match(raw)
    if not match:
        return {}, raw
    header, body = match.group(1), match.group(2)
    meta: dict = {}
    for line in header.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or ":" not in line:
            continue
        key, val = line.split(":", 1)
        key = key.strip()
        val = val.strip()
        if val.startswith("[") and val.endswith("]"):
            meta[key] = [x.strip().strip("\"'") for x in val[1:-1].split(",") if x.strip()]
        else:
            meta[key] = val.strip("\"'")
    return meta, body


def estimate_reading_time(text: str) -> int:
    clean = re.sub(r"```.*?```", "", text, flags=re.DOTALL)
    cjk = len(CJK_RE.findall(clean))
    words = len(WORD_RE.findall(CJK_RE.sub(" ", clean)))
    return max(1, round((cjk / 380) + (words / 220)))


def safe_url(url: str) -> str:
    s = url.strip()
    if s.lower().startswith(("http://", "https://", "mailto:", "/", "./", "../", "#")):
        return html.escape(s, quote=True)
    return "#"


def make_safe_slug(raw: str, prefix: str = "item") -> str:
    if ".." in raw or "/" in raw or "\\" in raw:
        raise ValueError(f"Unsafe slug contains path characters: {raw!r}")
    ascii_part = re.sub(r"[^a-z0-9-]+", "-", raw.strip().lower()).strip("-")
    ascii_part = re.sub(r"-{2,}", "-", ascii_part)
    # If non-ASCII characters were dropped, append a short deterministic hash
    # so distinct non-ASCII labels (e.g. Chinese tags) never collide or lose safety.
    if not ascii_part:
        digest = hashlib.sha1(raw.strip().encode("utf-8")).hexdigest()[:8]
        slug = f"{prefix}-{digest}"
    elif re.sub(r"[a-z0-9-]", "", raw.strip().lower()):
        digest = hashlib.sha1(raw.strip().encode("utf-8")).hexdigest()[:6]
        slug = f"{ascii_part}-{digest}"
    else:
        slug = ascii_part
    if not SAFE_SLUG_RE.fullmatch(slug):
        raise ValueError(f"Generated invalid slug {slug!r} from {raw!r}")
    return slug


def tag_slug(tag: str) -> str:
    return make_safe_slug(tag, prefix="tag")


def _render_inline_plain(text: str) -> str:
    text = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", text)
    text = re.sub(r"__([^_]+)__", r"<strong>\1</strong>", text)
    text = re.sub(r"~~([^~]+)~~", r"<del>\1</del>", text)
    text = re.sub(r"(?<!\*)\*([^*]+)\*(?!\*)", r"<em>\1</em>", text)
    text = re.sub(r"(?<!_)_([^_]+)_(?!_)", r"<em>\1</em>", text)
    return text


def render_inline(text: str) -> str:
    tokens: list[str] = []

    def stash(snippet: str) -> str:
        idx = len(tokens)
        tokens.append(snippet)
        return f"\x00{idx}\x00"

    text = re.sub(r"`([^`]+)`", lambda m: stash(f"<code>{html.escape(m.group(1))}</code>"), text)
    text = html.escape(text, quote=False)
    text = re.sub(
        r"!\[([^\]]*)\]\(([^)]+)\)",
        lambda m: stash(
            f'<img src="{safe_url(html.unescape(m.group(2)))}" alt="{html.escape(m.group(1), quote=True)}" loading="lazy" />'
        ),
        text,
    )
    text = re.sub(
        r"\[([^\]]+)\]\(([^)]+)\)",
        lambda m: stash(
            f'<a href="{safe_url(html.unescape(m.group(2)))}">{_render_inline_plain(m.group(1))}</a>'
        ),
        text,
    )
    text = re.sub(
        r"&lt;(https?://[^&\s]+)&gt;",
        lambda m: stash(f'<a href="{safe_url(html.unescape(m.group(1)))}">{m.group(1)}</a>'),
        text,
    )
    text = _render_inline_plain(text)
    for idx, snippet in enumerate(tokens):
        text = text.replace(f"\x00{idx}\x00", snippet)
    return text


def render_markdown(md: str) -> str:
    lines = md.replace("\r\n", "\n").split("\n")
    out: list[str] = []
    i, n = 0, len(lines)

    while i < n:
        line = lines[i]
        if not line.strip():
            i += 1
            continue

        fence = re.match(r"^```([\w+-]*)\s*$", line)
        if fence:
            lang = fence.group(1)
            buf: list[str] = []
            i += 1
            while i < n and not re.match(r"^```\s*$", lines[i]):
                buf.append(lines[i])
                i += 1
            i += 1
            badge = f'<span class="code-lang">{html.escape(lang)}</span>' if lang else ""
            out.append(f'<div class="code-wrap">{badge}<pre><code>{html.escape(chr(10).join(buf))}</code></pre></div>')
            continue

        if re.match(r"^(?:---+|\*\*\*+|___+)\s*$", line):
            out.append("<hr />")
            i += 1
            continue

        heading = re.match(r"^(#{1,6})\s+(.*)$", line)
        if heading:
            level = len(heading.group(1))
            raw_h = heading.group(2).strip()
            slug_id = re.sub(r"[^\w\u4e00-\u9fff-]+", "-", raw_h.lower()).strip("-")
            out.append(f'<h{level} id="{html.escape(slug_id, quote=True)}">{render_inline(raw_h)}</h{level}>')
            i += 1
            continue

        if line.lstrip().startswith(">"):
            q_lines: list[str] = []
            while i < n and lines[i].lstrip().startswith(">"):
                q_lines.append(re.sub(r"^\s*>\s?", "", lines[i]))
                i += 1
            out.append(f"<blockquote>{render_markdown(chr(10).join(q_lines))}</blockquote>")
            continue

        if "|" in line and i + 1 < n and re.match(r"^\s*\|?[\s:|-]+\|[\s:|-]*$", lines[i + 1]):
            def split_row(row: str) -> list[str]:
                return [c.strip() for c in row.strip().strip("|").split("|")]

            headers = split_row(line)
            i += 2
            rows: list[list[str]] = []
            while i < n and "|" in lines[i] and lines[i].strip():
                rows.append(split_row(lines[i]))
                i += 1
            th_html = "".join(f"<th>{render_inline(h)}</th>" for h in headers)
            tr_html = "".join(
                "<tr>" + "".join(f"<td>{render_inline(c)}</td>" for c in row) + "</tr>" for row in rows
            )
            out.append(
                f'<div class="table-wrap"><table><thead><tr>{th_html}</tr></thead><tbody>{tr_html}</tbody></table></div>'
            )
            continue

        if re.match(r"^\s*[-*+]\s+", line):
            items: list[str] = []
            while i < n and re.match(r"^\s*[-*+]\s+", lines[i]):
                item_text = re.sub(r"^\s*[-*+]\s+", "", lines[i])
                task = re.match(r"^\[( |x|X)\]\s+(.*)$", item_text)
                if task:
                    checked = " checked disabled" if task.group(1).lower() == "x" else " disabled"
                    items.append(f'<li><input type="checkbox"{checked} /> {render_inline(task.group(2))}</li>')
                else:
                    items.append(f"<li>{render_inline(item_text)}</li>")
                i += 1
            out.append("<ul>" + "".join(items) + "</ul>")
            continue

        if re.match(r"^\s*\d+\.\s+", line):
            items = []
            while i < n and re.match(r"^\s*\d+\.\s+", lines[i]):
                items.append(f"<li>{render_inline(re.sub(r'^\s*\d+\.\s+', '', lines[i]))}</li>")
                i += 1
            out.append("<ol>" + "".join(items) + "</ol>")
            continue

        para: list[str] = []
        while (
            i < n
            and lines[i].strip()
            and not lines[i].startswith(("```", "#", ">"))
            and not re.match(r"^(?:---+|\*\*\*+|___+)\s*$", lines[i])
            and not re.match(r"^\s*[-*+]\s+", lines[i])
            and not re.match(r"^\s*\d+\.\s+", lines[i])
        ):
            para.append(lines[i].strip())
            i += 1
        out.append(f"<p>{render_inline(' '.join(para))}</p>")

    return "\n".join(out)


def load_posts() -> list[dict]:
    posts: list[dict] = []
    seen_slugs: set[str] = set()
    if not POSTS_DIR.exists():
        return posts
    for md_file in sorted(POSTS_DIR.glob("*.md")):
        meta, body_md = parse_frontmatter(md_file.read_text(encoding="utf-8"))
        if str(meta.get("draft", "")).lower() in ("true", "1", "yes"):
            continue
        raw_slug = str(meta.get("slug") or md_file.stem)
        slug = make_safe_slug(raw_slug, prefix="post")
        if slug in seen_slugs:
            raise ValueError(f"Duplicate post slug detected: {slug!r} (file: {md_file.name})")
        seen_slugs.add(slug)
        date_str = str(meta.get("date") or "")
        if not re.match(r"^\d{4}-\d{2}-\d{2}$", date_str):
            m = re.match(r"^(\d{4}-\d{2}-\d{2})", md_file.stem)
            date_str = m.group(1) if m else dt.date.today().isoformat()
        tags = meta.get("tags") or []
        if isinstance(tags, str):
            tags = [t.strip() for t in tags.split(",") if t.strip()]
        summary = str(meta.get("summary") or "").strip()
        if not summary:
            plain = re.sub(r"```.*?```", "", body_md, flags=re.DOTALL)
            plain = re.sub(r"[#>*_`\-\[\]()]", "", plain)
            plain = " ".join(plain.split())
            summary = (plain[:78] + "…") if len(plain) > 78 else plain
        posts.append(
            {
                "slug": slug,
                "title": str(meta.get("title") or slug),
                "date": date_str,
                "date_obj": dt.date.fromisoformat(date_str),
                "tags": tags,
                "tag_pairs": [(t, tag_slug(t)) for t in tags],
                "summary": summary,
                "body_md": body_md,
                "body_html": render_markdown(body_md),
                "read_min": estimate_reading_time(body_md),
                "url": f"/posts/{slug}/",
                "docx_url": f"/downloads/{slug}.docx",
            }
        )
    posts.sort(key=lambda p: (p["date"], p["slug"]), reverse=True)
    return posts


def collect_tags(posts: list[dict]) -> dict[str, dict]:
    grouped: dict[str, dict] = {}
    for p in posts:
        for name, slug in p["tag_pairs"]:
            if not SAFE_SLUG_RE.fullmatch(slug):
                raise ValueError(f"Invalid tag slug: {slug!r}")
            entry = grouped.setdefault(slug, {"name": name, "slug": slug, "posts": []})
            if entry["name"] != name:
                raise ValueError(f"Tag slug collision for {slug!r}: {entry['name']!r} vs {name!r}")
            entry["posts"].append(p)
    return grouped


@app.context_processor
def inject_globals() -> dict:
    return {"cfg": load_config(), "year": dt.date.today().year}


@app.route("/")
def index() -> str:
    posts = load_posts()
    return render_template("index.html", posts=posts, active="home")


@app.route("/posts/<slug>/")
def post_detail(slug: str) -> str:
    if not SAFE_SLUG_RE.fullmatch(slug):
        abort(404)
    posts = load_posts()
    for idx, p in enumerate(posts):
        if p["slug"] == slug:
            newer = posts[idx - 1] if idx > 0 else None
            older = posts[idx + 1] if idx + 1 < len(posts) else None
            return render_template("post.html", post=p, newer=newer, older=older, active="home")
    abort(404)


@app.route("/archive/")
def archive() -> str:
    posts = load_posts()
    by_year: dict[int, list[dict]] = defaultdict(list)
    for p in posts:
        by_year[p["date_obj"].year].append(p)
    years = sorted(by_year.items(), key=lambda kv: kv[0], reverse=True)
    return render_template("archive.html", years=years, active="archive")


@app.route("/tags/")
def tags_index() -> str:
    grouped = collect_tags(load_posts())
    ordered = sorted(grouped.values(), key=lambda g: (-len(g["posts"]), g["name"]))
    return render_template("tags.html", tags=ordered, active="tags")


@app.route("/tags/<slug>/")
def tag_detail(slug: str) -> str:
    if not SAFE_SLUG_RE.fullmatch(slug):
        abort(404)
    grouped = collect_tags(load_posts())
    entry = grouped.get(slug)
    if not entry:
        abort(404)
    return render_template("tag.html", tag=entry, active="tags")


@app.route("/downloads/<slug>.docx")
def download_post_docx(slug: str) -> Response:
    if not SAFE_SLUG_RE.fullmatch(slug):
        abort(404)
    posts = load_posts()
    for p in posts:
        if p["slug"] == slug:
            data = build_post_docx_bytes(p, load_config(), ROOT)
            return Response(
                data,
                mimetype=DOCX_MIMETYPE,
                headers={"Content-Disposition": f'attachment; filename="{slug}.docx"'},
            )
    abort(404)


@app.route("/about/")
def about() -> str:
    return render_template("about.html", active="about")


@app.route("/404.html")
def not_found_page() -> str:
    return render_template("404.html", active="")


@app.errorhandler(404)
def handle_404(_err) -> tuple[str, int]:
    return render_template("404.html", active=""), 404


@app.route("/feed.xml")
def feed() -> Response:
    cfg = load_config()
    site_url = cfg["url"].rstrip("/")
    posts = load_posts()[:20]
    items = []
    for p in posts:
        pub = dt.datetime.combine(p["date_obj"], dt.time(12, 0), tzinfo=dt.timezone.utc)
        items.append(
            f"""  <item>
    <title>{html.escape(p['title'])}</title>
    <link>{site_url}{p['url']}</link>
    <guid>{site_url}{p['url']}</guid>
    <pubDate>{format_datetime(pub)}</pubDate>
    <description>{html.escape(p['summary'])}</description>
  </item>"""
        )
    xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0">
<channel>
  <title>{html.escape(cfg['title'])}</title>
  <link>{site_url}</link>
  <description>{html.escape(cfg['description'])}</description>
  <language>zh-cn</language>
{chr(10).join(items)}
</channel>
</rss>
"""
    return Response(xml, mimetype="application/rss+xml; charset=utf-8")


@app.route("/sitemap.xml")
def sitemap() -> Response:
    cfg = load_config()
    site_url = cfg["url"].rstrip("/")
    posts = load_posts()
    urls = [f"{site_url}/", f"{site_url}/archive/", f"{site_url}/tags/", f"{site_url}/about/"]
    urls.extend(f"{site_url}{p['url']}" for p in posts)
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + "\n".join(f"  <url><loc>{html.escape(u)}</loc></url>" for u in urls)
        + "\n</urlset>\n"
    )
    return Response(xml, mimetype="application/xml; charset=utf-8")


@app.after_request
def no_cache(resp: Response) -> Response:
    if app.debug:
        resp.headers["Cache-Control"] = "no-store, must-revalidate"
        resp.headers["Pragma"] = "no-cache"
    return resp


if __name__ == "__main__":
    app.config.update(
        TEMPLATES_AUTO_RELOAD=True,
        SEND_FILE_MAX_AGE_DEFAULT=0,
    )
    app.jinja_env.auto_reload = True
    app.jinja_env.cache = None
    extra = [str(CONFIG_PATH), str(POSTS_DIR)] if POSTS_DIR.exists() else [str(CONFIG_PATH)]
    app.run(host="127.0.0.1", port=5000, debug=True, extra_files=extra)
