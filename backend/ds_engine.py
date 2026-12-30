import json
import math
import os
import subprocess

C_ENGINE_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "c_engine",
    "cinema_engine.exe",
)

TIER_MAP = {"Standard": 0, "Premium": 1, "VIP": 2}
TIER_NAMES = {0: "Standard", 1: "Premium", 2: "VIP"}


def _seat_label(r, c):
    return f"{chr(65 + r)}{c + 1}"


def _build_engine_input(showtime, seats_rows, bookings_rows, waitlist_rows, cmd_line):
    rows = showtime["rows"]
    cols = showtime["cols"]
    base_price = showtime["base_price"]

    grid = [[0] * cols for _ in range(rows)]
    for s in seats_rows:
        grid[s["row_idx"]][s["col_idx"]] = s["status"]

    lines = [f"GRID {rows} {cols} {base_price:.2f}"]
    for r in range(rows):
        lines.append(" ".join(str(grid[r][c]) for c in range(cols)))

    active_bookings = [b for b in bookings_rows if b["status"] == "CONFIRMED"]
    lines.append(f"BOOKINGS {len(active_bookings)}")
    for b in active_bookings:
        seats = json.loads(b["seats_json"])
        coords = " ".join(f"{s['row']} {s['col']}" for s in seats)
        cname = str(b["customer_name"]).replace("\n", " ").replace("|", " ")
        lines.append(f"{b['booking_id']} {b['showtime_id']} 1 {len(seats)} {coords} | {cname}")

    waiting = [w for w in waitlist_rows if w["status"] == "WAITING"]
    lines.append(f"WAITLIST {len(waiting)}")
    for w in waiting:
        cname = str(w["customer_name"]).replace("\n", " ").replace("|", " ")
        lines.append(f"{w['id']} {w['priority']} {int(w['created_at'])} {w['seats_requested']} | {cname}")

    lines.append(f"CMD {cmd_line}")
    return "\n".join(lines) + "\n"


# =====================================================================
# 1-to-1 Mirror of c_engine/ds.c (used if OS blocks unsigned .exe)
# =====================================================================

class _MinHeap:
    def __init__(self):
        self.nodes = []

    @staticmethod
    def _less(a, b):
        if abs(a[0] - b[0]) > 1e-6:
            return a[0] < b[0]
        if a[1] != b[1]:
            return a[1] < b[1]
        return a[2] < b[2]

    def push(self, dist, row, col, span_len=1):
        self.nodes.append((dist, row, col, span_len))
        idx = len(self.nodes) - 1
        while idx > 0:
            parent = (idx - 1) // 2
            if self._less(self.nodes[idx], self.nodes[parent]):
                self.nodes[idx], self.nodes[parent] = self.nodes[parent], self.nodes[idx]
                idx = parent
            else:
                break

    def pop(self):
        if not self.nodes:
            return None
        top = self.nodes[0]
        last = self.nodes.pop()
        if self.nodes:
            self.nodes[0] = last
            idx = 0
            n = len(self.nodes)
            while True:
                left = 2 * idx + 1
                right = 2 * idx + 2
                smallest = idx
                if left < n and self._less(self.nodes[left], self.nodes[smallest]):
                    smallest = left
                if right < n and self._less(self.nodes[right], self.nodes[smallest]):
                    smallest = right
                if smallest != idx:
                    self.nodes[idx], self.nodes[smallest] = self.nodes[smallest], self.nodes[idx]
                    idx = smallest
                else:
                    break
        return top


class _WaitlistPQ:
    def __init__(self):
        self.items = []

    @staticmethod
    def _higher(a, b):
        if a["priority"] != b["priority"]:
            return a["priority"] > b["priority"]
        if a["created_at"] != b["created_at"]:
            return a["created_at"] < b["created_at"]
        return a["id"] < b["id"]

    def push(self, entry):
        self.items.append(entry)
        idx = len(self.items) - 1
        while idx > 0:
            parent = (idx - 1) // 2
            if self._higher(self.items[idx], self.items[parent]):
                self.items[idx], self.items[parent] = self.items[parent], self.items[idx]
                idx = parent
            else:
                break

    def pop(self):
        if not self.items:
            return None
        top = self.items[0]
        last = self.items.pop()
        if self.items:
            self.items[0] = last
            idx = 0
            n = len(self.items)
            while True:
                left = 2 * idx + 1
                right = 2 * idx + 2
                best = idx
                if left < n and self._higher(self.items[left], self.items[best]):
                    best = left
                if right < n and self._higher(self.items[right], self.items[best]):
                    best = right
                if best != idx:
                    self.items[idx], self.items[best] = self.items[best], self.items[idx]
                    idx = best
                else:
                    break
        return top


class _AVLNode:
    def __init__(self, data):
        self.data = data
        self.left = None
        self.right = None
        self.height = 1


class _AVLTree:
    def __init__(self):
        self.root = None

    @staticmethod
    def _h(node):
        return node.height if node else 0

    @classmethod
    def _bf(cls, node):
        return (cls._h(node.left) - cls._h(node.right)) if node else 0

    @classmethod
    def _upd(cls, node):
        if node:
            node.height = 1 + max(cls._h(node.left), cls._h(node.right))

    @classmethod
    def _rot_right(cls, y):
        x = y.left
        t2 = x.right
        x.right = y
        y.left = t2
        cls._upd(y)
        cls._upd(x)
        return x

    @classmethod
    def _rot_left(cls, x):
        y = x.right
        t2 = y.left
        y.left = x
        x.right = t2
        cls._upd(x)
        cls._upd(y)
        return y

    @classmethod
    def _rebalance(cls, node):
        cls._upd(node)
        bf = cls._bf(node)
        if bf > 1:
            if cls._bf(node.left) < 0:
                node.left = cls._rot_left(node.left)
            return cls._rot_right(node)
        if bf < -1:
            if cls._bf(node.right) > 0:
                node.right = cls._rot_right(node.right)
            return cls._rot_left(node)
        return node

    def insert(self, rec):
        def _ins(node, r):
            if not node:
                return _AVLNode(r)
            if r["booking_id"] < node.data["booking_id"]:
                node.left = _ins(node.left, r)
            elif r["booking_id"] > node.data["booking_id"]:
                node.right = _ins(node.right, r)
            else:
                node.data = r
                return node
            return self._rebalance(node)

        self.root = _ins(self.root, rec)

    def search(self, booking_id):
        curr = self.root
        while curr:
            if booking_id < curr.data["booking_id"]:
                curr = curr.left
            elif booking_id > curr.data["booking_id"]:
                curr = curr.right
            else:
                return curr.data
        return None

    def delete(self, booking_id):
        deleted = False

        def _min_node(n):
            while n and n.left:
                n = n.left
            return n

        def _del(node, bid):
            nonlocal deleted
            if not node:
                return None
            if bid < node.data["booking_id"]:
                node.left = _del(node.left, bid)
            elif bid > node.data["booking_id"]:
                node.right = _del(node.right, bid)
            else:
                deleted = True
                if not node.left:
                    return node.right
                if not node.right:
                    return node.left
                succ = _min_node(node.right)
                node.data = succ.data
                node.right = _del(node.right, succ.data["booking_id"])
            return self._rebalance(node)

        self.root = _del(self.root, booking_id)
        return deleted

    def inorder(self):
        out = []

        def _walk(n):
            if not n:
                return
            _walk(n.left)
            out.append(
                {
                    "booking_id": n.data["booking_id"],
                    "active": True,
                    "seat_count": len(n.data["seats"]),
                    "height": n.height,
                    "bf": self._bf(n),
                    "customer": n.data["customer_name"],
                }
            )
            _walk(n.right)

        _walk(self.root)
        return out


def _run_python_mirror(showtime, seats_rows, bookings_rows, waitlist_rows, cmd_name, args):
    rows = showtime["rows"]
    cols = showtime["cols"]
    sweet_row = min(rows - 1, (rows * 6) // 10)
    sweet_col = cols // 2

    # 2D Array
    grid = [[None] * cols for _ in range(rows)]
    for s in seats_rows:
        grid[s["row_idx"]][s["col_idx"]] = {
            "row": s["row_idx"],
            "col": s["col_idx"],
            "tier": s["tier"],
            "tier_id": TIER_MAP.get(s["tier"], 0),
            "status": s["status"],
            "price": s["price"],
        }

    def available_count():
        return sum(1 for r in range(rows) for c in range(cols) if grid[r][c]["status"] == 0)

    # AVL Tree
    avl = _AVLTree()
    for b in bookings_rows:
        if b["status"] == "CONFIRMED":
            avl.insert(
                {
                    "booking_id": b["booking_id"],
                    "customer_name": b["customer_name"],
                    "seats": json.loads(b["seats_json"]),
                }
            )

    # Waitlist Priority Queue
    wpq = _WaitlistPQ()
    for w in waitlist_rows:
        if w["status"] == "WAITING":
            wpq.push(dict(w))

    if cmd_name == "NEAREST":
        anchor_r, anchor_c, k, prefer_contig, tier_filter = args
        if anchor_r < 0 or anchor_r >= rows:
            anchor_r = sweet_row
        if anchor_c < 0 or anchor_c >= cols:
            anchor_c = sweet_col
        if k <= 0 or k > 16:
            return {"ok": False, "error": "Seat count must be between 1 and 16"}

        used_contig = False
        chosen = []
        heap_candidates = 0

        if prefer_contig and k > 1 and k <= cols:
            h = _MinHeap()
            for r in range(rows):
                run = 0
                for c in range(cols):
                    cell = grid[r][c]
                    ok = cell["status"] == 0 and (tier_filter < 0 or cell["tier_id"] == tier_filter)
                    if ok:
                        run += 1
                        if run >= k:
                            sc = c - k + 1
                            bc = sc + (k - 1) / 2.0
                            dist = math.hypot(r - anchor_r, bc - anchor_c)
                            h.push(dist, r, sc, k)
                    else:
                        run = 0
            heap_candidates = len(h.nodes)
            if h.nodes:
                _, br, bc, _ = h.pop()
                used_contig = True
                for i in range(k):
                    c_idx = bc + i
                    cell = grid[br][c_idx]
                    chosen.append((br, c_idx, math.hypot(br - anchor_r, c_idx - anchor_c), cell))

        if not chosen:
            h = _MinHeap()
            for r in range(rows):
                for c in range(cols):
                    cell = grid[r][c]
                    if cell["status"] == 0 and (tier_filter < 0 or cell["tier_id"] == tier_filter):
                        dist = math.hypot(r - anchor_r, c - anchor_c)
                        h.push(dist, r, c, 1)
            heap_candidates = len(h.nodes)
            if len(h.nodes) < k:
                return {"ok": False, "error": "Not enough matching seats available", "available": available_count()}
            for _ in range(k):
                dist, r, c, _ = h.pop()
                chosen.append((r, c, dist, grid[r][c]))

        seats_out = []
        total = 0.0
        for r, c, dist, cell in chosen:
            total += cell["price"]
            seats_out.append(
                {
                    "row": r,
                    "col": c,
                    "label": _seat_label(r, c),
                    "distance": round(dist, 3),
                    "tier": cell["tier"],
                    "price": cell["price"],
                }
            )
        return {
            "ok": True,
            "used_contiguous": used_contig,
            "heap_candidates": heap_candidates,
            "seats": seats_out,
            "total_price": round(total, 2),
        }

    if cmd_name == "BOOK_MANUAL":
        coords = args
        if not coords or len(coords) > 16:
            return {"ok": False, "error": "Select between 1 and 16 seats"}
        seen = set()
        for r, c in coords:
            if r < 0 or r >= rows or c < 0 or c >= cols:
                return {"ok": False, "error": "Seat out of bounds"}
            if (r, c) in seen:
                return {"ok": False, "error": f"Duplicate seat {_seat_label(r, c)}"}
            seen.add((r, c))
            if grid[r][c]["status"] != 0:
                return {"ok": False, "error": f"Seat {_seat_label(r, c)} is not available"}

        seats_out = []
        total = 0.0
        for r, c in coords:
            grid[r][c]["status"] = 1
            cell = grid[r][c]
            total += cell["price"]
            seats_out.append(
                {"row": r, "col": c, "label": _seat_label(r, c), "tier": cell["tier"], "price": cell["price"]}
            )
        return {
            "ok": True,
            "seats": seats_out,
            "total_price": round(total, 2),
            "available_after": available_count(),
        }

    if cmd_name == "CANCEL":
        booking_id = args[0]
        h_before = _AVLTree._h(avl.root)
        found = avl.search(booking_id)
        if not found:
            return {"ok": False, "error": f"Booking ID {booking_id} not found in AVL tree"}
        released = []
        for s in found["seats"]:
            r, c = s["row"], s["col"]
            if 0 <= r < rows and 0 <= c < cols and grid[r][c]["status"] == 1:
                grid[r][c]["status"] = 0
            released.append({"row": r, "col": c, "label": _seat_label(r, c)})
        avl.delete(booking_id)
        h_after = _AVLTree._h(avl.root)
        avail_after = available_count()

        promoted = None
        while True:
            cand = wpq.pop()
            if not cand:
                break
            if cand["seats_requested"] <= avail_after:
                promoted = {
                    "id": cand["id"],
                    "priority": cand["priority"],
                    "seats_requested": cand["seats_requested"],
                    "customer": cand["customer_name"],
                }
                break

        return {
            "ok": True,
            "booking_id": booking_id,
            "avl_height_before": h_before,
            "avl_height_after": h_after,
            "available_after": avail_after,
            "released_seats": released,
            "promoted_waitlist": promoted,
        }

    if cmd_name == "INSPECT":
        anchor_r, anchor_c = args
        if anchor_r < 0 or anchor_r >= rows:
            anchor_r = sweet_row
        if anchor_c < 0 or anchor_c >= cols:
            anchor_c = sweet_col
        h = _MinHeap()
        for r in range(rows):
            for c in range(cols):
                if grid[r][c]["status"] == 0:
                    h.push(math.hypot(r - anchor_r, c - anchor_c), r, c, 1)
        heap_size = len(h.nodes)
        top_nearest = []
        for _ in range(min(8, heap_size)):
            dist, r, c, _ = h.pop()
            top_nearest.append({"label": _seat_label(r, c), "row": r, "col": c, "distance": round(dist, 3)})

        ordered_wl = []
        while True:
            w = wpq.pop()
            if not w:
                break
            ordered_wl.append(
                {
                    "id": w["id"],
                    "priority": w["priority"],
                    "seats_requested": w["seats_requested"],
                    "customer": w["customer_name"],
                }
            )

        avail = available_count()
        total = rows * cols
        inorder = avl.inorder()
        return {
            "ok": True,
            "grid": {
                "rows": rows,
                "cols": cols,
                "total": total,
                "available": avail,
                "booked": total - avail,
                "sweet_row": sweet_row,
                "sweet_col": sweet_col,
            },
            "heap": {"size": heap_size, "top_nearest": top_nearest},
            "avl": {
                "node_count": len(inorder),
                "height": _AVLTree._h(avl.root),
                "balance_factor": _AVLTree._bf(avl.root),
                "inorder": inorder,
            },
            "waitlist": {"size": len(ordered_wl), "ordered": ordered_wl},
        }

    return {"ok": False, "error": "Unknown command"}


def execute_ds_command(showtime, seats_rows, bookings_rows, waitlist_rows, cmd_name, args):
    if cmd_name == "NEAREST":
        cmd_line = f"NEAREST {' '.join(str(x) for x in args)}"
    elif cmd_name == "BOOK_MANUAL":
        flat = " ".join(f"{r} {c}" for r, c in args)
        cmd_line = f"BOOK_MANUAL {len(args)} {flat}"
    elif cmd_name == "CANCEL":
        cmd_line = f"CANCEL {args[0]}"
    elif cmd_name == "INSPECT":
        cmd_line = f"INSPECT {args[0]} {args[1]}"
    else:
        return {"ok": False, "error": f"Unknown command: {cmd_name}"}

    if os.path.exists(C_ENGINE_PATH):
        payload = _build_engine_input(showtime, seats_rows, bookings_rows, waitlist_rows, cmd_line)
        try:
            proc = subprocess.run(
                [C_ENGINE_PATH],
                input=payload,
                text=True,
                capture_output=True,
                timeout=5,
            )
            if proc.returncode == 0 and proc.stdout.strip():
                res = json.loads(proc.stdout.strip())
                res["engine_mode"] = "c_binary"
                return res
        except (OSError, subprocess.SubprocessError, json.JSONDecodeError):
            pass

    res = _run_python_mirror(showtime, seats_rows, bookings_rows, waitlist_rows, cmd_name, args)
    res["engine_mode"] = "c_mirror_python"
    return res


def _run_feature_mirror(feat_name, data):
    if feat_name == "COUPON":
        phone = data["phone"]
        original_price = float(data["original_price"])
        phone_counts = data["phone_counts"]  # list of (phone, count)
        # Chaining Hash Map mirror (64 buckets, djb2)
        buckets = [[] for _ in range(64)]

        def _h(s):
            hv = 5381
            for ch in s:
                hv = ((hv << 5) + hv) + ord(ch)
            return hv % 64

        size = 0
        for ph, cnt in phone_counts:
            b = _h(ph)
            updated = False
            for i, (k, _) in enumerate(buckets[b]):
                if k == ph:
                    buckets[b][i] = (ph, cnt)
                    updated = True
                    break
            if not updated:
                buckets[b].append((ph, cnt))
                size += 1

        existing = 0
        for k, v in buckets[_h(phone)]:
            if k == phone:
                existing = v
                break
        if existing <= 0:
            rate = 0.20
        elif (existing + 1) % 3 == 0:
            rate = 0.15
        else:
            rate = 0.0
        discount = round(original_price * rate, 2)
        final_price = round(original_price - discount, 2)
        return {
            "ok": True,
            "phone": phone,
            "completed_bookings": existing,
            "discount_rate": rate,
            "original_price": round(original_price, 2),
            "discount_amount": discount,
            "final_price": final_price,
            "hashmap_size": size,
        }

    if feat_name == "TRIE_SEARCH":
        prefix = data["prefix"].lower()
        items = data["items"]  # list of (kind, ref_id, label)
        root = {"children": {}, "items": []}
        for kind, ref_id, label in items:
            curr = root
            for ch in label.lower():
                if ch not in curr["children"]:
                    curr["children"][ch] = {"children": {}, "items": []}
                curr = curr["children"][ch]
            curr["items"].append({"label": label, "kind": kind, "ref_id": ref_id})

        curr = root
        for ch in prefix:
            if ch not in curr["children"]:
                return {"ok": True, "results": []}
            curr = curr["children"][ch]

        results = []

        def _collect(node):
            if len(results) >= 10:
                return
            for it in node["items"]:
                results.append(it)
                if len(results) >= 10:
                    return
            for k in sorted(node["children"].keys()):
                _collect(node["children"][k])
                if len(results) >= 10:
                    return

        _collect(curr)
        return {"ok": True, "results": results}

    if feat_name == "SEGTREE_GROUP":
        min_needed = int(data["min_needed"])
        vals = [int(v) for v in data["values"]]
        n = len(vals)
        if n == 0:
            return {"ok": True, "overall_max": 0, "matching_indices": []}
        tree = [0] * (4 * n)

        def _build(node, l, r):
            if l == r:
                tree[node] = vals[l]
                return
            mid = (l + r) // 2
            _build(2 * node, l, mid)
            _build(2 * node + 1, mid + 1, r)
            tree[node] = max(tree[2 * node], tree[2 * node + 1])

        _build(1, 0, n - 1)
        matching = []

        def _find(node, l, r):
            if tree[node] < min_needed:
                return
            if l == r:
                matching.append(l)
                return
            mid = (l + r) // 2
            _find(2 * node, l, mid)
            _find(2 * node + 1, mid + 1, r)

        _find(1, 0, n - 1)
        return {"ok": True, "overall_max": tree[1], "matching_indices": matching}

    return {"ok": False, "error": f"Unknown feature command: {feat_name}"}


def execute_feature_command(feat_name, data):
    if feat_name == "COUPON":
        lines = [f"FEAT COUPON {data['phone']} {float(data['original_price']):.2f} {len(data['phone_counts'])}"]
        for ph, cnt in data["phone_counts"]:
            lines.append(f"{ph} {cnt}")
        payload = "\n".join(lines) + "\n"
    elif feat_name == "TRIE_SEARCH":
        lines = [f"FEAT TRIE_SEARCH {len(data['items'])}", data["prefix"]]
        for kind, ref_id, label in data["items"]:
            clean_lbl = str(label).replace("\n", " ")
            lines.append(f"{kind} {ref_id} {clean_lbl}")
        payload = "\n".join(lines) + "\n"
    elif feat_name == "SEGTREE_GROUP":
        vals_str = " ".join(str(int(v)) for v in data["values"])
        payload = f"FEAT SEGTREE_GROUP {int(data['min_needed'])} {len(data['values'])}\n{vals_str}\n"
    else:
        return {"ok": False, "error": f"Unknown feature command: {feat_name}"}

    if os.path.exists(C_ENGINE_PATH):
        try:
            proc = subprocess.run(
                [C_ENGINE_PATH],
                input=payload,
                text=True,
                capture_output=True,
                timeout=5,
            )
            if proc.returncode == 0 and proc.stdout.strip():
                res = json.loads(proc.stdout.strip())
                res["engine_mode"] = "c_binary"
                return res
        except (OSError, subprocess.SubprocessError, json.JSONDecodeError):
            pass

    res = _run_feature_mirror(feat_name, data)
    res["engine_mode"] = "c_mirror_python"
    return res
