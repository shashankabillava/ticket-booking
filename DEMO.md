# CineDS — 5-Minute Evaluator Demo & Viva Guide

## 1. 5-Minute Live Demo Script

1. **Minute 0:00 – 0:45 | Architecture & Auth (RBAC + Hash Map Coupon)**
   - Open `http://127.0.0.1:8080` and click **How It Works** in the top bar so evaluators can watch every data structure update live.
   - Click **Login / Register** -> log in as `9123456789` / `pass123` (Maya Lin, 0 completed bookings). Point out the **20% OFF Next** badge (computed by the **Hash Map** keyed by phone number).
2. **Minute 0:45 – 1:45 | City -> Theatre -> Trie Search -> Group Finder (Segment Tree)**
   - Use the **City** and **Theatre** dropdowns (`Bengaluru` -> `CineDS IMAX Koramangala`).
   - Type `"Int"` or `"Dune"` in the **Trie Prefix Search** bar to show live autocomplete suggestions.
   - Switch to **Group Finder**, enter `4` adjacent seats, and click **Find Showtimes** (powered by the **Segment Tree** range-max query). Click **Select Showtime** to jump straight to the seat map.
3. **Minute 1:45 – 2:45 | 2D Array Seat Map & Min-Heap Nearest-Seat Allocation**
   - Point out the **VIP / Premium / Standard** price-grouped seat map and the Sweet Spot (`★`).
   - In **Smart Nearest-Seat Finder**, enter `2` seats and click **Preview Nearest** -> show the **Min-Heap** distance calculation and **20% Hash Map Coupon** breakdown (Original, Discount, Final price).
4. **Minute 2:45 – 3:45 | 2-Minute Server-Enforced Hold & Per-Seat FIFO Queue**
   - Click **Hold Nearest (2m)** -> show the live `02:00` countdown banner. Refresh the page (`F5`) to prove the hold is server-enforced in SQLite and restores automatically.
   - Open a second browser/incognito window, log in as `9000000001` / `pass123` (Liam Chen, 15% off 3rd booking), and click one of the orange **Held** seats -> show that he is placed in the **FIFO Queue** at position `#1`.
   - Back in Window 1, click **Fail / Cancel Payment** -> show Window 2 automatically receiving the promoted 2-minute hold! Complete payment in Window 2 (**Pay Now**).
5. **Minute 3:45 – 5:00 | AVL Tree Cancellation, RBAC & Waitlist Priority Queue**
   - Go to **My Bookings & Cancel** -> show Liam only sees his own bookings.
   - Log in as Admin (`9999999999` / `admin123`) -> show Admin sees **all** bookings. Search a Booking ID (`AVL Search`), cancel it, and show **Waitlist & DS Inspector** updating the **AVL Tree** height/balance factor and **Waitlist Priority Queue** (without ever touching held seats).

---

## 2. Data Structures Reference & Viva Questions

### 1. 2D Array (`SeatGrid`)
- **File & Functions:** `c_engine/ds.h`, `c_engine/ds.c` (`grid_init`, `grid_is_valid`, `grid_available_count`, `grid_book_seat`, `grid_release_seat`).
- **Why chosen:** Cinema halls are naturally 2D grids of rows and columns; a 2D array gives `O(1)` direct indexing by `(row, col)` and cache-friendly row-wise scanning for contiguous seats.
- **Time Complexity:** `O(1)` lookup/book/release; `O(R · C)` full-grid scan.
- **Viva Q&A:**
  1. *Why not a 1D array or linked list?* Direct `(row, col)` indexing in a 2D array avoids pointer chasing and makes adjacent-seat row checks trivial.
  2. *How are seat prices and tiers represented?* Each `Seat` struct in `cells[r][c]` stores its `tier` (`Standard`, `Premium`, `VIP`) and `price`.
  3. *What happens if someone sends out-of-bounds coordinates?* `grid_is_valid` checks `0 <= row < rows && 0 <= col < cols` before any array access.

### 2. Min-Heap Priority Queue (`MinHeap`)
- **File & Functions:** `c_engine/ds.h`, `c_engine/ds.c` (`heap_init`, `heap_push`, `heap_pop`, `allocate_nearest_seats`).
- **Why chosen:** Finding the `K` closest seats to the sweet spot (or an anchor seat) without sorting all `R · C` seats every time.
- **Time Complexity:** `O(log(R · C))` per push/pop; `O((R · C) log(R · C))` worst-case allocation.
- **Viva Q&A:**
  1. *How do you keep groups together?* Phase 1 scans each row with a sliding window of size `K` and pushes valid contiguous blocks into the Min-Heap ordered by block-center distance to the anchor.
  2. *What if no contiguous block of size K exists?* Phase 2 falls back to pushing individual available seats into the Min-Heap and popping the `K` closest.
  3. *How are ties in distance broken?* Smaller row index first, then smaller column index.

### 3. Waitlist Priority Queue (`WaitlistPQ`)
- **File & Functions:** `c_engine/ds.h`, `c_engine/ds.c` (`waitlist_init`, `waitlist_push`, `waitlist_pop`).
- **Why chosen:** Sold-out showtimes must promote VIP/Member users ahead of Standard users while preserving FIFO order within the same tier.
- **Time Complexity:** `O(log W)` insert and extract-max (`W` = waiting users).
- **Viva Q&A:**
  1. *How do you prevent starvation or unfairness within the same tier?* `waitlist_higher` compares `priority` descending, then `created_at` ascending (FIFO tie-breaker).
  2. *How do you ensure waitlist promotion doesn't steal a seat currently held in payment?* `backend/server.py` overlays active `HELD` seats as unavailable (`status = 2`) before running `NEAREST` allocation for the promoted user.
  3. *What if the top waitlist user needs 4 seats but only 2 were freed?* The loop pops and checks `seats_requested <= available_after`, promoting the highest-priority user who fits.

### 4. Self-Balancing AVL Tree (`AVLNode`)
- **File & Functions:** `c_engine/ds.h`, `c_engine/ds.c` (`avl_insert`, `avl_search`, `avl_delete`, `rebalance`, `rotate_left`, `rotate_right`).
- **Why chosen:** Booking IDs are auto-incremented sequentially (`1001, 1002, 1003...`). A plain BST would degenerate into a `O(B)` linked list; an AVL Tree guarantees `O(log B)` height via rotations.
- **Time Complexity:** `O(log B)` search, insert, and delete (`B` = active bookings).
- **Viva Q&A:**
  1. *Why AVL over a Red-Black Tree?* AVL trees are more strictly balanced (`|bf| <= 1`), giving slightly faster lookups for read-heavy booking queries.
  2. *Which rotations are implemented?* All four: LL (`rotate_right`), RR (`rotate_left`), LR (`rotate_left` then `rotate_right`), and RL (`rotate_right` then `rotate_left`).
  3. *How is cancellation handled?* `avl_search` finds the booking's seat coordinates to release them in the 2D Array, then `avl_delete` removes the node and rebalances the tree.

### 5. Hash Map (`PhoneHashMap`)
- **File & Functions:** `c_engine/features.h`, `c_engine/features.c` (`hm_init`, `hm_put`, `hm_get`, `hm_increment`, `hm_coupon_rate`).
- **Why chosen:** Instant `O(1)` average lookup of a customer's completed booking count by phone number to compute loyalty coupons (`20%` off 1st, `15%` off every 3rd).
- **Time Complexity:** `O(1)` average, `O(N)` worst-case.
- **Viva Q&A:**
  1. *Which hash function and collision strategy are used?* `djb2` string hash with separate chaining (`HASH_BUCKETS = 64`).
  2. *How is the coupon rule evaluated?* `completed_bookings == 0` -> `20%`; `(completed_bookings + 1) % 3 == 0` -> `15%`; otherwise `0%`.
  3. *Why key by phone instead of name?* Phone numbers are unique per user account.

### 6. FIFO Queue (`SeatFIFOQueue`)
- **File & Functions:** `c_engine/features.h`, `c_engine/features.c` (`fifo_init`, `fifo_enqueue`, `fifo_dequeue`, `fifo_position`, `fifo_remove`), enforced server-side in `backend/server.py` + `seat_fifo_queue` table.
- **Why chosen:** When a seat is held in a 2-minute payment window, waiting users must be served strictly First-In, First-Out if the hold fails or expires.
- **Time Complexity:** `O(1)` enqueue/dequeue; `O(Q)` position lookup.
- **Viva Q&A:**
  1. *How is the 2-minute hold enforced if the user closes or refreshes their browser?* `seat_holds.expires_at` is stored in SQLite; `_sweep_expired_holds()` runs on every API request and promotes the next FIFO user even if the original user never comes back.
  2. *Can the same user join the same seat's queue twice?* No, `fifo_position` / SQLite check prevents duplicate entries.
  3. *What happens when a user is promoted from the FIFO queue?* They immediately receive a fresh 120-second `HELD` record with their own Hash Map coupon applied.

### 7. Trie (`TrieNode`)
- **File & Functions:** `c_engine/features.h`, `c_engine/features.c` (`trie_create`, `trie_insert`, `trie_search_prefix`, `trie_free`).
- **Why chosen:** Instant prefix autocomplete across movies, theatres, and cities as the user types.
- **Time Complexity:** `O(L + K)` where `L` is prefix length and `K` is total characters in returned suggestions.
- **Viva Q&A:**
  1. *Why a Trie instead of SQL `LIKE '%q%'`?* A Trie searches in time proportional to the prefix length `L`, independent of total catalog size.
  2. *How do you handle case-insensitivity?* Characters are lowercased via `tolower()` during both `trie_insert` and `trie_search_prefix`.
  3. *What if there are hundreds of matches?* `trie_collect` caps results at `MAX_SUGGESTIONS = 10`.

### 8. Segment Tree (`ShowtimeSegTree`)
- **File & Functions:** `c_engine/features.h`, `c_engine/features.c` (`segtree_build`, `segtree_update`, `segtree_query_max`, `segtree_find_at_least`).
- **Why chosen:** Group Finder needs to quickly find all showtimes with at least `N` contiguous available seats.
- **Time Complexity:** `O(S)` build, `O(log S)` range-max query/update, `O(k + log S)` pruned search (`S` = showtimes).
- **Viva Q&A:**
  1. *How does `segtree_find_at_least` avoid scanning every showtime?* If an internal node's `tree[node] < min_needed`, the entire subtree is pruned immediately.
  2. *Does Group Finder count held seats as available?* No, active `HELD` seats are overlaid as unavailable before computing each showtime's max contiguous run.
  3. *What does `segtree_query_max(0, S-1)` return?* The largest contiguous group size available across all showtimes.
