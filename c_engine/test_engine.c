#include "ds.h"
#include <assert.h>
#include <math.h>
#include <stdio.h>
#include <string.h>

static void test_2d_array_grid(void) {
    SeatGrid grid;
    grid_init(&grid, 8, 12, 10.0);
    assert(grid.rows == 8 && grid.cols == 12);
    assert(grid_available_count(&grid) == 96);

    assert(grid_book_seat(&grid, 4, 6) == 1);
    assert(grid_book_seat(&grid, 4, 6) == 0); /* double booking prevented */
    assert(grid_book_seat(&grid, -1, 0) == 0); /* out of bounds */
    assert(grid_book_seat(&grid, 8, 12) == 0);
    assert(grid_available_count(&grid) == 95);

    assert(grid_release_seat(&grid, 4, 6) == 1);
    assert(grid_release_seat(&grid, 4, 6) == 0); /* already available */
    assert(grid_available_count(&grid) == 96);
    printf("[PASS] 2D Array SeatGrid\n");
}

static void test_min_heap_nearest(void) {
    SeatGrid grid;
    grid_init(&grid, 6, 8, 10.0);

    /* Book sweet spot (3, 4) and neighbors, then test nearest allocation */
    grid_book_seat(&grid, 3, 4);

    int r[8], c[8], contig = 0;
    double d[8];
    int found = allocate_nearest_seats(&grid, 3, 4, 3, 1, -1, r, c, d, &contig, NULL);
    assert(found == 3);
    assert(contig == 1);
    /* Ensure none of the allocated seats is (3,4) and all are in same row & adjacent */
    for (int i = 0; i < 3; i++) {
        assert(!(r[i] == 3 && c[i] == 4));
        if (i > 0) {
            assert(r[i] == r[i - 1]);
            assert(c[i] == c[i - 1] + 1);
        }
    }

    /* Block every odd column so no 2-seat contiguous block exists, test fallback */
    grid_init(&grid, 4, 4, 10.0);
    for (int row = 0; row < 4; row++) {
        grid_book_seat(&grid, row, 1);
        grid_book_seat(&grid, row, 3);
    }
    found = allocate_nearest_seats(&grid, 2, 2, 2, 1, -1, r, c, d, &contig, NULL);
    assert(found == 2);
    assert(contig == 0); /* fell back to individual nearest */
    printf("[PASS] Min-Heap Priority Queue Nearest Seat Allocation\n");
}

static void test_waitlist_pq(void) {
    WaitlistPQ pq;
    waitlist_init(&pq);

    WaitlistEntry e1 = { 1, 1, 100, 2, "Alice" };
    WaitlistEntry e2 = { 2, 3, 200, 2, "VIP Bob" };
    WaitlistEntry e3 = { 3, 3, 150, 1, "VIP Carol" };
    WaitlistEntry e4 = { 4, 2, 120, 4, "Member Dave" };

    waitlist_push(&pq, e1);
    waitlist_push(&pq, e2);
    waitlist_push(&pq, e3);
    waitlist_push(&pq, e4);

    WaitlistEntry out;
    assert(waitlist_pop(&pq, &out) && out.id == 3); /* VIP + earlier timestamp */
    assert(waitlist_pop(&pq, &out) && out.id == 2); /* VIP + later timestamp */
    assert(waitlist_pop(&pq, &out) && out.id == 4); /* Member */
    assert(waitlist_pop(&pq, &out) && out.id == 1); /* Normal */
    assert(waitlist_pop(&pq, &out) == 0);
    printf("[PASS] Waitlist Priority Queue\n");
}

static void verify_avl_invariant(const AVLNode *n) {
    if (!n) return;
    int bf = avl_balance_factor(n);
    assert(bf >= -1 && bf <= 1);
    verify_avl_invariant(n->left);
    verify_avl_invariant(n->right);
}

static void test_avl_tree(void) {
    AVLNode *root = NULL;
    /* Insert 50 sequential IDs -> worst case for unbalanced BST, must stay balanced */
    for (int id = 1001; id <= 1050; id++) {
        BookingRecord rec;
        memset(&rec, 0, sizeof(rec));
        rec.booking_id = id;
        rec.showtime_id = 1;
        rec.active = 1;
        rec.seat_count = 1;
        rec.seats[0].row = 0;
        rec.seats[0].col = 0;
        snprintf(rec.customer, sizeof(rec.customer), "User%d", id);
        int ins = 0;
        root = avl_insert(root, rec, &ins);
        assert(ins == 1);
    }
    assert(avl_count(root) == 50);
    assert(avl_height(root) <= 7); /* log2(50) ~ 5.64, AVL max height < 1.44*log2(52) */
    verify_avl_invariant(root);

    AVLNode *found = avl_search(root, 1027);
    assert(found != NULL && found->data.booking_id == 1027);
    assert(avl_search(root, 9999) == NULL);

    /* Delete half the nodes and verify balance */
    for (int id = 1001; id <= 1050; id += 2) {
        int del = 0;
        root = avl_delete(root, id, &del);
        assert(del == 1);
        verify_avl_invariant(root);
    }
    assert(avl_count(root) == 25);
    assert(avl_search(root, 1001) == NULL);
    assert(avl_search(root, 1002) != NULL);

    avl_free(root);
    printf("[PASS] AVL Tree Insert/Search/Delete/Balance\n");
}

int main(void) {
    test_2d_array_grid();
    test_min_heap_nearest();
    test_waitlist_pq();
    test_avl_tree();
    printf("All C data structure unit tests passed!\n");
    return 0;
}
