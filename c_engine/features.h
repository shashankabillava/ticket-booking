#ifndef FEATURES_H
#define FEATURES_H

#define HASH_BUCKETS 64
#define MAX_FIFO_CAP 64
#define MAX_SEGTREE_ITEMS 128
#define TRIE_ALPHA 128
#define MAX_SUGGESTIONS 10

/* =========================================================
 * 5. HASH MAP: Coupon & Booking Count by Phone Number
 * ========================================================= */
typedef struct HMNode {
    char phone[24];
    int booking_count;
    struct HMNode *next;
} HMNode;

typedef struct {
    HMNode *buckets[HASH_BUCKETS];
    int size;
} PhoneHashMap;

void hm_init(PhoneHashMap *hm);
void hm_put(PhoneHashMap *hm, const char *phone, int booking_count);
int hm_get(const PhoneHashMap *hm, const char *phone, int *out_count);
int hm_increment(PhoneHashMap *hm, const char *phone);
/* Returns discount rate: 0.20 (1st booking), 0.15 (every 3rd booking), else 0.0 */
double hm_coupon_rate(int completed_bookings);
void hm_free(PhoneHashMap *hm);

/* =========================================================
 * 6. FIFO QUEUE: Per-Seat Hold Waitlist Queue
 * ========================================================= */
typedef struct {
    int user_id;
    char phone[24];
    char name[64];
} FIFOUser;

typedef struct {
    FIFOUser items[MAX_FIFO_CAP];
    int front;
    int rear;
    int count;
} SeatFIFOQueue;

void fifo_init(SeatFIFOQueue *q);
int fifo_enqueue(SeatFIFOQueue *q, int user_id, const char *phone, const char *name);
int fifo_dequeue(SeatFIFOQueue *q, FIFOUser *out);
int fifo_position(const SeatFIFOQueue *q, int user_id); /* 1-based, 0 if absent */
int fifo_remove(SeatFIFOQueue *q, int user_id);

/* =========================================================
 * 7. TRIE: Prefix Autocomplete Search
 * ========================================================= */
typedef struct {
    char label[96];
    char kind[24]; /* "movie", "theatre", "city" */
    int ref_id;
} TrieItem;

typedef struct TrieNode {
    struct TrieNode *children[TRIE_ALPHA];
    int is_end;
    TrieItem item;
} TrieNode;

TrieNode *trie_create(void);
void trie_insert(TrieNode *root, const char *key, const char *kind, int ref_id);
int trie_search_prefix(const TrieNode *root, const char *prefix, TrieItem out[], int max_out);
void trie_free(TrieNode *root);

/* =========================================================
 * 8. SEGMENT TREE: Range-Max Contiguous Seats Finder
 * ========================================================= */
typedef struct {
    int n;
    int tree[4 * MAX_SEGTREE_ITEMS];
    int values[MAX_SEGTREE_ITEMS];
} ShowtimeSegTree;

void segtree_build(ShowtimeSegTree *st, const int values[], int n);
void segtree_update(ShowtimeSegTree *st, int idx, int new_val);
int segtree_query_max(const ShowtimeSegTree *st, int ql, int qr);
/* Finds all leaf indices with value >= min_needed using O(k + log N) pruning */
int segtree_find_at_least(const ShowtimeSegTree *st, int min_needed, int out_indices[], int max_out);

#endif /* FEATURES_H */
