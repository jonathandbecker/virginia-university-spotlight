"""Scrape all schools and build the public, self-contained website.

Run by .github/workflows/update-site.yml on a schedule, or by hand:

    python publish/build_site.py              # scrape, then build
    python publish/build_site.py --no-scrape  # rebuild from saved stories

Stories are kept in publish/stories.json between runs, so a school whose site
is down keeps its existing stories. No subscriber data is involved.
"""
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
STORE = HERE / "stories.json"
OUT = HERE / "site" / "index.html"
sys.path.insert(0, str(ROOT))

from featured import pick_featured  # noqa: E402
from scraper import CATEGORIES, SCRAPERS, scrape_all  # noqa: E402
from search import ALIASES, STOPWORDS, add_search_words  # noqa: E402

MAX_PER_SCHOOL = 60
MIN_SCHOOLS_OK = 8  # below this, assume a wider problem and leave the live site alone
FIELDS = ("institution", "title", "url", "summary", "image_url", "category",
          "published_at", "is_featured")


def warn(message):
    prefix = "::warning::" if os.environ.get("GITHUB_ACTIONS") else "WARNING: "
    print(prefix + " ".join(str(message).split())[:300])


def newest_first(stories):
    """Dated stories first, newest to oldest; undated ones by when first seen."""
    dated = [s for s in stories if s["published_at"]]
    undated = [s for s in stories if not s["published_at"]]
    dated.sort(key=lambda s: (s["published_at"], s["first_seen_at"]), reverse=True)
    undated.sort(key=lambda s: s["first_seen_at"], reverse=True)
    return dated + undated


def update(store):
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    known = {s["url"]: s for s in store["stories"]}
    images = {url: s["image_url"] for url, s in known.items() if s["image_url"]}
    fresh, errors = scrape_all(known_images=images)
    fresh = [s for s in fresh if s["url"].startswith(("https://", "http://"))]

    counts = {name: sum(s["institution"] == name for s in fresh) for name in SCRAPERS}
    for name, count in counts.items():
        print(f"  {name}: {count}")
        if not count:
            warn(f"{name} returned no stories; keeping its saved ones. {errors.get(name, 'Its page layout may have changed.')}")
    ok = sum(1 for c in counts.values() if c)
    if ok < MIN_SCHOOLS_OK:
        sys.exit(f"Only {ok} of {len(SCRAPERS)} schools worked. Nothing was changed.")

    for school in {s["institution"] for s in fresh if s.get("is_featured")}:
        for s in known.values():
            if s["institution"] == school:
                s["is_featured"] = False
    for s in fresh:
        old = known.get(s["url"], {})
        row = {f: s.get(f) for f in FIELDS}
        row["is_featured"] = bool(row["is_featured"])
        row["image_url"] = row["image_url"] or old.get("image_url")
        row["first_seen_at"] = old.get("first_seen_at", now)
        row["scraped_at"] = now
        row["search_words"] = old.get("search_words")
        known[s["url"]] = row

    kept, per_school = [], {}
    for s in newest_first(known.values()):
        n = per_school.get(s["institution"], 0)
        if s["institution"] in SCRAPERS and n < MAX_PER_SCHOOL:
            per_school[s["institution"]] = n + 1
            kept.append(s)
    unread = add_search_words(kept)
    if unread:
        print(f"  {unread} article pages could not be read for search; will retry next time")
    return {"updated_at": now, "stories": kept}


def js(obj):
    # Escaping "<" keeps scraped text from ever closing the <script> tag.
    return json.dumps(obj, ensure_ascii=False).replace("<", "\\u003c")


def swap(text, old, new):
    if text.count(old) != 1:
        sys.exit(f"static/index.html changed; could not find: {old[:60]}")
    return text.replace(old, new)


def build(store):
    static = ROOT / "static"
    html = (static / "index.html").read_text(encoding="utf-8")
    css = (static / "styles.css").read_text(encoding="utf-8")
    app = (HERE / "app.js").read_text(encoding="utf-8")
    stories = [{k: v for k, v in s.items() if k != "first_seen_at"}
               for s in newest_first(store["stories"])]
    meta = {"institutions": sorted({s["institution"] for s in stories}),
            "all_categories": CATEGORIES, "total_stories": len(stories)}
    meta["search_aliases"], meta["search_stopwords"] = ALIASES, STOPWORDS
    top = pick_featured(store["stories"])
    meta["featured_url"] = top["url"] if top else None

    # No signup on the public site: there is no server to store addresses.
    start = html.index('  <section class="wrap subscribe-section"')
    end = html.index("</section>", start) + len("</section>\n")
    html = html[:start] + html[end:]
    html = swap(html, '<link rel="stylesheet" href="styles.css">', f"<style>\n{css}\n</style>")
    html = swap(html, '<script src="app.js"></script>',
                f"<script>\nconst SNAPSHOT_STORIES = {js(stories)};\n"
                f"const SNAPSHOT_META = {js(meta)};\n"
                f"const SNAPSHOT_TIME = {js(store['updated_at'])};\n{app}\n</script>")
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(html, encoding="utf-8")
    print(f"Built {OUT.name}: {len(stories)} stories, {len(meta['institutions'])} schools; "
          f"featuring {top['institution'] if top else 'the newest story'}")


if __name__ == "__main__":
    data = json.loads(STORE.read_text(encoding="utf-8"))
    if "--no-scrape" not in sys.argv:
        data = update(data)
        STORE.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    build(data)
