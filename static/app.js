const state = {
  institution: null,
  category: null,
  q: "",
};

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
  subscribeForm: document.getElementById("subscribe-form"),
  subscribeEmail: document.getElementById("subscribe-email"),
  subscribeMessage: document.getElementById("subscribe-message"),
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
  // Double-quoted SVG attrs matter here: encodeURIComponent leaves single
  // quotes unescaped, which would collide with the url('...') wrapper below
  // and truncate the background-image value. Escape "&" too (e.g. "William
  // & Mary") since it's raw XML text content, not just a URL component.
  const label = inst.replace(/&/g, "&amp;");
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="400" height="240"><rect width="100%" height="100%" fill="#${c}"/><text x="50%" y="50%" font-family="sans-serif" font-size="20" fill="white" text-anchor="middle" dominant-baseline="middle">${label}</text></svg>`;
  return `data:image/svg+xml,${encodeURIComponent(svg)}`;
}

function formatDate(iso) {
  if (!iso) return "";
  const d = new Date(iso);
  // Dates with no time-of-day (most sites) parse to midnight UTC; format in
  // UTC too, or local-timezone browsers west of Greenwich show the day before.
  return isNaN(d) ? "" : d.toLocaleDateString("en-US", { month: "short", day: "numeric", timeZone: "UTC" });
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
    <a class="story-card" href="${story.url}" target="_blank" rel="noopener">
      <div class="story-media" style="${mediaStyle(story)}"></div>
      <div class="story-body">
        <h3>${escapeHTML(story.title)}</h3>
        ${story.summary ? `<p class="dek">${escapeHTML(truncate(story.summary, 130))}</p>` : ""}
        <div class="tag-row">
          <span class="byline"><span class="inst-dot ${instClass(story.institution)}"></span>${story.institution}${date ? " · " + date : ""}</span>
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
    <a class="featured-card" href="${story.url}" target="_blank" rel="noopener">
      <div class="featured-media" style="${mediaStyle(story)}"></div>
      <div class="featured-body">
        <span class="eyebrow">${featuredEyebrow(story)}</span>
        <h2>${escapeHTML(story.title)}</h2>
        ${story.summary ? `<p class="dek">${escapeHTML(story.summary)}</p>` : ""}
        <span class="byline"><span class="inst-dot ${instClass(story.institution)}"></span>${story.category}${date ? " · " + date : ""}</span>
      </div>
    </a>`;
}

function escapeHTML(str) {
  const div = document.createElement("div");
  div.textContent = str || "";
  return div.innerHTML;
}

function truncate(str, n) {
  return str.length > n ? str.slice(0, n - 1).trimEnd() + "…" : str;
}

function chip(label, active, onClick) {
  const btn = document.createElement("button");
  btn.className = "chip" + (active ? " active" : "");
  btn.textContent = label;
  btn.addEventListener("click", onClick);
  return btn;
}

async function loadMeta() {
  const [meta, subscriberInfo] = await Promise.all([
    fetch("/api/meta").then((r) => r.json()),
    fetch("/api/subscribers/count").then((r) => r.json()),
  ]);

  els.institutionSelect.querySelectorAll("option:not([value=''])").forEach((o) => o.remove());
  meta.institutions.forEach((inst) => {
    const opt = document.createElement("option");
    opt.value = inst;
    opt.textContent = inst;
    els.institutionSelect.appendChild(opt);
  });
  els.institutionSelect.value = state.institution || "";

  els.categoryFilters.querySelectorAll(".chip").forEach((c) => c.remove());
  els.categoryFilters.appendChild(
    chip("All", state.category === null, () => { state.category = null; render(); })
  );
  meta.all_categories.forEach((cat) => {
    els.categoryFilters.appendChild(
      chip(cat, state.category === cat, () => { state.category = cat; render(); })
    );
  });

  const when = meta.last_scraped_at
    ? new Date(meta.last_scraped_at).toLocaleString()
    : "never";
  els.siteMeta.innerHTML = `
    ${meta.total_stories} stories tracked${subscriberInfo.count > 0 ? ` · ${subscriberInfo.count} subscribed` : ""}<br>
    Last refreshed: ${when}<br>
    <button id="refresh-btn">Refresh now</button>`;
  document.getElementById("refresh-btn").addEventListener("click", async (e) => {
    e.target.disabled = true;
    e.target.textContent = "Refreshing…";
    await fetch("/api/refresh", { method: "POST" });
    await loadMeta();
    await refreshResults();
  });
}

function filterParams() {
  const params = new URLSearchParams();
  if (state.institution) params.set("institution", state.institution);
  if (state.category) params.set("category", state.category);
  if (state.q) params.set("q", state.q);
  return params;
}

let currentFeaturedUrl = null;
let gridOffset = 0;

async function loadFeatured() {
  document.getElementById("grid-heading").textContent = state.q ? "More matches" : "Latest stories";
  const res = await fetch(`/api/stories/featured?${filterParams().toString()}`);
  const story = await res.json();
  currentFeaturedUrl = story ? story.url : null;
  els.featuredSection.innerHTML = featuredHTML(story);
}

// reset=true (filters/search/refresh changed): replace the grid from page 1.
// reset=false ("See more" clicked): fetch the next page and append it.
async function loadStories(reset = true) {
  if (reset) gridOffset = 0;

  const params = filterParams();
  if (currentFeaturedUrl) params.set("exclude_url", currentFeaturedUrl);
  params.set("limit", PAGE_SIZE);
  params.set("offset", gridOffset);

  const res = await fetch(`/api/stories?${params.toString()}`);
  const stories = await res.json();

  els.storyGrid.insertAdjacentHTML(reset ? "afterbegin" : "beforeend", stories.map(storyCardHTML).join(""));
  if (reset) {
    [...els.storyGrid.children].slice(stories.length).forEach((el) => el.remove());
  }
  gridOffset += stories.length;

  const shown = els.storyGrid.children.length;
  els.resultCount.textContent = `Showing ${shown} ${shown === 1 ? "story" : "stories"}`;
  els.emptyState.hidden = shown !== 0 || !!currentFeaturedUrl;
  els.loadMoreBtn.hidden = stories.length < PAGE_SIZE;
}

// The grid excludes whatever story the featured section is currently
// showing, so featured must load first every time filters change.
async function refreshResults() {
  await loadFeatured();
  await loadStories(true);
}

els.loadMoreBtn.addEventListener("click", async () => {
  els.loadMoreBtn.disabled = true;
  els.loadMoreBtn.textContent = "Loading…";
  await loadStories(false);
  els.loadMoreBtn.disabled = false;
  els.loadMoreBtn.textContent = "See more stories";
});

function render() {
  loadMeta();
  refreshResults();
}

els.institutionSelect.addEventListener("change", (e) => {
  state.institution = e.target.value || null;
  refreshResults();
});

let searchDebounce;
els.searchInput.addEventListener("input", (e) => {
  clearTimeout(searchDebounce);
  searchDebounce = setTimeout(() => {
    state.q = e.target.value.trim();
    refreshResults();
  }, 250);
});

els.subscribeForm.addEventListener("submit", async (e) => {
  e.preventDefault();
  const submitBtn = els.subscribeForm.querySelector("button");
  const email = els.subscribeEmail.value.trim();

  submitBtn.disabled = true;
  try {
    const res = await fetch("/api/subscribe", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ email }),
    });
    const data = await res.json();
    els.subscribeMessage.className = res.ok ? "subscribe-message success" : "subscribe-message error";
    els.subscribeMessage.textContent = res.ok
      ? "You're subscribed — look out for the first weekly email."
      : data.error || "Something went wrong. Try again.";
    if (res.ok) {
      els.subscribeForm.reset();
      loadMeta();
    }
  } catch (err) {
    els.subscribeMessage.className = "subscribe-message error";
    els.subscribeMessage.textContent = "Something went wrong. Try again.";
  }
  els.subscribeMessage.hidden = false;
  submitBtn.disabled = false;
});

loadMeta();
refreshResults();
