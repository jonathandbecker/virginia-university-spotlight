"""Search: which words describe a story, and which stories match a query.

Headlines alone miss a lot, so each article page is visited once and the words
it uses repeatedly are saved with the story as `search_words`. That is an
alphabetical word list, not article text.

publish/app.js repeats normalize/tokens/rank in JavaScript for the public page;
keep the two in step. ALIASES and STOPWORDS are passed to it by build_site.py.
"""
import re
import time
import unicodedata
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

from bs4 import BeautifulSoup

from scraper import _get

MAX_WORDS = 60
MAX_FETCHES_PER_SCHOOL = 60
PAUSE_SECONDS = 0.5  # between pages of the same site

# Different ways of writing one thing -> a single search word. Checked in
# order, so longer names come before shorter ones they contain.
ALIASES = [
    ("artificial intelligence", "ai"), ("a i", "ai"),
    ("university of virginia college at wise", "uvawise"), ("uva wise", "uvawise"),
    ("university of virginia", "uva"), ("u va", "uva"),
    ("virginia commonwealth university", "vcu"), ("virginia commonwealth", "vcu"),
    ("virginia tech", "vt"), ("james madison university", "jmu"), ("james madison", "jmu"),
    ("george mason university", "gmu"), ("george mason", "gmu"),
    ("college of william and mary", "wm"), ("william and mary", "wm"),
    ("william mary", "wm"), ("w m", "wm"),
    ("christopher newport university", "cnu"), ("christopher newport", "cnu"),
    ("norfolk state university", "nsu"), ("norfolk state", "nsu"),
    ("old dominion university", "odu"), ("old dominion", "odu"),
    ("university of mary washington", "umw"), ("mary washington", "umw"),
    ("virginia military institute", "vmi"),
    ("virginia state university", "vsu"), ("virginia state", "vsu"),
]

STOPWORDS = """a about above after again all also am an and any are as at be because been
before being both but by can could did do does each for from further get had has have he her
here him his how i if in into is it its just like many may me more most much my new no not of
on one only or other our out over own said say says she should so some such than that the their
them then there these they this those through to too two under until up us very was we well were
what when where which while who why will with would you your""".split()
_STOP = set(STOPWORDS)


def normalize(text):
    """Lowercase, no accents or punctuation, single-spaced."""
    text = unicodedata.normalize("NFD", (text or "").lower().replace("\u2019", "'"))
    text = "".join(c for c in text if not unicodedata.combining(c))
    text = re.sub(r"'s\b", "", text).replace("'", "")
    return re.sub(r"[^a-z0-9]+", " ", text).strip()


def story_words(text):
    """Every word in the text, plus the short form of any alias it contains."""
    padded = f" {normalize(text)} "
    for phrase, short in ALIASES:
        if f" {phrase} " in padded:
            # Keep the original words too, except that "UVA Wise" isn't "UVA".
            keep = "wise" if short == "uvawise" else phrase
            padded = padded.replace(f" {phrase} ", f" {keep} {short} ")
    return padded.split()


def query_words(query):
    """The words a story must match. Aliases are replaced by their short form."""
    padded = f" {normalize(query)} "
    for phrase, short in ALIASES:
        padded = padded.replace(f" {phrase} ", f" {short} ")
    words = padded.split()
    return [w for w in words if w not in _STOP] or words


def stem(word):
    """Trim common endings so nurse, nurses and nursing count as the same word."""
    if len(word) > 6 and word.endswith("ing"):
        word = word[:-3]
    elif len(word) > 4 and word.endswith("ies"):
        word = word[:-3] + "y"
    elif len(word) > 3 and word.endswith("s") and not word.endswith("ss"):
        word = word[:-1]
    return word[:-1] if len(word) > 4 and word.endswith("e") else word


def _hit(wanted, words):
    # Short words must match whole ("art" is not "article"); longer ones may be
    # the beginning of a word, which also keeps results steady while typing.
    return any(stem(w) == stem(wanted) or (len(wanted) >= 4 and w.startswith(wanted))
               for w in words)


def rank(stories, query):
    """Stories matching every query word, best first; ties keep their order."""
    wanted = query_words(query)
    if not wanted:
        return list(stories)
    phrase = f" {' '.join(wanted)} "
    scored = []
    for s in stories:
        fields = ((4, set(story_words(s["title"]))), (3, set(story_words(s["institution"]))),
                  (2, set(story_words(s.get("summary")))), (1, set((s.get("search_words") or "").split())))
        points = [max((n for n, words in fields if _hit(w, words)), default=0) for w in wanted]
        if all(points):
            near = f" {' '.join(story_words(s['title']))} | {' '.join(story_words(s.get('summary')))} "
            bonus = 3 if len(wanted) > 1 and phrase in near else 0  # exact phrase
            scored.append((sum(points) + bonus, s))
    return [s for _, s in sorted(scored, key=lambda pair: -pair[0])]


def words_from_page(html):
    """Main words of an article: its description, plus words it repeats."""
    soup = BeautifulSoup(html, "html.parser")
    tag = soup.find("meta", property="og:description") or soup.find("meta", attrs={"name": "description"})
    description = set(story_words(tag.get("content", "") if tag else ""))
    for junk in soup.select("nav, header, footer, aside, script, style, a p"):
        junk.decompose()
    articles = soup.select("article")  # several usually means teaser boxes
    body = (articles[0] if len(articles) == 1 else None) or soup.select_one("main") or soup.body or soup
    paragraphs = dict.fromkeys(p.get_text(" ", strip=True) for p in body.find_all("p"))
    counts = Counter(w for p in paragraphs for w in story_words(p))
    useful = lambda w: w not in _STOP and len(w) > 1 and not w.isdigit()  # noqa: E731
    repeated = [w for w, n in counts.most_common() if n >= 2 and useful(w)][:MAX_WORDS]
    return " ".join(sorted(set(repeated) | {w for w in description if useful(w)}))


def add_search_words(stories):
    """Fill in `search_words` where missing. Schools run side by side, with a
    pause between pages of one site. Failures are left to retry next time."""
    by_school = {}
    for s in stories:
        if s.get("search_words") is None:
            by_school.setdefault(s["institution"], []).append(s)

    def one_school(todo):
        failed = 0
        for s in todo[:MAX_FETCHES_PER_SCHOOL]:
            try:
                s["search_words"] = words_from_page(_get(s["url"]))
            except Exception:  # noqa: BLE001 -- the story is still searchable by headline
                failed += 1
            time.sleep(PAUSE_SECONDS)
        return failed

    if not by_school:
        return 0
    with ThreadPoolExecutor(8) as pool:
        return sum(pool.map(one_school, by_school.values()))
