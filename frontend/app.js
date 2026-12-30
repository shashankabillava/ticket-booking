const state = {
  token: localStorage.getItem("cineds_token") || "",
  user: null,
  cities: [],
  theatres: [],
  movies: [],
  showtimes: [],
  selectedCityId: "all",
  selectedTheatreId: "all",
  activeShowtimeId: null,
  showtimeData: null,
  selectedSeats: [],
  previewSeats: [],
  activeHold: null,
  holdTimerId: null,
  authMode: "login",
};

function esc(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function showToast(msg, type = "info") {
  const area = document.getElementById("toastArea");
  const el = document.createElement("div");
  el.className = `toast ${type}`;
  el.textContent = msg;
  area.appendChild(el);
  setTimeout(() => el.remove(), 4800);
}

function updateEngineBadge(mode) {
  if (!mode) return;
  const badge = document.getElementById("engineBadge");
  const txt = document.getElementById("engineBadgeText");
  if (mode === "c_binary") {
    badge.classList.remove("fallback");
    txt.textContent = "C11 Binary Engine";
  } else {
    badge.classList.add("fallback");
    txt.textContent = "Python Fallback (C11 Mirror)";
  }
}

function traceDS(dsKey, message) {
  const card = document.querySelector(`.how-card[data-ds="${dsKey}"]`);
  if (!card) return;
  card.querySelector("span").textContent = message;
  card.classList.remove("pulse");
  void card.offsetWidth;
  card.classList.add("pulse");
}

async function apiFetch(url, options = {}) {
  const headers = { "Content-Type": "application/json", ...(options.headers || {}) };
  if (state.token) {
    headers["Authorization"] = `Bearer ${state.token}`;
  }
  const res = await fetch(url, { ...options, headers });
  const data = await res.json();
  if (data.engine_mode) updateEngineBadge(data.engine_mode);
  if (!res.ok || !data.ok) {
    const err = new Error(data.error || `Request failed (${res.status})`);
    err.data = data;
    err.status = res.status;
    throw err;
  }
  return data;
}

// =========================================================
// Movie Poster SVG Artwork (no external assets)
// =========================================================
function getPosterSVG(code, accent) {
  const glyphs = {
    interstellar: `<circle cx="34" cy="46" r="18" fill="none" stroke="${accent}" stroke-width="2.5"/><ellipse cx="34" cy="46" rx="28" ry="8" fill="none" stroke="#93c5fd" stroke-width="1.5" transform="rotate(-20 34 46)"/><circle cx="34" cy="46" r="5" fill="#fff"/>`,
    dune: `<path d="M6 74 Q24 52 44 64 T64 58 L64 90 L6 90 Z" fill="${accent}" opacity="0.8"/><circle cx="48" cy="28" r="11" fill="#fde68a"/>`,
    spider: `<circle cx="34" cy="48" r="20" fill="none" stroke="${accent}" stroke-width="2"/><path d="M14 48 L54 48 M34 28 L34 68 M20 34 L48 62 M48 34 L20 62" stroke="#fca5a5" stroke-width="1.4"/>`,
    oppenheimer: `<circle cx="34" cy="46" r="16" fill="none" stroke="${accent}" stroke-width="2"/><ellipse cx="34" cy="46" rx="24" ry="9" fill="none" stroke="#6ee7b7" stroke-width="1.3" transform="rotate(35 34 46)"/><ellipse cx="34" cy="46" rx="24" ry="9" fill="none" stroke="#6ee7b7" stroke-width="1.3" transform="rotate(-35 34 46)"/><circle cx="34" cy="46" r="4" fill="${accent}"/>`,
  };
  return `<svg viewBox="0 0 68 96" width="68" height="96" xmlns="http://www.w3.org/2000/svg">
    <defs><linearGradient id="g-${esc(code)}" x1="0" y1="0" x2="1" y2="1"><stop offset="0%" stop-color="#0f172a"/><stop offset="100%" stop-color="#1e293b"/></linearGradient></defs>
    <rect width="68" height="96" fill="url(#g-${esc(code)})"/>
    ${glyphs[code] || glyphs.interstellar}
  </svg>`;
}

// =========================================================
// Auth (Login / Register / Logout)
// =========================================================
function renderAuthHeader() {
  const area = document.getElementById("authHeaderArea");
  const hint = document.getElementById("checkoutAuthHint");
  if (!state.user) {
    area.innerHTML = `<button class="btn btn-primary btn-sm" id="btnOpenAuth">Login / Register</button>`;
    document.getElementById("btnOpenAuth").addEventListener("click", openAuthModal);
    hint.textContent = "Login required to hold seats for payment and apply phone coupons.";
    return;
  }
  const roleTag = state.user.role === "admin" ? `<span class="role-tag">ADMIN</span>` : "";
  const rate = state.user.next_discount_rate || 0;
  const couponTag = rate > 0 ? `<span class="coupon-tag">${Math.round(rate * 100)}% OFF Next</span>` : "";
  area.innerHTML = `
    <div class="user-pill">
      <span>${esc(state.user.name)} (${esc(state.user.phone)})</span>
      ${roleTag}
      ${couponTag}
    </div>
    <button class="btn btn-ghost btn-sm" id="btnLogout">Logout</button>
  `;
  document.getElementById("btnLogout").addEventListener("click", logout);
  hint.textContent = rate > 0
    ? `Hash Map Coupon active: ${Math.round(rate * 100)}% off your next booking!`
    : `Logged in as ${state.user.name}.`;
}

function openAuthModal() {
  document.getElementById("authModal").classList.remove("hidden");
}
function closeAuthModal() {
  document.getElementById("authModal").classList.add("hidden");
}
document.getElementById("btnCloseAuth").addEventListener("click", closeAuthModal);

document.getElementById("tabLoginMode").addEventListener("click", () => {
  state.authMode = "login";
  document.getElementById("tabLoginMode").classList.add("active");
  document.getElementById("tabRegisterMode").classList.remove("active");
  document.getElementById("authNameWrap").classList.add("hidden");
  document.getElementById("authModalTitle").textContent = "Login to CineDS";
  document.getElementById("btnAuthSubmit").textContent = "Login";
});

document.getElementById("tabRegisterMode").addEventListener("click", () => {
  state.authMode = "register";
  document.getElementById("tabRegisterMode").classList.add("active");
  document.getElementById("tabLoginMode").classList.remove("active");
  document.getElementById("authNameWrap").classList.remove("hidden");
  document.getElementById("authModalTitle").textContent = "Register Account";
  document.getElementById("btnAuthSubmit").textContent = "Create Account";
});

document.getElementById("btnAuthSubmit").addEventListener("click", async () => {
  const phone = document.getElementById("authPhone").value.trim();
  const password = document.getElementById("authPassword").value;
  const name = document.getElementById("authName").value.trim();
  try {
    const endpoint = state.authMode === "register" ? "/api/auth/register" : "/api/auth/login";
    const body = state.authMode === "register" ? { phone, name, password } : { phone, password };
    const res = await apiFetch(endpoint, { method: "POST", body: JSON.stringify(body) });
    state.token = res.token;
    state.user = res.user;
    localStorage.setItem("cineds_token", res.token);
    closeAuthModal();
    renderAuthHeader();
    updateSelectedSummary();
    traceDS("hashmap", `Checked phone ${res.user.phone}: ${Math.round((res.user.next_discount_rate || 0) * 100)}% coupon ready.`);
    showToast(`Welcome, ${res.user.name}!`, "success");
    await checkActiveHold();
    await loadSeats();
  } catch (err) {
    showToast(err.message, "error");
  }
});

async function logout() {
  try {
    await apiFetch("/api/auth/logout", { method: "POST", body: "{}" });
  } catch (_) {}
  state.token = "";
  state.user = null;
  state.activeHold = null;
  clearInterval(state.holdTimerId);
  document.getElementById("activeHoldBanner").classList.add("hidden");
  localStorage.removeItem("cineds_token");
  renderAuthHeader();
  updateSelectedSummary();
  showToast("Logged out.", "info");
}

async function restoreSession() {
  if (!state.token) {
    renderAuthHeader();
    return;
  }
  try {
    const res = await apiFetch("/api/auth/me");
    state.user = res.user;
    renderAuthHeader();
    await checkActiveHold();
  } catch (_) {
    state.token = "";
    state.user = null;
    localStorage.removeItem("cineds_token");
    renderAuthHeader();
  }
}

// =========================================================
// Active 2-Minute Hold & Countdown (Server-Enforced)
// =========================================================
async function checkActiveHold() {
  if (!state.user) return;
  try {
    const res = await apiFetch("/api/holds/active");
    if (res.hold) {
      showHoldBanner(res.hold);
    } else {
      document.getElementById("activeHoldBanner").classList.add("hidden");
      state.activeHold = null;
      clearInterval(state.holdTimerId);
      if (res.queued && res.queued.length) {
        traceDS("fifo", `Waiting in FIFO queue for ${res.queued.length} held seat(s).`);
      }
    }
  } catch (_) {}
}

function showHoldBanner(hold) {
  state.activeHold = hold;
  const banner = document.getElementById("activeHoldBanner");
  const text = document.getElementById("holdBannerText");
  const labels = hold.seats.map((s) => s.label).join(", ");
  const discTxt = hold.discount_amount > 0 ? ` (Saved $${hold.discount_amount.toFixed(2)}!)` : "";
  text.textContent = `${labels} · Final $${hold.final_amount.toFixed(2)}${discTxt}`;
  banner.classList.remove("hidden");

  clearInterval(state.holdTimerId);
  const updateTimer = async () => {
    const rem = Math.max(0, hold.expires_at - Math.floor(Date.now() / 1000));
    const mm = String(Math.floor(rem / 60)).padStart(2, "0");
    const ss = String(rem % 60).padStart(2, "0");
    document.getElementById("holdCountdown").textContent = `${mm}:${ss}`;
    if (rem <= 0) {
      clearInterval(state.holdTimerId);
      banner.classList.add("hidden");
      state.activeHold = null;
      showToast("2-minute seat hold expired! Seat released / promoted to next FIFO user.", "error");
      traceDS("fifo", "Hold expired -> popped next user from seat FIFO queue.");
      await loadCatalog();
      await loadSeats();
    }
  };
  updateTimer();
  state.holdTimerId = setInterval(updateTimer, 1000);
}

document.getElementById("btnPayHold").addEventListener("click", async () => {
  if (!state.activeHold) return;
  try {
    const res = await apiFetch("/api/holds/confirm", {
      method: "POST",
      body: JSON.stringify({ hold_id: state.activeHold.id }),
    });
    clearInterval(state.holdTimerId);
    document.getElementById("activeHoldBanner").classList.add("hidden");
    state.activeHold = null;
    state.selectedSeats = [];
    showToast(`Payment successful! Booking #${res.booking_id} confirmed ($${res.total_amount.toFixed(2)}).`, "success");
    traceDS("avl", `Inserted Booking #${res.booking_id} into AVL Tree (O(log B)).`);
    traceDS("hashmap", `Incremented booking count for ${state.user.phone}.`);
    await restoreSession();
    await loadCatalog();
    await loadSeats();
    updateSelectedSummary();
  } catch (err) {
    showToast(err.message, "error");
    await checkActiveHold();
    await loadSeats();
  }
});

document.getElementById("btnFailHold").addEventListener("click", async () => {
  if (!state.activeHold) return;
  try {
    const res = await apiFetch("/api/holds/fail", {
      method: "POST",
      body: JSON.stringify({ hold_id: state.activeHold.id }),
    });
    clearInterval(state.holdTimerId);
    document.getElementById("activeHoldBanner").classList.add("hidden");
    state.activeHold = null;
    if (res.promoted && res.promoted.length) {
      const p = res.promoted[0];
      showToast(`Hold released! FIFO Queue promoted ${p.user_name} to seat ${p.seat}.`, "info");
      traceDS("fifo", `Dequeued ${p.user_name} -> granted 2:00 hold on ${p.seat}.`);
    } else {
      showToast("Payment cancelled; held seats released back to 2D Array.", "info");
    }
    await loadCatalog();
    await loadSeats();
  } catch (err) {
    showToast(err.message, "error");
  }
});

// =========================================================
// Tabs & How It Works Toggle
// =========================================================
document.querySelectorAll(".tab-btn[data-tab]").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".tab-btn[data-tab]").forEach((b) => b.classList.remove("active"));
    document.querySelectorAll(".tab-panel").forEach((p) => p.classList.remove("active"));
    btn.classList.add("active");
    const tab = btn.dataset.tab;
    document.getElementById(`tab-${tab}`).classList.add("active");
    if (tab === "bookings") loadBookings();
    if (tab === "inspector") loadInspector();
  });
});

document.getElementById("btnToggleHow").addEventListener("click", () => {
  document.getElementById("howItWorksPanel").classList.toggle("hidden");
});
document.getElementById("btnCloseHow").addEventListener("click", () => {
  document.getElementById("howItWorksPanel").classList.add("hidden");
});

// =========================================================
// Catalog: City -> Theatre -> Movie -> Showtime + Trie Search
// =========================================================
async function loadCatalog() {
  try {
    const data = await apiFetch("/api/catalog");
    state.cities = data.cities;
    state.theatres = data.theatres;
    state.movies = data.movies;
    state.showtimes = data.showtimes;
    populateCityAndTheatreDropdowns();
    renderMovies();
    populateWaitlistShowtimes();
    if (!state.activeShowtimeId && data.showtimes.length) {
      await selectShowtime(data.showtimes[0].id);
    }
  } catch (err) {
    showToast(err.message, "error");
  }
}

function populateCityAndTheatreDropdowns() {
  const cSel = document.getElementById("citySelect");
  const tSel = document.getElementById("theatreSelect");
  cSel.innerHTML = `<option value="all">All Cities</option>` +
    state.cities.map((c) => `<option value="${c.id}">${esc(c.name)}</option>`).join("");
  cSel.value = state.selectedCityId;

  const filteredTheatres = state.selectedCityId === "all"
    ? state.theatres
    : state.theatres.filter((t) => String(t.city_id) === String(state.selectedCityId));
  tSel.innerHTML = `<option value="all">All Theatres</option>` +
    filteredTheatres.map((t) => `<option value="${t.id}">${esc(t.name)} (${esc(t.city_name)})</option>`).join("");
  if (filteredTheatres.some((t) => String(t.id) === String(state.selectedTheatreId))) {
    tSel.value = state.selectedTheatreId;
  } else {
    state.selectedTheatreId = "all";
    tSel.value = "all";
  }
}

document.getElementById("citySelect").addEventListener("change", (e) => {
  state.selectedCityId = e.target.value;
  state.selectedTheatreId = "all";
  populateCityAndTheatreDropdowns();
  renderMovies();
});

document.getElementById("theatreSelect").addEventListener("change", (e) => {
  state.selectedTheatreId = e.target.value;
  renderMovies();
});

// Trie Search
const searchInput = document.getElementById("trieSearchInput");
const searchDrop = document.getElementById("trieSuggestions");

searchInput.addEventListener("input", async () => {
  const q = searchInput.value.trim();
  if (!q) {
    searchDrop.classList.add("hidden");
    return;
  }
  try {
    const res = await apiFetch(`/api/search?q=${encodeURIComponent(q)}`);
    traceDS("trie", `Prefix "${q}" -> ${res.results.length} matches in O(L + K).`);
    if (!res.results.length) {
      searchDrop.innerHTML = `<div class="trie-item"><span>No matches</span></div>`;
    } else {
      searchDrop.innerHTML = res.results
        .map((r) => `<div class="trie-item" data-kind="${esc(r.kind)}" data-id="${r.ref_id}">
          <span>${esc(r.label)}</span><span class="trie-kind">${esc(r.kind)}</span>
        </div>`)
        .join("");
      searchDrop.querySelectorAll(".trie-item[data-kind]").forEach((el) => {
        el.addEventListener("click", () => {
          const kind = el.dataset.kind;
          const id = Number(el.dataset.id);
          searchDrop.classList.add("hidden");
          searchInput.value = el.querySelector("span").textContent;
          if (kind === "city") {
            state.selectedCityId = String(id);
            state.selectedTheatreId = "all";
            populateCityAndTheatreDropdowns();
            renderMovies();
          } else if (kind === "theatre") {
            const th = state.theatres.find((t) => t.id === id);
            if (th) state.selectedCityId = String(th.city_id);
            state.selectedTheatreId = String(id);
            populateCityAndTheatreDropdowns();
            renderMovies();
          } else if (kind === "movie") {
            const mv = state.movies.find((m) => m.id === id);
            if (mv && mv.showtimes.length) selectShowtime(mv.showtimes[0].id);
          }
        });
      });
    }
    searchDrop.classList.remove("hidden");
  } catch (_) {}
});

document.addEventListener("click", (e) => {
  if (!e.target.closest(".search-wrap")) searchDrop.classList.add("hidden");
});

function renderMovies() {
  const container = document.getElementById("moviesList");
  container.innerHTML = "";
  for (const m of state.movies) {
    const matchingShows = m.showtimes.filter((s) => {
      if (state.selectedCityId !== "all" && String(s.city_id) !== String(state.selectedCityId)) return false;
      if (state.selectedTheatreId !== "all" && String(s.theatre_id) !== String(state.selectedTheatreId)) return false;
      return true;
    });
    if (!matchingShows.length) continue;

    const card = document.createElement("div");
    card.className = "movie-card";
    card.style.borderTop = `3px solid ${m.accent_color}`;

    const pills = matchingShows
      .map((s) => {
        const active = s.id === state.activeShowtimeId ? "active" : "";
        return `<button class="show-pill ${active}" data-sid="${s.id}">
          ${esc(s.theatre_name)} · ${esc(s.start_time)} (${s.available_seats}/${s.total_seats} free)
        </button>`;
      })
      .join("");

    card.innerHTML = `
      <div class="movie-poster">${getPosterSVG(m.poster_code, m.accent_color)}</div>
      <div class="movie-body">
        <h3>${esc(m.title)}</h3>
        <div class="movie-meta">${esc(m.genre)} · ${m.duration_min} min · ${esc(m.rating)}</div>
        <div class="showtime-pills">${pills}</div>
      </div>
    `;
    card.querySelectorAll(".show-pill").forEach((btn) => {
      btn.addEventListener("click", () => selectShowtime(Number(btn.dataset.sid)));
    });
    container.appendChild(card);
  }
}

function populateWaitlistShowtimes() {
  const sel = document.getElementById("waitlistShowtime");
  sel.innerHTML = state.showtimes
    .map((s) => {
      const m = state.movies.find((mv) => mv.id === s.movie_id);
      return `<option value="${s.id}" ${s.id === state.activeShowtimeId ? "selected" : ""}>
        ${esc(m ? m.title : "")} — ${esc(s.theatre_name)} (${esc(s.start_time)}, ${s.available_seats} free)
      </option>`;
    })
    .join("");
}

async function selectShowtime(sid) {
  state.activeShowtimeId = sid;
  state.selectedSeats = [];
  state.previewSeats = [];
  document.getElementById("nearestPreviewBox").classList.add("hidden");
  renderMovies();
  await loadSeats();
  updateSelectedSummary();
}

async function loadSeats() {
  if (!state.activeShowtimeId) return;
  try {
    const data = await apiFetch(`/api/showtimes/${state.activeShowtimeId}/seats`);
    state.showtimeData = data;
    renderSeatGrid();
    traceDS("2d", `Loaded ${data.showtime.rows}×${data.showtime.cols} 2D Array (${data.available_count} free, ${data.held_count} held).`);
  } catch (err) {
    showToast(err.message, "error");
  }
}

function renderSeatGrid() {
  const data = state.showtimeData;
  if (!data) return;
  const st = data.showtime;
  document.getElementById("activeShowTitle").textContent = st.movie_title;
  document.getElementById("activeShowMeta").textContent = `${st.city_name} · ${st.theatre_name} · ${st.screen_name} · ${st.start_time}`;
  document.getElementById("seatStats").innerHTML = `
    <span class="stat-chip">Available: <strong>${data.available_count}</strong>/${data.total_count}</span>
    <span class="stat-chip">Held: <strong>${data.held_count}</strong></span>
    <span class="stat-chip">Sweet Spot: <strong>${esc(data.sweet_spot.label)}</strong></span>
  `;

  const gridEl = document.getElementById("seatGrid");
  gridEl.innerHTML = "";

  const matrix = Array.from({ length: st.rows }, () => Array(st.cols).fill(null));
  for (const s of data.seats) matrix[s.row_idx][s.col_idx] = s;

  let currentTier = "";
  for (let r = 0; r < st.rows; r++) {
    const rowTier = matrix[r][0].tier;
    const rowPrice = matrix[r][0].price;
    if (rowTier !== currentTier) {
      currentTier = rowTier;
      const hdr = document.createElement("div");
      hdr.className = "tier-section-header";
      hdr.textContent = `${rowTier} Tier — $${rowPrice.toFixed(2)} per seat`;
      gridEl.appendChild(hdr);
    }

    const rowDiv = document.createElement("div");
    rowDiv.className = "seat-row";

    const lbl = document.createElement("div");
    lbl.className = "row-label";
    lbl.textContent = String.fromCharCode(65 + r);
    rowDiv.appendChild(lbl);

    for (let c = 0; c < st.cols; c++) {
      const seat = matrix[r][c];
      const btn = document.createElement("button");
      const label = `${String.fromCharCode(65 + r)}${c + 1}`;
      btn.className = `seat-btn tier-${seat.tier}`;
      btn.textContent = label;

      if (r === data.sweet_spot.row && c === data.sweet_spot.col) btn.classList.add("sweet-spot");

      if (seat.status === 1) {
        btn.classList.add("booked");
        btn.disabled = true;
        btn.title = `${label} · Booked`;
      } else if (seat.status === 2) {
        btn.classList.add("held");
        btn.title = `${label} · Held in Payment (${seat.fifo_count} in FIFO queue) — Click to join queue`;
        if (seat.fifo_count > 0) {
          const badge = document.createElement("span");
          badge.className = "fifo-badge";
          badge.textContent = `Q${seat.fifo_count}`;
          btn.appendChild(badge);
        }
        btn.addEventListener("click", () => joinSeatFifoQueue(st.id, r, c, label));
      } else {
        btn.title = `${label} · ${seat.tier} · $${seat.price.toFixed(2)} (Shift+Click for Anchor)`;
        if (state.selectedSeats.some((x) => x.row === r && x.col === c)) btn.classList.add("selected");
        if (state.previewSeats.some((x) => x.row === r && x.col === c)) btn.classList.add("preview");

        btn.addEventListener("click", (e) => {
          if (e.shiftKey) {
            document.getElementById("anchorRow").value = r;
            document.getElementById("anchorCol").value = c;
            showToast(`Anchor set to ${label} (row=${r}, col=${c})`, "info");
            return;
          }
          toggleSeatSelection(r, c, label, seat.tier, seat.price);
        });
      }
      rowDiv.appendChild(btn);
    }
    gridEl.appendChild(rowDiv);
  }
}

async function joinSeatFifoQueue(sid, row, col, label) {
  if (!state.user) {
    openAuthModal();
    showToast("Please login to join a held seat's FIFO queue.", "error");
    return;
  }
  try {
    const res = await apiFetch("/api/holds/queue", {
      method: "POST",
      body: JSON.stringify({ showtime_id: sid, row, col }),
    });
    showToast(`Joined FIFO Queue for seat ${label}! Your position: #${res.position}`, "info");
    traceDS("fifo", `Enqueued ${state.user.name} for ${label} at position #${res.position}.`);
    await loadSeats();
  } catch (err) {
    showToast(err.message, "error");
  }
}

function toggleSeatSelection(row, col, label, tier, price) {
  state.previewSeats = [];
  const idx = state.selectedSeats.findIndex((s) => s.row === row && s.col === col);
  if (idx >= 0) {
    state.selectedSeats.splice(idx, 1);
  } else {
    if (state.selectedSeats.length >= 16) {
      showToast("Maximum 16 seats per booking", "error");
      return;
    }
    state.selectedSeats.push({ row, col, label, tier, price });
  }
  renderSeatGrid();
  updateSelectedSummary();
}

function updateSelectedSummary() {
  const box = document.getElementById("selectedSeatsSummary");
  const couponBox = document.getElementById("couponBreakdown");
  const btn = document.getElementById("btnHoldSelected");

  if (!state.selectedSeats.length) {
    box.className = "selected-summary muted";
    box.textContent = "Click seats on the 2D map or use Smart Nearest-Seat Finder.";
    couponBox.classList.add("hidden");
    btn.disabled = true;
    return;
  }

  const orig = state.selectedSeats.reduce((acc, s) => acc + s.price, 0);
  const labels = state.selectedSeats.map((s) => `${esc(s.label)} ($${s.price.toFixed(2)})`).join(", ");
  box.className = "selected-summary";
  box.innerHTML = `<strong>Selected (${state.selectedSeats.length}):</strong> ${labels}`;

  const rate = state.user ? (state.user.next_discount_rate || 0) : 0;
  const disc = orig * rate;
  const finalAmt = orig - disc;
  couponBox.classList.remove("hidden");
  couponBox.innerHTML = `
    <div>Original Price: <strong>$${orig.toFixed(2)}</strong></div>
    <div>Coupon Discount (${Math.round(rate * 100)}%): <strong>-$${disc.toFixed(2)}</strong></div>
    <div>Final Price: <strong>$${finalAmt.toFixed(2)}</strong></div>
  `;
  btn.disabled = false;
}

// =========================================================
// Hold Seats (Manual & Nearest) -> 2-Minute Payment Flow
// =========================================================
document.getElementById("btnHoldSelected").addEventListener("click", async () => {
  if (!state.user) {
    openAuthModal();
    showToast("Please login first to hold seats for payment.", "error");
    return;
  }
  try {
    const res = await apiFetch("/api/holds", {
      method: "POST",
      body: JSON.stringify({
        showtime_id: state.activeShowtimeId,
        mode: "manual",
        seats: state.selectedSeats.map((s) => ({ row: s.row, col: s.col })),
      }),
    });
    showHoldBanner(res.hold);
    traceDS("fifo", `Created 120s hold #${res.hold.id}; other users can queue in FIFO.`);
    showToast("Seats held for 2 minutes! Complete payment in the top banner.", "success");
    await loadSeats();
  } catch (err) {
    showToast(err.message, "error");
    await loadSeats();
  }
});

function getNearestPayload() {
  return {
    showtime_id: state.activeShowtimeId,
    count: Number(document.getElementById("nearestCount").value || 1),
    anchor_row: Number(document.getElementById("anchorRow").value),
    anchor_col: Number(document.getElementById("anchorCol").value),
    prefer_contiguous: document.getElementById("preferContiguous").checked,
    tier_filter: Number(document.getElementById("nearestTier").value),
  };
}

document.getElementById("btnPreviewNearest").addEventListener("click", async () => {
  try {
    const res = await apiFetch("/api/bookings/nearest/preview", {
      method: "POST",
      body: JSON.stringify(getNearestPayload()),
    });
    state.previewSeats = res.seats;
    state.selectedSeats = res.seats.map((s) => ({ ...s }));
    renderSeatGrid();
    updateSelectedSummary();
    traceDS("heap", `Min-Heap evaluated ${res.heap_candidates} candidates (${res.used_contiguous ? "contiguous" : "individual"}).`);

    const box = document.getElementById("nearestPreviewBox");
    box.classList.remove("hidden");
    const list = res.seats.map((s) => `${esc(s.label)} (d=${s.distance})`).join(", ");
    box.innerHTML = `
      <strong>${res.used_contiguous ? "Contiguous Block Found" : "Nearest Individual Seats"}</strong><br/>
      Seats: ${list}<br/>
      Original: <strong>$${res.total_price.toFixed(2)}</strong>
      ${res.discount_amount > 0 ? `<br/>After ${Math.round(res.discount_rate * 100)}% Coupon: <strong>$${res.final_price.toFixed(2)}</strong>` : ""}
    `;
  } catch (err) {
    showToast(err.message, "error");
  }
});

document.getElementById("btnBookNearest").addEventListener("click", async () => {
  if (!state.user) {
    openAuthModal();
    showToast("Please login first to hold nearest seats.", "error");
    return;
  }
  try {
    const res = await apiFetch("/api/holds", {
      method: "POST",
      body: JSON.stringify({ ...getNearestPayload(), mode: "nearest" }),
    });
    showHoldBanner(res.hold);
    traceDS("heap", `Min-Heap allocated & held ${res.hold.seats.map((s) => s.label).join(", ")} for 2m.`);
    showToast("Nearest seats held for 2 minutes! Click Pay Now in top banner.", "success");
    await loadSeats();
  } catch (err) {
    showToast(err.message, "error");
  }
});

// =========================================================
// Group Finder (Segment Tree)
// =========================================================
document.getElementById("btnFindGroup").addEventListener("click", async () => {
  const n = Number(document.getElementById("groupSizeInput").value || 2);
  const wrap = document.getElementById("groupResultsWrap");
  try {
    const res = await apiFetch(`/api/group-finder?seats=${n}`);
    traceDS("segtree", `Queried N=${n} adjacent seats (overall max=${res.overall_max}): ${res.matches.length} showtimes.`);
    if (!res.matches.length) {
      wrap.innerHTML = `<p class="muted">No showtime currently has ${n} adjacent available seats (max available: ${res.overall_max}).</p>`;
      return;
    }
    wrap.innerHTML = `
      <table>
        <thead><tr><th>Movie</th><th>City &amp; Theatre</th><th>Showtime</th><th>Max Adjacent</th><th>Action</th></tr></thead>
        <tbody>
          ${res.matches
            .map(
              (s) => `<tr>
                <td><strong>${esc(s.movie_title)}</strong></td>
                <td>${esc(s.city_name)} · ${esc(s.theatre_name)}</td>
                <td>${esc(s.start_time)} (${esc(s.screen_name)})</td>
                <td><strong>${s.max_contiguous}</strong> seats</td>
                <td><button class="btn btn-primary btn-sm btn-pick-show" data-sid="${s.id}">Select Showtime</button></td>
              </tr>`
            )
            .join("")}
        </tbody>
      </table>
    `;
    wrap.querySelectorAll(".btn-pick-show").forEach((b) => {
      b.addEventListener("click", () => {
        document.querySelector('.tab-btn[data-tab="book"]').click();
        selectShowtime(Number(b.dataset.sid));
      });
    });
  } catch (err) {
    showToast(err.message, "error");
  }
});

// =========================================================
// Bookings & Cancellation (AVL Tree + RBAC)
// =========================================================
async function loadBookings(singleId = null) {
  const wrap = document.getElementById("bookingsTableWrap");
  if (!state.user) {
    wrap.innerHTML = `<p class="muted">Please login to view your bookings (or login as Admin 9999999999 to view all).</p>`;
    return;
  }
  try {
    let rows = [];
    if (singleId) {
      const data = await apiFetch(`/api/bookings/${singleId}`);
      rows = [data.booking];
      traceDS("avl", `AVL Search for #${singleId} in O(log B).`);
    } else {
      const data = await apiFetch("/api/bookings");
      rows = data.bookings;
    }
    if (!rows.length) {
      wrap.innerHTML = `<p class="muted">No bookings found for your account.</p>`;
      return;
    }
    wrap.innerHTML = `
      <table>
        <thead>
          <tr><th>ID</th><th>Customer</th><th>Movie &amp; Theatre</th><th>Seats</th><th>Pricing</th><th>Status</th><th>Action</th></tr>
        </thead>
        <tbody>
          ${rows
            .map((b) => {
              const seats = b.seats.map((s) => esc(s.label)).join(", ");
              const badge = b.status === "CONFIRMED" ? "badge-confirmed" : "badge-cancelled";
              const disc = b.discount_amount > 0 ? `<br/><span class="muted small">Orig $${b.original_amount.toFixed(2)} · -${Math.round(b.discount_rate * 100)}%</span>` : "";
              const btn = b.status === "CONFIRMED"
                ? `<button class="btn btn-danger btn-sm btn-cancel" data-bid="${b.booking_id}">Cancel</button>`
                : `<span class="muted small">—</span>`;
              return `<tr>
                <td><strong>#${b.booking_id}</strong></td>
                <td>${esc(b.customer_name)}<br/><span class="muted small">${esc(b.customer_phone)}</span></td>
                <td>${esc(b.movie_title)}<br/><span class="muted small">${esc(b.theatre_name)} · ${esc(b.start_time)}</span></td>
                <td>${seats}</td>
                <td><strong>$${Number(b.total_amount).toFixed(2)}</strong>${disc}</td>
                <td><span class="badge ${badge}">${esc(b.status)}</span></td>
                <td>${btn}</td>
              </tr>`;
            })
            .join("")}
        </tbody>
      </table>
    `;
    wrap.querySelectorAll(".btn-cancel").forEach((btn) => {
      btn.addEventListener("click", () => cancelBooking(Number(btn.dataset.bid)));
    });
  } catch (err) {
    wrap.innerHTML = `<p class="muted">${esc(err.message)}</p>`;
  }
}

async function cancelBooking(bookingId) {
  try {
    const res = await apiFetch("/api/bookings/cancel", {
      method: "POST",
      body: JSON.stringify({ booking_id: bookingId, auto_promote_waitlist: true }),
    });
    traceDS("avl", `Deleted #${bookingId} from AVL Tree (height ${res.avl_height_before} → ${res.avl_height_after}).`);
    let msg = `Cancelled #${bookingId}.`;
    if (res.promoted_booking) {
      msg += ` Waitlist PQ promoted ${res.promoted_booking.customer_name} (#${res.promoted_booking.booking_id})!`;
      traceDS("waitlist", `Promoted ${res.promoted_booking.customer_name} without touching held seats.`);
    }
    showToast(msg, "success");
    await loadBookings();
    await loadCatalog();
    await loadSeats();
  } catch (err) {
    showToast(err.message, "error");
  }
}

document.getElementById("btnSearchBooking").addEventListener("click", () => {
  const val = Number(document.getElementById("searchBookingId").value);
  if (!val) return showToast("Enter a valid Booking ID", "error");
  loadBookings(val);
});
document.getElementById("btnRefreshBookings").addEventListener("click", () => {
  document.getElementById("searchBookingId").value = "";
  loadBookings();
});

// =========================================================
// Waitlist & DS Inspector
// =========================================================
document.getElementById("btnJoinWaitlist").addEventListener("click", async () => {
  if (!state.user) {
    openAuthModal();
    return showToast("Please login to join the waitlist.", "error");
  }
  const sid = Number(document.getElementById("waitlistShowtime").value);
  const seats_requested = Number(document.getElementById("wlSeats").value);
  const priority = Number(document.getElementById("wlPriority").value);
  try {
    const res = await apiFetch("/api/waitlist", {
      method: "POST",
      body: JSON.stringify({ showtime_id: sid, seats_requested, priority }),
    });
    traceDS("waitlist", `Pushed ${state.user.name} (P${priority}, ${seats_requested} seats) into Waitlist PQ.`);
    showToast(`Added to Waitlist Priority Queue (Entry #${res.waitlist_id})`, "success");
    await loadInspector();
  } catch (err) {
    showToast(err.message, "error");
  }
});

async function loadInspector() {
  const sid = state.activeShowtimeId || 1;
  const wrap = document.getElementById("dsInspectorContent");
  try {
    const res = await apiFetch(`/api/ds-inspector/${sid}`);
    const heapItems = res.heap.top_nearest
      .map((n) => `<li><strong>${esc(n.label)}</strong> (r=${n.row}, c=${n.col}) — dist ${n.distance}</li>`)
      .join("");
    const avlItems = res.avl.inorder
      .map((n) => `<li><strong>#${n.booking_id}</strong> ${esc(n.customer)} (${n.seat_count} seats, h=${n.height}, bf=${n.bf})</li>`)
      .join("");
    const wlItems = res.waitlist.ordered
      .map((w) => `<li><strong>P${w.priority}</strong> · ${esc(w.customer)} (${w.seats_requested} seats)</li>`)
      .join("");
    const fifoItems = (res.fifo_queues || [])
      .map((f) => `<li>Seat <strong>${String.fromCharCode(65 + f.row_idx)}${f.col_idx + 1}</strong>: ${esc(f.user_name)}</li>`)
      .join("");

    wrap.innerHTML = `
      <div class="ds-box">
        <h4>1. 2D Array (SeatGrid)</h4>
        <p>Size: <strong>${res.grid.rows} × ${res.grid.cols}</strong> (${res.grid.total} cells)</p>
        <p>Available: <strong>${res.grid.available}</strong> · Held: <strong>${res.held_count || 0}</strong></p>
        <p>Sweet Spot: <strong>(${res.grid.sweet_row}, ${res.grid.sweet_col})</strong></p>
      </div>
      <div class="ds-box">
        <h4>2. Min-Heap Priority Queue</h4>
        <p>Candidates: <strong>${res.heap.size}</strong></p>
        <ol class="ds-list">${heapItems || "<li>No seats available</li>"}</ol>
      </div>
      <div class="ds-box">
        <h4>3. AVL Tree (Bookings)</h4>
        <p>Nodes: <strong>${res.avl.node_count}</strong> · Height: <strong>${res.avl.height}</strong> · BF: <strong>${res.avl.balance_factor}</strong></p>
        <ul class="ds-list">${avlItems || "<li>Tree empty</li>"}</ul>
      </div>
      <div class="ds-box">
        <h4>4. Waitlist Priority Queue</h4>
        <p>Waiting: <strong>${res.waitlist.size}</strong></p>
        <ol class="ds-list">${wlItems || "<li>Queue empty</li>"}</ol>
      </div>
      <div class="ds-box">
        <h4>5. Per-Seat FIFO Queues</h4>
        <p>Waiting for Held Seats: <strong>${(res.fifo_queues || []).length}</strong></p>
        <ol class="ds-list">${fifoItems || "<li>No queued users</li>"}</ol>
      </div>
    `;
  } catch (err) {
    wrap.innerHTML = `<p class="muted">${esc(err.message)}</p>`;
  }
}

document.getElementById("btnRefreshInspector").addEventListener("click", loadInspector);

// Boot
(async function init() {
  await restoreSession();
  await loadCatalog();
})();
