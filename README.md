# SwimDL

**Get music onto your Shokz OpenSwim Pro, on Mac or Windows.**

Search for songs, or paste a YouTube, Spotify or Amazon Music link to a song,
album or playlist. SwimDL finds the audio, saves it as MP3 (the format the
OpenSwim plays) and copies it onto the headphones in the right order.

![SwimDL searching for songs, with a Spotify album and a song downloading](docs/screenshot.jpg)

## Download

| | |
|---|---|
| **Mac** (macOS 11 or newer, Apple silicon or Intel) | [**SwimDL-Mac.zip**](../../releases/latest/download/SwimDL-Mac.zip) |
| **Windows** (10 or 11) | [**SwimDL-Windows.exe**](../../releases/latest/download/SwimDL-Windows.exe) |

There's nothing else to install. The first time you open SwimDL it spends a
minute or two downloading what it needs (a private copy of Python and the
download tools). After that it opens in a couple of seconds.

### Installing on a Mac

1. Download **SwimDL-Mac.zip** and double-click it to unzip it.
2. Drag **SwimDL** into your **Applications** folder.
3. Open SwimDL. Because it isn't from the App Store, macOS blocks it the first time:
   - **macOS 15 (Sequoia) or newer:** click **Done** on the warning. Open
     **System Settings → Privacy & Security**, scroll down to *"SwimDL was blocked…"*,
     click **Open Anyway**, then enter your password.
   - **macOS 14 or older:** right-click (or Control-click) SwimDL, choose **Open**,
     then click **Open**.

   You only need to do this once.
4. A "Getting SwimDL ready" message appears while it sets itself up. Then the
   SwimDL window opens.

### Installing on Windows

1. Download **SwimDL-Windows.exe** and double-click it. You can keep it
   anywhere: on the Desktop, or in Documents.
2. If Windows shows *"Windows protected your PC"*, click **More info**, then
   **Run anyway**. This appears because SwimDL isn't from a big-name publisher.
3. A small "Getting SwimDL ready" window appears the first time. Then SwimDL
   opens.

## Using it

1. **Find music.** Type a song, artist or album and press Enter.
   - **Search on: YouTube Music** searches songs, videos, albums and playlists.
     **Songs** gives the cleanest audio, without music-video intros.
   - **Search on: Spotify** searches Spotify's songs.
   - Or paste links, one or many: a YouTube video or playlist, a Spotify song,
     album or playlist, an Amazon Music link, SoundCloud, Bandcamp and more.

   Every result and download is labelled with where it came from
   (YT Music, YouTube, Spotify, SoundCloud…).
2. **Download.** Everything goes into the **Downloads** list. Click **Tracks**
   on an album or playlist to see each song, and where its audio came from.
3. **Copy to your OpenSwim.** Put the OpenSwim Pro on its USB cradle and plug
   it into the computer. Open **Library & OpenSwim**, tick what you want, then
   click **Copy to OpenSwim**. Click **Eject** before unplugging it.

To quit, close the SwimDL window.

Music is saved to **Music → OpenSwim** in your home folder. You can change
this in Settings (the ⚙ button). Albums and playlists get their own folder, with
numbered tracks. The OpenSwim plays files in the order they were copied, so
SwimDL copies them in that numbered order.

### Settings

- **MP3 quality:** 192 kbps is the default, and plenty for swimming. At that
  rate the 32 GB OpenSwim Pro holds about 5,000 songs.
- **Even out volume** (on by default): makes every track about equally loud.
- **Use my browser's YouTube sign-in** (off by default): only needed for songs
  YouTube age-restricts. SwimDL reads that browser's YouTube sign-in on your
  computer and sends it only to YouTube.

## Where the music comes from

| You give it | What SwimDL does |
|---|---|
| A YouTube or YouTube Music link, or a YouTube Music search result | Downloads that audio and converts it to MP3 |
| A Spotify or Amazon Music link, or a Spotify search result | Reads the song list, finds each song on YouTube Music (matching title, artist and length), and downloads that |
| SoundCloud, Bandcamp, Vimeo and [many more sites](https://github.com/yt-dlp/yt-dlp/blob/master/supportedsites.md) | Downloads the audio directly |

Spotify and Amazon Music audio is copy-protected, so SwimDL never downloads it.
It only reads their song lists. Now and then a match is a different version of a
song, such as a remaster or live take. The Tracks list shows what each one
was matched to. If YouTube age-restricts the best match, SwimDL tries the next
best version by itself.

Please use SwimDL only for music you have the right to download.

## Troubleshooting

- **A song says "YouTube asked to confirm you're not a bot".** SwimDL retries it
  by itself after a minute. If it still fails, wait a while and click **Retry missed**.
- **A song says "Age-restricted".** Turn on *Use my browser's YouTube sign-in*
  in Settings. Pick a browser where you're signed in to YouTube. On Windows,
  Firefox works best.
- **Downloads suddenly fail for everything.** YouTube changes often, and
  SwimDL updates its downloader once a day when it opens. Close SwimDL and open
  it again.
- **The OpenSwim doesn't show up.** Check that it's seated on its cradle and the
  cable is plugged into the computer. It appears as a USB drive within a few
  seconds.
- **Setup failed on first start.** Check your internet connection and open SwimDL
  again. Details are in the setup log:
  - Mac: `~/Library/Application Support/SwimDL/setup.log`
  - Windows: `%LOCALAPPDATA%\SwimDL\setup.log`

### Uninstalling

Delete the app (**SwimDL.app** or **SwimDL-Windows.exe**), then delete its
data folder: `~/Library/Application Support/SwimDL` on a Mac, or
`%LOCALAPPDATA%\SwimDL` on Windows. Your music in Music → OpenSwim isn't touched.

---

## For developers

SwimDL is a small Python app. A local web server (`app.py`, listening only on
`127.0.0.1:8642`) serves a single page (`ui.html`), shown in a native window by
[pywebview](https://pywebview.flowrl.com/).

| File | What it does |
|---|---|
| `engine.py` | Search (YouTube Music via [ytmusicapi](https://github.com/sigma67/ytmusicapi), Spotify songs), reads links into track lists, matches songs, downloads and converts with [yt-dlp](https://github.com/yt-dlp/yt-dlp) and ffmpeg |
| `app.py` | Download queue, settings, the local API, the app window |
| `device.py` | Finds the OpenSwim, copies music to it in play order, ejects it |
| `amazon_music.py` | Reads Amazon Music track lists |
| `ui.html` | The whole interface |
| `packaging/` | The Mac app launcher, the Windows launcher, the icon, and `build.py` |

**Spotify:** public track lists come from Spotify's embed pages, with no login.
Those stop at 100 tracks, so longer playlists, and Spotify song search, go
through [spotDL](https://github.com/spotDL/spotify-downloader)'s anonymous client.

**The shareable apps** don't bundle Python. On first launch, the Mac `.app`'s
shell launcher and the Windows `.exe` (a small PyInstaller launcher) download
[uv](https://github.com/astral-sh/uv). uv installs a private Python 3.12 and the
packages in `requirements.txt` into the user's data folder. That's how the
YouTube downloader can keep updating itself, since YouTube changes often.

### Run from source

```sh
python -m venv .venv
.venv/bin/pip install -r requirements.txt        # Windows: .venv\Scripts\pip
.venv/bin/python app.py --window                  # or without --window to use your browser
```

`Start SwimDL (Windows).cmd` and `Start SwimDL (Mac).command` do the same with
one double-click. There's also a command line:
`python engine.py <link> [--to FOLDER] [--bitrate 192k] [--normalize]`.

### Build the apps

```sh
python packaging/build.py mac        # dist/SwimDL-Mac.zip   (works on any OS)
python packaging/build.py windows    # dist/SwimDL-Windows.exe (Windows, needs PyInstaller)
```

GitHub Actions builds both on every push and test-drives the Mac app on a clean
Mac. Pushing a tag like `v1.0.0` publishes both files as a release, which is
where the download links above point.

## License

MIT. See [LICENSE](LICENSE).
