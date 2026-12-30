#include "features.h"
#include <ctype.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

/* =========================================================
 * 5. HASH MAP: Coupon & Booking Count by Phone Number
 * ========================================================= */

static unsigned int hash_phone(const char *s) {
    unsigned int h = 5381;
    while (*s) {
        h = ((h << 5) + h) + (unsigned char)(*s);
        s++;
    }
    return h % HASH_BUCKETS;
}

void hm_init(PhoneHashMap *hm) {
    if (!hm) return;
    for (int i = 0; i < HASH_BUCKETS; i++) hm->buckets[i] = NULL;
    hm->size = 0;
}

void hm_put(PhoneHashMap *hm, const char *phone, int booking_count) {
    if (!hm || !phone || !*phone) return;
    unsigned int b = hash_phone(phone);
    HMNode *curr = hm->buckets[b];
    while (curr) {
        if (strcmp(curr->phone, phone) == 0) {
            curr->booking_count = booking_count;
            return;
        }
        curr = curr->next;
    }
    HMNode *node = (HMNode *)malloc(sizeof(HMNode));
    if (!node) return;
    snprintf(node->phone, sizeof(node->phone), "%s", phone);
    node->booking_count = booking_count;
    node->next = hm->buckets[b];
    hm->buckets[b] = node;
    hm->size++;
}

int hm_get(const PhoneHashMap *hm, const char *phone, int *out_count) {
    if (!hm || !phone) return 0;
    unsigned int b = hash_phone(phone);
    HMNode *curr = hm->buckets[b];
    while (curr) {
        if (strcmp(curr->phone, phone) == 0) {
            if (out_count) *out_count = curr->booking_count;
            return 1;
        }
        curr = curr->next;
    }
    return 0;
}

int hm_increment(PhoneHashMap *hm, const char *phone) {
    int count = 0;
    hm_get(hm, phone, &count);
    count++;
    hm_put(hm, phone, count);
    return count;
}

double hm_coupon_rate(int completed_bookings) {
    if (completed_bookings <= 0) return 0.20; /* 1st booking: 20% off */
    if ((completed_bookings + 1) % 3 == 0) return 0.15; /* 3rd, 6th, 9th: 15% off */
    return 0.0;
}

void hm_free(PhoneHashMap *hm) {
    if (!hm) return;
    for (int i = 0; i < HASH_BUCKETS; i++) {
        HMNode *curr = hm->buckets[i];
        while (curr) {
            HMNode *nxt = curr->next;
            free(curr);
            curr = nxt;
        }
        hm->buckets[i] = NULL;
    }
    hm->size = 0;
}

/* =========================================================
 * 6. FIFO QUEUE: Per-Seat Hold Waitlist Queue
 * ========================================================= */

void fifo_init(SeatFIFOQueue *q) {
    if (!q) return;
    q->front = 0;
    q->rear = 0;
    q->count = 0;
}

int fifo_enqueue(SeatFIFOQueue *q, int user_id, const char *phone, const char *name) {
    if (!q || q->count >= MAX_FIFO_CAP) return 0;
    if (fifo_position(q, user_id) > 0) return 0; /* already queued */
    FIFOUser u;
    memset(&u, 0, sizeof(u));
    u.user_id = user_id;
    snprintf(u.phone, sizeof(u.phone), "%s", phone ? phone : "");
    snprintf(u.name, sizeof(u.name), "%s", name ? name : "Guest");
    q->items[q->rear] = u;
    q->rear = (q->rear + 1) % MAX_FIFO_CAP;
    q->count++;
    return 1;
}

int fifo_dequeue(SeatFIFOQueue *q, FIFOUser *out) {
    if (!q || q->count <= 0) return 0;
    if (out) *out = q->items[q->front];
    q->front = (q->front + 1) % MAX_FIFO_CAP;
    q->count--;
    return 1;
}

int fifo_position(const SeatFIFOQueue *q, int user_id) {
    if (!q || q->count <= 0) return 0;
    for (int i = 0; i < q->count; i++) {
        int idx = (q->front + i) % MAX_FIFO_CAP;
        if (q->items[idx].user_id == user_id) return i + 1;
    }
    return 0;
}

int fifo_remove(SeatFIFOQueue *q, int user_id) {
    if (!q || q->count <= 0) return 0;
    SeatFIFOQueue tmp;
    fifo_init(&tmp);
    int removed = 0;
    for (int i = 0; i < q->count; i++) {
        int idx = (q->front + i) % MAX_FIFO_CAP;
        if (q->items[idx].user_id == user_id && !removed) {
            removed = 1;
        } else {
            fifo_enqueue(&tmp, q->items[idx].user_id, q->items[idx].phone, q->items[idx].name);
        }
    }
    *q = tmp;
    return removed;
}

/* =========================================================
 * 7. TRIE: Prefix Autocomplete Search
 * ========================================================= */

TrieNode *trie_create(void) {
    TrieNode *node = (TrieNode *)calloc(1, sizeof(TrieNode));
    return node;
}

void trie_insert(TrieNode *root, const char *key, const char *kind, int ref_id) {
    if (!root || !key || !*key) return;
    TrieNode *curr = root;
    for (const char *p = key; *p; p++) {
        unsigned char ch = (unsigned char)tolower((unsigned char)*p);
        if (ch >= TRIE_ALPHA) continue;
        if (!curr->children[ch]) {
            curr->children[ch] = trie_create();
            if (!curr->children[ch]) return;
        }
        curr = curr->children[ch];
    }
    curr->is_end = 1;
    snprintf(curr->item.label, sizeof(curr->item.label), "%s", key);
    snprintf(curr->item.kind, sizeof(curr->item.kind), "%s", kind ? kind : "movie");
    curr->item.ref_id = ref_id;
}

static void trie_collect(const TrieNode *node, TrieItem out[], int *count, int max_out) {
    if (!node || *count >= max_out) return;
    if (node->is_end) {
        out[(*count)++] = node->item;
        if (*count >= max_out) return;
    }
    for (int i = 0; i < TRIE_ALPHA; i++) {
        if (node->children[i]) {
            trie_collect(node->children[i], out, count, max_out);
            if (*count >= max_out) return;
        }
    }
}

int trie_search_prefix(const TrieNode *root, const char *prefix, TrieItem out[], int max_out) {
    if (!root || !prefix || max_out <= 0) return 0;
    const TrieNode *curr = root;
    for (const char *p = prefix; *p; p++) {
        unsigned char ch = (unsigned char)tolower((unsigned char)*p);
        if (ch >= TRIE_ALPHA) continue;
        if (!curr->children[ch]) return 0;
        curr = curr->children[ch];
    }
    int count = 0;
    trie_collect(curr, out, &count, max_out);
    return count;
}

void trie_free(TrieNode *root) {
    if (!root) return;
    for (int i = 0; i < TRIE_ALPHA; i++) {
        if (root->children[i]) trie_free(root->children[i]);
    }
    free(root);
}

/* =========================================================
 * 8. SEGMENT TREE: Range-Max Contiguous Seats Finder
 * ========================================================= */

static int max_i(int a, int b) { return a > b ? a : b; }

static void seg_build_rec(ShowtimeSegTree *st, int node, int l, int r) {
    if (l == r) {
        st->tree[node] = st->values[l];
        return;
    }
    int mid = (l + r) / 2;
    seg_build_rec(st, 2 * node, l, mid);
    seg_build_rec(st, 2 * node + 1, mid + 1, r);
    st->tree[node] = max_i(st->tree[2 * node], st->tree[2 * node + 1]);
}

void segtree_build(ShowtimeSegTree *st, const int values[], int n) {
    if (!st) return;
    if (n < 0) n = 0;
    if (n > MAX_SEGTREE_ITEMS) n = MAX_SEGTREE_ITEMS;
    st->n = n;
    for (int i = 0; i < n; i++) st->values[i] = values[i];
    if (n > 0) seg_build_rec(st, 1, 0, n - 1);
}

static void seg_update_rec(ShowtimeSegTree *st, int node, int l, int r, int idx, int val) {
    if (l == r) {
        st->values[idx] = val;
        st->tree[node] = val;
        return;
    }
    int mid = (l + r) / 2;
    if (idx <= mid) seg_update_rec(st, 2 * node, l, mid, idx, val);
    else seg_update_rec(st, 2 * node + 1, mid + 1, r, idx, val);
    st->tree[node] = max_i(st->tree[2 * node], st->tree[2 * node + 1]);
}

void segtree_update(ShowtimeSegTree *st, int idx, int new_val) {
    if (!st || idx < 0 || idx >= st->n) return;
    seg_update_rec(st, 1, 0, st->n - 1, idx, new_val);
}

static int seg_query_rec(const ShowtimeSegTree *st, int node, int l, int r, int ql, int qr) {
    if (qr < l || ql > r) return 0;
    if (ql <= l && r <= qr) return st->tree[node];
    int mid = (l + r) / 2;
    return max_i(seg_query_rec(st, 2 * node, l, mid, ql, qr),
                 seg_query_rec(st, 2 * node + 1, mid + 1, r, ql, qr));
}

int segtree_query_max(const ShowtimeSegTree *st, int ql, int qr) {
    if (!st || st->n <= 0 || ql > qr) return 0;
    if (ql < 0) ql = 0;
    if (qr >= st->n) qr = st->n - 1;
    return seg_query_rec(st, 1, 0, st->n - 1, ql, qr);
}

static void seg_find_rec(const ShowtimeSegTree *st, int node, int l, int r, int min_needed,
                         int out_indices[], int *count, int max_out) {
    if (*count >= max_out || st->tree[node] < min_needed) return;
    if (l == r) {
        out_indices[(*count)++] = l;
        return;
    }
    int mid = (l + r) / 2;
    seg_find_rec(st, 2 * node, l, mid, min_needed, out_indices, count, max_out);
    seg_find_rec(st, 2 * node + 1, mid + 1, r, min_needed, out_indices, count, max_out);
}

int segtree_find_at_least(const ShowtimeSegTree *st, int min_needed, int out_indices[], int max_out) {
    if (!st || st->n <= 0 || max_out <= 0) return 0;
    int count = 0;
    seg_find_rec(st, 1, 0, st->n - 1, min_needed, out_indices, &count, max_out);
    return count;
}
