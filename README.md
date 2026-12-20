# CineDS — Full-Stack Cinema Ticket Booking System

**CineDS** is a full-stack online cinema ticket booking application built around core **C11 Data Structures** (**2D Arrays**, **Min-Heap Priority Queue**, **Waitlist Priority Queue**, and **Self-Balancing AVL Tree**), a **Python 3 HTTP + SQLite3** backend, and an interactive **HTML/CSS/JavaScript** frontend.

---

## Architecture Overview

```
┌───────────────────────────┐
│   Frontend (HTML/CSS/JS)  │  Interactive 2D Seat Map, Nearest-Seat Finder,
│   frontend/               │  AVL Booking Lookup/Cancel, Live DS Inspector
└─────────────┬─────────────┘
              │ HTTP / JSON REST API
┌─────────────▼─────────────┐
│  Backend (Python 3.12)    │  ThreadingHTTPServer + Atomic SQLite3 (WAL)
│  backend/server.py        │  Routes requests & persists state in cinema.db
│  backend/ds_engine.py     │  Invokes C11 binary (or 1:1 Python mirror)
└─────────────┬─────────────┘
              │ stdin / stdout JSON protocol
┌─────────────▼─────────────┐
│   C11 DS Engine           │  2D Array (SeatGrid)
│   c_engine/ds.c           │  Min-Heap Priority Queue (Nearest Seat)
│   c_engine/main.c         │  Waitlist Priority Queue (VIP > Member > Std)
└───────────────────────────┘  AVL Tree (Booking Index)
```

---

## Where Each Data Structure Is Used

### 1. 2D Array (`SeatGrid`)
- **Where:** `c_engine/ds.h`, `c_engine/ds.c` (`grid_init`, `grid_is_valid`, `grid_available_count`, `grid_book_seat`, `grid_release_seat`), mirrored in `backend/ds_engine.py`, and stored per showtime in SQLite (`seats` table).
- **Purpose:** Models each cinema auditorium as a `rows × cols` matrix (`Seat cells[MAX_ROWS][MAX_COLS]`).
- **How it's used:**
  - **Seat Availability & Pricing:** Each cell stores `(row, col, tier, status, price)`. Front rows are `Standard`, middle rows are `Premium` (`1.25×`), and back rows are `VIP` (`1.6×`).
  - **Manual Booking & Release:** `O(1)` direct coordinate access (`cells[row][col]`) to validate availability, mark seats `SEAT_BOOKED`, or release seats back to `SEAT_AVAILABLE` on cancellation.
  - **Contiguous Block Scanning:** Row-wise sliding window scans over the 2D array to find `K` adjacent available seats in the same row.

### 2. Min-Heap Priority Queue (`MinHeap`)
- **Where:** `c_engine/ds.h`, `c_engine/ds.c` (`heap_init`, `heap_push`, `heap_pop`, `allocate_nearest_seats`), used by `/api/bookings/nearest/preview`, `/api/bookings/nearest`, and `/api/ds-inspector/<id>`.
- **Purpose:** Powers **Smart Nearest-Seat Allocation** without sorting the entire auditorium.
- **How it's used:**
  - Computes the Euclidean distance from each available seat `(r, c)` (or contiguous `K`-seat block center) to an anchor point — either the auditorium's **Sweet Spot** `(sweet_row, sweet_col)` or any user-chosen anchor seat (`Shift+Click` on the UI).
  - Pushes candidates into a binary Min-Heap (`O(log N)` per push) and pops the minimum-distance seat(s) (`O(log N)` per pop).
  - **Contiguous Group Mode:** First pushes all valid `K`-seat contiguous blocks into the Min-Heap and pops the closest block. If no contiguous block of size `K` exists, it automatically falls back to popping the `K` closest individual seats from the Min-Heap.

### 3. Waitlist Priority Queue (`WaitlistPQ`)
- **Where:** `c_engine/ds.h`, `c_engine/ds.c` (`waitlist_init`, `waitlist_push`, `waitlist_pop`), backed by the `waitlist` table in `backend/db.py`, and triggered during `/api/waitlist` and `/api/bookings/cancel`.
- **Purpose:** Manages customers waiting for tickets when a showtime is sold out or preferred seats are unavailable.
- **How it's used:**
  - Binary heap ordered by `(priority DESC, created_at ASC, id ASC)` so **VIP (`priority=3`) > Member (`priority=2`) > Standard (`priority=1`)**, with strict FIFO tie-breaking within the same tier.
  - **Auto-Promotion on Cancellation:** Whenever a booking is cancelled, the engine pops the highest-priority eligible waitlist entry whose `seats_requested <= available_after` and automatically allocates their nearest seats via the Min-Heap.

### 4. Self-Balancing AVL Tree (`AVLNode`)
- **Where:** `c_engine/ds.h`, `c_engine/ds.c` (`avl_insert`, `avl_search`, `avl_delete`, `avl_height`, `avl_balance_factor`, `avl_count`), used during `/api/bookings/cancel`, `/api/bookings/<id>`, and `/api/ds-inspector/<id>`.
- **Purpose:** Indexes all active bookings by `booking_id` while guaranteeing worst-case `O(log B)` operations even when booking IDs are inserted sequentially (`1001, 1002, 1003, ...`).
- **How it's used:**
  - **Fast Lookup & Cancellation:** `avl_search` locates the booking in `O(log B)` time, retrieves its seat coordinates to release them in the 2D Array, and `avl_delete` removes the node while rebalancing via **LL, RR, LR, and RL rotations** to keep `|balance_factor| <= 1`.
  - **Live Inspector:** In-order traversal outputs all active bookings sorted by `booking_id` along with each node's subtree height and balance factor.

---

## Complexity Summary

| Operation | Data Structure | Time Complexity |
| :--- | :--- | :--- |
| Check / Book / Release a seat | 2D Array (`SeatGrid`) | `O(1)` |
| Find `K` nearest seats | Min-Heap (`MinHeap`) | `O((R·C) log(R·C))` |
| Add / Pop waitlist customer | Priority Queue (`WaitlistPQ`) | `O(log W)` |
| Lookup / Insert / Cancel booking | AVL Tree (`AVLNode`) | `O(log B)` |

*(Where `R × C` = auditorium dimensions, `W` = waitlist size, `B` = active bookings.)*

---

## Key Features & Edge Cases Handled

- **Interactive 2D Seat Map:** Visualizes Standard, Premium, VIP, Selected, Nearest-Preview, Booked, and Sweet-Spot (`★`) seats.
- **Double-Booking Prevention:** Atomic `DB_LOCK` + SQLite WAL transactions + 2D Array validation reject concurrent or duplicate seat selections with `409 Conflict`.
- **Smart Nearest-Seat Preview & Auto-Book:** Preview exact Euclidean distances and total price on the 2D map before confirming, with optional tier filtering (`Standard`, `Premium`, `VIP`) and contiguous-group toggle.
- **Contiguous Fallback:** If `K` adjacent seats aren't available in any row, the allocator gracefully falls back to the `K` nearest individual seats.
- **Safe Cancellation & Waitlist Promotion:** Prevents cancelling non-existent or already-cancelled bookings (`404`/`409`), releases seats in the 2D Array, rebalances the AVL Tree, and auto-promotes the highest-priority eligible waitlist customer.
- **Input & Boundary Validation:** Rejects out-of-bounds coordinates, empty customer names, invalid booking IDs, and bookings exceeding 16 seats.
- **Live DS Inspector:** Real-time view of the 2D Array dimensions/occupancy, Min-Heap top-8 nearest seats, AVL Tree height/balance factor/in-order nodes, and Waitlist Priority Queue order.

---

## Project Structure

```
ticket v2/
├── c_engine/
│   ├── ds.h               # C structs & prototypes (2D Array, MinHeap, WaitlistPQ, AVL)
│   ├── ds.c               # C11 implementations of all 4 data structures
│   ├── main.c             # CLI JSON engine (NEAREST, BOOK_MANUAL, CANCEL, INSPECT)
│   ├── test_engine.c      # C unit tests for all data structures & edge cases
│   ├── cinema_engine.exe  # Compiled C engine binary
│   └── test_engine.exe    # Compiled C unit test binary
├── backend/
│   ├── db.py              # SQLite3 schema, WAL setup, and seed data
│   ├── ds_engine.py       # C engine bridge + 1:1 Python mirror fallback
│   ├── server.py          # ThreadingHTTPServer REST API + static file server
│   └── cinema.db          # SQLite3 database (auto-created on startup)
├── frontend/
│   ├── index.html         # Single-page cinema booking UI
│   ├── styles.css         # Dark-mode responsive styling
│   └── app.js             # Seat map, nearest-seat finder, bookings, DS inspector
└── README.md
```

---

## REST API Endpoints

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/api/health` | Server health check |
| `GET` | `/api/movies` | List all movies and showtimes with live seat counts |
| `GET` | `/api/showtimes/<id>/seats` | Get 2D seat grid and sweet-spot coordinates |
| `POST` | `/api/bookings` | Book manually selected seats |
| `POST` | `/api/bookings/nearest/preview` | Preview `K` nearest seats via Min-Heap |
| `POST` | `/api/bookings/nearest` | Auto-book `K` nearest seats via Min-Heap |
| `GET` | `/api/bookings` | List all bookings |
| `GET` | `/api/bookings/<id>` | Lookup booking by ID |
| `POST` | `/api/bookings/cancel` | Cancel booking (AVL delete + 2D release + Waitlist promote) |
| `POST` | `/api/waitlist` | Add customer to Waitlist Priority Queue |
| `GET` | `/api/waitlist/<showtime_id>` | View ordered waitlist for a showtime |
| `GET` | `/api/ds-inspector/<showtime_id>` | Inspect live 2D Array, Min-Heap, AVL Tree & Waitlist PQ |

---

## Setup & Running

### 1. Run the Full-Stack Application
No external Python packages are required (uses Python 3 standard library `http.server` and `sqlite3`).

```powershell
python backend/server.py
```

Open **http://127.0.0.1:8080** in your browser.

### 2. Recompiling the C Engine (Optional)
```powershell
gcc -Wall -Wextra -std=c11 -O2 c_engine/ds.c c_engine/main.c -lm -o c_engine/cinema_engine.exe
gcc -Wall -Wextra -std=c11 -O2 c_engine/ds.c c_engine/test_engine.c -lm -o c_engine/test_engine.exe
```

> **Note for locked-down Windows hosts:** If Windows Application Control (`WinError 4551`) blocks executing locally compiled unsigned `.exe` binaries, `backend/ds_engine.py` automatically falls back to its 1-to-1 Python mirror of `c_engine/ds.c` so the application runs without interruption. On Linux/macOS or unrestricted Windows hosts, `cinema_engine.exe` executes directly.
