#ifndef DS_H
#define DS_H

#include <stddef.h>

#define MAX_ROWS 12
#define MAX_COLS 16
#define MAX_SEATS (MAX_ROWS * MAX_COLS)
#define MAX_BOOKING_SEATS 16
#define MAX_WAITLIST 128

typedef enum {
    TIER_STANDARD = 0,
    TIER_PREMIUM  = 1,
    TIER_VIP      = 2
} SeatTier;

typedef enum {
    SEAT_AVAILABLE = 0,
    SEAT_BOOKED    = 1,
    SEAT_BLOCKED   = 2
} SeatStatus;

/* =========================================================
 * 1. 2D ARRAY: Cinema Auditorium Seat Grid
 * ========================================================= */
typedef struct {
    int row;
    int col;
    SeatTier tier;
    SeatStatus status;
    double price;
} Seat;

typedef struct {
    int rows;
    int cols;
    int sweet_row;
    int sweet_col;
    Seat cells[MAX_ROWS][MAX_COLS];
} SeatGrid;

void grid_init(SeatGrid *grid, int rows, int cols, double base_price);
int grid_is_valid(const SeatGrid *grid, int row, int col);
int grid_available_count(const SeatGrid *grid);
int grid_book_seat(SeatGrid *grid, int row, int col);
int grid_release_seat(SeatGrid *grid, int row, int col);

/* =========================================================
 * 2. MIN-HEAP PRIORITY QUEUE: Nearest Seat & Contiguous Block
 * ========================================================= */
typedef struct {
    int row;
    int col;
    double distance;
    int span_len; /* 1 for single seat; k for contiguous block starting at (row, col) */
} HeapNode;

typedef struct {
    HeapNode nodes[MAX_SEATS];
    int size;
} MinHeap;

void heap_init(MinHeap *heap);
int heap_push(MinHeap *heap, HeapNode node);
int heap_pop(MinHeap *heap, HeapNode *out);

/* Allocates up to k nearest seats to (anchor_row, anchor_col).
 * If prefer_contiguous != 0, tries to find a contiguous block of k seats
 * in the same row closest to anchor using the Min-Heap, falling back to
 * k closest individual seats if no contiguous block exists.
 * Returns number of seats found (k on success, 0 if fewer than k available). */
int allocate_nearest_seats(
    const SeatGrid *grid,
    int anchor_row,
    int anchor_col,
    int k,
    int prefer_contiguous,
    int tier_filter, /* -1 = any tier */
    int out_rows[],
    int out_cols[],
    double out_dists[],
    int *used_contiguous,
    MinHeap *debug_heap
);

/* =========================================================
 * 3. PRIORITY QUEUE: Waitlist (Max-Priority, FIFO Tie-Break)
 * ========================================================= */
typedef struct {
    int id;
    int priority;       /* Higher = higher priority (e.g., VIP=3, Member=2, Normal=1) */
    unsigned long created_at;
    int seats_requested;
    char customer[64];
} WaitlistEntry;

typedef struct {
    WaitlistEntry items[MAX_WAITLIST];
    int size;
} WaitlistPQ;

void waitlist_init(WaitlistPQ *pq);
int waitlist_push(WaitlistPQ *pq, WaitlistEntry entry);
int waitlist_pop(WaitlistPQ *pq, WaitlistEntry *out);

/* =========================================================
 * 4. AVL TREE: Self-Balancing BST for Bookings
 * ========================================================= */
typedef struct {
    int row;
    int col;
} BookingSeat;

typedef struct {
    int booking_id;
    int showtime_id;
    int seat_count;
    BookingSeat seats[MAX_BOOKING_SEATS];
    double total_amount;
    int active; /* 1 = confirmed, 0 = cancelled */
    char customer[64];
} BookingRecord;

typedef struct AVLNode {
    BookingRecord data;
    struct AVLNode *left;
    struct AVLNode *right;
    int height;
} AVLNode;

AVLNode *avl_insert(AVLNode *root, BookingRecord record, int *inserted);
AVLNode *avl_search(AVLNode *root, int booking_id);
AVLNode *avl_delete(AVLNode *root, int booking_id, int *deleted);
int avl_height(const AVLNode *node);
int avl_balance_factor(const AVLNode *node);
int avl_count(const AVLNode *root);
void avl_free(AVLNode *root);

#endif /* DS_H */
