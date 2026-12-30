# CineDS — Full-Stack Cinema Ticket Booking System

A full-stack cinema ticket booking application powered by **8 C11 Data Structures** (`2D Array`, `Min-Heap Priority Queue`, `Waitlist Priority Queue`, `AVL Tree`, `Hash Map`, `FIFO Queue`, `Trie`, `Segment Tree`), a **Python 3 HTTP + SQLite3** backend, and a dark-theme **HTML/CSS/JS** frontend.

## Exact Windows Compile & Run Commands

### 1. Compile the C11 Engine & Unit Tests
```powershell
gcc -Wall -Wextra -std=c11 -O2 "c_engine\ds.c" "c_engine\features.c" "c_engine\main.c" -lm -o "c_engine\cinema_engine.exe"
gcc -Wall -Wextra -std=c11 -O2 "c_engine\ds.c" "c_engine\features.c" "c_engine\test_engine.c" -lm -o "c_engine\test_engine.exe"
```

### 2. Run the C Unit Tests (on unrestricted hosts)
```powershell
.\c_engine\test_engine.exe
```

### 3. Run the Full-Stack Application
No external Python packages are required (uses Python 3 standard library `http.server` and `sqlite3`).
```powershell
python backend/server.py
```
Open **http://127.0.0.1:8080** in your browser.

### Demo Accounts
- **Admin (sees & cancels all bookings):** `9999999999` / `admin123`
- **User 1 (0 bookings -> 20% off 1st booking):** `9123456789` / `pass123`
- **User 2 (2 bookings -> 15% off 3rd booking):** `9000000001` / `pass123`
- **User 3 (1 booking -> 0% off):** `9876543210` / `pass123`

## Engine Fallback Note
If Windows Application Control (`WinError 4551`) blocks executing locally compiled unsigned `.exe` binaries on your machine, [ds_engine.py](file:///c:/Users/SHASHANKA/ticket%20v2/backend/ds_engine.py) automatically falls back to a 1-to-1 Python mirror of `c_engine/ds.c` and `c_engine/features.c`, and displays **"Python Fallback (C11 Mirror)"** in the top-right badge on screen.

See [DEMO.md](file:///c:/Users/SHASHANKA/ticket%20v2/DEMO.md) for the 5-minute evaluator demo script and viva Q&A.
