import hashlib
import hmac
import json
import os
import sqlite3
import time

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "cinema.db")


def get_conn():
    conn = sqlite3.connect(DB_PATH, timeout=15.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA journal_mode = WAL;")
    return conn


def hash_password(password, salt_hex=None):
    if salt_hex is None:
        salt_bytes = os.urandom(16)
        salt_hex = salt_bytes.hex()
    else:
        salt_bytes = bytes.fromhex(salt_hex)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt_bytes, 120_000)
    return salt_hex, dk.hex()


def verify_password(password, salt_hex, expected_hash_hex):
    _, actual_hex = hash_password(password, salt_hex)
    return hmac.compare_digest(actual_hex, expected_hash_hex)


def compute_tier_and_price(row_idx, total_rows, base_price):
    if row_idx >= total_rows - 2:
        return "VIP", round(base_price * 1.6, 2)
    if row_idx >= total_rows // 2:
        return "Premium", round(base_price * 1.25, 2)
    return "Standard", round(base_price, 2)


def init_db():
    conn = get_conn()
    cur = conn.cursor()

    cols = [r[1] for r in cur.execute("PRAGMA table_info(bookings)").fetchall()]
    if cols and "user_id" not in cols:
        conn.close()
        os.remove(DB_PATH)
        conn = get_conn()
        cur = conn.cursor()

    cur.executescript(
        """
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            phone TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            password_salt TEXT NOT NULL,
            password_hash TEXT NOT NULL,
            role TEXT NOT NULL DEFAULT 'user',
            completed_bookings INTEGER NOT NULL DEFAULT 0,
            created_at INTEGER NOT NULL
        );

        CREATE TABLE IF NOT EXISTS sessions (
            token TEXT PRIMARY KEY,
            user_id INTEGER NOT NULL,
            created_at INTEGER NOT NULL,
            expires_at INTEGER NOT NULL,
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS cities (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE
        );

        CREATE TABLE IF NOT EXISTS theatres (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            city_id INTEGER NOT NULL,
            name TEXT NOT NULL,
            address TEXT NOT NULL,
            FOREIGN KEY (city_id) REFERENCES cities(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS movies (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            genre TEXT NOT NULL,
            duration_min INTEGER NOT NULL,
            rating TEXT NOT NULL,
            language TEXT NOT NULL,
            accent_color TEXT NOT NULL,
            poster_code TEXT NOT NULL,
            description TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS showtimes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            movie_id INTEGER NOT NULL,
            theatre_id INTEGER NOT NULL,
            screen_name TEXT NOT NULL,
            start_time TEXT NOT NULL,
            rows INTEGER NOT NULL,
            cols INTEGER NOT NULL,
            base_price REAL NOT NULL,
            FOREIGN KEY (movie_id) REFERENCES movies(id) ON DELETE CASCADE,
            FOREIGN KEY (theatre_id) REFERENCES theatres(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS seats (
            showtime_id INTEGER NOT NULL,
            row_idx INTEGER NOT NULL,
            col_idx INTEGER NOT NULL,
            tier TEXT NOT NULL,
            status INTEGER NOT NULL DEFAULT 0,
            price REAL NOT NULL,
            PRIMARY KEY (showtime_id, row_idx, col_idx),
            FOREIGN KEY (showtime_id) REFERENCES showtimes(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS bookings (
            booking_id INTEGER PRIMARY KEY AUTOINCREMENT,
            showtime_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            customer_name TEXT NOT NULL,
            customer_phone TEXT NOT NULL,
            seats_json TEXT NOT NULL,
            original_amount REAL NOT NULL,
            discount_rate REAL NOT NULL DEFAULT 0.0,
            discount_amount REAL NOT NULL DEFAULT 0.0,
            total_amount REAL NOT NULL,
            status TEXT NOT NULL DEFAULT 'CONFIRMED',
            created_at INTEGER NOT NULL,
            FOREIGN KEY (showtime_id) REFERENCES showtimes(id) ON DELETE CASCADE,
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS waitlist (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            showtime_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            customer_name TEXT NOT NULL,
            customer_phone TEXT NOT NULL,
            seats_requested INTEGER NOT NULL,
            priority INTEGER NOT NULL DEFAULT 1,
            created_at INTEGER NOT NULL,
            status TEXT NOT NULL DEFAULT 'WAITING',
            FOREIGN KEY (showtime_id) REFERENCES showtimes(id) ON DELETE CASCADE,
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS seat_holds (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            showtime_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            seats_json TEXT NOT NULL,
            original_amount REAL NOT NULL,
            discount_rate REAL NOT NULL DEFAULT 0.0,
            discount_amount REAL NOT NULL DEFAULT 0.0,
            final_amount REAL NOT NULL,
            status TEXT NOT NULL DEFAULT 'HELD',
            created_at INTEGER NOT NULL,
            expires_at INTEGER NOT NULL,
            FOREIGN KEY (showtime_id) REFERENCES showtimes(id) ON DELETE CASCADE,
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS seat_fifo_queue (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            showtime_id INTEGER NOT NULL,
            row_idx INTEGER NOT NULL,
            col_idx INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            user_name TEXT NOT NULL,
            user_phone TEXT NOT NULL,
            created_at INTEGER NOT NULL,
            status TEXT NOT NULL DEFAULT 'WAITING',
            FOREIGN KEY (showtime_id) REFERENCES showtimes(id) ON DELETE CASCADE,
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        );
        """
    )

    if cur.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0:
        now = int(time.time())
        cur.execute("INSERT OR IGNORE INTO sqlite_sequence (name, seq) VALUES ('bookings', 1000)")

        seed_users = [
            ("9999999999", "Cinema Admin", "admin123", "admin", 0),
            ("9876543210", "Aarav Sharma", "pass123", "user", 1),
            ("9123456789", "Maya Lin", "pass123", "user", 0),
            ("9000000001", "Liam Chen", "pass123", "user", 2),
        ]
        for phone, name, pw, role, comp in seed_users:
            salt, phash = hash_password(pw)
            cur.execute(
                "INSERT INTO users (phone, name, password_salt, password_hash, role, completed_bookings, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (phone, name, salt, phash, role, comp, now),
            )

        cur.executemany("INSERT INTO cities (name) VALUES (?)", [("Bengaluru",), ("Mumbai",), ("Delhi",)])
        cur.executemany(
            "INSERT INTO theatres (city_id, name, address) VALUES (?, ?, ?)",
            [
                (1, "CineDS IMAX Koramangala", "Forum Mall, Bengaluru"),
                (1, "CineDS Orion Gold", "Rajajinagar, Bengaluru"),
                (2, "CineDS Marine Drive", "Nariman Point, Mumbai"),
                (3, "CineDS Connaught Place", "Central Delhi"),
            ],
        )

        movies = [
            ("Interstellar: IMAX Re-Release", "Sci-Fi / Adventure", 169, "PG-13", "English", "#3b82f6", "interstellar",
             "A team of explorers travel through a wormhole in space in an attempt to ensure humanity's survival."),
            ("Dune: Part Two", "Sci-Fi / Epic", 166, "PG-13", "English", "#f59e0b", "dune",
             "Paul Atreides unites with the Fremen while on a warpath of revenge against the conspirators."),
            ("Spider-Man: Beyond the Spider-Verse", "Animation / Action", 140, "PG", "English", "#ef4444", "spider",
             "Miles Morales journeys across the multiverse to protect his family and redefine what it means to be a hero."),
            ("Oppenheimer", "Biography / Drama", 180, "R", "English", "#10b981", "oppenheimer",
             "The story of American scientist J. Robert Oppenheimer and his role in the development of the atomic bomb."),
        ]
        cur.executemany(
            "INSERT INTO movies (title, genre, duration_min, rating, language, accent_color, poster_code, description) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            movies,
        )

        showtimes = [
            (1, 1, "IMAX Laser Screen 1", "Today, 07:00 PM", 8, 12, 12.0),
            (1, 2, "Orion Gold Screen 2", "Today, 10:15 PM", 8, 12, 14.0),
            (2, 1, "Dolby Atmos Hall 2", "Today, 06:30 PM", 8, 12, 11.0),
            (3, 3, "Marine 3D Screen 1", "Today, 05:15 PM", 7, 10, 10.0),
            (4, 4, "CP Heritage Hall", "Today, 08:00 PM", 6, 10, 15.0),
            (2, 3, "Marine Mini Screen 2", "Today, 09:30 PM", 4, 4, 10.0),
        ]
        cur.executemany(
            "INSERT INTO showtimes (movie_id, theatre_id, screen_name, start_time, rows, cols, base_price) VALUES (?, ?, ?, ?, ?, ?, ?)",
            showtimes,
        )

        for st in cur.execute("SELECT id, rows, cols, base_price FROM showtimes").fetchall():
            sid, rows, cols, base_price = st["id"], st["rows"], st["cols"], st["base_price"]
            seat_rows = []
            for r in range(rows):
                for c in range(cols):
                    tier, price = compute_tier_and_price(r, rows, base_price)
                    seat_rows.append((sid, r, c, tier, 0, price))
            cur.executemany(
                "INSERT INTO seats (showtime_id, row_idx, col_idx, tier, status, price) VALUES (?, ?, ?, ?, ?, ?)",
                seat_rows,
            )

        sample_bookings = [
            (1, 2, "Aarav Sharma", "9876543210", [(4, 5), (4, 6)]),
            (1, 4, "Liam Chen", "9000000001", [(5, 5), (5, 6), (5, 7)]),
            (3, 4, "Liam Chen", "9000000001", [(3, 4), (3, 5)]),
            (6, 2, "Aarav Sharma", "9876543210", [(r, c) for r in range(4) for c in range(4) if not (r == 0 and c < 2)]),
        ]
        for sid, uid, cname, cphone, coords in sample_bookings:
            total = 0.0
            seat_objs = []
            for r, c in coords:
                row_data = cur.execute(
                    "SELECT tier, price FROM seats WHERE showtime_id=? AND row_idx=? AND col_idx=?",
                    (sid, r, c),
                ).fetchone()
                if row_data:
                    cur.execute(
                        "UPDATE seats SET status=1 WHERE showtime_id=? AND row_idx=? AND col_idx=?",
                        (sid, r, c),
                    )
                    total += row_data["price"]
                    seat_objs.append(
                        {"row": r, "col": c, "label": f"{chr(65 + r)}{c + 1}", "tier": row_data["tier"], "price": row_data["price"]}
                    )
            cur.execute(
                """
                INSERT INTO bookings (showtime_id, user_id, customer_name, customer_phone, seats_json, original_amount, discount_rate, discount_amount, total_amount, status, created_at)
                VALUES (?, ?, ?, ?, ?, ?, 0.0, 0.0, ?, 'CONFIRMED', ?)
                """,
                (sid, uid, cname, cphone, json.dumps(seat_objs), round(total, 2), round(total, 2), now),
            )

        cur.executemany(
            """
            INSERT INTO waitlist (showtime_id, user_id, customer_name, customer_phone, seats_requested, priority, created_at, status)
            VALUES (?, ?, ?, ?, ?, ?, ?, 'WAITING')
            """,
            [
                (1, 3, "Maya Lin", "9123456789", 2, 3, now - 120),
                (6, 3, "Maya Lin", "9123456789", 2, 3, now - 60),
            ],
        )

    conn.commit()
    conn.close()
