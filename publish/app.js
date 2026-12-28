const state = { institution: null, category: null, q: "" };

const els = {
  institutionSelect: document.getElementById("institution-select"),
  categoryFilters: document.getElementById("category-filters"),
  searchInput: document.getElementById("search-input"),
  featuredSection: document.getElementById("featured-section"),
  storyGrid: document.getElementById("story-grid"),
  resultCount: document.getElementById("result-count"),
  emptyState: document.getElementById("empty-state"),
  loadMoreBtn: document.getElementById("load-more-btn"),
  siteMeta: document.getElementById("site-meta"),
};

const PAGE_SIZE = 9;

const instClass = (inst) => "inst-" + inst.replace(/[^a-zA-Z0-9]+/g, "-").replace(/(^-|-$)/g, "");

const INSTITUTION_COLORS = {
  VCU: "8b2332",
  "Virginia Tech": "861f41",
  UVA: "232d4b",
  JMU: "450084",
  "George Mason": "006633",
  "William & Mary": "916f41",
  "Christopher Newport": "1b3a8c",
  Longwood: "2a7fba",
  "Norfolk State": "1e8f5a",
  "Old Dominion": "5b7fa6",
  Radford: "d4472b",
  "Mary Washington": "4a6fa5",
  "UVA Wise": "e57200",
  VMI: "b0302a",
  "Virginia State": "f08a00",
};

function placeholderImage(inst) {
  const c = INSTITUTION_COLORS[inst] || "56565c";
  const label = inst.replace(/&/g, "&amp;");
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="400" height="240"><rect width="100%" height="100%" fill="#${c}"/><text x="50%" y="50%" font-family="sans-serif" font-size="20" fill="white" text-anchor="middle" dominant-baseline="middle">${label}</text></svg>`;
  return `data:image/svg+xml,${encodeURIComponent(svg)}`;
}

function formatDate(iso) {
  if (!iso) return "";
  const d = new Date(iso);
  return isNaN(d) ? "" : d.toLocaleDateString("en-US", { month: "short", day: "numeric", timeZone: "UTC" });
}

function escapeHTML(str) {
  const div = document.createElement("div");
  div.textContent = str || "";
  return div.innerHTML;
}

function escapeAttr(str) {
  return escapeHTML(str).replace(/"/g, "&quot;").replace(/'/g, "&#39;");
}

function truncate(str, n) {
  return str.length > n ? str.slice(0, n - 1).trimEnd() + "…" : str;
}

// The photo is layered over a colored tile with the school's name, so the tile
// shows if the photo can't load (e.g. VCU's photos on VCU's own network, where
// browsers block public sites from reaching the campus-internal address).
function mediaStyle(story) {
  const tile = `url('${placeholderImage(story.institution)}')`;
  if (!story.image_url) return `background-image:${tile}`;
  const photo = story.image_url.replace(/'/g, "%27").replace(/"/g, "%22").replace(/&/g, "&amp;");
  return `background-image:url('${photo}'),${tile}`;
}

function storyCardHTML(story) {
  const date = formatDate(story.published_at);
  return `
    <a class="story-card" href="${escapeAttr(story.url)}" target="_blank" rel="noopener">
      <div class="story-media" style="${mediaStyle(story)}"></div>
      <div class="story-body">
        <h3>${escapeHTML(story.title)}</h3>
        ${story.summary ? `<p class="dek">${escapeHTML(truncate(story.summary, 130))}</p>` : ""}
        <div class="tag-row">
          <span class="byline"><span class="inst-dot ${instClass(story.institution)}"></span>${escapeHTML(story.institution)}${date ? " · " + date : ""}</span>
          <span class="category-pill">${escapeHTML(story.category)}</span>
        </div>
      </div>
    </a>`;
}

function featuredEyebrow(story) {
  if (state.q) return `Best match · ${story.institution}`;
  if (state.category && state.institution) return `Top ${state.category} story · ${state.institution}`;
  if (state.category) return `Top story · ${state.category}`;
  if (state.institution) return `Featured · ${state.institution}`;
  return `Featured · ${story.institution}`;
}

function featuredHTML(story) {
  if (!story) return "";
  const date = formatDate(story.published_at);
  return `
    <a class="featured-card" href="${escapeAttr(story.url)}" target="_blank" rel="noopener">
      <div class="featured-media" style="${mediaStyle(story)}"></div>
      <div class="featured-body">
        <span class="eyebrow">${escapeHTML(featuredEyebrow(story))}</span>
        <h2>${escapeHTML(story.title)}</h2>
        ${story.summary ? `<p class="dek">${escapeHTML(story.summary)}</p>` : ""}
        <span class="byline"><span class="inst-dot ${instClass(story.institution)}"></span>${escapeHTML(story.category)}${date ? " · " + date : ""}</span>
      </div>
    </a>`;
}

function chip(label, active, onClick) {
  const btn = document.createElement("button");
  btn.className = "chip" + (active ? " active" : "");
  btn.textContent = label;
  btn.addEventListener("click", onClick);
  return btn;
}

/* ---- search: the same rules as search.py; keep the two in step ---- */

const STOP = new Set(SNAPSHOT_META.search_stopwords);
const ALIASES = SNAPSHOT_META.search_aliases;

function normalize(text) {
  return (text || "").toLowerCase().replace(/\u2019/g, "'")
    .normalize("NFD").replace(/\p{M}/gu, "")
    .replace(/'s\b/g, "").replace(/'/g, "")
    .replace(/[^a-z0-9]+/g, " ").trim();
}

function storyWords(text) {
  let padded = ` ${normalize(text)} `;
  for (const [phrase, short] of ALIASES) {
    const keep = short === "uvawise" ? "wise" : phrase;
    if (padded.includes(` ${phrase} `)) padded = padded.replaceAll(` ${phrase} `, ` ${keep} ${short} `);
  }
  return padded.split(" ").filter(Boolean);
}

function queryWords(query) {
  let padded = ` ${normalize(query)} `;
  for (const [phrase, short] of ALIASES) padded = padded.replaceAll(` ${phrase} `, ` ${short} `);
  const words = padded.split(" ").filter(Boolean);
  const useful = words.filter((w) => !STOP.has(w));
  return useful.length ? useful : words;
}

function stem(word) {
  if (word.length > 6 && word.endsWith("ing")) word = word.slice(0, -3);
  else if (word.length > 4 && word.endsWith("ies")) word = word.slice(0, -3) + "y";
  else if (word.length > 3 && word.endsWith("s") && !word.endsWith("ss")) word = word.slice(0, -1);
  return word.length > 4 && word.endsWith("e") ? word.slice(0, -1) : word;
}

// Short words must match whole ("art" is not "article"); longer ones may be
// the beginning of a word, which also keeps results steady while typing.
function hit(wanted, words) {
  const root = stem(wanted);
  return words.some((w) => stem(w) === root || (wanted.length >= 4 && w.startsWith(wanted)));
}

const SEARCH_INDEX = new Map(SNAPSHOT_STORIES.map((s) => {
  const title = storyWords(s.title);
  const summary = storyWords(s.summary);
  return [s.url, {
    fields: [[4, title], [3, storyWords(s.institution)], [2, summary],
      [1, (s.search_words || "").split(" ").filter(Boolean)]],
    near: ` ${title.join(" ")} | ${summary.join(" ")} `,
  }];
}));

// Stories matching every query word, best first; ties keep their order.
function rank(stories, query) {
  const wanted = queryWords(query);
  if (!wanted.length) return stories;
  const phrase = ` ${wanted.join(" ")} `;
  const scored = [];
  for (const s of stories) {
    const { fields, near } = SEARCH_INDEX.get(s.url);
    let total = wanted.length > 1 && near.includes(phrase) ? 3 : 0;
    const all = wanted.every((w) => {
      const best = fields.find(([, words]) => hit(w, words));
      if (best) total += best[0];
      return !!best;
    });
    if (all) scored.push([total, s]);
  }
  return scored.sort((a, b) => b[0] - a[0]).map(([, s]) => s);
}

/* ---- client-side equivalents of the backend queries ---- */

// SNAPSHOT_STORIES is already sorted by the backend's recency order
// (dated stories first, newest first; undated stories last).
function matching() {
  const list = SNAPSHOT_STORIES.filter((s) =>
    (!state.institution || s.institution === state.institution) &&
    (!state.category || s.category === state.category));
  return state.q ? rank(list, state.q) : list;
}

// Homepage: the school whose turn it is (chosen in featured.py). One school
// selected: that school's own featured story. Topic: the newest. Search: the best.
function pickFeatured(list) {
  if (!state.institution && !state.category && !state.q) {
    const turn = list.find((s) => s.url === SNAPSHOT_META.featured_url);
    if (turn) return turn;
  }
  const flagged = state.institution && !state.q ? list.filter((s) => s.is_featured) : [];
  if (flagged.length) {
    return flagged.reduce((a, b) => (b.scraped_at > a.scraped_at ? b : a));
  }
  return list[0] || null;
}

let currentList = [];
let gridOffset = 0;

function renderMeta() {
  els.institutionSelect.innerHTML = '<option value="">All schools</option>';
  SNAPSHOT_META.institutions.forEach((inst) => {
    const opt = document.createElement("option");
    opt.value = inst;
    opt.textContent = inst;
    els.institutionSelect.appendChild(opt);
  });
  els.institutionSelect.value = state.institution || "";

  els.categoryFilters.querySelectorAll(".chip").forEach((c) => c.remove());
  els.categoryFilters.appendChild(chip("All", state.category === null, () => { state.category = null; renderMeta(); refresh(); }));
  SNAPSHOT_META.all_categories.forEach((cat) => {
    els.categoryFilters.appendChild(chip(cat, state.category === cat, () => { state.category = cat; renderMeta(); refresh(); }));
  });

  els.siteMeta.innerHTML = `${SNAPSHOT_META.total_stories} stories<br>Last updated: ${new Date(SNAPSHOT_TIME).toLocaleString("en-US", { dateStyle: "medium", timeStyle: "short" })}`;
}

function showMore(reset) {
  if (reset) {
    gridOffset = 0;
    els.storyGrid.innerHTML = "";
  }
  const page = currentList.slice(gridOffset, gridOffset + PAGE_SIZE);
  els.storyGrid.insertAdjacentHTML("beforeend", page.map(storyCardHTML).join(""));
  gridOffset += page.length;

  const shown = els.storyGrid.children.length;
  els.resultCount.textContent = `Showing ${shown} ${shown === 1 ? "story" : "stories"}`;
  els.emptyState.hidden = shown !== 0 || !!featured;
  els.loadMoreBtn.hidden = gridOffset >= currentList.length;
}

let featured = null;
function refresh() {
  document.getElementById("grid-heading").textContent = state.q ? "More matches" : "Latest stories";
  const list = matching();
  featured = pickFeatured(list);
  els.featuredSection.innerHTML = featuredHTML(featured);
  currentList = featured ? list.filter((s) => s.url !== featured.url) : list;
  showMore(true);
}

els.loadMoreBtn.addEventListener("click", () => showMore(false));

els.institutionSelect.addEventListener("change", (e) => {
  state.institution = e.target.value || null;
  refresh();
});

let searchDebounce;
els.searchInput.addEventListener("input", (e) => {
  clearTimeout(searchDebounce);
  searchDebounce = setTimeout(() => {
    state.q = e.target.value.trim();
    refresh();
  }, 250);
});

renderMeta();
refresh();
