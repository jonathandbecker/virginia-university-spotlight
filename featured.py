"""Choose the story in the homepage's top spot, giving every school a turn."""
from datetime import datetime, timedelta, timezone

from scraper import SCRAPERS

TURN_HOURS = 12      # matches the twice-a-day site updates
MAX_AGE_DAYS = 30    # a school with nothing this recent is skipped


def _when(story):
    """Publish date, or when we first saw it (UVA lists no dates)."""
    dt = datetime.fromisoformat(story.get("published_at") or story["first_seen_at"])
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def pick_featured(stories, now=None):
    """Return the featured story for the current turn, or None.

    The turn comes from the clock, so rebuilding the page within the same 12
    hours keeps the same school. Within a school, its own featured story (if
    its site marks one) wins, then the newest dated story with a photo. Undated
    stories come last, since an old page can look new the first time we see it.
    """
    now = now or datetime.now(timezone.utc)
    schools = list(SCRAPERS)
    turn = int(now.timestamp() // (TURN_HOURS * 3600))
    cutoff = now - timedelta(days=MAX_AGE_DAYS)
    for step in range(len(schools)):
        school = schools[(turn + step) % len(schools)]
        options = [s for s in stories
                   if s["institution"] == school and s.get("image_url") and _when(s) >= cutoff]
        if options:
            return max(options, key=lambda s: (
                bool(s["is_featured"]), bool(s.get("published_at")), _when(s)))
    return None
