# Lily — The player you need!

## Launch (Windows, терминал VS Code)
    py -3.15 -m venv .venv
    .venv\Scripts\python -m pip install -r requirements.txt
    .venv\Scripts\python main.py

## structure
- main.py — entry point
- lily/app.py — window initialization
- lily/library.py — tracks, album art, lyrics, favorites, playlists
- lily/player.py — playback, queue, shuffle, repeat
- lily/qml/ — user interface (Theme — colors, LibraryPage, NowPage, LyricsView, PlayerBar)

## Everything is local.
There is no server; the application does not connect to the network.
Album art is retrieved from file tags or from `cover.jpg`, `cover.png`, or `folder.jpg` files located in the same folder.
Lyrics are sourced from an `.lrc` file with the same name as the track, or from file tags.

## Keys
Space — pause, Ctrl+O — add files, Ctrl+←/→ — previous/next track, Esc — close lyrics.

## Font
Pirata One, лицензия SIL OFL (lily/fonts/OFL.txt).

## Year in Review
The third button from the left. Statistics are stored locally (stats.json), and the card can be saved as a PNG.

## Night Garden
Moon icon: activate now or set a period of inactivity. Music continues to play;
any mouse movement or key press brings the player back.

## Profile
An icon under "Year in Review." Upon first launch, it only asks for your name.

## Editors
«⋯» next to a track → «Tags and Cover Art» (writes to the file itself) or «Lyrics Editor»
(use the spacebar to mark a line, Backspace to go back; the result is saved as an .lrc file next to the track, while the previous version is kept as .lrc.bak).
