#include "ds.h"
#include "features.h"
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

static void test_hashmap_coupons(void) {
    PhoneHashMap hm;
    hm_init(&hm);
    int cnt = 0;
    assert(hm_get(&hm, "9876543210", &cnt) == 0);
    assert(fabs(hm_coupon_rate(0) - 0.20) < 1e-6); /* 1st booking: 20% */

    hm_increment(&hm, "9876543210"); /* 1 completed */
    assert(hm_get(&hm, "9876543210", &cnt) == 1 && cnt == 1);
    assert(fabs(hm_coupon_rate(cnt) - 0.0) < 1e-6); /* 2nd booking: 0% */

    hm_increment(&hm, "9876543210"); /* 2 completed */
    assert(fabs(hm_coupon_rate(2) - 0.15) < 1e-6); /* 3rd booking: 15% */

    hm_free(&hm);
    printf("[PASS] Hash Map Phone Coupons\n");
}

static void test_fifo_queue(void) {
    SeatFIFOQueue q;
    fifo_init(&q);
    assert(fifo_enqueue(&q, 10, "111", "Alice") == 1);
    assert(fifo_enqueue(&q, 10, "111", "Alice") == 0); /* duplicate user prevented */
    assert(fifo_enqueue(&q, 20, "222", "Bob") == 1);
    assert(fifo_enqueue(&q, 30, "333", "Carol") == 1);
    assert(fifo_position(&q, 20) == 2);

    FIFOUser out;
    assert(fifo_dequeue(&q, &out) == 1 && out.user_id == 10);
    assert(fifo_position(&q, 20) == 1);
    assert(fifo_remove(&q, 20) == 1);
    assert(fifo_dequeue(&q, &out) == 1 && out.user_id == 30);
    assert(fifo_dequeue(&q, &out) == 0);
    printf("[PASS] FIFO Queue Per-Seat Hold\n");
}

static void test_trie_search(void) {
    TrieNode *root = trie_create();
    trie_insert(root, "Interstellar", "movie", 1);
    trie_insert(root, "Inception", "movie", 2);
    trie_insert(root, "IMAX Laser Screen 1", "theatre", 1);
    trie_insert(root, "Dune: Part Two", "movie", 3);

    TrieItem out[MAX_SUGGESTIONS];
    int n = trie_search_prefix(root, "in", out, MAX_SUGGESTIONS);
    assert(n == 2);
    n = trie_search_prefix(root, "xyz", out, MAX_SUGGESTIONS);
    assert(n == 0);

    trie_free(root);
    printf("[PASS] Trie Prefix Autocomplete\n");
}

static void test_segment_tree(void) {
    int vals[] = {2, 6, 3, 8, 1, 5};
    ShowtimeSegTree st;
    segtree_build(&st, vals, 6);
    assert(segtree_query_max(&st, 0, 5) == 8);
    assert(segtree_query_max(&st, 0, 2) == 6);

    int idx[8];
    int found = segtree_find_at_least(&st, 5, idx, 8);
    assert(found == 3 && idx[0] == 1 && idx[1] == 3 && idx[2] == 5);

    segtree_update(&st, 3, 4);
    assert(segtree_query_max(&st, 0, 5) == 6);
    printf("[PASS] Segment Tree Group Finder\n");
}

int main(void) {
    test_2d_array_grid();
    test_min_heap_nearest();
    test_waitlist_pq();
    test_avl_tree();
    test_hashmap_coupons();
    test_fifo_queue();
    test_trie_search();
    test_segment_tree();
    printf("All 8 C data structure unit tests passed!\n");
    return 0;
}
