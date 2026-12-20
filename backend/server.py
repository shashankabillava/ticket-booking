import json
import mimetypes
import os
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

from db import get_conn, init_db
from ds_engine import execute_ds_command

FRONTEND_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "frontend")
DB_LOCK = threading.Lock()


def _load_showtime_context(conn, showtime_id):
    st = conn.execute(
        """
        SELECT s.*, m.title AS movie_title, m.genre, m.duration_min, m.rating, m.language, m.accent_color
        FROM showtimes s
        JOIN movies m ON m.id = s.movie_id
        WHERE s.id = ?
        """,
        (showtime_id,),
    ).fetchone()
    if not st:
        return None, None, None, None
    seats = conn.execute(
        "SELECT * FROM seats WHERE showtime_id = ? ORDER BY row_idx, col_idx",
        (showtime_id,),
    ).fetchall()
    bookings = conn.execute(
        "SELECT * FROM bookings WHERE showtime_id = ? ORDER BY booking_id",
        (showtime_id,),
    ).fetchall()
    waitlist = conn.execute(
        "SELECT * FROM waitlist WHERE showtime_id = ? ORDER BY priority DESC, created_at ASC, id ASC",
        (showtime_id,),
    ).fetchall()
    return dict(st), [dict(r) for r in seats], [dict(r) for r in bookings], [dict(r) for r in waitlist]


class CinemaHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format, *args):
        pass  # Keep server output clean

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

    def _serve_static(self, rel_path):
        if rel_path == "/" or rel_path == "":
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

        if not path.startswith("/api/"):
            self._serve_static(path)
            return

        conn = get_conn()
        try:
            if path == "/api/health":
                self._send_json(200, {"ok": True, "status": "healthy"})
                return

            if path == "/api/movies":
                movies = [dict(r) for r in conn.execute("SELECT * FROM movies ORDER BY id").fetchall()]
                showtimes = [
                    dict(r)
                    for r in conn.execute(
                        """
                        SELECT s.*,
                               (SELECT COUNT(*) FROM seats st WHERE st.showtime_id = s.id AND st.status = 0) AS available_seats,
                               (s.rows * s.cols) AS total_seats
                        FROM showtimes s
                        ORDER BY s.id
                        """
                    ).fetchall()
                ]
                for m in movies:
                    m["showtimes"] = [s for s in showtimes if s["movie_id"] == m["id"]]
                self._send_json(200, {"ok": True, "movies": movies})
                return

            m_seats = re.fullmatch(r"/api/showtimes/(\d+)/seats", path)
            if m_seats:
                sid = int(m_seats.group(1))
                st, seats, _, _ = _load_showtime_context(conn, sid)
                if not st:
                    self._send_json(404, {"ok": False, "error": "Showtime not found"})
                    return
                sweet_row = min(st["rows"] - 1, (st["rows"] * 6) // 10)
                sweet_col = st["cols"] // 2
                avail = sum(1 for s in seats if s["status"] == 0)
                self._send_json(
                    200,
                    {
                        "ok": True,
                        "showtime": st,
                        "sweet_spot": {"row": sweet_row, "col": sweet_col, "label": f"{chr(65 + sweet_row)}{sweet_col + 1}"},
                        "available_count": avail,
                        "total_count": st["rows"] * st["cols"],
                        "seats": seats,
                    },
                )
                return

            if path == "/api/bookings":
                rows = [
                    dict(r)
                    for r in conn.execute(
                        """
                        SELECT b.*, s.screen_name, s.start_time, m.title AS movie_title
                        FROM bookings b
                        JOIN showtimes s ON s.id = b.showtime_id
                        JOIN movies m ON m.id = s.movie_id
                        ORDER BY b.booking_id DESC
                        """
                    ).fetchall()
                ]
                for r in rows:
                    r["seats"] = json.loads(r["seats_json"])
                self._send_json(200, {"ok": True, "bookings": rows})
                return

            m_booking = re.fullmatch(r"/api/bookings/(\d+)", path)
            if m_booking:
                bid = int(m_booking.group(1))
                row = conn.execute(
                    """
                    SELECT b.*, s.screen_name, s.start_time, m.title AS movie_title
                    FROM bookings b
                    JOIN showtimes s ON s.id = b.showtime_id
                    JOIN movies m ON m.id = s.movie_id
                    WHERE b.booking_id = ?
                    """,
                    (bid,),
                ).fetchone()
                if not row:
                    self._send_json(404, {"ok": False, "error": f"Booking #{bid} not found"})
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
                st, seats, bookings, waitlist = _load_showtime_context(conn, sid)
                if not st:
                    self._send_json(404, {"ok": False, "error": "Showtime not found"})
                    return
                res = execute_ds_command(st, seats, bookings, waitlist, "INSPECT", [-1, -1])
                self._send_json(200, res)
                return

            self._send_json(404, {"ok": False, "error": "API endpoint not found"})
        finally:
            conn.close()

    def do_POST(self):
        path = urlparse(self.path).path
        data, err = self._read_json_body()
        if err:
            self._send_json(400, {"ok": False, "error": err})
            return

        if path == "/api/bookings":
            self._handle_manual_booking(data)
        elif path == "/api/bookings/nearest/preview":
            self._handle_nearest(data, commit=False)
        elif path == "/api/bookings/nearest":
            self._handle_nearest(data, commit=True)
        elif path == "/api/bookings/cancel":
            self._handle_cancel(data)
        elif path == "/api/waitlist":
            self._handle_waitlist_add(data)
        else:
            self._send_json(404, {"ok": False, "error": "API endpoint not found"})

    def _handle_manual_booking(self, data):
        try:
            sid = int(data.get("showtime_id", 0))
        except (TypeError, ValueError):
            self._send_json(400, {"ok": False, "error": "Invalid showtime_id"})
            return

        customer_name = str(data.get("customer_name", "")).strip()
        customer_email = str(data.get("customer_email", "")).strip() or "guest@cinema.local"
        seats_in = data.get("seats", [])

        if not customer_name:
            self._send_json(400, {"ok": False, "error": "Customer name is required"})
            return
        if not isinstance(seats_in, list) or not seats_in:
            self._send_json(400, {"ok": False, "error": "Select at least 1 seat"})
            return
        if len(seats_in) > 16:
            self._send_json(400, {"ok": False, "error": "Maximum 16 seats per booking"})
            return

        coords = []
        for item in seats_in:
            if not isinstance(item, dict) or "row" not in item or "col" not in item:
                self._send_json(400, {"ok": False, "error": "Each seat must include row and col"})
                return
            coords.append((int(item["row"]), int(item["col"])))

        with DB_LOCK:
            conn = get_conn()
            try:
                st, seats, bookings, waitlist = _load_showtime_context(conn, sid)
                if not st:
                    self._send_json(404, {"ok": False, "error": "Showtime not found"})
                    return

                ds_res = execute_ds_command(st, seats, bookings, waitlist, "BOOK_MANUAL", coords)
                if not ds_res.get("ok"):
                    self._send_json(409, ds_res)
                    return

                now = int(time.time())
                for s in ds_res["seats"]:
                    conn.execute(
                        "UPDATE seats SET status = 1 WHERE showtime_id = ? AND row_idx = ? AND col_idx = ?",
                        (sid, s["row"], s["col"]),
                    )
                cur = conn.execute(
                    """
                    INSERT INTO bookings (showtime_id, customer_name, customer_email, seats_json, total_amount, status, created_at)
                    VALUES (?, ?, ?, ?, ?, 'CONFIRMED', ?)
                    """,
                    (sid, customer_name, customer_email, json.dumps(ds_res["seats"]), ds_res["total_price"], now),
                )
                booking_id = cur.lastrowid
                conn.commit()
                self._send_json(
                    201,
                    {
                        "ok": True,
                        "booking_id": booking_id,
                        "customer_name": customer_name,
                        "seats": ds_res["seats"],
                        "total_amount": ds_res["total_price"],
                        "available_after": ds_res.get("available_after"),
                        "engine_mode": ds_res.get("engine_mode"),
                    },
                )
            except Exception as exc:
                conn.rollback()
                self._send_json(500, {"ok": False, "error": str(exc)})
            finally:
                conn.close()

    def _handle_nearest(self, data, commit=False):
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

        if k < 1 or k > 16:
            self._send_json(400, {"ok": False, "error": "Seat count must be between 1 and 16"})
            return

        customer_name = str(data.get("customer_name", "")).strip()
        customer_email = str(data.get("customer_email", "")).strip() or "guest@cinema.local"
        if commit and not customer_name:
            self._send_json(400, {"ok": False, "error": "Customer name is required to confirm booking"})
            return

        with DB_LOCK:
            conn = get_conn()
            try:
                st, seats, bookings, waitlist = _load_showtime_context(conn, sid)
                if not st:
                    self._send_json(404, {"ok": False, "error": "Showtime not found"})
                    return

                ds_res = execute_ds_command(
                    st,
                    seats,
                    bookings,
                    waitlist,
                    "NEAREST",
                    [anchor_r, anchor_c, k, prefer_contig, tier_filter],
                )
                if not ds_res.get("ok"):
                    self._send_json(409, ds_res)
                    return

                if not commit:
                    self._send_json(200, ds_res)
                    return

                now = int(time.time())
                for s in ds_res["seats"]:
                    conn.execute(
                        "UPDATE seats SET status = 1 WHERE showtime_id = ? AND row_idx = ? AND col_idx = ?",
                        (sid, s["row"], s["col"]),
                    )
                cur = conn.execute(
                    """
                    INSERT INTO bookings (showtime_id, customer_name, customer_email, seats_json, total_amount, status, created_at)
                    VALUES (?, ?, ?, ?, ?, 'CONFIRMED', ?)
                    """,
                    (sid, customer_name, customer_email, json.dumps(ds_res["seats"]), ds_res["total_price"], now),
                )
                booking_id = cur.lastrowid
                conn.commit()
                self._send_json(
                    201,
                    {
                        "ok": True,
                        "booking_id": booking_id,
                        "customer_name": customer_name,
                        "used_contiguous": ds_res["used_contiguous"],
                        "heap_candidates": ds_res["heap_candidates"],
                        "seats": ds_res["seats"],
                        "total_amount": ds_res["total_price"],
                        "engine_mode": ds_res.get("engine_mode"),
                    },
                )
            except Exception as exc:
                conn.rollback()
                self._send_json(500, {"ok": False, "error": str(exc)})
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
                b_row = conn.execute("SELECT * FROM bookings WHERE booking_id = ?", (booking_id,)).fetchone()
                if not b_row:
                    self._send_json(404, {"ok": False, "error": f"Booking #{booking_id} not found"})
                    return
                if b_row["status"] != "CONFIRMED":
                    self._send_json(409, {"ok": False, "error": f"Booking #{booking_id} is already cancelled"})
                    return

                sid = b_row["showtime_id"]
                st, seats, bookings, waitlist = _load_showtime_context(conn, sid)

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

                # If Waitlist PQ promoted a waiting customer, auto-allocate nearest seats for them!
                promoted_booking = None
                promo = ds_res.get("promoted_waitlist")
                if promo and data.get("auto_promote_waitlist", True):
                    wl_row = conn.execute("SELECT * FROM waitlist WHERE id = ?", (promo["id"],)).fetchone()
                    if wl_row and wl_row["status"] == "WAITING":
                        _, updated_seats, updated_bookings, updated_wl = _load_showtime_context(conn, sid)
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
                            cur = conn.execute(
                                """
                                INSERT INTO bookings (showtime_id, customer_name, customer_email, seats_json, total_amount, status, created_at)
                                VALUES (?, ?, ?, ?, ?, 'CONFIRMED', ?)
                                """,
                                (
                                    sid,
                                    wl_row["customer_name"],
                                    wl_row["customer_email"],
                                    json.dumps(alloc["seats"]),
                                    alloc["total_price"],
                                    now,
                                ),
                            )
                            new_bid = cur.lastrowid
                            conn.execute("UPDATE waitlist SET status = 'PROMOTED' WHERE id = ?", (wl_row["id"],))
                            promoted_booking = {
                                "waitlist_id": wl_row["id"],
                                "booking_id": new_bid,
                                "customer_name": wl_row["customer_name"],
                                "priority": wl_row["priority"],
                                "seats": alloc["seats"],
                                "total_amount": alloc["total_price"],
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
        try:
            sid = int(data.get("showtime_id", 0))
            seats_req = int(data.get("seats_requested", 1))
            priority = int(data.get("priority", 1))
        except (TypeError, ValueError):
            self._send_json(400, {"ok": False, "error": "Invalid waitlist parameters"})
            return

        customer_name = str(data.get("customer_name", "")).strip()
        customer_email = str(data.get("customer_email", "")).strip() or "guest@cinema.local"
        if not customer_name:
            self._send_json(400, {"ok": False, "error": "Customer name is required"})
            return
        if seats_req < 1 or seats_req > 16:
            self._send_json(400, {"ok": False, "error": "Seats requested must be between 1 and 16"})
            return
        if priority not in (1, 2, 3):
            priority = 1

        with DB_LOCK:
            conn = get_conn()
            try:
                st = conn.execute("SELECT id FROM showtimes WHERE id = ?", (sid,)).fetchone()
                if not st:
                    self._send_json(404, {"ok": False, "error": "Showtime not found"})
                    return
                now = int(time.time())
                cur = conn.execute(
                    """
                    INSERT INTO waitlist (showtime_id, customer_name, customer_email, seats_requested, priority, created_at, status)
                    VALUES (?, ?, ?, ?, ?, ?, 'WAITING')
                    """,
                    (sid, customer_name, customer_email, seats_req, priority, now),
                )
                conn.commit()
                self._send_json(201, {"ok": True, "waitlist_id": cur.lastrowid})
            except Exception as exc:
                conn.rollback()
                self._send_json(500, {"ok": False, "error": str(exc)})
            finally:
                conn.close()


def run_server(port=8080):
    init_db()
    server = ThreadingHTTPServer(("127.0.0.1", port), CinemaHandler)
    print(f"Cinema Ticket Booking Server running at http://127.0.0.1:{port}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    run_server(8080)
