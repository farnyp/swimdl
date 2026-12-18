# Security

## Reporting a problem

Please don't open a public issue for a security problem. Instead, use
**[Report a vulnerability](https://github.com/farnyp/swimdl/security/advisories/new)**
on this repository's Security tab. Only the maintainers can see it there.
Please include what you found and how to reproduce it. You'll get a reply as
soon as possible, and credit in the fix if you'd like it.

## What SwimDL protects

- **Your data is yours.** Settings (`~/.swimdl.json`), app data and logs live
  in your own user folders. On macOS and Linux they're readable by you alone.
  SwimDL has no servers, accounts or analytics, and puts nothing about you in
  the files it downloads.
- **The local server.** It listens on `127.0.0.1` only. Every API call needs a
  key made fresh at each launch, kept in `~/.swimdl-session` (mode 600). The
  server checks the `Host` header against DNS rebinding and limits request
  sizes. The page runs under a strict Content Security Policy, so only its own
  script runs, and it escapes all text from outside (song titles, drive
  names).
- **Downloaded music.** yt-dlp may only use its site-specific extractors
  (its catch-all "generic" extractor is off), and search results may only link
  to YouTube, YouTube Music and Spotify over HTTPS. ffmpeg re-encodes the first
  audio stream of each download into a fresh MP3 with no metadata carried over.
  The result must parse as valid MP3 audio, and all temporary files are
  deleted whether or not that works.
- **Setup downloads.** The Mac and Windows apps check the SHA-256 of the uv
  setup tool before running it. uv then installs Python and the libraries in
  `requirements.txt` from their official sources over HTTPS.
- **The build.** GitHub Actions runs with read-only rights, except the job that
  creates a release. Every action is pinned to an exact commit, and Dependabot
  proposes updates. Releases are built by GitHub Actions from the tagged
  source, never on someone's own computer.

## Supported versions

Only the latest release gets fixes. The apps keep the YouTube downloader
library up to date by themselves, at most once a day.
