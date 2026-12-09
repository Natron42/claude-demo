#!/usr/bin/env python3
"""Print today's morning brief from Google Drive.

Looks in the "Morning Brief Print" folder for brief-YYYY-MM-DD.txt (date in
America/New_York), downloads it and sends it to the default CUPS printer
with `lp`. Meant to run from cron at 7:15 AM, 15 minutes after the brief
task has saved the file.

One-time setup (on the computer the printer is attached to):
  pip install google-api-python-client google-auth-oauthlib
  Put an OAuth "Desktop app" client file at ~/.config/morning-brief/credentials.json
  python3 print_brief.py --auth        # opens a browser once; saves token.json

Cron (machine clock set to Eastern time):
  15 7 * * * /usr/bin/python3 /path/to/print_brief.py >> ~/.config/morning-brief/print.log 2>&1

Options: --printer NAME (default printer if omitted), --date YYYY-MM-DD,
--dry-run (download and show, don't print), --force (print again even if
already printed today).
"""
import argparse
import datetime as dt
import io
import shutil
import subprocess
import sys
import time
from pathlib import Path
from zoneinfo import ZoneInfo

FOLDER_ID = "1STydif0H6rJrGX2IQPYM-rvrKBG8WLGa"  # My Drive > claude > Morning Brief Print
TZ = ZoneInfo("America/New_York")
CONFIG_DIR = Path.home() / ".config" / "morning-brief"
CREDENTIALS = CONFIG_DIR / "credentials.json"
TOKEN = CONFIG_DIR / "token.json"
PRINTED_DIR = CONFIG_DIR / "printed"
# Read-only; needed because the brief file was created by another app.
SCOPES = ["https://www.googleapis.com/auth/drive.readonly"]
RETRIES = 4          # the file may land a little late
RETRY_WAIT_SEC = 120


def log(msg):
    print(f"{dt.datetime.now(TZ):%Y-%m-%d %H:%M:%S} {msg}", flush=True)


def get_service():
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build

    creds = None
    if TOKEN.exists():
        creds = Credentials.from_authorized_user_file(str(TOKEN), SCOPES)
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            raise SystemExit("Not logged in to Google. Run: print_brief.py --auth")
        TOKEN.write_text(creds.to_json())
    return build("drive", "v3", credentials=creds, cache_discovery=False)


def do_auth():
    from google_auth_oauthlib.flow import InstalledAppFlow

    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    flow = InstalledAppFlow.from_client_secrets_file(str(CREDENTIALS), SCOPES)
    creds = flow.run_local_server(port=0)
    TOKEN.write_text(creds.to_json())
    TOKEN.chmod(0o600)
    log(f"Saved {TOKEN}")


def find_file(service, name):
    q = f"'{FOLDER_ID}' in parents and name = '{name}' and trashed = false"
    res = service.files().list(
        q=q, fields="files(id,name,modifiedTime)", pageSize=5,
        orderBy="modifiedTime desc",
    ).execute()
    files = res.get("files", [])
    return files[0] if files else None


def download_text(service, file_id):
    from googleapiclient.http import MediaIoBaseDownload

    buf = io.BytesIO()
    req = service.files().get_media(fileId=file_id)
    dl = MediaIoBaseDownload(buf, req)
    done = False
    while not done:
        _, done = dl.next_chunk()
    return buf.getvalue().decode("utf-8")


def print_text(text, printer):
    lp = shutil.which("lp")
    if not lp:
        raise SystemExit("`lp` not found. Install CUPS (e.g. apt install cups-client).")
    cmd = [lp]
    if printer:
        cmd += ["-d", printer]
    subprocess.run(cmd, input=text.encode("utf-8"), check=True)


def main(argv=None, service=None, sleep=time.sleep):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--auth", action="store_true", help="one-time Google login")
    ap.add_argument("--printer")
    ap.add_argument("--date", help="YYYY-MM-DD (default: today, Eastern)")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args(argv)

    if args.auth:
        do_auth()
        return 0

    day = args.date or dt.datetime.now(TZ).strftime("%Y-%m-%d")
    name = f"brief-{day}.txt"
    marker = PRINTED_DIR / name
    if marker.exists() and not args.force and not args.dry_run:
        log(f"{name} already printed; nothing to do")
        return 0

    service = service or get_service()
    meta = None
    for attempt in range(1, RETRIES + 1):
        meta = find_file(service, name)
        if meta:
            break
        log(f"{name} not in Drive yet (try {attempt}/{RETRIES})")
        if attempt < RETRIES:
            sleep(RETRY_WAIT_SEC)
    if not meta:
        log(f"gave up: {name} never appeared")
        return 1

    text = download_text(service, meta["id"])
    if not text.strip():
        log(f"{name} is empty; not printing")
        return 1

    if args.dry_run:
        print(text)
        return 0

    print_text(text, args.printer)
    PRINTED_DIR.mkdir(parents=True, exist_ok=True)
    marker.write_text(dt.datetime.now(TZ).isoformat())
    log(f"printed {name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
