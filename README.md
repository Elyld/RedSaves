# RedSaves

Reddit saved-posts → JDownloader, now with a WebUI. Scans your Reddit saved
posts twice daily for media (`.gif`, `.mp4`, `.jpg`, `.png`, `.webp`, redgifs,
v.redd.it) and sends new links to JDownloader, with Pushover notifications. The scan behavior is
unchanged from the standalone `RedSaves2.0.py` script — the container just
gives it a real history database, a dashboard, and its own scheduler.

## Changelog

- **v2.19.0** — Feed zen mode: the ⤢ button (or Z) hides all chrome —
  title/author, star, count, progress bar, toasts — leaving just the clip
  and its ambient backdrop. A discreet corner button, Z, or Escape brings
  it back. Gestures are unchanged in zen, and it resets off every time the
  feed opens.

- **v2.17.2** — Feed audit round 2: reopening starts on slide 1 again,
  swipe-right "more like this" is capped at 8 and ignores [deleted]
  authors, the progress bar no longer overlaps the action buttons, the
  ambient backdrop no longer downloads the video a second time, and
  pruning no longer breaks far jumps.

- **v2.17.1** — Feed audit fixes: item-fetch failures no longer cache or
  blank a slide permanently, old slides are pruned so the deck/DOM stay
  bounded, look-ahead slides preload metadata only, and untitled posts get
  a short title fallback. Note: redgifs iframe slides have no embed
  controls, tap-pause, or auto-advance in the feed, by design, so swipes
  reach the feed instead of the embed.
- **v2.17.0** — Feed player enhancements: double-tap to ★, progress bar
  with tap/drag seek, long-press for 2x speed, swipe right for "more like
  this" (same author/subreddit queued next), and an ambient blurred
  backdrop filling the letterbox bars.
- **v2.16.0** — Shuffle mode is now a TikTok-style vertical feed: one item
  fills the screen, swipe up/down on mobile or mouse-wheel/arrow keys on
  desktop, no next button. Only the current slide and its neighbours are
  rendered (the deck can be 1000+ items), videos auto-advance on end and
  pause when swiped past, tap pauses/resumes, ★ toggle stays, and reaching
  the end of the deck reshuffles and keeps going.
- **v2.15.1** — Hardening from a 5k-link stress sim: stored-XSS fix (Reddit
  titles are `\u003c`-escaped in the media page's data blob), SQLite WAL mode
  (no more "database is locked" 500s when background jobs overlap browsing),
  graveyard pagination, dupe detector now catches www-vs-bare and
  http-vs-https URL variants, dupe badge cached (5 min TTL) instead of a
  full-table scan per page load, runs table pruned to the newest 200 rows.
- **v2.14.0** — Stash integration: new `GET /api/stash/lookup?filename=…`
  endpoint (title, performer, tags, URL, rating, date for any file in the
  library) plus a Stash plugin (`stash-plugin/redsaves/`) — a
  `Scene.Create.Post` hook fills new scenes' metadata from RedSaves, and a
  "Backfill from RedSaves" task covers the existing library. Never touches
  files, metadata only, stdlib-only Python. See `stash-plugin/redsaves/`
  README for install.
- **v2.13.0** — Post flair + upvote ratio (free in the Reddit payload — flair
  badges on cards, "97% upvoted" in the player); **🔄 Sync JD status** button
  (matches every link against JDownloader's download list + linkgrabber in the
  background, exact-URL plus slug/id fallback matching — ⬇ downloading /
  ⏳ queued / ✗ JD failed badges).
- **v2.13.0** also hardens deletes: dupe merge folds file pointers, stars, and
  best stats into the winner before deleting; graveyard purge never removes a
  row with a downloaded file (skipped + reported).
- **v2.15.0** — Media center keeps up with big libraries: server-side
  pagination (48 per page, phone-friendly), **🎬 Videos / 🖼️ Pictures**
  filter, and a proper **🔀 Shuffle mode** — fullscreen player, walks a
  freshly shuffled deck of everything matching your filters (no repeats
  until the deck runs out), prev/next + arrow keys, ★ toggle in-player.
  Downloaded pictures now play as images instead of a broken video tag.
- **v2.12.0** — Pictures are first-class media (`.jpg`/`.png`/`.webp`/`.jpeg`
  now collected, viewable, and matched to local downloads — previously only
  `.gif`/`.mp4`/redgifs/v.redd.it were picked up); **🧹 Dupes** detector
  (same post saved twice, or same file under two URL forms — merge keeps the
  auto-picked winner); **🪦 Graveyard** (dead links with bulk purge);
  **Stats** page (pics vs clips, playtime, views, top posters/subreddits/
  creators, monthly growth); **Playlists** (named collections, ＋ List button
  in the player); redgifs tags/views/likes captured during the dead-link check
  (zero extra requests) and shown in the player.
- **v2.11.0** — Local playback: `MEDIA_DIR` + downloads volume mount, "📁 Scan
  local files" matches JDownloader downloads to links by slug/id in the
  filename, `/media-file/{id}` streams with path-traversal protection, media
  center prefers local files (📁 badge) — bypasses regional blocks on redgifs
  embeds entirely.
- **v2.10.0** — Media-data collection: scan-time capture of score, comment
  count, thumbnail, duration, domain, `created_utc` (zero extra requests);
  "↻ Refresh metadata" backfill button (never touches titles); dead-link
  checker (redgifs via API temp token, rest via HEAD, ~1 req/s background,
  marks alive/dead/file size/checked_at, captures redgifs creator profile,
  never false-flags on API hiccups); media page shows thumbnails,
  duration/score badges, dead badges + hide-dead filter, creator filter.
- **v2.9.0** — Media center (`/media`): filterable video grid (search,
  poster/creator/subreddit dropdowns with counts, newest/oldest,
  favorites-only), hover-to-preview, lightbox player (prev/next, arrow keys,
  shuffle, auto-advance on end), redgifs via ifr embeds, v.redd.it/imgur
  direct; ★ favorite toggle on every card.
- **v2.8.0** — "Enrich missing info": backfills title/author/subreddit for
  imported links via Reddit's `/api/info` (polite 1.2s throttle, background
  thread, progress on the History page, never overwrites existing titles).
- **v2.7.0** — Configurable posts-per-scan limit (Settings, 1–100), optional
  upvoted-posts scanning (off by default; needs the Reddit token's `history`
  scope, with a dashboard warning + re-authorize guidance when missing), and a
  per-link source column (`saved` / `upvoted` / `both`) in History.
- **v2.6.0** — JDownloader auto-start (downloads begin immediately), post
  author captured and shown in History, Leaderboard page (top subreddits /
  posters / weekly volume), Logs page, and sent_links.txt import upload.
- **v2.5.0** — Container + WebUI with SQLite history database, own scheduler,
  first-boot sent_links.txt migration.

## Run it (Dockge)

Copy `dockge-compose.yml` into a new Dockge stack as-is, then fill in the
**Environment** section with your credentials (exact variable names — the app
reads these and only these):

| Variable             | What it is                              |
|----------------------|-----------------------------------------|
| `CLIENT_ID`          | Reddit API client ID                    |
| `SECRET_TOKEN`       | Reddit API secret                       |
| `REFRESH_TOKEN`      | Reddit OAuth refresh token              |
| `EMAIL`              | MyJDownloader account email             |
| `PASSWORD`           | MyJDownloader account password          |
| `DEVICE_NAME`        | JDownloader device name                 |
| `DESTINATION_FOLDER` | Download destination folder in JDownloader |
| `REDDIT_USERNAME`    | Reddit username whose saved posts to scan |
| `PUSHOVER_USER_KEY`  | Pushover user key                       |
| `PUSHOVER_API_TOKEN` | Pushover API token                      |
| `MEDIA_DIR`          | Host downloads folder mounted at `/downloads` (v2.11.0: local playback) |

That's it — deploy the stack. The WebUI lands on **port 4003**.

> **Local playback (v2.11.0):** redgifs embeds are region-blocked in some
> states, so the media center can play your JDownloader downloads straight
> from disk instead. Mount your downloads folder read-only at `/downloads`
> in the compose file (see the commented volume), set `MEDIA_DIR=/downloads`,
> then hit **📁 Scan local files** on the Media page. Matched videos get a
> 📁 badge and play locally — no regional block involved.

```yaml
# dockge-compose.yml — paste into Dockge, fill in Environment, deploy
services:
  redsaves:
    image: ghcr.io/elyld/redsaves:latest
    container_name: redsaves
    ports:
      - "4003:8000"
    environment:
      - TZ=America/Chicago
      - CLIENT_ID=
      - SECRET_TOKEN=
      - REFRESH_TOKEN=
      - REDDIT_USERNAME=
      - EMAIL=
      - PASSWORD=
      - DEVICE_NAME=
      - DESTINATION_FOLDER=
      - PUSHOVER_USER_KEY=
      - PUSHOVER_API_TOKEN=
    volumes:
      - redsaves-data:/data
    restart: unless-stopped

volumes:
  redsaves-data:
```

**Updating** is just a redeploy — the image is tagged `latest` on every merge
to `main` (plus `vX.Y.Z` tags on releases), so Dockge pulls the new build.

## What the container does

- **Runs the scans itself** — twice daily at 08:00 and 20:00 container-local
  time by default (set `TZ` in the compose file; times are adjustable in the
  WebUI under Settings). This replaces the external scheduler/cron the
  standalone script used. The scan logic is byte-for-byte the v2.4 behavior:
  first 25 saved posts, same media matching, same Pushover messages.
- **History database** — SQLite at `/data/redsaves.db` (kept on the
  `redsaves-data` volume so it survives redeploys). Every link JDownloader
  accepts is recorded with the post title, subreddit, and timestamp.
- **First-boot migration** — if the database is empty, an existing
  `sent_links.txt` (in `/data`, or next to the script) is imported, so
  nothing you've already sent gets re-downloaded. To use it: copy your
  `sent_links.txt` into the volume before first deploy, or place it in
  `/data` on the host bind.
- **WebUI** — dashboard (last/next run, totals, auth watchdog state, Scan
  Now button), searchable history (now with the post author), Top leaderboard
  (top subreddits, top posters, links per week), per-run detail, run logs
  viewer, and settings (scan times, notification toggles). Secrets stay in
  environment variables and are never shown or stored.
- **JDownloader auto-start** — links are moved from LinkGrabber into the
  download list right after sending, so downloads begin immediately instead
  of sitting in the grabber.
- **History import** — upload a `sent_links.txt` (one URL per line) from the
  History page to backfill the database; duplicates are skipped and the page
  reports how many were imported.

## Local dev

```bash
cp .env.example .env   # fill in your values
docker compose up --build
# or: python -m venv .venv && .venv/bin/pip install -r requirements.txt
#     REDSAVES_DATA_DIR=./data .venv/bin/uvicorn app.main:app --reload
```

Tests: `.venv/bin/python -m pytest tests/`

## The standalone script

`RedSaves2.0.py` remains in the repo as the reference implementation of the
scan. The containerized app (`app/scanner.py`) is a DB-backed refactor with
identical behavior; the script itself is unchanged.
