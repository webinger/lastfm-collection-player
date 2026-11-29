# lastfm-collection-player

Step 1: export your Last.fm listening stats (top tracks, artists and albums)
to CSV files. Later steps will match these stats against the music collection
on `Z:\` and build a small Windows player.

## Setup (Windows)

1. **Install Python 3** from https://www.python.org/downloads/ (tick
   "Add python.exe to PATH" during install). No extra packages are needed.
2. **Get a Last.fm API key** at https://www.last.fm/api/account/create.
   You only need the API key. Do not use or paste the shared secret.
3. **Copy the config file:** in this folder, copy `config.example.json` to
   `config.local.json` and edit it:
   - `api_key`: your API key
   - `username`: your Last.fm username
   - `periods`: any of `overall`, `7day`, `1month`, `3month`, `6month`, `12month`
   - `output_dir`: where the CSV files go (default `output`)
   - `music_root`: your music folder (`Z:\`). Not used yet, reserved for step 2.

   `config.local.json` is listed in `.gitignore`, so your key is never committed.
   Alternatively, set the environment variables `LASTFM_API_KEY` and
   `LASTFM_USERNAME` instead of editing the file.
4. **Run the export** from this folder in PowerShell or the Command Prompt:

   ```
   python lastfm_export.py
   ```

   Optional: pick periods on the command line:

   ```
   python lastfm_export.py --periods overall,12month
   ```

5. **Check the results** in the `output` folder. Each period makes three files,
   for example `webinger_overall_tracks.csv`, `webinger_overall_artists.csv`
   and `webinger_overall_albums.csv`. Columns: `artist`, `album`, `track`, `playcount`.
   Artist rows leave `album` and `track` empty, album rows leave `track` empty.
   Loved tracks go to one file, `webinger_loved_tracks.csv` (columns `artist`,
   `track`, `date`). They do not depend on the periods.

## Step 2: match against the collection

This step needs the `mutagen` package (reads MP3, FLAC and Opus tags):

```
pip install mutagen
```

Run it after the export, from this folder:

```
python match_collection.py
```

It scans `music_root` (`Z:\`) and writes one file per period and kind, for
example `webinger_overall_collection_tracks.csv`. Column `in_collection` is
`yes` or `no`, `file` shows where the match was found. Track files also have
a `loved` column. Loved tracks go to `webinger_loved_collection.csv`.

Artist, album and title come from the tags. If a tag is missing, the filename
(`Artist - Title.mp3`) and the parent folder name are used. Matching ignores
case, accents and punctuation, but not spelling differences.

## Notes

- The script is read-only. It only calls `user.gettoptracks`, `user.gettopartists`,
  `user.gettopalbums` and `user.getLovedTracks`.
- Large libraries take a few seconds per page because of the pause between requests.

## TODO

- Step 2: scan the music collection under `music_root` (`Z:\`) and match files
  to the exported stats.
- Step 3: small Windows player built from the matched data.
