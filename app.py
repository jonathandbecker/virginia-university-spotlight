import html
import re
import threading
import time

from flask import Flask, jsonify, request, send_from_directory

import db
from scraper import scrape_all, CATEGORIES
from search import add_search_words

REFRESH_INTERVAL_SECONDS = 30 * 60  # re-scrape every 30 minutes
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

app = Flask(__name__, static_folder="static", static_url_path="")

_refresh_lock = threading.Lock()
_last_refresh_errors = {}


def refresh_now():
    global _last_refresh_errors
    with _refresh_lock:
        stories, errors = scrape_all()
        new_count, updated_count = db.upsert_stories(stories)
        _last_refresh_errors = errors
        unread = db.stories_without_search_words()
        add_search_words(unread)
        db.save_search_words(unread)
        return {"scraped": len(stories), "new": new_count, "updated": updated_count, "errors": errors}


def _background_refresh_loop():
    while True:
        time.sleep(REFRESH_INTERVAL_SECONDS)
        try:
            refresh_now()
        except Exception as exc:  # noqa: BLE001 -- keep the loop alive no matter what
            print("Background refresh failed:", exc)


@app.get("/")
def index():
    return send_from_directory(app.static_folder, "index.html")


@app.get("/api/stories")
def api_stories():
    institution = request.args.get("institution") or None
    category = request.args.get("category") or None
    q = request.args.get("q") or None
    exclude_url = request.args.get("exclude_url") or None
    limit = min(int(request.args.get("limit", 60)), 200)
    offset = int(request.args.get("offset", 0))
    stories = db.query_stories(
        institution=institution, category=category, q=q,
        exclude_url=exclude_url, limit=limit, offset=offset,
    )
    return jsonify(stories)


@app.get("/api/stories/featured")
def api_featured():
    institution = request.args.get("institution") or None
    category = request.args.get("category") or None
    q = request.args.get("q") or None
    return jsonify(db.get_featured(institution=institution, category=category, q=q))


@app.get("/api/meta")
def api_meta():
    meta = db.get_meta()
    meta["all_categories"] = CATEGORIES
    meta["refresh_errors"] = _last_refresh_errors
    return jsonify(meta)


@app.post("/api/refresh")
def api_refresh():
    result = refresh_now()
    return jsonify(result)


@app.post("/api/subscribe")
def api_subscribe():
    data = request.get_json(silent=True) or {}
    email = (data.get("email") or "").strip().lower()
    if not EMAIL_RE.match(email):
        return jsonify({"error": "Enter a valid email address."}), 400
    db.add_subscriber(email)
    return jsonify({"ok": True})


@app.get("/api/subscribers/count")
def api_subscriber_count():
    return jsonify({"count": db.count_active_subscribers()})


_UNSUBSCRIBE_PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Unsubscribed - Virginia University Spotlight</title>
<link rel="stylesheet" href="/styles.css">
</head><body>
<main class="wrap" style="max-width:560px;padding-top:80px;text-align:center;font-family:system-ui,sans-serif;">
  <h1 style="font-family:Georgia,serif;">Virginia University Spotlight</h1>
  <p style="font-size:16px;color:var(--ink-soft);">{message}</p>
  <p><a href="/">Back to the site</a></p>
</main>
</body></html>"""


@app.get("/unsubscribe")
def unsubscribe_page():
    token = request.args.get("token", "")
    email = db.unsubscribe(token) if token else None
    if email:
        message = f"{html.escape(email)} has been unsubscribed. You won't receive any more weekly emails."
    else:
        message = "That unsubscribe link is invalid or has already been used."
    return _UNSUBSCRIBE_PAGE.format(message=message)


if __name__ == "__main__":
    db.init_db()
    if db.get_meta()["total_stories"] == 0:
        print("No stories in database yet -- running initial scrape...")
        print(refresh_now())

    t = threading.Thread(target=_background_refresh_loop, daemon=True)
    t.start()

    app.run(host="127.0.0.1", port=5050, debug=True, use_reloader=False)
