#include "ds.h"
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static void print_json_str(const char *s) {
    putchar('"');
    for (const char *p = s; *p; p++) {
        if (*p == '"' || *p == '\\') {
            putchar('\\');
            putchar(*p);
        } else if (*p == '\n') {
            fputs("\\n", stdout);
        } else if (*p == '\r') {
            fputs("\\r", stdout);
        } else if (*p == '\t') {
            fputs("\\t", stdout);
        } else {
            putchar(*p);
        }
    }
    putchar('"');
}

static const char *tier_name(SeatTier t) {
    switch (t) {
        case TIER_VIP: return "VIP";
        case TIER_PREMIUM: return "Premium";
        default: return "Standard";
    }
}

static void seat_label(int row, int col, char *buf, size_t sz) {
    snprintf(buf, sz, "%c%d", 'A' + row, col + 1);
}

static void print_avl_inorder(const AVLNode *node, int *first) {
    if (!node) return;
    print_avl_inorder(node->left, first);
    if (!*first) putchar(',');
    *first = 0;
    printf("{\"booking_id\":%d,\"active\":%s,\"seat_count\":%d,\"height\":%d,\"bf\":%d,\"customer\":",
           node->data.booking_id,
           node->data.active ? "true" : "false",
           node->data.seat_count,
           node->height,
           avl_balance_factor(node));
    print_json_str(node->data.customer);
    putchar('}');
    print_avl_inorder(node->right, first);
}

static int read_grid(FILE *fp, SeatGrid *grid) {
    char tag[32];
    int rows, cols;
    double base_price;
    if (fscanf(fp, "%31s %d %d %lf", tag, &rows, &cols, &base_price) != 4 || strcmp(tag, "GRID") != 0) {
        return 0;
    }
    grid_init(grid, rows, cols, base_price);
    for (int r = 0; r < grid->rows; r++) {
        for (int c = 0; c < grid->cols; c++) {
            int st = 0;
            if (fscanf(fp, "%d", &st) != 1) return 0;
            if (st == 1) grid->cells[r][c].status = SEAT_BOOKED;
            else if (st == 2) grid->cells[r][c].status = SEAT_BLOCKED;
            else grid->cells[r][c].status = SEAT_AVAILABLE;
        }
    }
    return 1;
}

static int read_bookings(FILE *fp, AVLNode **root) {
    char tag[32];
    int n;
    if (fscanf(fp, "%31s %d", tag, &n) != 2 || strcmp(tag, "BOOKINGS") != 0) {
        return 0;
    }
    for (int i = 0; i < n; i++) {
        BookingRecord rec;
        memset(&rec, 0, sizeof(rec));
        if (fscanf(fp, "%d %d %d %d", &rec.booking_id, &rec.showtime_id, &rec.active, &rec.seat_count) != 4) {
            return 0;
        }
        if (rec.seat_count > MAX_BOOKING_SEATS) rec.seat_count = MAX_BOOKING_SEATS;
        for (int s = 0; s < rec.seat_count; s++) {
            if (fscanf(fp, "%d %d", &rec.seats[s].row, &rec.seats[s].col) != 2) return 0;
        }
        char line[128];
        if (fgets(line, sizeof(line), fp)) {
            char *bar = strchr(line, '|');
            if (bar) {
                bar++;
                while (*bar == ' ') bar++;
                size_t len = strlen(bar);
                while (len > 0 && (bar[len - 1] == '\n' || bar[len - 1] == '\r')) {
                    bar[--len] = '\0';
                }
                snprintf(rec.customer, sizeof(rec.customer), "%s", bar);
            } else {
                snprintf(rec.customer, sizeof(rec.customer), "Guest");
            }
        }
        int ins = 0;
        *root = avl_insert(*root, rec, &ins);
    }
    return 1;
}

static int read_waitlist(FILE *fp, WaitlistPQ *pq) {
    char tag[32];
    int n;
    if (fscanf(fp, "%31s %d", tag, &n) != 2 || strcmp(tag, "WAITLIST") != 0) {
        return 0;
    }
    waitlist_init(pq);
    for (int i = 0; i < n; i++) {
        WaitlistEntry e;
        memset(&e, 0, sizeof(e));
        if (fscanf(fp, "%d %d %lu %d", &e.id, &e.priority, &e.created_at, &e.seats_requested) != 4) {
            return 0;
        }
        char line[128];
        if (fgets(line, sizeof(line), fp)) {
            char *bar = strchr(line, '|');
            if (bar) {
                bar++;
                while (*bar == ' ') bar++;
                size_t len = strlen(bar);
                while (len > 0 && (bar[len - 1] == '\n' || bar[len - 1] == '\r')) {
                    bar[--len] = '\0';
                }
                snprintf(e.customer, sizeof(e.customer), "%s", bar);
            } else {
                snprintf(e.customer, sizeof(e.customer), "Guest");
            }
        }
        waitlist_push(pq, e);
    }
    return 1;
}

int main(void) {
    SeatGrid grid;
    AVLNode *bookings = NULL;
    WaitlistPQ waitlist;
    waitlist_init(&waitlist);

    if (!read_grid(stdin, &grid) || !read_bookings(stdin, &bookings) || !read_waitlist(stdin, &waitlist)) {
        printf("{\"ok\":false,\"error\":\"Invalid engine input stream\"}\n");
        avl_free(bookings);
        return 1;
    }

    char tag[32], cmd[32];
    if (fscanf(stdin, "%31s %31s", tag, cmd) != 2 || strcmp(tag, "CMD") != 0) {
        printf("{\"ok\":false,\"error\":\"Missing CMD\"}\n");
        avl_free(bookings);
        return 1;
    }

    if (strcmp(cmd, "NEAREST") == 0) {
        int anchor_r, anchor_c, k, prefer_contig, tier_filter;
        if (fscanf(stdin, "%d %d %d %d %d", &anchor_r, &anchor_c, &k, &prefer_contig, &tier_filter) != 5) {
            printf("{\"ok\":false,\"error\":\"Invalid NEAREST args\"}\n");
            avl_free(bookings);
            return 1;
        }
        int out_r[MAX_BOOKING_SEATS], out_c[MAX_BOOKING_SEATS];
        double out_d[MAX_BOOKING_SEATS];
        int used_contig = 0;
        MinHeap dbg_heap;
        int found = allocate_nearest_seats(&grid, anchor_r, anchor_c, k, prefer_contig, tier_filter,
                                           out_r, out_c, out_d, &used_contig, &dbg_heap);
        if (found == 0) {
            printf("{\"ok\":false,\"error\":\"Not enough matching seats available\",\"available\":%d}\n",
                   grid_available_count(&grid));
        } else {
            double total = 0.0;
            printf("{\"ok\":true,\"used_contiguous\":%s,\"heap_candidates\":%d,\"seats\":[",
                   used_contig ? "true" : "false", dbg_heap.size);
            for (int i = 0; i < found; i++) {
                const Seat *s = &grid.cells[out_r[i]][out_c[i]];
                char lbl[16];
                seat_label(out_r[i], out_c[i], lbl, sizeof(lbl));
                total += s->price;
                if (i > 0) putchar(',');
                printf("{\"row\":%d,\"col\":%d,\"label\":\"%s\",\"distance\":%.3f,\"tier\":\"%s\",\"price\":%.2f}",
                       out_r[i], out_c[i], lbl, out_d[i], tier_name(s->tier), s->price);
            }
            printf("],\"total_price\":%.2f}\n", total);
        }
    } else if (strcmp(cmd, "BOOK_MANUAL") == 0) {
        int count = 0;
        if (fscanf(stdin, "%d", &count) != 1 || count <= 0 || count > MAX_BOOKING_SEATS) {
            printf("{\"ok\":false,\"error\":\"Invalid seat count (1-%d)\"}\n", MAX_BOOKING_SEATS);
            avl_free(bookings);
            return 1;
        }
        int r_arr[MAX_BOOKING_SEATS], c_arr[MAX_BOOKING_SEATS];
        for (int i = 0; i < count; i++) {
            if (fscanf(stdin, "%d %d", &r_arr[i], &c_arr[i]) != 2) {
                printf("{\"ok\":false,\"error\":\"Missing seat coordinates\"}\n");
                avl_free(bookings);
                return 1;
            }
        }
        for (int i = 0; i < count; i++) {
            if (!grid_is_valid(&grid, r_arr[i], c_arr[i])) {
                printf("{\"ok\":false,\"error\":\"Seat out of bounds\"}\n");
                avl_free(bookings);
                return 1;
            }
            if (grid.cells[r_arr[i]][c_arr[i]].status != SEAT_AVAILABLE) {
                char lbl[16];
                seat_label(r_arr[i], c_arr[i], lbl, sizeof(lbl));
                printf("{\"ok\":false,\"error\":\"Seat %s is not available\"}\n", lbl);
                avl_free(bookings);
                return 1;
            }
            for (int j = i + 1; j < count; j++) {
                if (r_arr[i] == r_arr[j] && c_arr[i] == c_arr[j]) {
                    char lbl[16];
                    seat_label(r_arr[i], c_arr[i], lbl, sizeof(lbl));
                    printf("{\"ok\":false,\"error\":\"Duplicate seat %s\"}\n", lbl);
                    avl_free(bookings);
                    return 1;
                }
            }
        }
        double total = 0.0;
        printf("{\"ok\":true,\"seats\":[");
        for (int i = 0; i < count; i++) {
            grid_book_seat(&grid, r_arr[i], c_arr[i]);
            const Seat *s = &grid.cells[r_arr[i]][c_arr[i]];
            char lbl[16];
            seat_label(r_arr[i], c_arr[i], lbl, sizeof(lbl));
            total += s->price;
            if (i > 0) putchar(',');
            printf("{\"row\":%d,\"col\":%d,\"label\":\"%s\",\"tier\":\"%s\",\"price\":%.2f}",
                   r_arr[i], c_arr[i], lbl, tier_name(s->tier), s->price);
        }
        printf("],\"total_price\":%.2f,\"available_after\":%d}\n", total, grid_available_count(&grid));
    } else if (strcmp(cmd, "CANCEL") == 0) {
        int booking_id = 0;
        if (fscanf(stdin, "%d", &booking_id) != 1) {
            printf("{\"ok\":false,\"error\":\"Missing booking_id\"}\n");
            avl_free(bookings);
            return 1;
        }
        int h_before = avl_height(bookings);
        AVLNode *found = avl_search(bookings, booking_id);
        if (!found) {
            printf("{\"ok\":false,\"error\":\"Booking ID %d not found in AVL tree\"}\n", booking_id);
            avl_free(bookings);
            return 1;
        }
        if (!found->data.active) {
            printf("{\"ok\":false,\"error\":\"Booking ID %d is already cancelled\"}\n", booking_id);
            avl_free(bookings);
            return 1;
        }

        BookingRecord copy = found->data;
        for (int i = 0; i < copy.seat_count; i++) {
            grid_release_seat(&grid, copy.seats[i].row, copy.seats[i].col);
        }
        int deleted = 0;
        bookings = avl_delete(bookings, booking_id, &deleted);
        int h_after = avl_height(bookings);
        int avail_after = grid_available_count(&grid);

        WaitlistEntry promoted;
        int has_promoted = 0;
        WaitlistPQ tmp_pq = waitlist;
        while (waitlist_pop(&tmp_pq, &promoted)) {
            if (promoted.seats_requested <= avail_after) {
                has_promoted = 1;
                break;
            }
        }

        printf("{\"ok\":true,\"booking_id\":%d,\"avl_height_before\":%d,\"avl_height_after\":%d,\"available_after\":%d,\"released_seats\":[",
               booking_id, h_before, h_after, avail_after);
        for (int i = 0; i < copy.seat_count; i++) {
            char lbl[16];
            seat_label(copy.seats[i].row, copy.seats[i].col, lbl, sizeof(lbl));
            if (i > 0) putchar(',');
            printf("{\"row\":%d,\"col\":%d,\"label\":\"%s\"}", copy.seats[i].row, copy.seats[i].col, lbl);
        }
        printf("],\"promoted_waitlist\":");
        if (has_promoted) {
            printf("{\"id\":%d,\"priority\":%d,\"seats_requested\":%d,\"customer\":",
                   promoted.id, promoted.priority, promoted.seats_requested);
            print_json_str(promoted.customer);
            putchar('}');
        } else {
            printf("null");
        }
        printf("}\n");
    } else if (strcmp(cmd, "INSPECT") == 0) {
        int anchor_r = grid.sweet_row, anchor_c = grid.sweet_col;
        if (fscanf(stdin, "%d %d", &anchor_r, &anchor_c) != 2) {
            anchor_r = grid.sweet_row;
            anchor_c = grid.sweet_col;
        }
        int avail = grid_available_count(&grid);
        int total = grid.rows * grid.cols;

        MinHeap h;
        heap_init(&h);
        for (int r = 0; r < grid.rows; r++) {
            for (int c = 0; c < grid.cols; c++) {
                if (grid.cells[r][c].status == SEAT_AVAILABLE) {
                    double dr = (double)(r - anchor_r);
                    double dc = (double)(c - anchor_c);
                    HeapNode n = { r, c, sqrt(dr * dr + dc * dc), 1 };
                    heap_push(&h, n);
                }
            }
        }
        int heap_total = h.size;
        printf("{\"ok\":true,\"grid\":{\"rows\":%d,\"cols\":%d,\"total\":%d,\"available\":%d,\"booked\":%d,\"sweet_row\":%d,\"sweet_col\":%d},",
               grid.rows, grid.cols, total, avail, total - avail, grid.sweet_row, grid.sweet_col);

        printf("\"heap\":{\"size\":%d,\"top_nearest\":[", heap_total);
        int limit = heap_total < 8 ? heap_total : 8;
        for (int i = 0; i < limit; i++) {
            HeapNode top;
            heap_pop(&h, &top);
            char lbl[16];
            seat_label(top.row, top.col, lbl, sizeof(lbl));
            if (i > 0) putchar(',');
            printf("{\"label\":\"%s\",\"row\":%d,\"col\":%d,\"distance\":%.3f}",
                   lbl, top.row, top.col, top.distance);
        }
        printf("]},");

        printf("\"avl\":{\"node_count\":%d,\"height\":%d,\"balance_factor\":%d,\"inorder\":[",
               avl_count(bookings), avl_height(bookings), avl_balance_factor(bookings));
        int first = 1;
        print_avl_inorder(bookings, &first);
        printf("]},");

        printf("\"waitlist\":{\"size\":%d,\"ordered\":[", waitlist.size);
        WaitlistPQ wpq = waitlist;
        int wfirst = 1;
        WaitlistEntry we;
        while (waitlist_pop(&wpq, &we)) {
            if (!wfirst) putchar(',');
            wfirst = 0;
            printf("{\"id\":%d,\"priority\":%d,\"seats_requested\":%d,\"customer\":",
                   we.id, we.priority, we.seats_requested);
            print_json_str(we.customer);
            putchar('}');
        }
        printf("]}}\n");
    } else {
        printf("{\"ok\":false,\"error\":\"Unknown command\"}\n");
    }

    avl_free(bookings);
    return 0;
}
