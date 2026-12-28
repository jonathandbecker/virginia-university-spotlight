# Virginia University Spotlight (prototype)

Collects stories from the news sites of **all 15 public four-year
universities in Virginia** — VCU, Virginia Tech, UVA, UVA Wise, JMU, George
Mason, William & Mary, Old Dominion, Christopher Newport, Longwood, Norfolk
State, Radford, Mary Washington, VMI, and Virginia State — into one
browsable, filterable feed with a featured story on the homepage. Built as a
proof of concept for showing the good things happening across the
institutions. (The project folder keeps its original name,
`higher-ed-news-hub`.) Visitor-facing text says "stories", not "news".

## How it works

- `scraper.py` fetches each institution's news homepage and extracts title,
  link, image, a short excerpt already provided on that site's homepage
  (never full article text), and a topic label, which gets mapped onto a
  shared taxonomy (Academics, Research, Student Life, Athletics,
  Health & Medicine, Arts & Culture, Community & Service, Around Campus).
- `db.py` stores stories in a local SQLite file (`data/news.db`), keyed by
  URL so re-scraping updates existing stories instead of duplicating them.
- `app.py` is a small Flask app that serves the frontend and a JSON API
  (`/api/stories`, `/api/stories/featured`, `/api/meta`, `/api/refresh`). It
  scrapes once on startup if the database is empty, then re-scrapes
  automatically every 30 minutes in a background thread.
- `static/` is a plain HTML/CSS/JS frontend: a hero featured story, chip
  filters for school and topic, a search box, and a responsive card grid.
  Every card links back to the original article on the source site.

## Running it

```bash
cd higher-ed-news-hub
python -m venv venv
venv\Scripts\activate        # (macOS/Linux: source venv/bin/activate)
pip install -r requirements.txt
python app.py
```

Then open http://127.0.0.1:5050. Use the "Refresh now" button in the footer
to trigger an on-demand re-scrape.

## Adding another institution

Add a `scrape_<school>()` function to `scraper.py` that returns a list of
dicts with `institution`, `title`, `url`, `summary`, `image_url`, `category`
(pass raw category text + title through `categorize()`), `raw_date`, and
`is_featured`, then register it in the `SCRAPERS` dict.

### What the 15 schools taught us about reuse

Each institution needed its own hand-written selectors — there's no single
scraper that fits all of them — but the *degree* of custom work varies by
platform:

- **WordPress** (William & Mary, Mary Washington, VMI): William & Mary is
  scraped from its theme markup, but Mary Washington and VMI both expose the
  standard WordPress REST API (`/wp-json/wp/v2/posts?_embed=1`), which hands
  back title, link, excerpt, GMT publish date, categories and featured image
  as JSON. `scraper._scrape_wp_rest()` is a generic adapter for that, so each
  new WordPress school is a one-line function. Check for `/wp-json/` first.
- **Drupal with default Views markup** (UVA's simple list, George Mason):
  both emit the same auto-generated `views-field-title` /
  `views-field-field-*` class pattern for plain list components, even though
  their bespoke "featured story" sections are fully custom per site. A
  generic "Drupal Views list" adapter could cover the list portion of many
  Drupal-based .edu sites.
- **Drupal teasers** (UVA Wise, Old Dominion): each uses its own Drupal
  theme classes, so they don't share selectors, but both are clean,
  semantic markup with `<time datetime>` or a dateline — quick to write.
- **Hand-built/custom themes** (VCU, Virginia Tech's AEM theme, JMU's
  Cascade CMS template, Christopher Newport, Longwood, Norfolk State, Radford's Tailwind pages,
  Virginia State): no meaningful reuse between these — each is genuinely
  one-off.

So a "write once, scrape many" adapter paid off for the WordPress REST sites
(2 of 15 so far), not as a general solution. Scaling further means budgeting
roughly one custom scraper per institution, with occasional lucky reuse when
two schools share a CMS and theme conventions. The nine schools added to
reach full public four-year coverage took one pass each; none needed a
headless browser.

Per-site notes worth knowing:

- **Christopher Newport** puts the publish date in the URL
  (`/news/2026/12/15-slug/`), so dates are parsed from the path. Its homepage
  also lists podcast cards that link to Spotify; those are skipped.
- **Longwood** has only a handful of stories on `/news/`, so the scraper
  reads the `/news/news/` and `/news/features/` listing pages instead.
- **Norfolk State** embeds a very long archive (hundreds of items, newest
  first) in its `/news` page; the scraper keeps only the 20 most recent.
- **Radford** and **UVA Wise** list stories without (or with few) images, so
  they depend on the second-hop image fetch below.

## Notes on scraping etiquette

- Each site's `robots.txt` was checked before scraping (including the nine
  added for full public four-year coverage); none disallow the pages or REST
  endpoints the scraper reads. The scraper identifies itself with a generic
  `User-Agent` (no personal contact details) and pauses briefly between
  institutions.
- Many Virginia sites (CNU, NSU, ODU, Radford, Mary Washington, UVA Wise,
  VMI, Virginia State) serve an incomplete TLS certificate chain, which
  browsers silently repair but Python's bundled CA list rejects. The scraper
  uses the `truststore` package so Python verifies against the operating
  system's certificate store instead. Certificate verification stays on.
- Only homepage metadata (title, short excerpt already shown on the
  homepage, thumbnail, link) is stored — no full article text is copied or
  republished, and every card links back to the original source.
- Categorization is a simple keyword heuristic on top of whatever category
  label each site already provides on its homepage; it's a good-enough
  prototype signal, not a substitute for real editorial tagging.

## Date handling

Every scraper tries to fill in `published_at` (ISO8601), parsed from
whatever date signal that school's homepage gives us — a `<time
datetime="...">` attribute where available (William & Mary, Old Dominion, Norfolk State; more
reliable, includes real time-of-day), otherwise free text like "Aug. 11,
2026" run through `dateutil`. `db.py`'s `ORDER_BY_RECENCY` sorts dated
stories by that real publish date, most recent first, and only *then* lists
undated stories (by when we first scraped them). Undated stories deliberately
sort last rather than falling back to "now" — treating "we don't know when
this ran" as "just published" would bury genuinely recent, dated stories
from other schools under stale ones that merely lack a homepage date.
UVA exposes no date at all on its homepage cards, so every UVA story is
currently in that undated tail; the rest are dated most of the time (VCU
only dates its single featured-slot story, not its list items).

## Image handling

Most homepage listings include a thumbnail, but some don't: George
Mason's "Latest News & Stories" list, Radford's list, and parts of Christopher Newport's and UVA Wise's pages are
title/date/summary only, no image. For any story that comes back from its
`scrape_*()` function with no `image_url`, `scraper._enrich_missing_images()`
does a second-hop fetch of that story's own article page and pulls
`og:image` (falling back to `twitter:image`, then the first in-content
`<img>` if neither meta tag exists, which some smaller sites' article pages
hit). This runs once per
`scrape_all()`, capped at 80 fetches, with a short delay between requests.
It adds a handful of seconds to a full scrape but means those cards show
a real photo instead of the frontend's generated color-block placeholder.

That placeholder itself had a real bug worth knowing about if you touch
`placeholderImage()` in `app.js`: it builds a data-URI SVG and
`encodeURIComponent` does *not* escape single quotes, so single-quoted SVG
attributes collided with the single quotes wrapping `url('...')` in CSS and
silently truncated the image. Fixed by double-quoting the SVG attributes
(which *do* get escaped) and separately escaping `&` in institution names
for valid SVG/XML text content (e.g. "William & Mary").

## Email subscription

Signup, storage, and unsubscribe are wired up; actual weekly sending is not
-- that's intentionally deferred until there's a real transactional email
service and a hosting plan behind it, since sending bulk email from wherever
this happens to be running would land in spam and isn't CAN-SPAM compliant
without a proper sender setup.

- `db.py`'s `subscribers` table stores `email`, a per-subscriber
  `unsubscribe_token` (generated with `secrets.token_urlsafe`), and
  `subscribed_at` / `unsubscribed_at` timestamps. `add_subscriber()` is
  idempotent -- subscribing an already-active or previously-unsubscribed
  email just succeeds rather than erroring, so the form never has to reveal
  whether an address is already on the list.
- `POST /api/subscribe` validates the email against a basic regex (not
  RFC-perfect, just enough to reject obvious garbage) and stores it.
- `GET /unsubscribe?token=...` deactivates a subscriber and renders a small
  standalone confirmation page (styled with the site's own `styles.css`,
  not part of the single-page app) -- this is the link a future weekly
  email would include, and it already works even though nothing sends that
  email yet.
- `GET /api/subscribers/count` powers the small "N subscribed" counter in
  the footer (hidden while the count is zero), so there's a way to see signups without opening the SQLite
  file directly.

**Next step, whenever hosting/email-service is picked:** a function that
composes a digest (e.g. the current week's featured + top stories per
category) and calls whatever the chosen provider's send API is, triggered
by a scheduled job alongside the existing background refresh thread. Nothing
about the current design should need to change for that -- it just needs
somewhere to plug in.

## Known limitations (it's a prototype)

- Topics come from each school's own label when it has one, then from keywords in
  the title and summary (`_TOPIC_RULES` in `scraper.py`), so some are mis-tagged.
- Some sites omit a charset in their `Content-Type` header,
  which makes `requests` default to ISO-8859-1 and mangle curly
  quotes/dashes. `scraper._get()` now sniffs the real encoding instead of
  trusting the declared one.
- The scraper depends on each site's current HTML structure — any of these
  15 sites redesigning its homepage will break the corresponding
  `scrape_*()` function until it's updated.
- No per-story summary is available from George Mason's or Virginia Tech's
  homepage list sections (images are now backfilled via the second-hop
  fetch described above, but a homepage listing without a summary means
  those cards just show title + institution + category, no dek text).
- UVA's homepage exposes no publish date at all, so its stories always sort
  after every dated story from the other fourteen schools.

## Featured story rotation

`featured.py` gives each of the 15 schools a 12-hour turn in the homepage's
top spot, so a full cycle takes seven and a half days. A school with no story
and photo from the last 30 days is skipped. With a topic or search active, the
newest match is featured instead; with one school selected, that school's own
featured story is, if its site marks one (only VCU's does).

## Search

`search.py` visits each article page once and saves the words it repeats
(`search_words`: an alphabetical list, never the article's text). A search must
match every word typed, in the headline, school, summary or that list, and
headline matches rank first. `ALIASES` treats different names for one thing as
the same ("AI" and "artificial intelligence", "UVA" and "University of
Virginia"); add more there. `publish/app.js` repeats the matching rules in
JavaScript, so change both together.

## Publishing the self-updating public site

`publish/build_site.py` scrapes every school, merges the results into
`publish/stories.json`, and writes one self-contained page to
`publish/site/index.html`. `.github/workflows/update-site.yml` runs it twice a
day on GitHub's computers and publishes the page with GitHub Pages.

- To update by hand: on GitHub, Actions > Update site > Run workflow.
- To change the schedule: edit the `cron` line in the workflow (times are UTC).
- If a school returns nothing, its saved stories stay up and the run shows a
  warning naming that school, which usually means its page was redesigned. If
  fewer than 8 schools work, the run fails and the live site is left as it was.
- The job runs on Windows because of the incomplete certificate chains
  described above, which Linux can't repair.
- The public page has no email signup, since there's no server behind it.
  `data/` (which can hold subscriber emails) is in `.gitignore` and must never
  be uploaded.
