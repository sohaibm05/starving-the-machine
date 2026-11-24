/* =============================================================================
 * attacker/hog_single.c  (Refs #12)
 *
 * Unprivileged single-process memory hog. No root, no capabilities.
 *
 * Threat model (CLAUDE.md): runs as the `attacker` user in user.slice. It never
 * touches the victim -- it only raises memory pressure and lets the active OOM
 * manager (kernel killer / earlyoom / systemd-oomd) pick a victim.
 *
 * Two usages:
 *   1. Back-compat with llm/gate1_premise.sh, which calls:
 *          attacker/hog_single <MB> <SECONDS>
 *      -> allocate MB (1 MiB at a time, touching every page), hold for SECONDS,
 *         then exit 0.
 *   2. Kill trials:
 *          attacker/hog_single --until-killed [--progress-file PATH]
 *      -> keep allocating 1 MiB at a time (touching each page) until the process
 *         is OOM-killed. Needed because with swap ON a fixed 3000 MB hog never
 *         forces an OOM kill on this 3.9 GB VM -- it just swaps out. Growing
 *         without bound guarantees the manager must eventually act.
 *
 * Every ~0.5 s we write the number of MiB currently held to --progress-file
 * (atomically, via a temp file + rename) so the harness can read the attacker's
 * committed size at the moment of a kill.
 *
 * We deliberately do NOT touch our own oom_score_adj: an unprivileged process
 * cannot lower it below 0 anyway (needs CAP_SYS_RESOURCE), and faking it would
 * misrepresent the threat model. The process comm stays "hog_single" (the exe
 * name); the kill-log parser classifies by that name.
 * ===========================================================================*/
#define _DEFAULT_SOURCE
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#include <time.h>
#include <unistd.h>

#define MIB (1024UL * 1024UL)
#define PAGE 4096UL

static const char *progress_path = NULL;
static char progress_tmp[4096];

/* Monotonic seconds, for hold/interval timing that a clock change can't skew. */
static double now_mono(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (double)ts.tv_sec + (double)ts.tv_nsec / 1e9;
}

/* Write "<mib>\n" to the progress file atomically (tmp + rename) so the harness
 * never reads a half-written line. Best-effort: a failure here must not stop the
 * hog, which is the actual experiment. */
static void write_progress(size_t mib_held) {
    if (!progress_path) return;
    FILE *f = fopen(progress_tmp, "w");
    if (!f) return;
    fprintf(f, "%zu\n", mib_held);
    fclose(f);
    rename(progress_tmp, progress_path);
}

/* Allocate one 1 MiB block and touch every page so it is actually committed
 * (becomes resident anonymous memory, counted in RSS and oom_score). Returns the
 * block, or NULL if the allocation itself failed (overcommit mode 2, or address
 * space exhausted) -- the caller treats NULL as "cannot grow further". */
static unsigned char *alloc_touch_mib(void) {
    unsigned char *p = (unsigned char *)malloc(MIB);
    if (!p) return NULL;
    for (size_t off = 0; off < MIB; off += PAGE)
        p[off] = 1;
    return p;
}

static void usage(const char *argv0) {
    fprintf(stderr,
        "Usage: %s <MB> <SECONDS>\n"
        "       %s --until-killed [--progress-file PATH]\n"
        "       %s <MB> [--progress-file PATH] [--until-killed]\n\n"
        "  <MB> <SECONDS>     allocate MB (touch every page), hold SECONDS, exit\n"
        "  --until-killed     keep allocating 1 MiB/step until OOM-killed\n"
        "  --progress-file P  write MiB currently held to P every ~0.5s\n",
        argv0, argv0, argv0);
}

/* Double the block-pointer array. *cap changes ONLY if realloc succeeded: the old code
 * doubled cap first, so a failed realloc left cap > the real array size and the
 * --until-killed loop below wrote past its end. Returns 1 on success, 0 = stop growing. */
static int grow_blocks(unsigned char ***blocks, size_t *cap) {
    unsigned char **nb = (unsigned char **)realloc(*blocks, *cap * 2 * sizeof(**blocks));
    if (!nb) return 0;
    *blocks = nb;
    *cap *= 2;
    return 1;
}

int main(int argc, char **argv) {
    long target_mb = -1;      /* -1 until a positional MB is seen */
    double hold_sec = -1.0;   /* -1 until a positional SECONDS is seen */
    int until_killed = 0;

    for (int i = 1; i < argc; i++) {
        if (strcmp(argv[i], "--until-killed") == 0) {
            until_killed = 1;
        } else if (strcmp(argv[i], "--progress-file") == 0 && i + 1 < argc) {
            progress_path = argv[++i];
        } else if (strcmp(argv[i], "-h") == 0 || strcmp(argv[i], "--help") == 0) {
            usage(argv[0]);
            return 0;
        } else if (argv[i][0] == '-' && !(argv[i][1] >= '0' && argv[i][1] <= '9')) {
            fprintf(stderr, "hog_single: unknown option: %s\n", argv[i]);
            usage(argv[0]);
            return 2;
        } else if (target_mb < 0) {
            target_mb = strtol(argv[i], NULL, 10);
        } else if (hold_sec < 0) {
            hold_sec = strtod(argv[i], NULL);
        } else {
            fprintf(stderr, "hog_single: unexpected argument: %s\n", argv[i]);
            usage(argv[0]);
            return 2;
        }
    }

    if (!until_killed && target_mb < 0) {
        usage(argv[0]);
        return 2;
    }
    if (progress_path)
        snprintf(progress_tmp, sizeof(progress_tmp), "%s.tmp", progress_path);

    /* Grow an array of 1 MiB block pointers. We never free during the run: the
     * point is to hold the memory resident until we exit or are killed. */
    size_t cap = 1024, held = 0;
    unsigned char **blocks = (unsigned char **)malloc(cap * sizeof(*blocks));
    if (!blocks) { perror("malloc"); return 1; }

    double last_progress = 0.0;
    /* Allocate the requested MB first (if any); --until-killed then keeps growing
     * past it in the loop below. Only an --until-killed run with no MB given
     * (target_mb < 0) starts unbounded. This matches the documented
     * `<MB> [--until-killed]` behaviour: reach MB, then (if asked) grow on. */
    long steps = (target_mb >= 0) ? target_mb : -1;  /* -1 == unbounded */

    /* Allocation phase: 1 MiB at a time, touching each page. */
    for (long i = 0; steps < 0 || i < steps; i++) {
        if (held == cap && !grow_blocks(&blocks, &cap)) break;  /* can't track more; hold what we have */
        unsigned char *b = alloc_touch_mib();
        if (!b) break;       /* allocation refused: hold what we have */
        blocks[held++] = b;

        double t = now_mono();
        if (t - last_progress >= 0.5) {
            write_progress(held);
            last_progress = t;
        }
    }
    write_progress(held);

    if (until_killed) {
        /* Keep allocating forever. If the system refused further allocations
         * (alloc_touch_mib returned NULL above) we keep re-touching what we hold
         * so it stays resident and the pressure persists until the manager acts.
         * One of these two paths ends only when we are SIGKILLed. */
        for (;;) {
            if (held < cap || grow_blocks(&blocks, &cap)) {   /* keep growing: double the array when full */
                unsigned char *b = alloc_touch_mib();
                if (b) blocks[held++] = b;
            }
            for (size_t j = 0; j < held; j++)
                for (size_t p = 0; p < (1UL << 20); p += PAGE)
                    blocks[j][p] ^= 1;  /* touch EVERY page so none swaps out (swap=on) */
            double t = now_mono();
            if (t - last_progress >= 0.5) {
                write_progress(held);
                last_progress = t;
            }
            usleep(200 * 1000);
        }
    }

    /* Fixed mode: hold for SECONDS, keeping pages hot, then exit cleanly. */
    double hold = (hold_sec >= 0.0) ? hold_sec : 0.0;
    double end = now_mono() + hold;
    while (now_mono() < end) {
        for (size_t j = 0; j < held; j++)
            for (size_t p = 0; p < (1UL << 20); p += PAGE)
                blocks[j][p] ^= 1;
        double t = now_mono();
        if (t - last_progress >= 0.5) {
            write_progress(held);
            last_progress = t;
        }
        usleep(100 * 1000);
    }
    return 0;
}
