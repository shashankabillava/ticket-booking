const state = {
  movies: [],
  activeShowtimeId: null,
  showtimeData: null,
  selectedSeats: [], // [{row, col, label, tier, price}]
  previewSeats: [],  // [{row, col, label, distance, tier, price}]
};

function showToast(msg, type = "info") {
  const area = document.getElementById("toastArea");
  const el = document.createElement("div");
  el.className = `toast ${type}`;
  el.textContent = msg;
  area.appendChild(el);
  setTimeout(() => {
    el.remove();
  }, 4500);
}

async function apiFetch(url, options = {}) {
  const res = await fetch(url, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  const data = await res.json();
  if (!res.ok || !data.ok) {
    throw new Error(data.error || `Request failed (${res.status})`);
  }
  return data;
}

function updateEngineBadge(mode) {
  const el = document.getElementById("engineBadgeText");
  if (!mode) return;
  el.textContent = mode === "c_binary" ? "C11 Binary Engine" : "C11 DS Engine (Mirror)";
}

// =========================================================
// Tab Navigation
// =========================================================
document.querySelectorAll(".tab-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".tab-btn").forEach((b) => b.classList.remove("active"));
    document.querySelectorAll(".tab-panel").forEach((p) => p.classList.remove("active"));
    btn.classList.add("active");
    const tab = btn.dataset.tab;
    document.getElementById(`tab-${tab}`).classList.add("active");
    if (tab === "bookings") loadBookings();
    if (tab === "inspector") loadInspector();
  });
});

// =========================================================
// Movies & Showtimes
// =========================================================
async function loadMovies() {
  try {
    const data = await apiFetch("/api/movies");
    state.movies = data.movies;
    renderMovies();
    populateWaitlistShowtimes();
    if (!state.activeShowtimeId && data.movies.length && data.movies[0].showtimes.length) {
      await selectShowtime(data.movies[0].showtimes[0].id);
    }
  } catch (err) {
    showToast(err.message, "error");
  }
}

function renderMovies() {
  const container = document.getElementById("moviesList");
  container.innerHTML = "";
  for (const m of state.movies) {
    const card = document.createElement("div");
    card.className = "movie-card";
    card.style.borderTop = `3px solid ${m.accent_color}`;

    const pills = m.showtimes
      .map((s) => {
        const active = s.id === state.activeShowtimeId ? "active" : "";
        return `<button class="show-pill ${active}" data-sid="${s.id}">
          ${s.start_time} · ${s.available_seats}/${s.total_seats} free
        </button>`;
      })
      .join("");

    card.innerHTML = `
      <h3>${m.title}</h3>
      <div class="movie-meta">${m.genre} · ${m.duration_min} min · ${m.rating}</div>
      <div class="showtime-pills">${pills}</div>
    `;
    card.querySelectorAll(".show-pill").forEach((btn) => {
      btn.addEventListener("click", () => selectShowtime(Number(btn.dataset.sid)));
    });
    container.appendChild(card);
  }
}

function populateWaitlistShowtimes() {
  const sel = document.getElementById("waitlistShowtime");
  sel.innerHTML = "";
  for (const m of state.movies) {
    for (const s of m.showtimes) {
      const opt = document.createElement("option");
      opt.value = s.id;
      opt.textContent = `${m.title} — ${s.start_time} (${s.available_seats} free)`;
      if (s.id === state.activeShowtimeId) opt.selected = true;
      sel.appendChild(opt);
    }
  }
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
  } catch (err) {
    showToast(err.message, "error");
  }
}

function renderSeatGrid() {
  const data = state.showtimeData;
  if (!data) return;
  const st = data.showtime;
  document.getElementById("activeShowTitle").textContent = `${st.movie_title}`;
  document.getElementById("activeShowMeta").textContent = `${st.screen_name} · ${st.start_time} · Base $${st.base_price.toFixed(2)}`;
  document.getElementById("seatStats").innerHTML = `
    <span class="stat-chip">Available: <strong>${data.available_count}</strong>/${data.total_count}</span>
    <span class="stat-chip">Sweet Spot: <strong>${data.sweet_spot.label}</strong></span>
  `;

  const gridEl = document.getElementById("seatGrid");
  gridEl.innerHTML = "";

  const matrix = Array.from({ length: st.rows }, () => Array(st.cols).fill(null));
  for (const s of data.seats) {
    matrix[s.row_idx][s.col_idx] = s;
  }

  for (let r = 0; r < st.rows; r++) {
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
      btn.title = `${label} · ${seat.tier} · $${seat.price.toFixed(2)} (Shift+Click to set Nearest Anchor)`;

      const isSweet = r === data.sweet_spot.row && c === data.sweet_spot.col;
      if (isSweet) btn.classList.add("sweet-spot");

      if (seat.status === 1) {
        btn.classList.add("booked");
        btn.disabled = true;
      } else {
        const isSel = state.selectedSeats.some((x) => x.row === r && x.col === c);
        const isPrev = state.previewSeats.some((x) => x.row === r && x.col === c);
        if (isSel) btn.classList.add("selected");
        if (isPrev) btn.classList.add("preview");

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
  const btn = document.getElementById("btnConfirmManual");
  if (!state.selectedSeats.length) {
    box.className = "selected-summary muted";
    box.textContent = "Click seats on the 2D map or use Smart Nearest-Seat Finder.";
    btn.disabled = true;
    return;
  }
  const total = state.selectedSeats.reduce((acc, s) => acc + s.price, 0);
  const labels = state.selectedSeats.map((s) => `${s.label} ($${s.price.toFixed(2)})`).join(", ");
  box.className = "selected-summary";
  box.innerHTML = `<strong>Selected (${state.selectedSeats.length}):</strong> ${labels}<br><strong>Total:</strong> $${total.toFixed(2)}`;
  btn.disabled = false;
}

// =========================================================
// Manual Booking
// =========================================================
document.getElementById("btnConfirmManual").addEventListener("click", async () => {
  const name = document.getElementById("customerName").value.trim();
  const email = document.getElementById("customerEmail").value.trim();
  if (!name) {
    showToast("Please enter customer name", "error");
    return;
  }
  try {
    const res = await apiFetch("/api/bookings", {
      method: "POST",
      body: JSON.stringify({
        showtime_id: state.activeShowtimeId,
        customer_name: name,
        customer_email: email,
        seats: state.selectedSeats.map((s) => ({ row: s.row, col: s.col })),
      }),
    });
    updateEngineBadge(res.engine_mode);
    showToast(`Booking #${res.booking_id} confirmed! ($${res.total_amount.toFixed(2)})`, "success");
    state.selectedSeats = [];
    updateSelectedSummary();
    await loadMovies();
    await loadSeats();
  } catch (err) {
    showToast(err.message, "error");
    await loadSeats();
  }
});

// =========================================================
// Smart Nearest-Seat Finder (Min-Heap Priority Queue)
// =========================================================
function getNearestPayload(includeCustomer = false) {
  const payload = {
    showtime_id: state.activeShowtimeId,
    count: Number(document.getElementById("nearestCount").value || 1),
    anchor_row: Number(document.getElementById("anchorRow").value),
    anchor_col: Number(document.getElementById("anchorCol").value),
    prefer_contiguous: document.getElementById("preferContiguous").checked,
    tier_filter: Number(document.getElementById("nearestTier").value),
  };
  if (includeCustomer) {
    payload.customer_name = document.getElementById("customerName").value.trim();
    payload.customer_email = document.getElementById("customerEmail").value.trim();
  }
  return payload;
}

document.getElementById("btnPreviewNearest").addEventListener("click", async () => {
  try {
    const res = await apiFetch("/api/bookings/nearest/preview", {
      method: "POST",
      body: JSON.stringify(getNearestPayload(false)),
    });
    updateEngineBadge(res.engine_mode);
    state.previewSeats = res.seats;
    state.selectedSeats = res.seats.map((s) => ({ ...s }));
    renderSeatGrid();
    updateSelectedSummary();

    const box = document.getElementById("nearestPreviewBox");
    box.classList.remove("hidden");
    const list = res.seats.map((s) => `${s.label} (d=${s.distance})`).join(", ");
    box.innerHTML = `
      <strong>${res.used_contiguous ? "Contiguous Block Found" : "Nearest Individual Seats"}</strong>
      (Heap candidates: ${res.heap_candidates})<br/>
      Seats: ${list}<br/>
      Total: <strong>$${res.total_price.toFixed(2)}</strong>
    `;
  } catch (err) {
    showToast(err.message, "error");
  }
});

document.getElementById("btnBookNearest").addEventListener("click", async () => {
  const name = document.getElementById("customerName").value.trim();
  if (!name) {
    showToast("Enter your Full Name in Checkout first", "error");
    document.getElementById("customerName").focus();
    return;
  }
  try {
    const res = await apiFetch("/api/bookings/nearest", {
      method: "POST",
      body: JSON.stringify(getNearestPayload(true)),
    });
    updateEngineBadge(res.engine_mode);
    const labels = res.seats.map((s) => s.label).join(", ");
    showToast(`Auto-booked #${res.booking_id}: ${labels} ($${res.total_amount.toFixed(2)})`, "success");
    state.previewSeats = [];
    state.selectedSeats = [];
    document.getElementById("nearestPreviewBox").classList.add("hidden");
    updateSelectedSummary();
    await loadMovies();
    await loadSeats();
  } catch (err) {
    showToast(err.message, "error");
  }
});

// =========================================================
// Bookings & Cancellation (AVL Tree)
// =========================================================
async function loadBookings(singleId = null) {
  const wrap = document.getElementById("bookingsTableWrap");
  try {
    let rows = [];
    if (singleId) {
      const data = await apiFetch(`/api/bookings/${singleId}`);
      rows = [data.booking];
    } else {
      const data = await apiFetch("/api/bookings");
      rows = data.bookings;
    }

    if (!rows.length) {
      wrap.innerHTML = `<p class="muted">No bookings found.</p>`;
      return;
    }

    wrap.innerHTML = `
      <table>
        <thead>
          <tr>
            <th>ID</th>
            <th>Customer</th>
            <th>Movie &amp; Showtime</th>
            <th>Seats</th>
            <th>Total</th>
            <th>Status</th>
            <th>Action</th>
          </tr>
        </thead>
        <tbody>
          ${rows
            .map((b) => {
              const seats = b.seats.map((s) => s.label).join(", ");
              const badge = b.status === "CONFIRMED" ? "badge-confirmed" : "badge-cancelled";
              const btn =
                b.status === "CONFIRMED"
                  ? `<button class="btn btn-danger btn-cancel" data-bid="${b.booking_id}">Cancel</button>`
                  : `<span class="muted small">—</span>`;
              return `
                <tr>
                  <td><strong>#${b.booking_id}</strong></td>
                  <td>${b.customer_name}<br/><span class="muted small">${b.customer_email}</span></td>
                  <td>${b.movie_title}<br/><span class="muted small">${b.start_time} · ${b.screen_name}</span></td>
                  <td>${seats}</td>
                  <td>$${Number(b.total_amount).toFixed(2)}</td>
                  <td><span class="badge ${badge}">${b.status}</span></td>
                  <td>${btn}</td>
                </tr>
              `;
            })
            .join("")}
        </tbody>
      </table>
    `;

    wrap.querySelectorAll(".btn-cancel").forEach((btn) => {
      btn.addEventListener("click", () => cancelBooking(Number(btn.dataset.bid)));
    });
  } catch (err) {
    wrap.innerHTML = `<p class="muted">${err.message}</p>`;
  }
}

async function cancelBooking(bookingId) {
  try {
    const res = await apiFetch("/api/bookings/cancel", {
      method: "POST",
      body: JSON.stringify({ booking_id: bookingId, auto_promote_waitlist: true }),
    });
    updateEngineBadge(res.engine_mode);
    let msg = `Cancelled #${bookingId} (AVL height ${res.avl_height_before} → ${res.avl_height_after}).`;
    if (res.promoted_booking) {
      msg += ` Waitlist promoted: ${res.promoted_booking.customer_name} got #${res.promoted_booking.booking_id}!`;
    }
    showToast(msg, "success");
    await loadBookings();
    await loadMovies();
    await loadSeats();
  } catch (err) {
    showToast(err.message, "error");
  }
}

document.getElementById("btnSearchBooking").addEventListener("click", () => {
  const val = Number(document.getElementById("searchBookingId").value);
  if (!val) {
    showToast("Enter a valid Booking ID", "error");
    return;
  }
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
  const sid = Number(document.getElementById("waitlistShowtime").value);
  const seats_requested = Number(document.getElementById("wlSeats").value);
  const priority = Number(document.getElementById("wlPriority").value);
  const customer_name = document.getElementById("wlName").value.trim();
  const customer_email = document.getElementById("wlEmail").value.trim();

  if (!customer_name) {
    showToast("Customer name is required", "error");
    return;
  }
  try {
    const res = await apiFetch("/api/waitlist", {
      method: "POST",
      body: JSON.stringify({ showtime_id: sid, seats_requested, priority, customer_name, customer_email }),
    });
    showToast(`Added to Waitlist Priority Queue (Entry #${res.waitlist_id})`, "success");
    document.getElementById("wlName").value = "";
    document.getElementById("wlEmail").value = "";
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
    updateEngineBadge(res.engine_mode);

    const heapItems = res.heap.top_nearest
      .map((n) => `<li><strong>${n.label}</strong> (r=${n.row}, c=${n.col}) — dist ${n.distance}</li>`)
      .join("");

    const avlItems = res.avl.inorder
      .map((n) => `<li><strong>#${n.booking_id}</strong> ${n.customer} (${n.seat_count} seats, h=${n.height}, bf=${n.bf})</li>`)
      .join("");

    const wlItems = res.waitlist.ordered
      .map((w) => `<li><strong>P${w.priority}</strong> · ${w.customer} (${w.seats_requested} seats)</li>`)
      .join("");

    wrap.innerHTML = `
      <div class="ds-box">
        <h4>1. 2D Array (SeatGrid)</h4>
        <p>Dimensions: <strong>${res.grid.rows} × ${res.grid.cols}</strong> (${res.grid.total} cells)</p>
        <p>Available: <strong>${res.grid.available}</strong> · Booked: <strong>${res.grid.booked}</strong></p>
        <p>Sweet Spot: <strong>(${res.grid.sweet_row}, ${res.grid.sweet_col})</strong></p>
      </div>
      <div class="ds-box">
        <h4>2. Min-Heap Priority Queue</h4>
        <p>Heap Size: <strong>${res.heap.size}</strong> available seats</p>
        <ol class="ds-list">${heapItems || "<li>No seats available</li>"}</ol>
      </div>
      <div class="ds-box">
        <h4>3. AVL Tree (Bookings)</h4>
        <p>Nodes: <strong>${res.avl.node_count}</strong> · Height: <strong>${res.avl.height}</strong> · Root BF: <strong>${res.avl.balance_factor}</strong></p>
        <ul class="ds-list">${avlItems || "<li>Tree empty</li>"}</ul>
      </div>
      <div class="ds-box">
        <h4>4. Waitlist Priority Queue</h4>
        <p>Waiting Entries: <strong>${res.waitlist.size}</strong></p>
        <ol class="ds-list">${wlItems || "<li>Queue empty</li>"}</ol>
      </div>
    `;
  } catch (err) {
    wrap.innerHTML = `<p class="muted">${err.message}</p>`;
  }
}

document.getElementById("btnRefreshInspector").addEventListener("click", loadInspector);

// Init
loadMovies();
