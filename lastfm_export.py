#!/usr/bin/env python3
"""Export Last.fm top tracks, artists and albums to CSV files.

Read-only: only the public user.gettop* methods are called. Only the API
key is needed (no shared secret). Standard library only, no installs.

Usage:
    python lastfm_export.py
    python lastfm_export.py --periods overall,12month --out output
"""

import argparse
import csv
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

API_URL = "https://ws.audioscrobbler.com/2.0/"
VALID_PERIODS = ("overall", "7day", "1month", "3month", "6month", "12month")
PAGE_LIMIT = 200
PAUSE_SECONDS = 0.3  # small pause between requests to be polite to the API
CSV_FIELDS = ["artist", "album", "track", "playcount"]
LOVED_FIELDS = ["artist", "track", "date"]
SCRIPT_DIR = Path(__file__).resolve().parent

# kind -> (API method, key of the list in the response, key of each item)
ENDPOINTS = {
    "tracks": ("user.gettoptracks", "toptracks", "track"),
    "artists": ("user.gettopartists", "topartists", "artist"),
    "albums": ("user.gettopalbums", "topalbums", "album"),
}

# TODO (step 2): scan the music collection under config "music_root" (Z:\)
# and match it against these exported stats. Step 1 only reads the setting.


def load_config(path):
    config = {}
    if path.exists():
        with path.open(encoding="utf-8") as f:
            config = json.load(f)
    # Environment variables override the config file.
    if os.environ.get("LASTFM_API_KEY"):
        config["api_key"] = os.environ["LASTFM_API_KEY"]
    if os.environ.get("LASTFM_USERNAME"):
        config["username"] = os.environ["LASTFM_USERNAME"]
    return config


RETRY_ATTEMPTS = 4  # total tries for temporary Last.fm failures
RETRY_ERROR_CODES = {8, 11, 16, 29}  # operation failed, service offline/temporarily unavailable, rate limit


def api_get(api_key, params):
    query = dict(params, api_key=api_key, format="json")
    url = API_URL + "?" + urllib.parse.urlencode(query)
    for attempt in range(1, RETRY_ATTEMPTS + 1):
        request = urllib.request.Request(
            url, headers={"User-Agent": "lastfm-collection-player/0.1"}
        )
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                body = response.read()
        except urllib.error.HTTPError as e:
            # Last.fm sends error details as JSON together with an HTTP error code.
            body = e.read()
        except urllib.error.URLError as e:
            raise RuntimeError(f"Could not reach Last.fm: {e.reason}") from None
        try:
            data = json.loads(body)
        except ValueError:
            raise RuntimeError("Last.fm sent a response that is not JSON") from None
        if "error" not in data:
            return data
        if data["error"] in RETRY_ERROR_CODES and attempt < RETRY_ATTEMPTS:
            wait = 2 ** attempt
            print(f"  Last.fm temporary error {data['error']}, retrying in {wait}s")
            time.sleep(wait)
            continue
        raise RuntimeError(f"Last.fm error {data['error']}: {data.get('message', '')}")


def as_list(value):
    # Last.fm returns a single object instead of a list when there is one result.
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


def fetch_all(api_key, method, user, period, list_key, item_key):
    items = []
    page = 1
    while True:
        data = api_get(api_key, {
            "method": method,
            "user": user,
            "period": period,
            "limit": PAGE_LIMIT,
            "page": page,
        })
        top = data.get(list_key, {})
        items.extend(as_list(top.get(item_key)))
        total_pages = int(top.get("@attr", {}).get("totalPages", 1))
        print(f"  page {page}/{total_pages}")
        if page >= total_pages:
            break
        page += 1
        time.sleep(PAUSE_SECONDS)
    return items


def fetch_loved(api_key, user):
    # Loved tracks have no period; user.getLovedTracks returns all of them.
    tracks = []
    page = 1
    while True:
        data = api_get(api_key, {
            "method": "user.getLovedTracks",
            "user": user,
            "limit": PAGE_LIMIT,
            "page": page,
        })
        top = data.get("lovedtracks", {})
        tracks.extend(as_list(top.get("track")))
        total_pages = int(top.get("@attr", {}).get("totalPages", 1))
        print(f"  page {page}/{total_pages}")
        if page >= total_pages:
            break
        page += 1
        time.sleep(PAUSE_SECONDS)
    rows = []
    for item in tracks:
        artist = item.get("artist", {})
        artist_name = artist.get("name", "") if isinstance(artist, dict) else str(artist)
        date = item.get("date", {})
        date_text = date.get("#text", "") if isinstance(date, dict) else ""
        rows.append({"artist": artist_name, "track": item.get("name", ""), "date": date_text})
    return rows


def to_rows(kind, items):
    rows = []
    for item in items:
        artist = item.get("artist", {})
        artist_name = artist.get("name", "") if isinstance(artist, dict) else str(artist)
        row = {"artist": artist_name, "album": "", "track": "", "playcount": item.get("playcount", "0")}
        if kind == "tracks":
            row["track"] = item.get("name", "")
        elif kind == "albums":
            row["album"] = item.get("name", "")
        else:  # artists
            row["artist"] = item.get("name", "")
        rows.append(row)
    return rows


def main():
    parser = argparse.ArgumentParser(description="Export Last.fm top stats to CSV.")
    parser.add_argument("--config", default=str(SCRIPT_DIR / "config.local.json"))
    parser.add_argument("--periods", help="comma separated, e.g. overall,12month (default: config)")
    parser.add_argument("--out", help="output folder (default: config output_dir)")
    args = parser.parse_args()

    config = load_config(Path(args.config))
    api_key = config.get("api_key", "")
    username = config.get("username", "")
    if not api_key or api_key.startswith("PASTE_YOUR"):
        sys.exit("No API key. Set api_key in config.local.json or LASTFM_API_KEY.")
    if not username or username.startswith("your_lastfm"):
        sys.exit("No username. Set username in config.local.json or LASTFM_USERNAME.")

    periods_text = args.periods or ",".join(config.get("periods", ["overall"]))
    periods = [p.strip() for p in periods_text.split(",") if p.strip()]
    bad = [p for p in periods if p not in VALID_PERIODS]
    if bad:
        sys.exit(f"Unknown period(s): {', '.join(bad)}. Use one of: {', '.join(VALID_PERIODS)}")

    out_dir = Path(args.out or config.get("output_dir", "output"))
    if not out_dir.is_absolute():
        out_dir = SCRIPT_DIR / out_dir
    out_dir.mkdir(parents=True, exist_ok=True)

    try:
        for period in periods:
            for kind, (method, list_key, item_key) in ENDPOINTS.items():
                print(f"Fetching {kind} for {username}, period {period}")
                items = fetch_all(api_key, method, username, period, list_key, item_key)
                rows = to_rows(kind, items)
                path = out_dir / f"{username}_{period}_{kind}.csv"
                with path.open("w", newline="", encoding="utf-8-sig") as f:
                    writer = csv.DictWriter(f, fieldnames=CSV_FIELDS)
                    writer.writeheader()
                    writer.writerows(rows)
                print(f"  wrote {len(rows)} rows to {path}")
        print(f"Fetching loved tracks for {username}")
        rows = fetch_loved(api_key, username)
        path = out_dir / f"{username}_loved_tracks.csv"
        with path.open("w", newline="", encoding="utf-8-sig") as f:
            writer = csv.DictWriter(f, fieldnames=LOVED_FIELDS)
            writer.writeheader()
            writer.writerows(rows)
        print(f"  wrote {len(rows)} rows to {path}")
    except RuntimeError as e:
        sys.exit(f"Error: {e}")


if __name__ == "__main__":
    main()
