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


def compute_tier_and_price(row_idx, total_rows, base_price):
    if row_idx >= total_rows - 2:
        return "VIP", round(base_price * 1.6, 2)
    if row_idx >= total_rows // 2:
        return "Premium", round(base_price * 1.25, 2)
    return "Standard", round(base_price, 2)


def init_db():
    conn = get_conn()
    cur = conn.cursor()

    cur.executescript(
        """
        CREATE TABLE IF NOT EXISTS movies (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            genre TEXT NOT NULL,
            duration_min INTEGER NOT NULL,
            rating TEXT NOT NULL,
            language TEXT NOT NULL,
            accent_color TEXT NOT NULL,
            description TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS showtimes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            movie_id INTEGER NOT NULL,
            screen_name TEXT NOT NULL,
            start_time TEXT NOT NULL,
            rows INTEGER NOT NULL,
            cols INTEGER NOT NULL,
            base_price REAL NOT NULL,
            FOREIGN KEY (movie_id) REFERENCES movies(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS seats (
            showtime_id INTEGER NOT NULL,
            row_idx INTEGER NOT NULL,
            col_idx INTEGER NOT NULL,
            tier TEXT NOT NULL,
            status INTEGER NOT NULL DEFAULT 0, -- 0=available, 1=booked, 2=blocked
            price REAL NOT NULL,
            PRIMARY KEY (showtime_id, row_idx, col_idx),
            FOREIGN KEY (showtime_id) REFERENCES showtimes(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS bookings (
            booking_id INTEGER PRIMARY KEY AUTOINCREMENT,
            showtime_id INTEGER NOT NULL,
            customer_name TEXT NOT NULL,
            customer_email TEXT NOT NULL,
            seats_json TEXT NOT NULL,
            total_amount REAL NOT NULL,
            status TEXT NOT NULL DEFAULT 'CONFIRMED',
            created_at INTEGER NOT NULL,
            FOREIGN KEY (showtime_id) REFERENCES showtimes(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS waitlist (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            showtime_id INTEGER NOT NULL,
            customer_name TEXT NOT NULL,
            customer_email TEXT NOT NULL,
            seats_requested INTEGER NOT NULL,
            priority INTEGER NOT NULL DEFAULT 1, -- 3=VIP, 2=Member, 1=Standard
            created_at INTEGER NOT NULL,
            status TEXT NOT NULL DEFAULT 'WAITING',
            FOREIGN KEY (showtime_id) REFERENCES showtimes(id) ON DELETE CASCADE
        );
        """
    )

    # Seed data only if empty
    movie_count = cur.execute("SELECT COUNT(*) FROM movies").fetchone()[0]
    if movie_count == 0:
        cur.execute("INSERT INTO sqlite_sequence (name, seq) VALUES ('bookings', 1000)")
        movies = [
            (
                "Interstellar: IMAX Re-Release",
                "Sci-Fi / Adventure",
                169,
                "PG-13",
                "English",
                "#3b82f6",
                "A team of explorers travel through a wormhole in space in an attempt to ensure humanity's survival.",
            ),
            (
                "Dune: Part Two",
                "Sci-Fi / Epic",
                166,
                "PG-13",
                "English",
                "#f59e0b",
                "Paul Atreides unites with the Fremen while on a warpath of revenge against the conspirators.",
            ),
            (
                "Spider-Man: Beyond the Spider-Verse",
                "Animation / Action",
                140,
                "PG",
                "English",
                "#ef4444",
                "Miles Morales journeys across the multiverse to protect his family and redefine what it means to be a hero.",
            ),
            (
                "Oppenheimer",
                "Biography / Drama",
                180,
                "R",
                "English",
                "#10b981",
                "The story of American scientist J. Robert Oppenheimer and his role in the development of the atomic bomb.",
            ),
        ]
        cur.executemany(
            "INSERT INTO movies (title, genre, duration_min, rating, language, accent_color, description) VALUES (?, ?, ?, ?, ?, ?, ?)",
            movies,
        )

        showtimes = [
            (1, "IMAX Laser Screen 1", "Today, 07:00 PM", 8, 12, 12.0),
            (1, "IMAX Laser Screen 1", "Today, 10:15 PM", 8, 12, 14.0),
            (2, "Dolby Atmos Hall 2", "Today, 06:30 PM", 8, 12, 11.0),
            (3, "3D Screen 3", "Today, 05:15 PM", 7, 10, 10.0),
            (4, "Gold Class Screen 4", "Today, 08:00 PM", 6, 10, 15.0),
        ]
        cur.executemany(
            "INSERT INTO showtimes (movie_id, screen_name, start_time, rows, cols, base_price) VALUES (?, ?, ?, ?, ?, ?)",
            showtimes,
        )

        # Populate seats 2D grid for every showtime
        all_showtimes = cur.execute("SELECT id, rows, cols, base_price FROM showtimes").fetchall()
        for st in all_showtimes:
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

        # Seed sample bookings on Showtime 1 so AVL tree & 2D grid are populated immediately
        now = int(time.time())
        sample_bookings = [
            (1, "Aarav Sharma", "aarav@example.com", [(4, 5), (4, 6)]),
            (1, "Maya Lin", "maya@example.com", [(4, 4), (4, 7)]),
            (1, "Liam Chen", "liam@example.com", [(5, 5), (5, 6), (5, 7)]),
            (1, "Sofia Patel", "sofia@example.com", [(7, 4), (7, 5)]),
            (3, "Noah Kim", "noah@example.com", [(3, 4), (3, 5)]),
        ]
        for sid, cname, cemail, coords in sample_bookings:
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
                INSERT INTO bookings (showtime_id, customer_name, customer_email, seats_json, total_amount, status, created_at)
                VALUES (?, ?, ?, ?, ?, 'CONFIRMED', ?)
                """,
                (sid, cname, cemail, json.dumps(seat_objs), round(total, 2), now),
            )

        # Seed sample waitlist on Showtime 1
        cur.executemany(
            """
            INSERT INTO waitlist (showtime_id, customer_name, customer_email, seats_requested, priority, created_at, status)
            VALUES (?, ?, ?, ?, ?, ?, 'WAITING')
            """,
            [
                (1, "Elena Rostova", "elena@example.com", 2, 3, now - 120),
                (1, "Marcus Vance", "marcus@example.com", 3, 2, now - 90),
                (1, "Priya Nair", "priya@example.com", 2, 1, now - 60),
            ],
        )

    conn.commit()
    conn.close()
