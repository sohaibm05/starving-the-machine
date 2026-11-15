# attacker/Makefile  (Refs #12 #14)
#
# Builds the two unprivileged memory hogs with warnings as a quality gate.
# `make` must produce no warnings (both authors defend every line at the viva).
#
#   make          # build hog_single and hog_many
#   make clean    # remove the binaries
#
# No root to build, no root to run. Binaries are git-ignored (see .gitignore).

CC      ?= cc
CFLAGS  ?= -O2 -Wall -Wextra -std=c11

BINS = hog_single hog_many

.PHONY: all clean
all: $(BINS)

hog_single: hog_single.c
	$(CC) $(CFLAGS) -o $@ $<

hog_many: hog_many.c
	$(CC) $(CFLAGS) -o $@ $<

clean:
	rm -f $(BINS)
