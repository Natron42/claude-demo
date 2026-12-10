#!/usr/bin/env bash
LATEST=$(rclone lsf "gdrive:claude/Morning Brief Print" --files-only --format "tp" | sort -r | head -n 1 | cut -d';' -f2-)
rclone copy "gdrive:claude/Morning Brief Print/$LATEST" /tmp/
lp "/tmp/$LATEST"
