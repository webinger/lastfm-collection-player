#!/usr/bin/env python3
"""Match the Last.fm CSV exports against the music collection under music_root.

Reads MP3, FLAC and Opus files. Artist, album and title come from the tags
(via mutagen). If a tag is missing, the filename is used ("Artist - Title.mp3")
and the parent folder name is used as album.

Writes, for each period, one CSV per kind (tracks, artists, albums) with a
column "in_collection" (yes/no) and the file path where it was found. Loved
tracks are marked in the track files and also written to a separate report.

Requires mutagen:  pip install mutagen

Usage:
    python match_collection.py
    python match_collection.py --periods overall --music-root "Z:\\"
"""

import argparse
import csv
import re
import sys
import unicodedata
from pathlib import Path

from mutagen import File as MutagenFile

from lastfm_export import SCRIPT_DIR, load_config

AUDIO_EXTENSIONS = {".mp3", ".flac", ".opus"}
MATCH_FIELDS = ["artist", "album", "track", "playcount", "loved", "in_collection", "file"]
LOVED_REPORT_FIELDS = ["artist", "track", "date", "in_collection", "file"]


def normalize(text):
    """Lowercase, strip accents and all punctuation, so 'Beyoncé!' == 'beyonce'."""
    text = unicodedata.normalize("NFKD", text or "")
    text = "".join(c for c in text if not unicodedata.combining(c))
    return re.sub(r"[^0-9a-z]+", "", text.lower())


def first_tag(tags, key):
    values = tags.get(key) if tags else None
    if values:
        return str(values[0]).strip()
    return ""


def read_file_info(path):
    """Return (artist, album, title) for one audio file."""
    tags = None
    try:
        audio = MutagenFile(path, easy=True)
        tags = audio.tags if audio is not None else None
    except Exception:  # unreadable or corrupt tags: fall back to the filename
        tags = None

    artist = first_tag(tags, "artist")
    album = first_tag(tags, "album")
    title = first_tag(tags, "title")

    stem = path.stem
    if " - " in stem:
        file_artist, file_title = stem.split(" - ", 1)
    else:
        file_artist, file_title = "", stem
    artist = artist or file_artist.strip()
    title = title or file_title.strip()
    album = album or path.parent.name
    return artist, album, title


def scan_collection(music_root):
    """Build lookup indexes: artist, (artist, album) and (artist, track) -> file path."""
    artists, albums, tracks = {}, {}, {}
    count = 0
    for path in Path(music_root).rglob("*"):
        if path.suffix.lower() not in AUDIO_EXTENSIONS or not path.is_file():
            continue
        count += 1
        artist, album, title = read_file_info(path)
        a, al, t = normalize(artist), normalize(album), normalize(title)
        if a:
            artists.setdefault(a, str(path))
        if a and al:
            albums.setdefault((a, al), str(path))
        if a and t:
            tracks.setdefault((a, t), str(path))
    return artists, albums, tracks, count


def read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def match_period(out_dir, username, period, artists, albums, tracks, loved_keys):
    results = {}
    for kind in ("tracks", "artists", "albums"):
        source = out_dir / f"{username}_{period}_{kind}.csv"
        if not source.exists():
            print(f"  skipped {kind}: {source.name} not found")
            continue
        rows_out = []
        found = 0
        rows = read_csv(source)
        for row in rows:
            a = normalize(row["artist"])
            if kind == "tracks":
                key = (a, normalize(row["track"]))
                file = tracks.get(key, "")
                loved = "yes" if key in loved_keys else "no"
            elif kind == "albums":
                file = albums.get((a, normalize(row["album"])), "")
                loved = ""
            else:
                file = artists.get(a, "")
                loved = ""
            in_collection = "yes" if file else "no"
            found += bool(file)
            rows_out.append({
                "artist": row["artist"], "album": row["album"], "track": row["track"],
                "playcount": row["playcount"], "loved": loved,
                "in_collection": in_collection, "file": file,
            })
        target = out_dir / f"{username}_{period}_collection_{kind}.csv"
        with target.open("w", newline="", encoding="utf-8-sig") as f:
            writer = csv.DictWriter(f, fieldnames=MATCH_FIELDS)
            writer.writeheader()
            writer.writerows(rows_out)
        print(f"  {kind}: {found}/{len(rows)} in collection -> {target.name}")
        results[kind] = (found, len(rows))
    return results


def main():
    parser = argparse.ArgumentParser(description="Match Last.fm exports against the music collection.")
    parser.add_argument("--config", default=str(SCRIPT_DIR / "config.local.json"))
    parser.add_argument("--periods", help="comma separated, e.g. overall,12month (default: config)")
    parser.add_argument("--out", help="folder with the exports (default: config output_dir)")
    parser.add_argument("--music-root", help="music folder (default: config music_root)")
    args = parser.parse_args()

    config = load_config(Path(args.config))
    username = config.get("username", "")
    if not username or username.startswith("your_lastfm"):
        sys.exit("No username. Set username in config.local.json or LASTFM_USERNAME.")

    music_root = args.music_root or config.get("music_root", "")
    if not music_root or not Path(music_root).is_dir():
        sys.exit(f"Music folder not found: {music_root!r}. Set music_root in config.local.json.")

    out_dir = Path(args.out or config.get("output_dir", "output"))
    if not out_dir.is_absolute():
        out_dir = SCRIPT_DIR / out_dir

    periods_text = args.periods or ",".join(config.get("periods", ["overall"]))
    periods = [p.strip() for p in periods_text.split(",") if p.strip()]

    print(f"Scanning {music_root} ...")
    artists, albums, tracks, count = scan_collection(music_root)
    print(f"  {count} audio files, {len(tracks)} unique tracks, {len(albums)} albums, {len(artists)} artists")

    loved_path = out_dir / f"{username}_loved_tracks.csv"
    loved_rows = []
    loved_keys = set()
    if loved_path.exists():
        loved_rows = read_csv(loved_path)
        loved_keys = {(normalize(r["artist"]), normalize(r["track"])) for r in loved_rows}
    else:
        print(f"  note: {loved_path.name} not found, run lastfm_export.py first for loved tracks")

    for period in periods:
        print(f"Matching period {period}")
        match_period(out_dir, username, period, artists, albums, tracks, loved_keys)

    if loved_rows:
        target = out_dir / f"{username}_loved_collection.csv"
        with target.open("w", newline="", encoding="utf-8-sig") as f:
            writer = csv.DictWriter(f, fieldnames=LOVED_REPORT_FIELDS)
            writer.writeheader()
            for r in loved_rows:
                key = (normalize(r["artist"]), normalize(r["track"]))
                file = tracks.get(key, "")
                writer.writerow({
                    "artist": r["artist"], "track": r["track"], "date": r["date"],
                    "in_collection": "yes" if file else "no", "file": file,
                })
        found = sum(1 for r in loved_rows if (normalize(r["artist"]), normalize(r["track"])) in tracks)
        print(f"Loved tracks: {found}/{len(loved_rows)} in collection -> {target.name}")


if __name__ == "__main__":
    main()
