import json
import mimetypes
import os
import re
import secrets
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from db import get_conn, hash_password, init_db, verify_password
from ds_engine import execute_ds_command, execute_feature_command

FRONTEND_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "frontend")
DB_LOCK = threading.Lock()
HOLD_SECONDS = 120


def _compute_coupon_for_user(conn, phone, original_amount):
    rows = conn.execute("SELECT phone, completed_bookings FROM users").fetchall()
    phone_counts = [(r["phone"], r["completed_bookings"]) for r in rows]
    return execute_feature_command(
        "COUPON",
        {"phone": phone, "original_price": original_amount, "phone_counts": phone_counts},
    )


def _promote_fifo_for_seat(conn, showtime_id, row_idx, col_idx, now):
    nxt = conn.execute(
        """
        SELECT * FROM seat_fifo_queue
        WHERE showtime_id = ? AND row_idx = ? AND col_idx = ? AND status = 'WAITING'
        ORDER BY id ASC LIMIT 1
        """,
        (showtime_id, row_idx, col_idx),
    ).fetchone()
    if not nxt:
        return None

    seat_row = conn.execute(
        "SELECT tier, price, status FROM seats WHERE showtime_id = ? AND row_idx = ? AND col_idx = ?",
        (showtime_id, row_idx, col_idx),
    ).fetchone()
    if not seat_row or seat_row["status"] != 0:
        return None

    conn.execute("UPDATE seat_fifo_queue SET status = 'PROMOTED' WHERE id = ?", (nxt["id"],))
    seat_obj = {
        "row": row_idx,
        "col": col_idx,
        "label": f"{chr(65 + row_idx)}{col_idx + 1}",
        "tier": seat_row["tier"],
        "price": seat_row["price"],
    }
    coupon = _compute_coupon_for_user(conn, nxt["user_phone"], seat_row["price"])
    expires_at = now + HOLD_SECONDS
    cur = conn.execute(
        """
        INSERT INTO seat_holds (showtime_id, user_id, seats_json, original_amount, discount_rate, discount_amount, final_amount, status, created_at, expires_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, 'HELD', ?, ?)
        """,
        (
            showtime_id,
            nxt["user_id"],
            json.dumps([seat_obj]),
            coupon["original_price"],
            coupon["discount_rate"],
            coupon["discount_amount"],
            coupon["final_price"],
            now,
            expires_at,
        ),
    )
    return {"hold_id": cur.lastrowid, "user_id": nxt["user_id"], "user_name": nxt["user_name"], "seat": seat_obj["label"]}


def _release_hold_and_promote(conn, hold_row, new_status, now):
    conn.execute("UPDATE seat_holds SET status = ? WHERE id = ?", (new_status, hold_row["id"]))
    seats = json.loads(hold_row["seats_json"])
    promoted_list = []
    for s in seats:
        promo = _promote_fifo_for_seat(conn, hold_row["showtime_id"], s["row"], s["col"], now)
        if promo:
            promoted_list.append(promo)
    return promoted_list


def _sweep_expired_holds(conn):
    now = int(time.time())
    expired = conn.execute(
        "SELECT * FROM seat_holds WHERE status = 'HELD' AND expires_at <= ?",
        (now,),
    ).fetchall()
    for h in expired:
        _release_hold_and_promote(conn, h, "EXPIRED", now)
    if expired:
        conn.commit()


def _active_held_map(conn, showtime_id):
    now = int(time.time())
    holds = conn.execute(
        "SELECT * FROM seat_holds WHERE showtime_id = ? AND status = 'HELD' AND expires_at > ?",
        (showtime_id, now),
    ).fetchall()
    held_map = {}
    for h in holds:
        for s in json.loads(h["seats_json"]):
            held_map[(s["row"], s["col"])] = {
                "hold_id": h["id"],
                "user_id": h["user_id"],
                "expires_at": h["expires_at"],
            }
    return held_map


def _load_showtime_context(conn, showtime_id):
    _sweep_expired_holds(conn)
    st = conn.execute(
        """
        SELECT s.*, m.title AS movie_title, m.genre, m.duration_min, m.rating, m.language, m.accent_color, m.poster_code,
               t.name AS theatre_name, t.address AS theatre_address, c.id AS city_id, c.name AS city_name
        FROM showtimes s
        JOIN movies m ON m.id = s.movie_id
        JOIN theatres t ON t.id = s.theatre_id
        JOIN cities c ON c.id = t.city_id
        WHERE s.id = ?
        """,
        (showtime_id,),
    ).fetchone()
    if not st:
        return None, None, None, None, {}

    seats = [
        dict(r)
        for r in conn.execute(
            "SELECT * FROM seats WHERE showtime_id = ? ORDER BY row_idx, col_idx",
            (showtime_id,),
        ).fetchall()
    ]
    held_map = _active_held_map(conn, showtime_id)

    fifo_rows = conn.execute(
        "SELECT row_idx, col_idx, COUNT(*) AS cnt FROM seat_fifo_queue WHERE showtime_id = ? AND status = 'WAITING' GROUP BY row_idx, col_idx",
        (showtime_id,),
    ).fetchall()
    fifo_counts = {(r["row_idx"], r["col_idx"]): r["cnt"] for r in fifo_rows}

    for s in seats:
        key = (s["row_idx"], s["col_idx"])
        s["fifo_count"] = fifo_counts.get(key, 0)
        if s["status"] == 0 and key in held_map:
            s["status"] = 2  # Held (unavailable to DS allocator & waitlist promotion)
            s["hold_user_id"] = held_map[key]["user_id"]
            s["hold_expires_at"] = held_map[key]["expires_at"]
        else:
            s["hold_user_id"] = None
            s["hold_expires_at"] = None

    bookings = [
        dict(r)
        for r in conn.execute(
            "SELECT * FROM bookings WHERE showtime_id = ? ORDER BY booking_id",
            (showtime_id,),
        ).fetchall()
    ]
    waitlist = [
        dict(r)
        for r in conn.execute(
            "SELECT * FROM waitlist WHERE showtime_id = ? ORDER BY priority DESC, created_at ASC, id ASC",
            (showtime_id,),
        ).fetchall()
    ]
    return dict(st), seats, bookings, waitlist, held_map


def _max_contiguous_in_showtime(rows, cols, seat_statuses):
    grid = [[0] * cols for _ in range(rows)]
    for s in seat_statuses:
        grid[s["row_idx"]][s["col_idx"]] = s["status"]
    best = 0
    for r in range(rows):
        run = 0
        for c in range(cols):
            if grid[r][c] == 0:
                run += 1
                if run > best:
                    best = run
            else:
                run = 0
    return best


class CinemaHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format, *args):
        pass

    def _send_json(self, status, payload):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _read_json_body(self):
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            return None, "Invalid Content-Length"
        if length <= 0 or length > 1024 * 1024:
            return None, "Request body empty or too large"
        raw = self.rfile.read(length)
        try:
            data = json.loads(raw.decode("utf-8"))
            if not isinstance(data, dict):
                return None, "JSON body must be an object"
            return data, None
        except (UnicodeDecodeError, json.JSONDecodeError):
            return None, "Malformed JSON payload"

    def _get_auth_user(self, conn):
        auth = self.headers.get("Authorization", "")
        token = ""
        if auth.startswith("Bearer "):
            token = auth[7:].strip()
        elif self.headers.get("X-Auth-Token"):
            token = self.headers.get("X-Auth-Token", "").strip()
        if not token:
            return None, ""
        now = int(time.time())
        row = conn.execute(
            """
            SELECT u.id, u.phone, u.name, u.role, u.completed_bookings
            FROM sessions s
            JOIN users u ON u.id = s.user_id
            WHERE s.token = ? AND s.expires_at > ?
            """,
            (token, now),
        ).fetchone()
        return (dict(row), token) if row else (None, "")

    def _serve_static(self, rel_path):
        if rel_path in ("/", ""):
            rel_path = "/index.html"
        safe_path = os.path.normpath(rel_path.lstrip("/"))
        if safe_path.startswith(".."):
            self._send_json(403, {"ok": False, "error": "Forbidden"})
            return
        full_path = os.path.join(FRONTEND_DIR, safe_path)
        if not os.path.isfile(full_path):
            self._send_json(404, {"ok": False, "error": "File not found"})
            return
        ctype, _ = mimetypes.guess_type(full_path)
        if not ctype:
            ctype = "application/octet-stream"
        with open(full_path, "rb") as f:
            data = f.read()
        self.send_response(200)
        self.send_header("Content-Type", f"{ctype}; charset=utf-8" if ctype.startswith("text/") or "javascript" in ctype else ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path
        qs = parse_qs(parsed.query)

        if not path.startswith("/api/"):
            self._serve_static(path)
            return

        with DB_LOCK:
            conn = get_conn()
            try:
                _sweep_expired_holds(conn)

                if path == "/api/health":
                    self._send_json(200, {"ok": True, "status": "healthy"})
                    return

                if path == "/api/auth/me":
                    user, _ = self._get_auth_user(conn)
                    if not user:
                        self._send_json(401, {"ok": False, "error": "Not authenticated"})
                        return
                    coupon = _compute_coupon_for_user(conn, user["phone"], 100.0)
                    user["next_discount_rate"] = coupon["discount_rate"]
                    user["engine_mode"] = coupon.get("engine_mode")
                    self._send_json(200, {"ok": True, "user": user})
                    return

                if path in ("/api/catalog", "/api/movies"):
                    cities = [dict(r) for r in conn.execute("SELECT * FROM cities ORDER BY id").fetchall()]
                    theatres = [
                        dict(r)
                        for r in conn.execute(
                            "SELECT t.*, c.name AS city_name FROM theatres t JOIN cities c ON c.id = t.city_id ORDER BY t.id"
                        ).fetchall()
                    ]
                    movies = [dict(r) for r in conn.execute("SELECT * FROM movies ORDER BY id").fetchall()]
                    now = int(time.time())
                    held_counts = {}
                    for h in conn.execute("SELECT showtime_id, seats_json FROM seat_holds WHERE status = 'HELD' AND expires_at > ?", (now,)).fetchall():
                        held_counts[h["showtime_id"]] = held_counts.get(h["showtime_id"], 0) + len(json.loads(h["seats_json"]))

                    showtimes = [
                        dict(r)
                        for r in conn.execute(
                            """
                            SELECT s.*, t.name AS theatre_name, t.city_id, c.name AS city_name,
                                   (SELECT COUNT(*) FROM seats st WHERE st.showtime_id = s.id AND st.status = 0) AS raw_available,
                                   (s.rows * s.cols) AS total_seats
                            FROM showtimes s
                            JOIN theatres t ON t.id = s.theatre_id
                            JOIN cities c ON c.id = t.city_id
                            ORDER BY s.id
                            """
                        ).fetchall()
                    ]
                    for s in showtimes:
                        hc = held_counts.get(s["id"], 0)
                        s["held_seats"] = hc
                        s["available_seats"] = max(0, s["raw_available"] - hc)
                    for m in movies:
                        m["showtimes"] = [s for s in showtimes if s["movie_id"] == m["id"]]
                    self._send_json(200, {"ok": True, "cities": cities, "theatres": theatres, "movies": movies, "showtimes": showtimes})
                    return

                if path == "/api/search":
                    q = (qs.get("q", [""])[0]).strip()
                    if not q:
                        self._send_json(200, {"ok": True, "results": []})
                        return
                    items = []
                    for c in conn.execute("SELECT id, name FROM cities").fetchall():
                        items.append(("city", c["id"], c["name"]))
                    for t in conn.execute("SELECT id, name FROM theatres").fetchall():
                        items.append(("theatre", t["id"], t["name"]))
                    for m in conn.execute("SELECT id, title FROM movies").fetchall():
                        items.append(("movie", m["id"], m["title"]))
                    res = execute_feature_command("TRIE_SEARCH", {"prefix": q, "items": items})
                    self._send_json(200, res)
                    return

                if path == "/api/group-finder":
                    try:
                        needed = int(qs.get("seats", ["2"])[0])
                    except ValueError:
                        self._send_json(400, {"ok": False, "error": "Invalid seats count"})
                        return
                    if needed < 1 or needed > 16:
                        self._send_json(400, {"ok": False, "error": "Seats must be between 1 and 16"})
                        return
                    all_st = [
                        dict(r)
                        for r in conn.execute(
                            """
                            SELECT s.*, m.title AS movie_title, t.name AS theatre_name, c.name AS city_name
                            FROM showtimes s
                            JOIN movies m ON m.id = s.movie_id
                            JOIN theatres t ON t.id = s.theatre_id
                            JOIN cities c ON c.id = t.city_id
                            ORDER BY s.id
                            """
                        ).fetchall()
                    ]
                    values = []
                    for st in all_st:
                        _, seats_ctx, _, _, _ = _load_showtime_context(conn, st["id"])
                        mx = _max_contiguous_in_showtime(st["rows"], st["cols"], seats_ctx)
                        st["max_contiguous"] = mx
                        values.append(mx)
                    seg = execute_feature_command("SEGTREE_GROUP", {"min_needed": needed, "values": values})
                    matches = [all_st[i] for i in seg.get("matching_indices", []) if i < len(all_st)]
                    self._send_json(
                        200,
                        {
                            "ok": True,
                            "needed": needed,
                            "overall_max": seg.get("overall_max", 0),
                            "matches": matches,
                            "engine_mode": seg.get("engine_mode"),
                        },
                    )
                    return

                m_seats = re.fullmatch(r"/api/showtimes/(\d+)/seats", path)
                if m_seats:
                    sid = int(m_seats.group(1))
                    st, seats, _, _, _ = _load_showtime_context(conn, sid)
                    if not st:
                        self._send_json(404, {"ok": False, "error": "Showtime not found"})
                        return
                    sweet_row = min(st["rows"] - 1, (st["rows"] * 6) // 10)
                    sweet_col = st["cols"] // 2
                    avail = sum(1 for s in seats if s["status"] == 0)
                    held = sum(1 for s in seats if s["status"] == 2)
                    self._send_json(
                        200,
                        {
                            "ok": True,
                            "showtime": st,
                            "sweet_spot": {"row": sweet_row, "col": sweet_col, "label": f"{chr(65 + sweet_row)}{sweet_col + 1}"},
                            "available_count": avail,
                            "held_count": held,
                            "total_count": st["rows"] * st["cols"],
                            "seats": seats,
                        },
                    )
                    return

                if path == "/api/holds/active":
                    user, _ = self._get_auth_user(conn)
                    if not user:
                        self._send_json(401, {"ok": False, "error": "Login required"})
                        return
                    now = int(time.time())
                    hold = conn.execute(
                        """
                        SELECT h.*, s.start_time, s.screen_name, m.title AS movie_title, t.name AS theatre_name
                        FROM seat_holds h
                        JOIN showtimes s ON s.id = h.showtime_id
                        JOIN movies m ON m.id = s.movie_id
                        JOIN theatres t ON t.id = s.theatre_id
                        WHERE h.user_id = ? AND h.status = 'HELD' AND h.expires_at > ?
                        ORDER BY h.id DESC LIMIT 1
                        """,
                        (user["id"], now),
                    ).fetchone()
                    if not hold:
                        # Also return any FIFO queue positions the user is waiting in
                        q_rows = [
                            dict(r)
                            for r in conn.execute(
                                "SELECT showtime_id, row_idx, col_idx, id FROM seat_fifo_queue WHERE user_id = ? AND status = 'WAITING'",
                                (user["id"],),
                            ).fetchall()
                        ]
                        self._send_json(200, {"ok": True, "hold": None, "queued": q_rows})
                        return
                    h_dict = dict(hold)
                    h_dict["seats"] = json.loads(h_dict["seats_json"])
                    h_dict["remaining_seconds"] = max(0, h_dict["expires_at"] - now)
                    self._send_json(200, {"ok": True, "hold": h_dict, "queued": []})
                    return

                if path == "/api/bookings":
                    user, _ = self._get_auth_user(conn)
                    if not user:
                        self._send_json(401, {"ok": False, "error": "Please login to view bookings"})
                        return
                    if user["role"] == "admin":
                        rows = conn.execute(
                            """
                            SELECT b.*, s.screen_name, s.start_time, m.title AS movie_title, t.name AS theatre_name
                            FROM bookings b
                            JOIN showtimes s ON s.id = b.showtime_id
                            JOIN movies m ON m.id = s.movie_id
                            JOIN theatres t ON t.id = s.theatre_id
                            ORDER BY b.booking_id DESC
                            """
                        ).fetchall()
                    else:
                        rows = conn.execute(
                            """
                            SELECT b.*, s.screen_name, s.start_time, m.title AS movie_title, t.name AS theatre_name
                            FROM bookings b
                            JOIN showtimes s ON s.id = b.showtime_id
                            JOIN movies m ON m.id = s.movie_id
                            JOIN theatres t ON t.id = s.theatre_id
                            WHERE b.user_id = ?
                            ORDER BY b.booking_id DESC
                            """,
                            (user["id"],),
                        ).fetchall()
                    out = []
                    for r in rows:
                        d = dict(r)
                        d["seats"] = json.loads(d["seats_json"])
                        out.append(d)
                    self._send_json(200, {"ok": True, "bookings": out})
                    return

                m_booking = re.fullmatch(r"/api/bookings/(\d+)", path)
                if m_booking:
                    user, _ = self._get_auth_user(conn)
                    if not user:
                        self._send_json(401, {"ok": False, "error": "Please login to search bookings"})
                        return
                    bid = int(m_booking.group(1))
                    row = conn.execute(
                        """
                        SELECT b.*, s.screen_name, s.start_time, m.title AS movie_title, t.name AS theatre_name
                        FROM bookings b
                        JOIN showtimes s ON s.id = b.showtime_id
                        JOIN movies m ON m.id = s.movie_id
                        JOIN theatres t ON t.id = s.theatre_id
                        WHERE b.booking_id = ?
                        """,
                        (bid,),
                    ).fetchone()
                    if not row:
                        self._send_json(404, {"ok": False, "error": f"Booking #{bid} not found"})
                        return
                    if user["role"] != "admin" and row["user_id"] != user["id"]:
                        self._send_json(403, {"ok": False, "error": "You can only view your own bookings"})
                        return
                    res = dict(row)
                    res["seats"] = json.loads(res["seats_json"])
                    self._send_json(200, {"ok": True, "booking": res})
                    return

                m_wl = re.fullmatch(r"/api/waitlist/(\d+)", path)
                if m_wl:
                    sid = int(m_wl.group(1))
                    rows = [
                        dict(r)
                        for r in conn.execute(
                            """
                            SELECT * FROM waitlist
                            WHERE showtime_id = ?
                            ORDER BY CASE WHEN status='WAITING' THEN 0 ELSE 1 END, priority DESC, created_at ASC, id ASC
                            """,
                            (sid,),
                        ).fetchall()
                    ]
                    self._send_json(200, {"ok": True, "waitlist": rows})
                    return

                m_insp = re.fullmatch(r"/api/ds-inspector/(\d+)", path)
                if m_insp:
                    sid = int(m_insp.group(1))
                    st, seats, bookings, waitlist, held_map = _load_showtime_context(conn, sid)
                    if not st:
                        self._send_json(404, {"ok": False, "error": "Showtime not found"})
                        return
                    res = execute_ds_command(st, seats, bookings, waitlist, "INSPECT", [-1, -1])
                    res["held_count"] = len(held_map)
                    fifo_rows = [
                        dict(r)
                        for r in conn.execute(
                            "SELECT row_idx, col_idx, user_name, user_phone, id FROM seat_fifo_queue WHERE showtime_id = ? AND status = 'WAITING' ORDER BY id ASC",
                            (sid,),
                        ).fetchall()
                    ]
                    res["fifo_queues"] = fifo_rows
                    self._send_json(200, res)
                    return

                self._send_json(404, {"ok": False, "error": "API endpoint not found"})
            finally:
                conn.close()

    def do_POST(self):
        path = urlparse(self.path).path
        data, err = self._read_json_body()
        if err and path != "/api/auth/logout":
            self._send_json(400, {"ok": False, "error": err})
            return

        if path == "/api/auth/register":
            self._handle_register(data)
        elif path == "/api/auth/login":
            self._handle_login(data)
        elif path == "/api/auth/logout":
            self._handle_logout()
        elif path == "/api/bookings/nearest/preview":
            self._handle_nearest_preview(data)
        elif path == "/api/holds":
            self._handle_create_hold(data)
        elif path == "/api/holds/queue":
            self._handle_join_fifo(data)
        elif path == "/api/holds/confirm":
            self._handle_confirm_hold(data)
        elif path == "/api/holds/fail":
            self._handle_fail_hold(data)
        elif path == "/api/bookings/cancel":
            self._handle_cancel(data)
        elif path == "/api/waitlist":
            self._handle_waitlist_add(data)
        else:
            self._send_json(404, {"ok": False, "error": "API endpoint not found"})

    def _handle_register(self, data):
        phone = re.sub(r"\D", "", str(data.get("phone", "")))
        name = str(data.get("name", "")).strip()
        password = str(data.get("password", ""))
        if len(phone) < 6 or len(phone) > 15:
            self._send_json(400, {"ok": False, "error": "Enter a valid phone number (6-15 digits)"})
            return
        if not name:
            self._send_json(400, {"ok": False, "error": "Full name is required"})
            return
        if len(password) < 4:
            self._send_json(400, {"ok": False, "error": "Password must be at least 4 characters"})
            return

        with DB_LOCK:
            conn = get_conn()
            try:
                existing = conn.execute("SELECT id FROM users WHERE phone = ?", (phone,)).fetchone()
                if existing:
                    self._send_json(409, {"ok": False, "error": "Phone number is already registered"})
                    return
                now = int(time.time())
                salt, phash = hash_password(password)
                cur = conn.execute(
                    "INSERT INTO users (phone, name, password_salt, password_hash, role, completed_bookings, created_at) VALUES (?, ?, ?, ?, 'user', 0, ?)",
                    (phone, name, salt, phash, now),
                )
                uid = cur.lastrowid
                token = secrets.token_urlsafe(32)
                conn.execute(
                    "INSERT INTO sessions (token, user_id, created_at, expires_at) VALUES (?, ?, ?, ?)",
                    (token, uid, now, now + 86400 * 7),
                )
                conn.commit()
                self._send_json(
                    201,
                    {
                        "ok": True,
                        "token": token,
                        "user": {"id": uid, "phone": phone, "name": name, "role": "user", "completed_bookings": 0, "next_discount_rate": 0.20},
                    },
                )
            finally:
                conn.close()

    def _handle_login(self, data):
        phone = re.sub(r"\D", "", str(data.get("phone", "")))
        password = str(data.get("password", ""))
        if not phone or not password:
            self._send_json(400, {"ok": False, "error": "Phone and password are required"})
            return
        with DB_LOCK:
            conn = get_conn()
            try:
                u = conn.execute("SELECT * FROM users WHERE phone = ?", (phone,)).fetchone()
                if not u or not verify_password(password, u["password_salt"], u["password_hash"]):
                    self._send_json(401, {"ok": False, "error": "Invalid phone number or password"})
                    return
                now = int(time.time())
                token = secrets.token_urlsafe(32)
                conn.execute(
                    "INSERT INTO sessions (token, user_id, created_at, expires_at) VALUES (?, ?, ?, ?)",
                    (token, u["id"], now, now + 86400 * 7),
                )
                conn.commit()
                coupon = _compute_coupon_for_user(conn, u["phone"], 100.0)
                self._send_json(
                    200,
                    {
                        "ok": True,
                        "token": token,
                        "user": {
                            "id": u["id"],
                            "phone": u["phone"],
                            "name": u["name"],
                            "role": u["role"],
                            "completed_bookings": u["completed_bookings"],
                            "next_discount_rate": coupon["discount_rate"],
                        },
                    },
                )
            finally:
                conn.close()

    def _handle_logout(self):
        with DB_LOCK:
            conn = get_conn()
            try:
                _, token = self._get_auth_user(conn)
                if token:
                    conn.execute("DELETE FROM sessions WHERE token = ?", (token,))
                    conn.commit()
                self._send_json(200, {"ok": True})
            finally:
                conn.close()

    def _handle_nearest_preview(self, data):
        try:
            sid = int(data.get("showtime_id", 0))
            k = int(data.get("count", 1))
            anchor_r = int(data.get("anchor_row", -1))
            anchor_c = int(data.get("anchor_col", -1))
            prefer_contig = 1 if data.get("prefer_contiguous", True) else 0
            tier_filter = int(data.get("tier_filter", -1))
        except (TypeError, ValueError):
            self._send_json(400, {"ok": False, "error": "Invalid numeric parameters"})
            return

        with DB_LOCK:
            conn = get_conn()
            try:
                st, seats, bookings, waitlist, _ = _load_showtime_context(conn, sid)
                if not st:
                    self._send_json(404, {"ok": False, "error": "Showtime not found"})
                    return
                res = execute_ds_command(st, seats, bookings, waitlist, "NEAREST", [anchor_r, anchor_c, k, prefer_contig, tier_filter])
                if not res.get("ok"):
                    self._send_json(409, res)
                    return
                user, _ = self._get_auth_user(conn)
                if user:
                    coupon = _compute_coupon_for_user(conn, user["phone"], res["total_price"])
                    res["original_price"] = coupon["original_price"]
                    res["discount_rate"] = coupon["discount_rate"]
                    res["discount_amount"] = coupon["discount_amount"]
                    res["final_price"] = coupon["final_price"]
                self._send_json(200, res)
            finally:
                conn.close()

    def _handle_create_hold(self, data):
        with DB_LOCK:
            conn = get_conn()
            try:
                _sweep_expired_holds(conn)
                user, _ = self._get_auth_user(conn)
                if not user:
                    self._send_json(401, {"ok": False, "error": "Please login to hold seats for payment"})
                    return

                sid = int(data.get("showtime_id", 0))
                mode = data.get("mode", "manual")
                st, seats, bookings, waitlist, held_map = _load_showtime_context(conn, sid)
                if not st:
                    self._send_json(404, {"ok": False, "error": "Showtime not found"})
                    return

                # Cancel any previous active hold by the same user before creating a new one
                now = int(time.time())
                prev_holds = conn.execute(
                    "SELECT * FROM seat_holds WHERE user_id = ? AND status = 'HELD' AND expires_at > ?",
                    (user["id"], now),
                ).fetchall()
                for ph in prev_holds:
                    _release_hold_and_promote(conn, ph, "FAILED", now)
                if prev_holds:
                    st, seats, bookings, waitlist, held_map = _load_showtime_context(conn, sid)

                if mode == "nearest":
                    k = int(data.get("count", 1))
                    anchor_r = int(data.get("anchor_row", -1))
                    anchor_c = int(data.get("anchor_col", -1))
                    prefer_contig = 1 if data.get("prefer_contiguous", True) else 0
                    tier_filter = int(data.get("tier_filter", -1))
                    ds_res = execute_ds_command(st, seats, bookings, waitlist, "NEAREST", [anchor_r, anchor_c, k, prefer_contig, tier_filter])
                    if not ds_res.get("ok"):
                        self._send_json(409, ds_res)
                        return
                    chosen_seats = ds_res["seats"]
                    orig_price = ds_res["total_price"]
                    engine_mode = ds_res.get("engine_mode")
                else:
                    seats_in = data.get("seats", [])
                    if not isinstance(seats_in, list) or not seats_in or len(seats_in) > 16:
                        self._send_json(400, {"ok": False, "error": "Select 1 to 16 seats"})
                        return
                    coords = [(int(s["row"]), int(s["col"])) for s in seats_in]

                    # Check if any requested seat is currently HELD by another user -> offer FIFO queue!
                    held_conflicts = []
                    for r, c in coords:
                        if (r, c) in held_map and held_map[(r, c)]["user_id"] != user["id"]:
                            held_conflicts.append({"row": r, "col": c, "label": f"{chr(65 + r)}{c + 1}"})
                    if held_conflicts:
                        self._send_json(
                            409,
                            {
                                "ok": False,
                                "code": "SEAT_HELD",
                                "held_seats": held_conflicts,
                                "error": f"Seat {', '.join(h['label'] for h in held_conflicts)} is currently held by another user in payment. You can join its FIFO queue!",
                            },
                        )
                        return

                    ds_res = execute_ds_command(st, seats, bookings, waitlist, "BOOK_MANUAL", coords)
                    if not ds_res.get("ok"):
                        self._send_json(409, ds_res)
                        return
                    chosen_seats = ds_res["seats"]
                    orig_price = ds_res["total_price"]
                    engine_mode = ds_res.get("engine_mode")

                coupon = _compute_coupon_for_user(conn, user["phone"], orig_price)
                expires_at = now + HOLD_SECONDS
                cur = conn.execute(
                    """
                    INSERT INTO seat_holds (showtime_id, user_id, seats_json, original_amount, discount_rate, discount_amount, final_amount, status, created_at, expires_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, 'HELD', ?, ?)
                    """,
                    (
                        sid,
                        user["id"],
                        json.dumps(chosen_seats),
                        coupon["original_price"],
                        coupon["discount_rate"],
                        coupon["discount_amount"],
                        coupon["final_price"],
                        now,
                        expires_at,
                    ),
                )
                conn.commit()
                self._send_json(
                    201,
                    {
                        "ok": True,
                        "hold": {
                            "id": cur.lastrowid,
                            "showtime_id": sid,
                            "seats": chosen_seats,
                            "original_amount": coupon["original_price"],
                            "discount_rate": coupon["discount_rate"],
                            "discount_amount": coupon["discount_amount"],
                            "final_amount": coupon["final_price"],
                            "expires_at": expires_at,
                            "remaining_seconds": HOLD_SECONDS,
                        },
                        "engine_mode": engine_mode,
                    },
                )
            except Exception as exc:
                conn.rollback()
                self._send_json(500, {"ok": False, "error": str(exc)})
            finally:
                conn.close()

    def _handle_join_fifo(self, data):
        with DB_LOCK:
            conn = get_conn()
            try:
                _sweep_expired_holds(conn)
                user, _ = self._get_auth_user(conn)
                if not user:
                    self._send_json(401, {"ok": False, "error": "Please login to join seat queue"})
                    return
                sid = int(data.get("showtime_id", 0))
                row = int(data.get("row", -1))
                col = int(data.get("col", -1))
                held_map = _active_held_map(conn, sid)
                if (row, col) not in held_map:
                    self._send_json(409, {"ok": False, "error": "Seat is not currently held"})
                    return
                existing = conn.execute(
                    "SELECT id FROM seat_fifo_queue WHERE showtime_id = ? AND row_idx = ? AND col_idx = ? AND user_id = ? AND status = 'WAITING'",
                    (sid, row, col, user["id"]),
                ).fetchone()
                if not existing:
                    conn.execute(
                        """
                        INSERT INTO seat_fifo_queue (showtime_id, row_idx, col_idx, user_id, user_name, user_phone, created_at, status)
                        VALUES (?, ?, ?, ?, ?, ?, ?, 'WAITING')
                        """,
                        (sid, row, col, user["id"], user["name"], user["phone"], int(time.time())),
                    )
                    conn.commit()
                pos = conn.execute(
                    """
                    SELECT COUNT(*) FROM seat_fifo_queue
                    WHERE showtime_id = ? AND row_idx = ? AND col_idx = ? AND status = 'WAITING'
                      AND id <= (SELECT id FROM seat_fifo_queue WHERE showtime_id = ? AND row_idx = ? AND col_idx = ? AND user_id = ? AND status = 'WAITING')
                    """,
                    (sid, row, col, sid, row, col, user["id"]),
                ).fetchone()[0]
                self._send_json(
                    201,
                    {
                        "ok": True,
                        "seat_label": f"{chr(65 + row)}{col + 1}",
                        "position": pos,
                    },
                )
            finally:
                conn.close()

    def _handle_confirm_hold(self, data):
        with DB_LOCK:
            conn = get_conn()
            try:
                _sweep_expired_holds(conn)
                user, _ = self._get_auth_user(conn)
                if not user:
                    self._send_json(401, {"ok": False, "error": "Login required"})
                    return
                hold_id = int(data.get("hold_id", 0))
                hold = conn.execute("SELECT * FROM seat_holds WHERE id = ?", (hold_id,)).fetchone()
                if not hold:
                    self._send_json(404, {"ok": False, "error": "Hold not found"})
                    return
                if hold["user_id"] != user["id"]:
                    self._send_json(403, {"ok": False, "error": "This hold belongs to another user"})
                    return
                now = int(time.time())
                if hold["status"] != "HELD" or hold["expires_at"] <= now:
                    self._send_json(409, {"ok": False, "error": "Seat hold expired! Please select seats again."})
                    return

                seats = json.loads(hold["seats_json"])
                for s in seats:
                    st_row = conn.execute(
                        "SELECT status FROM seats WHERE showtime_id = ? AND row_idx = ? AND col_idx = ?",
                        (hold["showtime_id"], s["row"], s["col"]),
                    ).fetchone()
                    if not st_row or st_row["status"] != 0:
                        self._send_json(409, {"ok": False, "error": f"Seat {s['label']} is no longer available"})
                        return

                for s in seats:
                    conn.execute(
                        "UPDATE seats SET status = 1 WHERE showtime_id = ? AND row_idx = ? AND col_idx = ?",
                        (hold["showtime_id"], s["row"], s["col"]),
                    )
                conn.execute("UPDATE seat_holds SET status = 'COMPLETED' WHERE id = ?", (hold_id,))
                cur = conn.execute(
                    """
                    INSERT INTO bookings (showtime_id, user_id, customer_name, customer_phone, seats_json, original_amount, discount_rate, discount_amount, total_amount, status, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'CONFIRMED', ?)
                    """,
                    (
                        hold["showtime_id"],
                        user["id"],
                        user["name"],
                        user["phone"],
                        hold["seats_json"],
                        hold["original_amount"],
                        hold["discount_rate"],
                        hold["discount_amount"],
                        hold["final_amount"],
                        now,
                    ),
                )
                booking_id = cur.lastrowid
                conn.execute("UPDATE users SET completed_bookings = completed_bookings + 1 WHERE id = ?", (user["id"],))
                conn.commit()
                self._send_json(
                    201,
                    {
                        "ok": True,
                        "booking_id": booking_id,
                        "seats": seats,
                        "original_amount": hold["original_amount"],
                        "discount_amount": hold["discount_amount"],
                        "total_amount": hold["final_amount"],
                    },
                )
            except Exception as exc:
                conn.rollback()
                self._send_json(500, {"ok": False, "error": str(exc)})
            finally:
                conn.close()

    def _handle_fail_hold(self, data):
        with DB_LOCK:
            conn = get_conn()
            try:
                _sweep_expired_holds(conn)
                user, _ = self._get_auth_user(conn)
                if not user:
                    self._send_json(401, {"ok": False, "error": "Login required"})
                    return
                hold_id = int(data.get("hold_id", 0))
                hold = conn.execute("SELECT * FROM seat_holds WHERE id = ?", (hold_id,)).fetchone()
                if not hold or hold["user_id"] != user["id"]:
                    self._send_json(404, {"ok": False, "error": "Active hold not found"})
                    return
                if hold["status"] != "HELD":
                    self._send_json(200, {"ok": True, "promoted": []})
                    return
                promoted = _release_hold_and_promote(conn, hold, "FAILED", int(time.time()))
                conn.commit()
                self._send_json(200, {"ok": True, "promoted": promoted})
            finally:
                conn.close()

    def _handle_cancel(self, data):
        try:
            booking_id = int(data.get("booking_id", 0))
        except (TypeError, ValueError):
            self._send_json(400, {"ok": False, "error": "Invalid booking_id"})
            return

        with DB_LOCK:
            conn = get_conn()
            try:
                _sweep_expired_holds(conn)
                user, _ = self._get_auth_user(conn)
                if not user:
                    self._send_json(401, {"ok": False, "error": "Please login to cancel bookings"})
                    return

                b_row = conn.execute("SELECT * FROM bookings WHERE booking_id = ?", (booking_id,)).fetchone()
                if not b_row:
                    self._send_json(404, {"ok": False, "error": f"Booking #{booking_id} not found"})
                    return
                if user["role"] != "admin" and b_row["user_id"] != user["id"]:
                    self._send_json(403, {"ok": False, "error": "You can only cancel your own bookings"})
                    return
                if b_row["status"] != "CONFIRMED":
                    self._send_json(409, {"ok": False, "error": f"Booking #{booking_id} is already cancelled"})
                    return

                sid = b_row["showtime_id"]
                st, seats, bookings, waitlist, _ = _load_showtime_context(conn, sid)

                ds_res = execute_ds_command(st, seats, bookings, waitlist, "CANCEL", [booking_id])
                if not ds_res.get("ok"):
                    self._send_json(409, ds_res)
                    return

                for s in ds_res["released_seats"]:
                    conn.execute(
                        "UPDATE seats SET status = 0 WHERE showtime_id = ? AND row_idx = ? AND col_idx = ?",
                        (sid, s["row"], s["col"]),
                    )
                conn.execute("UPDATE bookings SET status = 'CANCELLED' WHERE booking_id = ?", (booking_id,))

                promoted_booking = None
                promo = ds_res.get("promoted_waitlist")
                if promo and data.get("auto_promote_waitlist", True):
                    wl_row = conn.execute("SELECT * FROM waitlist WHERE id = ?", (promo["id"],)).fetchone()
                    if wl_row and wl_row["status"] == "WAITING":
                        # _load_showtime_context overlays active HELD seats as status=2 so NEAREST never takes a held seat!
                        _, updated_seats, updated_bookings, updated_wl, _ = _load_showtime_context(conn, sid)
                        alloc = execute_ds_command(
                            st,
                            updated_seats,
                            updated_bookings,
                            updated_wl,
                            "NEAREST",
                            [-1, -1, wl_row["seats_requested"], 1, -1],
                        )
                        if alloc.get("ok"):
                            now = int(time.time())
                            for s in alloc["seats"]:
                                conn.execute(
                                    "UPDATE seats SET status = 1 WHERE showtime_id = ? AND row_idx = ? AND col_idx = ?",
                                    (sid, s["row"], s["col"]),
                                )
                            coupon = _compute_coupon_for_user(conn, wl_row["customer_phone"], alloc["total_price"])
                            cur = conn.execute(
                                """
                                INSERT INTO bookings (showtime_id, user_id, customer_name, customer_phone, seats_json, original_amount, discount_rate, discount_amount, total_amount, status, created_at)
                                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'CONFIRMED', ?)
                                """,
                                (
                                    sid,
                                    wl_row["user_id"],
                                    wl_row["customer_name"],
                                    wl_row["customer_phone"],
                                    json.dumps(alloc["seats"]),
                                    coupon["original_price"],
                                    coupon["discount_rate"],
                                    coupon["discount_amount"],
                                    coupon["final_price"],
                                    now,
                                ),
                            )
                            new_bid = cur.lastrowid
                            conn.execute("UPDATE waitlist SET status = 'PROMOTED' WHERE id = ?", (wl_row["id"],))
                            conn.execute("UPDATE users SET completed_bookings = completed_bookings + 1 WHERE id = ?", (wl_row["user_id"],))
                            promoted_booking = {
                                "waitlist_id": wl_row["id"],
                                "booking_id": new_bid,
                                "customer_name": wl_row["customer_name"],
                                "priority": wl_row["priority"],
                                "seats": alloc["seats"],
                                "total_amount": coupon["final_price"],
                            }

                conn.commit()
                self._send_json(
                    200,
                    {
                        "ok": True,
                        "booking_id": booking_id,
                        "released_seats": ds_res["released_seats"],
                        "avl_height_before": ds_res.get("avl_height_before"),
                        "avl_height_after": ds_res.get("avl_height_after"),
                        "available_after": ds_res.get("available_after"),
                        "promoted_booking": promoted_booking,
                        "engine_mode": ds_res.get("engine_mode"),
                    },
                )
            except Exception as exc:
                conn.rollback()
                self._send_json(500, {"ok": False, "error": str(exc)})
            finally:
                conn.close()

    def _handle_waitlist_add(self, data):
        with DB_LOCK:
            conn = get_conn()
            try:
                user, _ = self._get_auth_user(conn)
                if not user:
                    self._send_json(401, {"ok": False, "error": "Please login to join the waitlist"})
                    return
                sid = int(data.get("showtime_id", 0))
                seats_req = int(data.get("seats_requested", 1))
                priority = int(data.get("priority", 1))
                if seats_req < 1 or seats_req > 16:
                    self._send_json(400, {"ok": False, "error": "Seats requested must be 1-16"})
                    return
                if priority not in (1, 2, 3):
                    priority = 1
                st = conn.execute("SELECT id FROM showtimes WHERE id = ?", (sid,)).fetchone()
                if not st:
                    self._send_json(404, {"ok": False, "error": "Showtime not found"})
                    return
                now = int(time.time())
                cur = conn.execute(
                    """
                    INSERT INTO waitlist (showtime_id, user_id, customer_name, customer_phone, seats_requested, priority, created_at, status)
                    VALUES (?, ?, ?, ?, ?, ?, ?, 'WAITING')
                    """,
                    (sid, user["id"], user["name"], user["phone"], seats_req, priority, now),
                )
                conn.commit()
                self._send_json(201, {"ok": True, "waitlist_id": cur.lastrowid})
            finally:
                conn.close()


def run_server(port=8080):
    init_db()
    server = ThreadingHTTPServer(("127.0.0.1", port), CinemaHandler)
    print(f"Cinema Ticket Booking Server running at http://127.0.0.1:{port}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    run_server(8080)
