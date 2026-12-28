"""
Scrapers for pilot institution news homepages.

Each scrape_* function fetches the public news homepage and pulls out a
lightweight record per story: title, link, image, short summary, a raw
category label from the site itself, and a best-effort published date.
Only metadata + short original excerpts are stored, plus a word list per story
for search (see search.py) -- never full article text -- and every card links
back to the original source.
"""
import re
import time
from datetime import datetime, timezone
from urllib.parse import urljoin

import requests
import truststore
from bs4 import BeautifulSoup
from dateutil import parser as dateparser

# Several Virginia sites (CNU, NSU, ODU, Radford, UMW, UVA Wise, VMI, VSU) serve
# an incomplete certificate chain. Browsers fix that by fetching the missing
# intermediate cert; Python's bundled CA list doesn't. truststore makes Python
# use the operating system's certificate store (full verification stays on).
truststore.inject_into_ssl()

USER_AGENT = "VirginiaUniversitySpotlight/0.1 (prototype story aggregator)"
HEADERS = {"User-Agent": USER_AGENT}
REQUEST_TIMEOUT = 15

# Unified tag taxonomy every story gets mapped into.
CATEGORIES = [
    "Academics",
    "Research",
    "Student Life",
    "Athletics",
    "Health & Medicine",
    "Arts & Culture",
    "Community & Service",
    "Around Campus",
]

# Topic rules, checked in this order. A trailing * matches any ending, so
# "athlet*" covers athlete, athletes and athletics; everything else must match
# as a whole word or phrase (otherwise "art" would match "article").
_TOPIC_RULES = [
    ("Athletics", """athlet* sport sports basketball football baseball softball soccer
        lacrosse volleyball swimming swimmer* wrestling wrestler* golf tennis ncaa coach
        coaches championship championships|field hockey|cross country|track and field"""),
    ("Health & Medicine", """health healthcare healthy medic* hospital* clinic clinics
        clinical nurse nurses nursing patient patients cancer disease* surgeon* surgery
        pharmac* dental dentist* therapy therapies therapeutic* vaccine* wellness
        biomedical alzheimer* diabetes|well being"""),
    ("Research", """research researcher* discover* innovat* laborator* lab labs study
        studies scien* scientist* experiment* nasa quantum fusion archaeolog* fossil*
        invention* patent patents"""),
    ("Arts & Culture", """art arts artist* artistic cultur* music musical musician*
        theatre theater museum* film films filmmaker* exhibit* gallery galleries orchestra
        symphony concert concerts poet poets poetry novelist* author authors sculpt*
        dance dancer* choir shakespeare literature literary"""),
    ("Student Life", """student students cadet cadets commencement* graduat* orientation
        housing dorm dorms freshman freshmen convocation homecoming rotc|campus life
        |student life|class of|dean's list|study abroad|residence hall|move in"""),
    ("Academics", """academic* degree degrees curriculum program programs faculty
        professor* course courses classroom* minor scholar* dean provost accredit* teach*
        lecture*|school of|college of"""),
    ("Community & Service", """communit* outreach volunteer* partnership* partner partners
        service nonprofit* donat* philanthrop* endow* gift"""),
]


def _compile_rule(words):
    # Phrases are separated by "|"; the first segment is a list of single words.
    head, *phrases = " ".join(words.split()).split("|")
    parts = [re.escape(w).replace(r"\*", r"\w*") for w in head.split() + [p.strip() for p in phrases]]
    return re.compile(r"\b(?:" + "|".join(parts) + r")\b")


_TOPIC_PATTERNS = [(topic, _compile_rule(words)) for topic, words in _TOPIC_RULES]


def categorize(*texts):
    """Map a story onto CATEGORIES.

    Pass texts from most to least trustworthy: the site's own topic label,
    then the title, then the summary. The first text that matches any rule
    decides, so a school's own "Athletics" label beats a stray word elsewhere.
    """
    for text in texts:
        text = (text or "").lower().replace("\u2019", "'").replace("-", " ")
        # "study abroad" is student life, not research.
        text = text.replace("study abroad", "student life")
        for topic, pattern in _TOPIC_PATTERNS:
            if pattern.search(text):
                return topic
    return "Around Campus"


def _clean(text):
    if not text:
        return ""
    return re.sub(r"\s+", " ", text).strip()


def _parse_date(text):
    """Best-effort parse of a site's date string (or an ISO <time datetime> attr) into ISO8601."""
    if not text:
        return None
    try:
        dt = dateparser.parse(text, fuzzy=True)
    except (ValueError, OverflowError):
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.isoformat()


def _get(url):
    resp = requests.get(url, headers=HEADERS, timeout=REQUEST_TIMEOUT)
    resp.raise_for_status()
    # Some sites omit a charset in Content-Type, which makes requests fall
    # back to ISO-8859-1 and mangle curly quotes/dashes; sniff instead.
    if resp.encoding is None or resp.encoding.lower() == "iso-8859-1":
        resp.encoding = resp.apparent_encoding
    return resp.text


# ---------------------------------------------------------------------------
# VCU -- news.vcu.edu
# ---------------------------------------------------------------------------
def scrape_vcu():
    base = "https://news.vcu.edu"
    html = _get(base + "/")
    soup = BeautifulSoup(html, "html.parser")
    stories = []

    for a in soup.select("a.feature"):
        href = a.get("href", "")
        if not href:
            continue
        url = href if href.startswith("http") else base + href

        headline_el = a.select_one("h2.headline")
        title = _clean(headline_el.get_text()) if headline_el else None
        if not title:
            continue

        subhead_el = a.select_one("p.subhead")
        summary = _clean(subhead_el.get_text()) if subhead_el else ""

        img_el = a.select_one("img")
        image = None
        if img_el:
            image = img_el.get("src") or img_el.get("data-src")
            if image and not image.startswith("http"):
                image = base + image

        cat_el = a.select_one("div.categories p")
        raw_category = _clean(cat_el.get_text()) if cat_el else ""

        date_el = a.select_one("p.article-date")
        raw_date = _clean(date_el.get_text()) if date_el else ""

        is_featured = "main-feature" in (a.get("class") or [])

        stories.append({
            "institution": "VCU",
            "title": title,
            "url": url,
            "summary": summary,
            "image_url": image,
            "category": categorize(raw_category, title, summary),
            "raw_date": raw_date,
            "published_at": _parse_date(raw_date),
            "is_featured": is_featured,
        })

    return _dedupe(stories)


# ---------------------------------------------------------------------------
# Virginia Tech -- news.vt.edu
# ---------------------------------------------------------------------------
def scrape_vt():
    base = "https://news.vt.edu"
    html = _get(base + "/index.html")
    soup = BeautifulSoup(html, "html.parser")
    stories = []

    for li in soup.select("li.article-page"):
        link_el = li.select_one("a.vt-list-item-title-link")
        if not link_el:
            continue
        url = link_el.get("href", "")
        if url and not url.startswith("http"):
            url = base + url
        # Drop the visually-hidden ", article"/", event" accessibility suffix
        # VT appends inside the link (it survives get_text() otherwise).
        sr_only = link_el.select_one(".sr-only")
        if sr_only:
            sr_only.extract()
        title = _clean(link_el.get_text())
        if not title or not url:
            continue

        img_el = li.select_one("img.vt-list-item-img")
        image = img_el.get("src") if img_el else None
        if image and not image.startswith("http"):
            image = base + image

        date_el = li.select_one(".vt-list-item-date-start")
        raw_date = _clean(date_el.get_text()) if date_el else ""

        # VT tags topical keywords as extra classes on the <li>; strip the
        # structural ones so what's left is a rough topic fingerprint.
        classes = li.get("class") or []
        ignore = {
            "col-md-3", "col-12", "first", "item", "article-page", "categories",
            "categories_-impact",
        }
        topic_words = " ".join(c.replace("-", " ") for c in classes if c not in ignore and not c.startswith("item-count"))

        stories.append({
            "institution": "Virginia Tech",
            "title": title,
            "url": url,
            "summary": "",
            "image_url": image,
            "category": categorize(title, topic_words),
            "raw_date": raw_date,
            "published_at": _parse_date(raw_date),
            "is_featured": False,
        })

    return _dedupe(stories)


# ---------------------------------------------------------------------------
# UVA -- news.virginia.edu
# ---------------------------------------------------------------------------
def scrape_uva():
    base = "https://news.virginia.edu"
    html = _get(base + "/")
    soup = BeautifulSoup(html, "html.parser")
    stories = []

    for article in soup.select("article.featured-story, article.supplemental-story"):
        link_el = article.select_one("a[href]")
        if not link_el:
            continue
        href = link_el.get("href", "")
        url = href if href.startswith("http") else base + href

        title_el = article.select_one("h3.title a") or article.select_one(".title a")
        title = _clean(title_el.get_text()) if title_el else _clean(link_el.get("aria-label", ""))
        if not title:
            continue

        teaser_el = article.select_one(".teaser")
        summary = _clean(teaser_el.get_text()) if teaser_el else ""

        img_el = article.select_one("img")
        image = img_el.get("src") if img_el else None
        if image and not image.startswith("http"):
            image = base + image

        term_el = article.select_one("label.term")
        raw_category = _clean(term_el.get_text()) if term_el else ""

        stories.append({
            "institution": "UVA",
            "title": title,
            "url": url,
            "summary": summary,
            "image_url": image,
            "category": categorize(raw_category, title, summary),
            "raw_date": "",
            "published_at": None,
            "is_featured": False,
        })

    return _dedupe(stories)


# ---------------------------------------------------------------------------
# James Madison University -- www.jmu.edu/news (hand-built Cascade CMS template)
# ---------------------------------------------------------------------------
def _jmu_date(url):
    """JMU puts the date in the path, in a few hand-typed styles:
    /2026/12/09-slug, /2026/12/10_slug, /2026/12-15-slug, /2026/12/12-15-slug."""
    m = (re.search(r"/(20\d\d)/(\d\d)/\2-(\d\d)[-_]", url)
         or re.search(r"/(20\d\d)/(\d\d)[/-](\d\d)[-_]", url))
    return "-".join(m.groups()) if m else ""


def scrape_jmu():
    base = "https://www.jmu.edu/news/"
    soup = BeautifulSoup(_get(base + "index.shtml"), "html.parser")
    stories = []

    for card in soup.select("div.jmu-card"):
        link_el = card.select_one(".jmu-card-title a[href]")
        if not link_el:
            continue
        url = urljoin(base, link_el["href"])
        # Other cards on the page link to outside coverage (WHSV, ESPN, ...).
        if not url.startswith(base):
            continue
        title = _clean(link_el.get_text())
        if not title:
            continue
        img_el = card.select_one("img.jmu-card-image")
        cat_el = card.select_one(".jmu-card-category")
        summary_el = card.select_one(".jmu-card-summary")
        summary = _clean(summary_el.get_text()) if summary_el else ""
        raw_date = _jmu_date(url)
        stories.append({
            "institution": "JMU",
            "title": title,
            "url": url,
            "summary": summary,
            "image_url": urljoin(base, img_el["src"]) if img_el and img_el.get("src") else None,
            "category": categorize(_clean(cat_el.get_text()) if cat_el else "", title, summary),
            "raw_date": raw_date,
            "published_at": _parse_date(raw_date),
            "is_featured": False,
        })

    return _dedupe(stories)


# ---------------------------------------------------------------------------
# George Mason University -- www.gmu.edu/news (Drupal, default Views markup)
# ---------------------------------------------------------------------------
def scrape_gmu():
    base = "https://www.gmu.edu"
    html = _get(base + "/news")
    soup = BeautifulSoup(html, "html.parser")
    stories = []

    for li in soup.select("li.news-item"):
        link_el = li.select_one(".views-field-title a")
        if not link_el:
            continue
        url = urljoin(base, link_el.get("href", ""))
        title = _clean(link_el.get_text())
        if not title:
            continue

        date_el = li.select_one(".views-field-field-publish-date .field-content")
        raw_date = _clean(date_el.get_text()) if date_el else ""

        stories.append({
            "institution": "George Mason",
            "title": title,
            "url": url,
            "summary": "",
            "image_url": None,
            "category": categorize(title),
            "raw_date": raw_date,
            "published_at": _parse_date(raw_date),
            "is_featured": False,
        })

    return _dedupe(stories)


# ---------------------------------------------------------------------------
# William & Mary -- news.wm.edu (standard WordPress theme)
# ---------------------------------------------------------------------------
def scrape_wm():
    base = "https://news.wm.edu"
    html = _get(base + "/")
    soup = BeautifulSoup(html, "html.parser")
    stories = []

    for article in soup.select("article.post"):
        title_el = article.select_one("h3.entry-title a") or article.select_one(".entry-title a")
        if not title_el:
            continue
        url = title_el.get("href", "")
        title = _clean(title_el.get_text())
        if not title or not url:
            continue

        img_el = article.select_one(".post-thumbnail img")
        image = img_el.get("src") if img_el else None

        cat_el = article.select_one(".post-categories__wrapper")
        raw_category = _clean(cat_el.get_text()) if cat_el else ""

        excerpt_el = article.select_one(".entry-content .excerpt")
        summary = _clean(excerpt_el.get_text()) if excerpt_el else ""

        date_el = article.select_one(".entry-date")
        raw_date = _clean(date_el.get_text()) if date_el else ""
        published_at = _parse_date((date_el.get("datetime") if date_el else None) or raw_date)

        stories.append({
            "institution": "William & Mary",
            "title": title,
            "url": url,
            "summary": summary,
            "image_url": image,
            "category": categorize(raw_category, title, summary),
            "raw_date": raw_date,
            "published_at": published_at,
            "is_featured": False,
        })

    return _dedupe(stories)


# ---------------------------------------------------------------------------
# Remaining Virginia public four-year institutions.
#
# Added to cover every public 4-year university in the Commonwealth:
#   CNU, Longwood, Norfolk State, ODU, Radford, Mary Washington, UVA Wise,
#   VMI, Virginia State (joining VCU, VT, UVA, JMU, George Mason, W&M).
# ---------------------------------------------------------------------------
def _wp_text(html_fragment):
    """Plain text from a WordPress REST 'rendered' field (decodes entities)."""
    return _clean(BeautifulSoup(html_fragment or "", "html.parser").get_text(" "))


def _wp_excerpt(html_fragment):
    text = _wp_text(html_fragment)
    text = re.sub(r"\s*\[\s*(…|\.\.\.)\s*\]\s*$", "", text)
    # Some themes prefix the excerpt with a byline artifact ("by ‘Tis the...").
    return re.sub(r"^by\s*(?=[A-Z‘“'\"])", "", text)


def _scrape_wp_rest(institution, base, per_page=20):
    """Pull recent posts from a WordPress site's public REST API.

    Cleaner than screen-scraping when a site exposes it: structured dates,
    excerpts, categories, and featured image all come back as JSON.
    """
    resp = requests.get(
        f"{base}/wp-json/wp/v2/posts",
        params={"per_page": per_page, "_embed": 1,
                "_fields": "link,date_gmt,title,excerpt,_embedded,_links"},
        headers=HEADERS, timeout=REQUEST_TIMEOUT,
    )
    resp.raise_for_status()
    stories = []
    for post in resp.json():
        title = _wp_text(post.get("title", {}).get("rendered"))
        url = post.get("link")
        if not title or not url:
            continue

        embedded = post.get("_embedded", {})
        media = embedded.get("wp:featuredmedia") or []
        image = media[0].get("source_url") if media and isinstance(media[0], dict) else None

        terms = [t.get("name", "") for group in embedded.get("wp:term", []) for t in group
                 if t.get("taxonomy") == "category"]
        raw_category = " ".join(_wp_text(t) for t in terms)

        date_gmt = post.get("date_gmt") or ""
        summary = _wp_excerpt(post.get("excerpt", {}).get("rendered"))
        stories.append({
            "institution": institution,
            "title": title,
            "url": url,
            "summary": summary,
            "image_url": image,
            "category": categorize(raw_category, title, summary),
            "raw_date": date_gmt[:10],
            "published_at": _parse_date(date_gmt),
            "is_featured": False,
        })
    return _dedupe(stories)


# Christopher Newport University -- cnu.edu/news (hand-built Bootstrap pages;
# the publish date lives in the URL path, e.g. /2026/12/15-slug/).
def scrape_cnu():
    base = "https://cnu.edu/news/"
    soup = BeautifulSoup(_get(base), "html.parser")
    stories = []

    for a in soup.select("article a.card, article a.row"):
        title_el = a.select_one("h3.card-title, h4.card-title")
        if not title_el:
            continue
        url = urljoin(base, a.get("href", ""))
        if "cnu.edu" not in url:  # skip the podcast cards that link to Spotify
            continue
        title = _clean(title_el.get_text())
        if not title:
            continue

        img_el = a.select_one("img")
        image = urljoin(base, img_el["src"]) if img_el and img_el.get("src") else None
        desc_el = a.select_one("p.description")
        cat_el = a.select_one("p.category")
        summary = _clean(desc_el.get_text()) if desc_el else ""

        m = re.search(r"/(\d{4})/(\d{2})/(\d{2})-", url)
        raw_date = "-".join(m.groups()) if m else ""

        stories.append({
            "institution": "Christopher Newport",
            "title": title,
            "url": url,
            "summary": summary,
            "image_url": image,
            "category": categorize(_clean(cat_el.get_text()) if cat_el else "", title, summary),
            "raw_date": raw_date,
            "published_at": _parse_date(raw_date),
            "is_featured": False,
        })
    return _dedupe(stories)


# Longwood University -- longwood.edu/news (category listing pages, masonry layout)
def scrape_longwood():
    root = "https://www.longwood.edu"
    stories = []
    failures = []
    for path in ("/news/news/", "/news/features/"):
        try:
            soup = BeautifulSoup(_get(root + path), "html.parser")
        except requests.RequestException as exc:
            failures.append(exc)
            continue
        for item in soup.select("div.masonry-item"):
            link_el = item.select_one("h4 a[href]")
            if not link_el:
                continue
            url = urljoin(root, link_el["href"])
            title = _clean(link_el.get_text())
            if not title:
                continue
            img_el = item.select_one("img")
            date_el = item.select_one("h6")
            p_el = item.select_one("p")
            raw_date = _clean(date_el.get_text()) if date_el else ""
            summary = _clean(p_el.get_text()) if p_el else ""
            stories.append({
                "institution": "Longwood",
                "title": title,
                "url": url,
                "summary": summary,
                "image_url": urljoin(root, img_el["src"]) if img_el and img_el.get("src") else None,
                "category": categorize(title, summary),
                "raw_date": raw_date,
                "published_at": _parse_date(raw_date),
                "is_featured": False,
            })
    if failures and not stories:
        raise failures[0]  # every page failed -- report it rather than return nothing
    return _dedupe(stories)


# Norfolk State University -- nsu.edu/news (custom CMS; "news" box in the page body)
def scrape_nsu():
    base = "https://www.nsu.edu"
    soup = BeautifulSoup(_get(base + "/news"), "html.parser")
    stories = []

    # The page embeds a long archive (hundreds of items, newest first); the
    # most recent 20 is plenty for a homepage-style feed.
    for li in soup.select("section.box-news-events div.news li")[:20]:
        link_el = li.select_one("h4 a[href]")
        if not link_el:
            continue
        url = urljoin(base, link_el["href"])
        title = _clean(link_el.get_text())
        if not title:
            continue
        img_el = li.select_one("img")
        time_el = li.select_one("time")
        raw_date = _clean(time_el.get_text()) if time_el else ""
        iso_date = time_el.get("datetime") if time_el else None
        p_el = li.select_one("p")
        summary = ""
        if p_el:
            if time_el:
                time_el.extract()
            summary = _clean(p_el.get_text()).lstrip("- ").strip()
        stories.append({
            "institution": "Norfolk State",
            "title": title,
            "url": url,
            "summary": summary,
            "image_url": urljoin(base, img_el["src"]) if img_el and img_el.get("src") else None,
            "category": categorize(title, summary),
            "raw_date": raw_date,
            "published_at": _parse_date(iso_date or raw_date),
            "is_featured": False,
        })
    return _dedupe(stories)


# Old Dominion University -- odu.edu/news (Drupal; tiles are <a class="news-item">)
def scrape_odu():
    base = "https://www.odu.edu"
    soup = BeautifulSoup(_get(base + "/news"), "html.parser")
    stories = []

    for a in soup.select("a.news-item"):
        title_el = a.select_one("h2, h3")
        if not title_el:
            continue
        title = _clean(title_el.get_text())
        url = urljoin(base, a.get("href", ""))
        if not title or not url:
            continue
        img_el = a.select_one("img")
        time_el = a.select_one("time")
        raw_date = _clean(time_el.get_text()) if time_el else ""
        stories.append({
            "institution": "Old Dominion",
            "title": title,
            "url": url,
            "summary": "",
            "image_url": urljoin(base, img_el["src"]) if img_el and img_el.get("src") else None,
            "category": categorize(title),
            "raw_date": raw_date,
            "published_at": _parse_date((time_el.get("datetime") if time_el else None) or raw_date),
            "is_featured": False,
        })
    return _dedupe(stories)


# Radford University -- radford.edu/news (Tailwind markup, no images in listing)
def scrape_radford():
    base = "https://www.radford.edu"
    soup = BeautifulSoup(_get(base + "/news/"), "html.parser")
    stories = []

    for link_el in soup.select("h3 a[href^='/news/20']"):
        url = urljoin(base, link_el["href"])
        title = _clean(link_el.get_text())
        group = link_el.find_parent("hgroup")
        if not title or not group:
            continue
        date_el = group.select_one("p")
        raw_date = _clean(date_el.get_text()) if date_el else ""
        container = group.parent.parent if group.parent and group.parent.parent else None
        prose = container.select_one(".prose p") if container else None
        summary = _clean(prose.get_text()) if prose else ""
        stories.append({
            "institution": "Radford",
            "title": title,
            "url": url,
            "summary": summary,
            "image_url": None,  # filled in by second-hop enrichment
            "category": categorize(title, summary),
            "raw_date": raw_date,
            "published_at": _parse_date(raw_date),
            "is_featured": False,
        })
    return _dedupe(stories)


# University of Mary Washington -- umw.edu/news (WordPress)
def scrape_umw():
    return _scrape_wp_rest("Mary Washington", "https://www.umw.edu/news")


# UVA Wise -- uvawise.edu/news (Drupal teasers)
def scrape_uvawise():
    base = "https://www.uvawise.edu"
    soup = BeautifulSoup(_get(base + "/news"), "html.parser")
    stories = []

    for node in soup.select("div.node--teaser"):
        link_el = node.select_one(".node__title a[href]")
        if not link_el:
            continue
        url = urljoin(base, link_el["href"])
        title = _clean(link_el.get_text())
        if not title:
            continue
        summary_el = node.select_one(".field--name-field-summary")
        date_el = node.select_one(".node__field-dateline")
        img_el = node.select_one(".node--teaser__image img")
        raw_date = _clean(date_el.get_text()) if date_el else ""
        summary = _clean(summary_el.get_text()) if summary_el else ""
        stories.append({
            "institution": "UVA Wise",
            "title": title,
            "url": url,
            "summary": summary,
            "image_url": urljoin(base, img_el["src"]) if img_el and img_el.get("src") else None,
            "category": categorize(title, summary),
            "raw_date": raw_date,
            "published_at": _parse_date(raw_date),
            "is_featured": False,
        })
    return _dedupe(stories)


# Virginia Military Institute -- vmi.edu (WordPress)
def scrape_vmi():
    return _scrape_wp_rest("VMI", "https://www.vmi.edu")


# Virginia State University -- vsu.edu/news (custom PHP pages)
def scrape_vsu():
    base = "https://www.vsu.edu/news/"
    soup = BeautifulSoup(_get(base), "html.parser")
    stories = []

    for item in soup.select("div.news-item"):
        link_el = item.select_one("h3 a[href]")
        if not link_el:
            continue
        url = urljoin(base, link_el["href"])
        title = _clean(link_el.get_text())
        if not title:
            continue
        img_el = item.select_one("img")
        date_el = item.select_one("p.byline")
        raw_date = _clean(date_el.get_text()) if date_el else ""
        summary = ""
        for p in item.select("div > p"):
            if "byline" not in (p.get("class") or []):
                summary = _clean(p.get_text())
                break
        stories.append({
            "institution": "Virginia State",
            "title": title,
            "url": url,
            "summary": summary,
            "image_url": urljoin(base, img_el["src"]) if img_el and img_el.get("src") else None,
            "category": categorize(title, summary),
            "raw_date": raw_date,
            "published_at": _parse_date(raw_date),
            "is_featured": False,
        })
    return _dedupe(stories)


def _dedupe(stories):
    seen = set()
    out = []
    for s in stories:
        if s["url"] in seen:
            continue
        seen.add(s["url"])
        out.append(s)
    return out


def _fetch_article_image(url):
    """Second-hop fetch of an article page for an image, when the homepage
    listing didn't include one (e.g. George Mason, Radford). Tries og:image,
    then twitter:image, then falls back to the first in-content <img>.
    """
    try:
        html = _get(url)
    except requests.RequestException:
        return None

    soup = BeautifulSoup(html, "html.parser")

    for attrs in ({"property": "og:image"}, {"name": "twitter:image"}):
        tag = soup.find("meta", attrs=attrs)
        if tag and tag.get("content"):
            return urljoin(url, tag["content"])

    img_el = soup.select_one("article img, main img, .text-content img, .page img")
    if img_el and img_el.get("src"):
        return urljoin(url, img_el["src"])

    return None


def _enrich_missing_images(stories, max_fetches=80):
    """Fill in image_url for stories the homepage listing didn't provide one
    for, by visiting each article page directly. Capped and best-effort --
    a missing image here just means the frontend's placeholder stays."""
    missing = [s for s in stories if not s.get("image_url")]
    for s in missing[:max_fetches]:
        s["image_url"] = _fetch_article_image(s["url"])
        time.sleep(0.3)


SCRAPERS = {
    "VCU": scrape_vcu,
    "Virginia Tech": scrape_vt,
    "UVA": scrape_uva,
    "JMU": scrape_jmu,
    "George Mason": scrape_gmu,
    "William & Mary": scrape_wm,
    "Christopher Newport": scrape_cnu,
    "Longwood": scrape_longwood,
    "Norfolk State": scrape_nsu,
    "Old Dominion": scrape_odu,
    "Radford": scrape_radford,
    "Mary Washington": scrape_umw,
    "UVA Wise": scrape_uvawise,
    "VMI": scrape_vmi,
    "Virginia State": scrape_vsu,
}


def scrape_all(known_images=None):
    """Run every scraper, tolerating individual site failures.

    known_images maps story URL -> image already found on an earlier run, so
    those article pages aren't fetched again.
    """
    all_stories = []
    errors = {}
    for name, fn in SCRAPERS.items():
        try:
            found = fn()
            if not found:
                errors[name] = "returned no stories (page layout may have changed)"
            all_stories.extend(found)
        except Exception as exc:  # noqa: BLE001 -- surface all scrape failures the same way
            errors[name] = str(exc)
        time.sleep(1)  # be polite between institution requests

    for s in all_stories:
        if not s.get("image_url"):
            s["image_url"] = (known_images or {}).get(s["url"])
    _enrich_missing_images(all_stories)
    return all_stories, errors


if __name__ == "__main__":
    stories, errors = scrape_all()
    print(f"Scraped {len(stories)} stories across {len(SCRAPERS)} sites at {datetime.now(timezone.utc).isoformat()}")
    for inst in SCRAPERS:
        count = sum(1 for s in stories if s["institution"] == inst)
        print(f"  {inst}: {count}")
    if errors:
        print("Errors:", errors)
