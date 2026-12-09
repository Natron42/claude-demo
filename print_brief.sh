#!/usr/bin/env bash
# Print the newest file in the "Morning Brief Print" Drive folder.
#
# Source (first match wins):
#   BRIEF_DIR   a local folder (e.g. a Drive-for-desktop / rclone mount of the folder)
#   rclone      remote named by RCLONE_REMOTE (default "gdrive"), limited to the
#               folder ID below. One-time setup: `rclone config` -> new remote
#               "gdrive", type "drive", scope "drive.readonly".
#
# Cron (machine clock set to Eastern time):
#   15 7 * * * /path/to/print_brief.sh >> ~/.config/morning-brief/print.log 2>&1
#
# Options via environment: PRINTER (default printer if unset), DRY_RUN=1 (show, don't
# print), FORCE=1 (print even if this exact file was already printed).
set -euo pipefail

FOLDER_ID="${FOLDER_ID:-1STydif0H6rJrGX2IQPYM-rvrKBG8WLGa}"
RCLONE_REMOTE="${RCLONE_REMOTE:-gdrive}"
STATE_DIR="${STATE_DIR:-$HOME/.config/morning-brief/printed}"

log() { printf '%s %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$*"; }
die() { log "error: $*"; exit 1; }

command -v lp >/dev/null || die "\`lp\` not found (install CUPS, e.g. apt install cups-client)"

tmp="$(mktemp)"
trap 'rm -f "$tmp"' EXIT

if [[ -n "${BRIEF_DIR:-}" ]]; then
  [[ -d "$BRIEF_DIR" ]] || die "BRIEF_DIR not a directory: $BRIEF_DIR"
  # newest regular file by modification time; prints "<epoch>|<name>"
  newest="$(find "$BRIEF_DIR" -maxdepth 1 -type f -printf '%T@|%f\n' | sort -n | tail -n 1)"
  [[ -n "$newest" ]] || die "no files in $BRIEF_DIR"
  name="${newest#*|}"
  stamp="${newest%%|*}"
  cp -- "$BRIEF_DIR/$name" "$tmp"
else
  command -v rclone >/dev/null || die "rclone not found and BRIEF_DIR not set"
  rc=(rclone --drive-root-folder-id "$FOLDER_ID")
  # "<modtime>|<name>", modtime sorts as text
  newest="$("${rc[@]}" lsf "$RCLONE_REMOTE:" --files-only --format 'tp' --separator '|' | sort | tail -n 1)"
  [[ -n "$newest" ]] || die "no files in the Drive folder"
  name="${newest#*|}"
  stamp="${newest%%|*}"
  "${rc[@]}" cat "$RCLONE_REMOTE:$name" > "$tmp"
fi

[[ -s "$tmp" ]] || die "$name is empty; not printing"

mkdir -p "$STATE_DIR"
marker="$STATE_DIR/$(printf '%s' "$name|$stamp" | tr -c 'A-Za-z0-9._-' '_')"
if [[ -e "$marker" && "${FORCE:-0}" != 1 && "${DRY_RUN:-0}" != 1 ]]; then
  log "$name already printed; nothing to do"
  exit 0
fi

if [[ "${DRY_RUN:-0}" == 1 ]]; then
  log "newest file: $name"
  cat "$tmp"
  exit 0
fi

lp_args=()
[[ -n "${PRINTER:-}" ]] && lp_args=(-d "$PRINTER")
lp ${lp_args[@]+"${lp_args[@]}"} < "$tmp"
: > "$marker"
log "printed $name"
