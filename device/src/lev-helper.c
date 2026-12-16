#define _POSIX_C_SOURCE 200809L
#include <errno.h>
#include <fcntl.h>
#include <linux/input.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>

#define FB_W 1024
#define FB_H 758
#define FB_SIZE (FB_W * FB_H)

#define DISP_IOCTL_EINK_UPDATE 0x0402
#define MODE_GC16_PARTIAL 0x0484
#define MODE_DU_PARTIAL 0x0482

#ifndef ABS_MT_POSITION_X
#define ABS_MT_POSITION_X 0x35
#endif
#ifndef ABS_MT_POSITION_Y
#define ABS_MT_POSITION_Y 0x36
#endif
#ifndef ABS_MT_TRACKING_ID
#define ABS_MT_TRACKING_ID 0x39
#endif
#ifndef BTN_TOUCH
#define BTN_TOUCH 0x14a
#endif
#ifndef SYN_REPORT
#define SYN_REPORT 0
#endif
#ifndef SYN_MT_REPORT
#define SYN_MT_REPORT 2
#endif

typedef struct __attribute__((packed)) {
    char magic[4];
    uint16_t height;
    uint16_t count;
} lvf_header_t;

typedef struct __attribute__((packed)) {
    uint8_t ch;
    uint8_t width;
    uint16_t advance;
    uint32_t offset;
} lvf_glyph_t;

static int cmd_fb_check(void) {
    int fd = open("/dev/fb0", O_RDONLY);
    if (fd < 0) {
        perror("open /dev/fb0");
        return 1;
    }
    uint8_t *fb = mmap(NULL, FB_SIZE, PROT_READ, MAP_SHARED, fd, 0);
    if (fb == MAP_FAILED) {
        perror("mmap /dev/fb0");
        close(fd);
        return 1;
    }
    printf("(50, 10) = 0x%02x\n", fb[10 * FB_W + 50]);
    printf("(50, 740) = 0x%02x\n", fb[740 * FB_W + 50]);
    printf("(900, 100) = 0x%02x\n", fb[100 * FB_W + 900]);
    munmap(fb, FB_SIZE);
    close(fd);
    return 0;
}

static const lvf_glyph_t *find_glyph(const lvf_glyph_t *table, uint16_t count, uint8_t c) {
    for (uint16_t i = 0; i < count; i++) {
        if (table[i].ch == c) {
            return &table[i];
        }
    }
    return NULL;
}

static int cmd_clock(int argc, char **argv) {
    if (argc < 8) {
        fprintf(stderr, "Usage: %s clock <font.bin> <x> <y> <w> <h> <time_str> [gc16|du]\n", argv[0]);
        return 1;
    }
    const char *font_path = argv[2];
    int x = atoi(argv[3]);
    int y = atoi(argv[4]);
    int w = atoi(argv[5]);
    int h = atoi(argv[6]);
    const char *text = argv[7];
    unsigned int mode = MODE_GC16_PARTIAL;
    if (argc >= 9 && strcmp(argv[8], "du") == 0) {
        mode = MODE_DU_PARTIAL;
    }

    if (x < 0 || y < 0 || w <= 0 || h <= 0 || x + w > FB_W || y + h > FB_H) {
        fprintf(stderr, "Invalid box (%d,%d,%d,%d)\n", x, y, w, h);
        return 1;
    }

    int ffd = open(font_path, O_RDONLY);
    if (ffd < 0) {
        perror("open font");
        return 1;
    }
    struct stat st;
    if (fstat(ffd, &st) < 0 || st.st_size < (off_t)sizeof(lvf_header_t)) {
        perror("fstat font");
        close(ffd);
        return 1;
    }
    uint8_t *fbuf = malloc((size_t)st.st_size);
    if (!fbuf) {
        close(ffd);
        return 1;
    }
    size_t got = 0;
    while (got < (size_t)st.st_size) {
        ssize_t n = read(ffd, fbuf + got, (size_t)st.st_size - got);
        if (n <= 0) break;
        got += (size_t)n;
    }
    close(ffd);
    if (got != (size_t)st.st_size) {
        fprintf(stderr, "Short read on font\n");
        free(fbuf);
        return 1;
    }

    const lvf_header_t *hdr = (const lvf_header_t *)fbuf;
    if (memcmp(hdr->magic, "LVF1", 4) != 0) {
        fprintf(stderr, "Bad font magic\n");
        free(fbuf);
        return 1;
    }
    size_t table_end = sizeof(lvf_header_t) + (size_t)hdr->count * sizeof(lvf_glyph_t);
    if (table_end > (size_t)st.st_size) {
        fprintf(stderr, "Truncated font table\n");
        free(fbuf);
        return 1;
    }
    const lvf_glyph_t *table = (const lvf_glyph_t *)(fbuf + sizeof(lvf_header_t));

    int fb_fd = open("/dev/fb0", O_RDWR);
    if (fb_fd < 0) {
        perror("open /dev/fb0");
        free(fbuf);
        return 1;
    }
    uint8_t *fb = mmap(NULL, FB_SIZE, PROT_READ | PROT_WRITE, MAP_SHARED, fb_fd, 0);
    if (fb == MAP_FAILED) {
        perror("mmap /dev/fb0");
        close(fb_fd);
        free(fbuf);
        return 1;
    }

    /* Fill target box with white (0xff) without touching outside */
    for (int row = 0; row < h; row++) {
        memset(fb + (y + row) * FB_W + x, 0xff, (size_t)w);
    }

    int total_w = 0;
    for (const unsigned char *p = (const unsigned char *)text; *p; p++) {
        const lvf_glyph_t *g = find_glyph(table, hdr->count, *p);
        if (g) {
            total_w += g->advance;
        }
    }

    int gx = x + w - total_w;
    if (gx < x) gx = x;

    int gh = hdr->height;
    if (gh > h) gh = h;

    for (const unsigned char *p = (const unsigned char *)text; *p; p++) {
        const lvf_glyph_t *g = find_glyph(table, hdr->count, *p);
        if (!g) continue;
        size_t gbytes = (size_t)g->width * (size_t)hdr->height;
        if (g->offset + gbytes <= (size_t)st.st_size) {
            const uint8_t *src = fbuf + g->offset;
            for (int row = 0; row < gh; row++) {
                for (int col = 0; col < (int)g->width; col++) {
                    int dx = gx + col;
                    if (dx >= x && dx < x + w) {
                        uint8_t px = src[row * g->width + col];
                        if (px < 0xff) {
                            fb[(y + row) * FB_W + dx] = px;
                        }
                    }
                }
            }
        }
        gx += g->advance;
    }

    munmap(fb, FB_SIZE);
    close(fb_fd);
    free(fbuf);

    int disp_fd = open("/dev/disp", O_RDWR);
    if (disp_fd < 0) {
        perror("open /dev/disp");
        return 1;
    }
    unsigned int arg[8] = {
        0, 0, mode, 0,
        (unsigned int)x, (unsigned int)(x + w),
        (unsigned int)y, (unsigned int)(y + h)
    };
    if (ioctl(disp_fd, DISP_IOCTL_EINK_UPDATE, arg) < 0) {
        perror("ioctl /dev/disp");
        close(disp_fd);
        return 1;
    }
    close(disp_fd);
    return 0;
}

static void get_abs_range(int fd, int code, int *min_v, int *max_v, int def_min, int def_max) {
    struct input_absinfo info;
    memset(&info, 0, sizeof(info));
    if (ioctl(fd, EVIOCGABS(code), &info) == 0 && info.maximum > info.minimum) {
        *min_v = info.minimum;
        *max_v = info.maximum;
    } else {
        *min_v = def_min;
        *max_v = def_max;
    }
}

static int cmd_touch_info(int argc, char **argv) {
    const char *dev = (argc >= 3) ? argv[2] : "/dev/input/event2";
    int fd = open(dev, O_RDONLY);
    if (fd < 0) {
        perror("open touch dev");
        return 1;
    }
    int mt_xmin, mt_xmax, mt_ymin, mt_ymax;
    int abs_xmin, abs_xmax, abs_ymin, abs_ymax;
    get_abs_range(fd, ABS_MT_POSITION_X, &mt_xmin, &mt_xmax, 0, -1);
    get_abs_range(fd, ABS_MT_POSITION_Y, &mt_ymin, &mt_ymax, 0, -1);
    get_abs_range(fd, ABS_X, &abs_xmin, &abs_xmax, 0, -1);
    get_abs_range(fd, ABS_Y, &abs_ymin, &abs_ymax, 0, -1);
    printf("mt_x=%d..%d mt_y=%d..%d abs_x=%d..%d abs_y=%d..%d\n",
           mt_xmin, mt_xmax, mt_ymin, mt_ymax, abs_xmin, abs_xmax, abs_ymin, abs_ymax);
    close(fd);
    return 0;
}

static int clamp_int(int v, int lo, int hi) {
    if (v < lo) return lo;
    if (v > hi) return hi;
    return v;
}

static uint64_t now_ms(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (uint64_t)ts.tv_sec * 1000ULL + (uint64_t)(ts.tv_nsec / 1000000L);
}

static int cmd_touch(int argc, char **argv) {
    const char *dev = (argc >= 3) ? argv[2] : "/dev/input/event2";
    const char *transform = (argc >= 4) ? argv[3] : "auto";

    int fd = open(dev, O_RDONLY);
    if (fd < 0) {
        perror("open touch dev");
        return 1;
    }

    int min_x, max_x, min_y, max_y;
    get_abs_range(fd, ABS_MT_POSITION_X, &min_x, &max_x, 0, -1);
    get_abs_range(fd, ABS_MT_POSITION_Y, &min_y, &max_y, 0, -1);
    if (max_x <= min_x) {
        get_abs_range(fd, ABS_X, &min_x, &max_x, 0, 1023);
    }
    if (max_y <= min_y) {
        get_abs_range(fd, ABS_Y, &min_y, &max_y, 0, 757);
    }

    const char *eff_tf = transform;
    if (strcmp(transform, "auto") == 0) {
        eff_tf = ((max_x - min_x) < (max_y - min_y)) ? "swap" : "none";
    }

    int rx = -1, ry = -1;
    int have_x = 0, have_y = 0;
    int touching = 0;
    int saw_pos_in_frame = 0;
    uint64_t last_tap_ms = 0;

    struct input_event ev;
    while (1) {
        ssize_t n = read(fd, &ev, sizeof(ev));
        if (n < 0) {
            if (errno == EINTR) continue;
            perror("read touch");
            break;
        }
        if (n != (ssize_t)sizeof(ev)) {
            continue;
        }

        if (ev.type == EV_ABS) {
            if (ev.code == ABS_MT_TRACKING_ID) {
                if (ev.value == -1) {
                    if (touching && have_x && have_y) {
                        uint64_t t = now_ms();
                        if (t - last_tap_ms >= 350) {
                            last_tap_ms = t;
                            goto emit_tap;
                        }
                    }
                    touching = 0;
                    have_x = 0;
                    have_y = 0;
                } else {
                    touching = 1;
                }
            } else if (ev.code == ABS_MT_POSITION_X || ev.code == ABS_X) {
                rx = ev.value;
                have_x = 1;
                touching = 1;
                saw_pos_in_frame = 1;
            } else if (ev.code == ABS_MT_POSITION_Y || ev.code == ABS_Y) {
                ry = ev.value;
                have_y = 1;
                touching = 1;
                saw_pos_in_frame = 1;
            }
            continue;
        }

        if (ev.type == EV_KEY && ev.code == BTN_TOUCH && ev.value == 0) {
            if (touching && have_x && have_y) {
                uint64_t t = now_ms();
                if (t - last_tap_ms >= 350) {
                    last_tap_ms = t;
                    goto emit_tap;
                }
            }
            touching = 0;
            have_x = 0;
            have_y = 0;
            continue;
        }

        if (ev.type == EV_SYN && ev.code == SYN_REPORT) {
            if (!saw_pos_in_frame && touching && have_x && have_y) {
                uint64_t t = now_ms();
                touching = 0;
                if (t - last_tap_ms >= 350) {
                    last_tap_ms = t;
                    saw_pos_in_frame = 0;
                    goto emit_tap;
                }
                have_x = 0;
                have_y = 0;
            }
            saw_pos_in_frame = 0;
        }
        continue;

    emit_tap:
        {
            long span_x = (long)(max_x - min_x);
            long span_y = (long)(max_y - min_y);
            if (span_x <= 0) span_x = 1;
            if (span_y <= 0) span_y = 1;

            int sx, sy;
            if (strcmp(eff_tf, "swap") == 0) {
                sx = (int)(((long)(ry - min_y) * (FB_W - 1)) / span_y);
                sy = (int)(((long)(rx - min_x) * (FB_H - 1)) / span_x);
            } else if (strcmp(eff_tf, "rot90") == 0) {
                sx = (int)(((long)(max_y - ry) * (FB_W - 1)) / span_y);
                sy = (int)(((long)(rx - min_x) * (FB_H - 1)) / span_x);
            } else if (strcmp(eff_tf, "rot270") == 0) {
                sx = (int)(((long)(ry - min_y) * (FB_W - 1)) / span_y);
                sy = (int)(((long)(max_x - rx) * (FB_H - 1)) / span_x);
            } else if (strcmp(eff_tf, "flipx") == 0) {
                sx = (int)(((long)(max_x - rx) * (FB_W - 1)) / span_x);
                sy = (int)(((long)(ry - min_y) * (FB_H - 1)) / span_y);
            } else if (strcmp(eff_tf, "flipy") == 0) {
                sx = (int)(((long)(rx - min_x) * (FB_W - 1)) / span_x);
                sy = (int)(((long)(max_y - ry) * (FB_H - 1)) / span_y);
            } else {
                sx = (int)(((long)(rx - min_x) * (FB_W - 1)) / span_x);
                sy = (int)(((long)(ry - min_y) * (FB_H - 1)) / span_y);
            }

            sx = clamp_int(sx, 0, FB_W - 1);
            sy = clamp_int(sy, 0, FB_H - 1);
            printf("%d %d\n", sx, sy);
            fflush(stdout);
            have_x = 0;
            have_y = 0;
            touching = 0;
        }
    }

    close(fd);
    return 0;
}

int main(int argc, char **argv) {
    if (argc < 2) {
        fprintf(stderr, "Usage: %s <fb-check|clock|touch-info|touch> ...\n", argv[0]);
        return 1;
    }
    if (strcmp(argv[1], "fb-check") == 0) return cmd_fb_check();
    if (strcmp(argv[1], "clock") == 0) return cmd_clock(argc, argv);
    if (strcmp(argv[1], "touch-info") == 0) return cmd_touch_info(argc, argv);
    if (strcmp(argv[1], "touch") == 0) return cmd_touch(argc, argv);
    fprintf(stderr, "Unknown subcommand: %s\n", argv[1]);
    return 1;
}
