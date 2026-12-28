import os
import secrets
import sqlite3
from datetime import datetime, timezone

from featured import pick_featured
from search import rank

DB_PATH = os.path.join(os.path.dirname(__file__), "data", "news.db")

SCHEMA = """
CREATE TABLE IF NOT EXISTS stories (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    institution TEXT NOT NULL,
    title TEXT NOT NULL,
    url TEXT NOT NULL UNIQUE,
    summary TEXT DEFAULT '',
    image_url TEXT,
    category TEXT NOT NULL,
    raw_date TEXT DEFAULT '',
    published_at TEXT,
    is_featured INTEGER NOT NULL DEFAULT 0,
    first_seen_at TEXT NOT NULL,
    scraped_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_stories_institution ON stories(institution);
CREATE INDEX IF NOT EXISTS idx_stories_category ON stories(category);

CREATE TABLE IF NOT EXISTS subscribers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    email TEXT NOT NULL UNIQUE,
    unsubscribe_token TEXT NOT NULL UNIQUE,
    subscribed_at TEXT NOT NULL,
    unsubscribed_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_subscribers_token ON subscribers(unsubscribe_token);
"""

# Dated stories sort by their real publish date, most recent first. Stories
# with no parseable date (e.g. every UVA story, or VCU's non-featured list
# items) sort after all dated ones, by when we first saw them -- treating
# "we don't know when this ran" as "just published" would be dishonest and
# would bury genuinely recent, dated stories from other schools.
ORDER_BY_RECENCY = "ORDER BY (published_at IS NULL), published_at DESC, first_seen_at DESC"


def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = get_conn()
    conn.executescript(SCHEMA)
    columns = {row[1] for row in conn.execute("PRAGMA table_info(stories)").fetchall()}
    if "published_at" not in columns:
        conn.execute("ALTER TABLE stories ADD COLUMN published_at TEXT")
    if "search_words" not in columns:
        conn.execute("ALTER TABLE stories ADD COLUMN search_words TEXT")
    conn.commit()
    conn.close()


def upsert_stories(stories):
    """Insert new stories / refresh existing ones by URL. Returns (new, updated) counts."""
    now = datetime.now(timezone.utc).isoformat()
    conn = get_conn()
    new_count = 0
    updated_count = 0

    # A fresh scrape's featured pick (if any) should replace the old one.
    featured_institutions = {s["institution"] for s in stories if s.get("is_featured")}
    for inst in featured_institutions:
        conn.execute("UPDATE stories SET is_featured = 0 WHERE institution = ?", (inst,))

    for s in stories:
        existing = conn.execute("SELECT id FROM stories WHERE url = ?", (s["url"],)).fetchone()
        if existing:
            conn.execute(
                """UPDATE stories SET title=?, summary=?, image_url=?, category=?,
                   raw_date=?, published_at=?, is_featured=?, scraped_at=? WHERE url=?""",
                (s["title"], s.get("summary", ""), s.get("image_url"), s["category"],
                 s.get("raw_date", ""), s.get("published_at"),
                 int(bool(s.get("is_featured"))), now, s["url"]),
            )
            updated_count += 1
        else:
            conn.execute(
                """INSERT INTO stories
                   (institution, title, url, summary, image_url, category, raw_date,
                    published_at, is_featured, first_seen_at, scraped_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (s["institution"], s["title"], s["url"], s.get("summary", ""),
                 s.get("image_url"), s["category"], s.get("raw_date", ""),
                 s.get("published_at"), int(bool(s.get("is_featured"))), now, now),
            )
            new_count += 1
    conn.commit()
    conn.close()
    return new_count, updated_count


def stories_without_search_words():
    conn = get_conn()
    rows = conn.execute("SELECT url, institution, search_words FROM stories WHERE search_words IS NULL").fetchall()
    conn.close()
    return [dict(r) for r in rows]


def save_search_words(stories):
    conn = get_conn()
    conn.executemany("UPDATE stories SET search_words = ? WHERE url = ?",
                     [(s["search_words"], s["url"]) for s in stories if s["search_words"] is not None])
    conn.commit()
    conn.close()


def query_stories(institution=None, category=None, q=None, exclude_url=None, limit=100, offset=0):
    conn = get_conn()
    clauses = []
    params = []
    if institution:
        clauses.append("institution = ?")
        params.append(institution)
    if category:
        clauses.append("category = ?")
        params.append(category)
    if exclude_url:
        clauses.append("url != ?")
        params.append(exclude_url)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = conn.execute(f"SELECT * FROM stories {where} {ORDER_BY_RECENCY}", params).fetchall()
    conn.close()
    stories = [dict(r) for r in rows]
    if q:
        stories = rank(stories, q)
    return stories[offset:offset + limit]


def get_featured(institution=None, category=None, q=None):
    """Pick a featured story honoring the current filters.

    With no filters, schools take turns (see featured.py). With one school
    selected, prefer the story that school itself features. For a topic, use
    the newest story; for a search, the best match.
    """
    if q:
        return next(iter(query_stories(institution, category, q, limit=1)), None)
    conn = get_conn()
    clauses = []
    params = []
    if institution:
        clauses.append("institution = ?")
        params.append(institution)
    if category:
        clauses.append("category = ?")
        params.append(category)
    filter_sql = " AND ".join(clauses)

    if not clauses:
        turn = pick_featured([dict(r) for r in conn.execute("SELECT * FROM stories")])
        if turn:
            conn.close()
            return turn

    featured_where = "is_featured = 1" + (f" AND {filter_sql}" if filter_sql else "")
    row = conn.execute(
        f"SELECT * FROM stories WHERE {featured_where} ORDER BY scraped_at DESC LIMIT 1", params
    ).fetchone()

    if not row or not institution:
        fallback_where = f"WHERE {filter_sql}" if filter_sql else ""
        row = conn.execute(
            f"SELECT * FROM stories {fallback_where} {ORDER_BY_RECENCY} LIMIT 1", params
        ).fetchone()

    conn.close()
    return dict(row) if row else None


def get_meta():
    conn = get_conn()
    institutions = [r[0] for r in conn.execute(
        "SELECT DISTINCT institution FROM stories ORDER BY institution"
    ).fetchall()]
    categories = [r[0] for r in conn.execute(
        "SELECT DISTINCT category FROM stories ORDER BY category"
    ).fetchall()]
    total = conn.execute("SELECT COUNT(*) FROM stories").fetchone()[0]
    last_scraped = conn.execute("SELECT MAX(scraped_at) FROM stories").fetchone()[0]
    conn.close()
    return {
        "institutions": institutions,
        "categories": categories,
        "total_stories": total,
        "last_scraped_at": last_scraped,
    }


def add_subscriber(email):
    """Add an email to the weekly-digest list (idempotent: re-subscribing an
    already-active email, or one that previously unsubscribed, both just
    succeed rather than erroring)."""
    now = datetime.now(timezone.utc).isoformat()
    conn = get_conn()
    existing = conn.execute(
        "SELECT id, unsubscribed_at FROM subscribers WHERE email = ?", (email,)
    ).fetchone()

    if existing:
        if existing["unsubscribed_at"]:
            conn.execute(
                "UPDATE subscribers SET unsubscribed_at = NULL, subscribed_at = ? WHERE id = ?",
                (now, existing["id"]),
            )
            conn.commit()
    else:
        conn.execute(
            "INSERT INTO subscribers (email, unsubscribe_token, subscribed_at) VALUES (?, ?, ?)",
            (email, secrets.token_urlsafe(24), now),
        )
        conn.commit()

    conn.close()


def unsubscribe(token):
    """Deactivate a subscriber by their unsubscribe token. Returns their
    email on success, or None if the token doesn't match anyone."""
    conn = get_conn()
    row = conn.execute(
        "SELECT id, email FROM subscribers WHERE unsubscribe_token = ?", (token,)
    ).fetchone()
    if not row:
        conn.close()
        return None
    conn.execute(
        "UPDATE subscribers SET unsubscribed_at = ? WHERE id = ?",
        (datetime.now(timezone.utc).isoformat(), row["id"]),
    )
    conn.commit()
    conn.close()
    return row["email"]


def count_active_subscribers():
    conn = get_conn()
    count = conn.execute(
        "SELECT COUNT(*) FROM subscribers WHERE unsubscribed_at IS NULL"
    ).fetchone()[0]
    conn.close()
    return count
