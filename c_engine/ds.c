#include "ds.h"
#include <math.h>
#include <stdlib.h>
#include <string.h>

/* =========================================================
 * 1. 2D ARRAY: Cinema Auditorium Seat Grid
 * ========================================================= */

void grid_init(SeatGrid *grid, int rows, int cols, double base_price) {
    if (!grid) return;
    if (rows < 1) rows = 1;
    if (rows > MAX_ROWS) rows = MAX_ROWS;
    if (cols < 1) cols = 1;
    if (cols > MAX_COLS) cols = MAX_COLS;

    grid->rows = rows;
    grid->cols = cols;
    /* Sweet spot: slightly behind exact middle row, exact middle column */
    grid->sweet_row = (rows * 6) / 10;
    if (grid->sweet_row >= rows) grid->sweet_row = rows - 1;
    grid->sweet_col = cols / 2;

    for (int r = 0; r < rows; r++) {
        for (int c = 0; c < cols; c++) {
            Seat *s = &grid->cells[r][c];
            s->row = r;
            s->col = c;
            s->status = SEAT_AVAILABLE;
            if (r >= rows - 2) {
                s->tier = TIER_VIP;
                s->price = base_price * 1.6;
            } else if (r >= rows / 2) {
                s->tier = TIER_PREMIUM;
                s->price = base_price * 1.25;
            } else {
                s->tier = TIER_STANDARD;
                s->price = base_price;
            }
        }
    }
}

int grid_is_valid(const SeatGrid *grid, int row, int col) {
    if (!grid) return 0;
    return row >= 0 && row < grid->rows && col >= 0 && col < grid->cols;
}

int grid_available_count(const SeatGrid *grid) {
    if (!grid) return 0;
    int count = 0;
    for (int r = 0; r < grid->rows; r++) {
        for (int c = 0; c < grid->cols; c++) {
            if (grid->cells[r][c].status == SEAT_AVAILABLE) {
                count++;
            }
        }
    }
    return count;
}

int grid_book_seat(SeatGrid *grid, int row, int col) {
    if (!grid_is_valid(grid, row, col)) return 0;
    if (grid->cells[row][col].status != SEAT_AVAILABLE) return 0;
    grid->cells[row][col].status = SEAT_BOOKED;
    return 1;
}

int grid_release_seat(SeatGrid *grid, int row, int col) {
    if (!grid_is_valid(grid, row, col)) return 0;
    if (grid->cells[row][col].status != SEAT_BOOKED) return 0;
    grid->cells[row][col].status = SEAT_AVAILABLE;
    return 1;
}

/* =========================================================
 * 2. MIN-HEAP PRIORITY QUEUE: Nearest Seat Allocation
 * ========================================================= */

void heap_init(MinHeap *heap) {
    if (heap) heap->size = 0;
}

static void heap_swap(HeapNode *a, HeapNode *b) {
    HeapNode tmp = *a;
    *a = *b;
    *b = tmp;
}

static int heap_less(const HeapNode *a, const HeapNode *b) {
    if (fabs(a->distance - b->distance) > 1e-6) {
        return a->distance < b->distance;
    }
    if (a->row != b->row) return a->row < b->row;
    return a->col < b->col;
}

int heap_push(MinHeap *heap, HeapNode node) {
    if (!heap || heap->size >= MAX_SEATS) return 0;
    int idx = heap->size++;
    heap->nodes[idx] = node;
    while (idx > 0) {
        int parent = (idx - 1) / 2;
        if (heap_less(&heap->nodes[idx], &heap->nodes[parent])) {
            heap_swap(&heap->nodes[idx], &heap->nodes[parent]);
            idx = parent;
        } else {
            break;
        }
    }
    return 1;
}

int heap_pop(MinHeap *heap, HeapNode *out) {
    if (!heap || heap->size <= 0) return 0;
    if (out) *out = heap->nodes[0];
    heap->nodes[0] = heap->nodes[--heap->size];
    int idx = 0;
    while (1) {
        int left = 2 * idx + 1;
        int right = 2 * idx + 2;
        int smallest = idx;
        if (left < heap->size && heap_less(&heap->nodes[left], &heap->nodes[smallest])) {
            smallest = left;
        }
        if (right < heap->size && heap_less(&heap->nodes[right], &heap->nodes[smallest])) {
            smallest = right;
        }
        if (smallest != idx) {
            heap_swap(&heap->nodes[idx], &heap->nodes[smallest]);
            idx = smallest;
        } else {
            break;
        }
    }
    return 1;
}

static double seat_distance(double r1, double c1, double r2, double c2) {
    double dr = r1 - r2;
    double dc = c1 - c2;
    return sqrt(dr * dr + dc * dc);
}

int allocate_nearest_seats(
    const SeatGrid *grid,
    int anchor_row,
    int anchor_col,
    int k,
    int prefer_contiguous,
    int tier_filter,
    int out_rows[],
    int out_cols[],
    double out_dists[],
    int *used_contiguous,
    MinHeap *debug_heap
) {
    if (!grid || k <= 0 || k > MAX_BOOKING_SEATS) return 0;
    if (used_contiguous) *used_contiguous = 0;

    if (anchor_row < 0 || anchor_row >= grid->rows) anchor_row = grid->sweet_row;
    if (anchor_col < 0 || anchor_col >= grid->cols) anchor_col = grid->sweet_col;

    MinHeap local_heap;
    heap_init(&local_heap);

    /* Phase 1: Try contiguous block allocation using sliding window + Min-Heap */
    if (prefer_contiguous && k > 1 && k <= grid->cols) {
        for (int r = 0; r < grid->rows; r++) {
            int run = 0;
            for (int c = 0; c < grid->cols; c++) {
                const Seat *s = &grid->cells[r][c];
                int ok = (s->status == SEAT_AVAILABLE) &&
                         (tier_filter < 0 || (int)s->tier == tier_filter);
                if (ok) {
                    run++;
                    if (run >= k) {
                        int start_col = c - k + 1;
                        double block_center_col = start_col + (k - 1) / 2.0;
                        double dist = seat_distance((double)r, block_center_col,
                                                    (double)anchor_row, (double)anchor_col);
                        HeapNode node = { r, start_col, dist, k };
                        heap_push(&local_heap, node);
                    }
                } else {
                    run = 0;
                }
            }
        }

        if (debug_heap) *debug_heap = local_heap;

        if (local_heap.size > 0) {
            HeapNode best;
            heap_pop(&local_heap, &best);
            for (int i = 0; i < k; i++) {
                out_rows[i] = best.row;
                out_cols[i] = best.col + i;
                out_dists[i] = seat_distance((double)best.row, (double)(best.col + i),
                                             (double)anchor_row, (double)anchor_col);
            }
            if (used_contiguous) *used_contiguous = 1;
            return k;
        }
    }

    /* Phase 2: Individual nearest seats via Min-Heap */
    heap_init(&local_heap);
    for (int r = 0; r < grid->rows; r++) {
        for (int c = 0; c < grid->cols; c++) {
            const Seat *s = &grid->cells[r][c];
            if (s->status == SEAT_AVAILABLE &&
                (tier_filter < 0 || (int)s->tier == tier_filter)) {
                double dist = seat_distance((double)r, (double)c,
                                            (double)anchor_row, (double)anchor_col);
                HeapNode node = { r, c, dist, 1 };
                heap_push(&local_heap, node);
            }
        }
    }

    if (debug_heap) *debug_heap = local_heap;

    if (local_heap.size < k) {
        return 0;
    }

    for (int i = 0; i < k; i++) {
        HeapNode best;
        heap_pop(&local_heap, &best);
        out_rows[i] = best.row;
        out_cols[i] = best.col;
        out_dists[i] = best.distance;
    }
    return k;
}

/* =========================================================
 * 3. PRIORITY QUEUE: Waitlist (Max-Priority, FIFO Tie-Break)
 * ========================================================= */

void waitlist_init(WaitlistPQ *pq) {
    if (pq) pq->size = 0;
}

static int waitlist_higher(const WaitlistEntry *a, const WaitlistEntry *b) {
    if (a->priority != b->priority) {
        return a->priority > b->priority;
    }
    if (a->created_at != b->created_at) {
        return a->created_at < b->created_at;
    }
    return a->id < b->id;
}

int waitlist_push(WaitlistPQ *pq, WaitlistEntry entry) {
    if (!pq || pq->size >= MAX_WAITLIST) return 0;
    int idx = pq->size++;
    pq->items[idx] = entry;
    while (idx > 0) {
        int parent = (idx - 1) / 2;
        if (waitlist_higher(&pq->items[idx], &pq->items[parent])) {
            WaitlistEntry tmp = pq->items[idx];
            pq->items[idx] = pq->items[parent];
            pq->items[parent] = tmp;
            idx = parent;
        } else {
            break;
        }
    }
    return 1;
}

int waitlist_pop(WaitlistPQ *pq, WaitlistEntry *out) {
    if (!pq || pq->size <= 0) return 0;
    if (out) *out = pq->items[0];
    pq->items[0] = pq->items[--pq->size];
    int idx = 0;
    while (1) {
        int left = 2 * idx + 1;
        int right = 2 * idx + 2;
        int best = idx;
        if (left < pq->size && waitlist_higher(&pq->items[left], &pq->items[best])) {
            best = left;
        }
        if (right < pq->size && waitlist_higher(&pq->items[right], &pq->items[best])) {
            best = right;
        }
        if (best != idx) {
            WaitlistEntry tmp = pq->items[idx];
            pq->items[idx] = pq->items[best];
            pq->items[best] = tmp;
            idx = best;
        } else {
            break;
        }
    }
    return 1;
}

/* =========================================================
 * 4. AVL TREE: Self-Balancing BST for Bookings
 * ========================================================= */

int avl_height(const AVLNode *node) {
    return node ? node->height : 0;
}

int avl_balance_factor(const AVLNode *node) {
    if (!node) return 0;
    return avl_height(node->left) - avl_height(node->right);
}

static int max_int(int a, int b) {
    return a > b ? a : b;
}

static void update_height(AVLNode *node) {
    if (node) {
        node->height = 1 + max_int(avl_height(node->left), avl_height(node->right));
    }
}

static AVLNode *rotate_right(AVLNode *y) {
    AVLNode *x = y->left;
    AVLNode *T2 = x->right;
    x->right = y;
    y->left = T2;
    update_height(y);
    update_height(x);
    return x;
}

static AVLNode *rotate_left(AVLNode *x) {
    AVLNode *y = x->right;
    AVLNode *T2 = y->left;
    y->left = x;
    x->right = T2;
    update_height(x);
    update_height(y);
    return y;
}

static AVLNode *rebalance(AVLNode *node) {
    update_height(node);
    int bf = avl_balance_factor(node);

    /* Left Heavy */
    if (bf > 1) {
        if (avl_balance_factor(node->left) < 0) {
            node->left = rotate_left(node->left);
        }
        return rotate_right(node);
    }
    /* Right Heavy */
    if (bf < -1) {
        if (avl_balance_factor(node->right) > 0) {
            node->right = rotate_right(node->right);
        }
        return rotate_left(node);
    }
    return node;
}

AVLNode *avl_insert(AVLNode *root, BookingRecord record, int *inserted) {
    if (!root) {
        AVLNode *node = (AVLNode *)malloc(sizeof(AVLNode));
        if (!node) {
            if (inserted) *inserted = 0;
            return NULL;
        }
        node->data = record;
        node->left = NULL;
        node->right = NULL;
        node->height = 1;
        if (inserted) *inserted = 1;
        return node;
    }

    if (record.booking_id < root->data.booking_id) {
        root->left = avl_insert(root->left, record, inserted);
    } else if (record.booking_id > root->data.booking_id) {
        root->right = avl_insert(root->right, record, inserted);
    } else {
        root->data = record;
        if (inserted) *inserted = 1;
        return root;
    }

    return rebalance(root);
}

AVLNode *avl_search(AVLNode *root, int booking_id) {
    AVLNode *curr = root;
    while (curr) {
        if (booking_id < curr->data.booking_id) {
            curr = curr->left;
        } else if (booking_id > curr->data.booking_id) {
            curr = curr->right;
        } else {
            return curr;
        }
    }
    return NULL;
}

static AVLNode *avl_min_node(AVLNode *node) {
    AVLNode *curr = node;
    while (curr && curr->left) curr = curr->left;
    return curr;
}

AVLNode *avl_delete(AVLNode *root, int booking_id, int *deleted) {
    if (!root) {
        if (deleted) *deleted = 0;
        return NULL;
    }

    if (booking_id < root->data.booking_id) {
        root->left = avl_delete(root->left, booking_id, deleted);
    } else if (booking_id > root->data.booking_id) {
        root->right = avl_delete(root->right, booking_id, deleted);
    } else {
        if (deleted) *deleted = 1;
        if (!root->left || !root->right) {
            AVLNode *temp = root->left ? root->left : root->right;
            if (!temp) {
                free(root);
                return NULL;
            } else {
                *root = *temp;
                free(temp);
            }
        } else {
            AVLNode *succ = avl_min_node(root->right);
            root->data = succ->data;
            int dummy = 0;
            root->right = avl_delete(root->right, succ->data.booking_id, &dummy);
        }
    }

    return rebalance(root);
}

int avl_count(const AVLNode *root) {
    if (!root) return 0;
    return 1 + avl_count(root->left) + avl_count(root->right);
}

void avl_free(AVLNode *root) {
    if (!root) return;
    avl_free(root->left);
    avl_free(root->right);
    free(root);
}
