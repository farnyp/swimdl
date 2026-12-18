# SwimDL

**Get music onto any music player, headphones or USB drive, on Mac or Windows.**

Search for songs, or paste a YouTube, Spotify or Amazon Music link to a song,
album or playlist. SwimDL finds the audio, saves it as MP3 (which almost every
player can play) and copies it onto your device in the right order.

It works with anything that shows up as a drive when you plug it in: MP3
players, swim and sports headphones, USB sticks, SD cards, and the USB stick
in your car.

![SwimDL searching YouTube Music, with a Spotify album and a song in Downloads](docs/screenshot.jpg)

## Download

| | |
|---|---|
| **Mac** (macOS 11 Big Sur or newer, Apple silicon or Intel) | [**SwimDL-Mac.zip**](../../releases/latest/download/SwimDL-Mac.zip) |
| **Windows** (10 or 11, Intel/AMD or ARM) | [**SwimDL-Windows.exe**](../../releases/latest/download/SwimDL-Windows.exe) |

There's nothing else to install. The first time you open SwimDL it spends a
minute or two downloading what it needs (a private copy of Python and the
download tools). After that it opens in a couple of seconds.

### Installing on a Mac

**Easiest, with no security warning:** open **Terminal** (press ⌘-Space, type
*Terminal*, press Return), paste this line and press Return:

```sh
curl -fsSL https://raw.githubusercontent.com/farnyp/swimdl/main/install-mac.sh | bash
```

It downloads the latest SwimDL-Mac.zip, checks it against the fingerprint
GitHub publishes for it, puts SwimDL in Applications and opens it. Run the
same line again any time to update. ([What the script does](install-mac.sh).)

**Or by hand:**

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
3. **Copy to your device.** Plug in your player or USB drive. Open
   **Library & devices**, tick what you want, then click **Copy to** *(your
   device's name)*. If more than one device is plugged in, pick one under
   **Copy to**. Click **Eject** before unplugging it.

To quit, close the SwimDL window.

Music is saved to **Music → SwimDL** in your home folder. You can change
this in Settings (the ⚙ button). Albums and playlists get their own folder, with
numbered tracks. Many simple players play files in the order they were copied,
so SwimDL copies them in that numbered order.

**Phones:** iPhones and most Android phones don't show up as drives. Click
**Open folder** in SwimDL and add the songs with your phone's own app instead
(Finder or Apple Music for iPhone, Android File Transfer or Files for Android).

**Keyboard:** press <kbd>/</kbd> to jump to the search box, <kbd>←</kbd>
<kbd>→</kbd> to switch pages, and <kbd>Esc</kbd> to close Settings. SwimDL
works with screen readers (VoiceOver, Narrator, NVDA), follows your system's
light or dark mode, and respects "reduce motion".

### Settings

- **MP3 quality:** 192 kbps is the default, and plenty for headphones. At that
  rate 1 GB holds about 170 songs, so a 32 GB player holds about 5,000.
- **Even out volume** (on by default): makes every track about equally loud.
- **Folder on the device** (empty by default): some players only look in one
  folder, such as `Music` or `MUSIC`. Type its name here and SwimDL copies into
  it.
- **Use my browser's YouTube sign-in** (off by default): only needed for songs
  YouTube age-restricts. SwimDL reads that browser's YouTube sign-in on your
  computer and sends it only to YouTube. Note that YouTube then sees those
  downloads as coming from your account.

## Privacy and security

- **No account, no tracking.** SwimDL has no sign-up, no analytics and no
  servers of its own. Your searches go only to YouTube Music or Spotify, and
  downloads come from the site the music is on.
- **Everything stays with you.** Each person on a computer gets their own
  settings, music folder and app data, in their own user folders. On a Mac or
  Linux these files are readable by you alone.
- **Nothing about you goes into the music.** MP3s are tagged with the song's
  title, artist, album and track number, never your name, account or computer.
- **Only your SwimDL window can control SwimDL.** Its built-in server listens
  on this computer only, and each launch makes a new secret key that only
  your window and your user account can read. Websites, other programs and
  other people's accounts on the same computer can't drive it or read your
  settings. The window also runs only SwimDL's own code, so a song title with
  hidden code in it is shown as plain text.
- **Only clean songs, never programs.** SwimDL only downloads from music and
  video sites it specifically supports, never from a random web page, and
  search results only link to YouTube, YouTube Music and Spotify. Every song is
  re-encoded from its audio alone into a brand-new MP3, then checked to be real,
  playable audio. Anything else (a program, a script, a zip pretending to be a
  song) is refused and deleted, and only the finished MP3 ever reaches your
  music folder.
- **Checked downloads.** On first start the apps download a small setup tool
  (uv) and check it against a known fingerprint before running it. Python and
  the downloader libraries come from their official sources over HTTPS.

Found a security problem? Please report it privately, as described in
[SECURITY.md](SECURITY.md).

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
- **My device doesn't show up.** Check that it's switched on (or seated in its
  charging cradle) and that the cable carries data: some cables only charge.
  Some players need *USB storage* or *File transfer* turned on in their own
  settings. It appears in SwimDL within a few seconds of showing up as a drive.
- **Copied songs don't appear on the player.** Some players only read one
  folder. Set **Folder on the device** in Settings (often `Music`), then copy
  again.
- **SwimDL opened in my web browser instead of its own window (Windows).**
  Its window needs Microsoft Edge WebView2, which Windows 10 and 11 normally
  have. If it's missing, install the "Evergreen" runtime from Microsoft's
  WebView2 page and open SwimDL again. Everything works in the browser too.
- **Setup failed on first start, or SwimDL won't open.** Check your internet
  connection and open SwimDL again. Details are in the logs (`setup.log` and
  `app.log`):
  - Mac: `~/Library/Application Support/SwimDL/`
  - Windows: `%LOCALAPPDATA%\SwimDL\`

### Uninstalling

Delete the app (**SwimDL.app** or **SwimDL-Windows.exe**), then delete its
data folder: `~/Library/Application Support/SwimDL` on a Mac, or
`%LOCALAPPDATA%\SwimDL` on Windows. Your settings are in `.swimdl.json` in your
home folder (`.swimdl-session` there only exists while SwimDL runs). Your music
in Music → SwimDL isn't touched.

---

## For developers

SwimDL is a small Python app. A local web server (`app.py`, listening only on
`127.0.0.1`, port 8642 or the next free one) serves a single page (`ui.html`),
shown in a native window by [pywebview](https://pywebview.flowrl.com/). If no
native window is available, SwimDL opens in the default browser instead.

Every API call carries the header `X-SwimDL: <key>`. The key is made fresh at
each launch and reaches the page in the address's `#k=` fragment, which is
never sent to a server. It's also stored in `~/.swimdl-session` (mode 600) so a
second launch can hand over to the first. The server also checks the `Host`
header (against DNS rebinding) and serves the page with a strict Content
Security Policy (only its own nonce-tagged script runs). `GET /api/hello` is
the only call that works without the key, and it reveals nothing but the name.

| File | What it does |
|---|---|
| `engine.py` | Search (YouTube Music via [ytmusicapi](https://github.com/sigma67/ytmusicapi), Spotify songs), reads links into track lists, matches songs, downloads and converts with [yt-dlp](https://github.com/yt-dlp/yt-dlp) and ffmpeg |
| `app.py` | Download queue, settings, the local API, the app window |
| `device.py` | Finds music players and USB drives, copies music in play order, ejects them |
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

### Run from source (Windows, Mac or Linux)

Needs Python 3.11 or newer.

```sh
python -m venv .venv
.venv/bin/pip install -r requirements.txt        # Windows: .venv\Scripts\pip
.venv/bin/python app.py --window                  # or without --window to use your browser
```

On Linux, `--window` needs GTK or Qt bindings for pywebview; without them SwimDL
opens in your browser. Devices are found under `/media` and `/run/media`.
`Start SwimDL (Windows).cmd` and `Start SwimDL (Mac).command` set this up with
one double-click. There's also a command line:
`python engine.py <link> [--to FOLDER] [--bitrate 192k] [--normalize]`.

### Tests

```sh
pip install -r requirements-dev.txt
python -m pytest -m "not network"     # fast checks, no internet needed
python -m pytest -m network           # live YouTube Music and Spotify checks
```

The tests cover file naming on every filesystem, link parsing, song matching,
copying to a device (with a folder standing in for the drive), the local
server's security rules (the key, the page's security policy, private
files), the build's supply chain (checked uv downloads, pinned GitHub
Actions, a read-only workflow), and the interface's accessibility: every control has a
name, and text contrast meets WCAG AA in light and dark mode.

### Build the apps

```sh
python packaging/build.py mac        # dist/SwimDL-Mac.zip   (works on any OS)
python packaging/build.py windows    # dist/SwimDL-Windows.exe (Windows, needs PyInstaller)
```

GitHub Actions runs the tests on Windows, macOS and Linux, builds both apps,
and test-drives the Mac app on a clean Mac. Pushing a tag like `v1.1.0`
publishes both files as a release, which is where the download links above
point.

## License

MIT. See [LICENSE](LICENSE).
