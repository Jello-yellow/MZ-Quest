# Rogue Nanni

Nanni's quest to end the dragon of Ember Peak.

A small, complete role-playing game for Windows, written in Python with Tkinter.
The game draws all of its art with canvas shapes. There are no image files to load,
no sound files and no external packages. The program icon is painted by the same code.

**Version 3.1** · single Python file · about 14,000 lines · 314 maps · 5 main chapters · 50 side quests

![Title screen](screenshots/01-title.png)

## Download and play

1. Open **[Rogue Nanni.exe](https://github.com/Jello-yellow/Rogue-Nanni/releases/download/v3.1.0/Rogue.Nanni.exe)** and choose **Download**.
   The same file also sits in the repository as [`Rogue Nanni.exe`](https://github.com/Jello-yellow/Rogue-Nanni/raw/main/Rogue%20Nanni.exe).
2. Put the file in a folder where you can write (for example `Desktop\Rogue Nanni\`).
3. Double-click **Rogue Nanni.exe**.

There is nothing to install. The game keeps its save files in the same folder.

> The exe is not code-signed. Windows SmartScreen may show a warning the first time.
> Choose **More info** → **Run anyway**.

**System:** Windows 10 or 11, 64-bit. The game window is 768 × 720 and does not resize.

## Updates

- The game asks GitHub for the newest release when it starts.
- If a newer version exists, the game shows an update screen. Press **Enter** to download it.
- The game checks the file with the SHA-256 that GitHub gives. A damaged file is not installed.
- Then the game closes, swaps in the new exe, and starts again. **Save your game first.**
- To check by hand: press **E**, then **U**.
- The check needs internet. If GitHub is not reachable, the game starts as normal.
- A run from the Python file cannot replace itself. The update screen has a button that opens the GitHub page instead.
- Version 3.0 and older have no updater. Download version 3.1 once by hand.
- The check sends no data about you.

## How to play

You are **Nanni the Shadow Rogue**. Elder Rowan sends you to Ember Peak to end
the dragon Ignis. After the dragon falls, the story goes on: four more chapters,
ten far regions, a guild hall and many side jobs wait for you.

| Key | Action |
| --- | --- |
| **WASD** / arrow keys | Walk |
| **Space** / **Enter** | Talk, open, read |
| **I** | Satchel (items) |
| **Q** | Quest log |
| **E** | Menu (save, load, world map, travel, books, bounties, path, deeds, renown) |
| **U** (in the menu) | Check GitHub for a new version |
| **T** | Fast travel (costs MP) |
| **ESC** | Help on the map; close a menu |
| **F5** / **F9** | Quick save / quick load |
| **1–6** | Battle actions |

In a shop: **1–3** buy, **S** sells old gear, **ESC** leaves.
At a level up: pick one boon with **1–4**.

## Features

- **Story:** a five-chapter main quest that continues after the dragon, plus 50 side quests.
- **World:** 314 maps across ten regions and the old world, with roads, towns, villages,
  houses you can enter, guild halls, caves, ruins and a castle.
- **Battles:** turn-based fights against 31 kinds of foe, including 11 bosses.
  Use Dagger Strike, Guard, Shadowstep, Smoke Bomb, potions or escape.
- **Growth:** level-up boons (ATK, DEF, HP, MP), three paths (Blade, Shadow, Trickery),
  forged gear and set bonuses.
- **Town life:** shops and smiths, inns, a workbench, a bounty board, a rematch hall,
  a library of 100 books, a deeds wall, renown and your own guild room.
- **Books that matter:** read lore books to weaken beasts and make potions stronger.
- **Living road:** day and night, weather, and random encounters with at least five
  steps between fights.
- **Saving:** three save slots and one rolling autosave. **F5** quick save writes slot 1 without asking; **F9** quick load reads it.
- **Difficulty:** Easy, Normal or Hard, chosen on the title screen.
- **Updates:** the game finds new releases on GitHub and installs them with a checksum check.

## Screenshots

| | |
| --- | --- |
| ![Oakhaven Village](screenshots/02-map.png) <br> **Oakhaven Village** | ![How to play](screenshots/03-help.png) <br> **How to play** |
| ![Menu](screenshots/04-menu.png) <br> **Menu** | ![Satchel](screenshots/05-satchel.png) <br> **Satchel** |
| ![Quest log: main quests](screenshots/06-quests-main.png) <br> **Quest log: main quests** | ![Quest log: side quests](screenshots/07-quests-side.png) <br> **Quest log: side quests** |
| ![Battle with Ignis](screenshots/08-battle.png) <br> **Battle with Ignis** | ![Smith shop](screenshots/09-shop.png) <br> **Smith shop** |
| ![Level up](screenshots/10-levelup.png) <br> **Level-up boons** | ![Dialogue](screenshots/11-dialogue.png) <br> **Dialogue** |
| ![World map](screenshots/12-world-map.png) <br> **World map** | ![Guild hall](screenshots/13-guild.png) <br> **Rogues' Guild Hall** |
| ![Books](screenshots/14-books.png) <br> **Book shelf** | ![Book page](screenshots/15-book-page.png) <br> **Book page** |

## Save files

- Saves live next to the game: `savegame_1.json` to `savegame_3.json`, plus `savegame_4.json` for the autosave.
- If that folder is read-only, the game uses `%LOCALAPPDATA%\Rogue Nanni` instead.
- To start again, delete those files or use an empty save slot.
- Saves from older versions still load. The old "Second Life" and "Third Life" deeds stay
  on the record for those saves.

## Run from source

You need **Python 3.10 or newer** with Tkinter. No `pip install` is needed.

```bash
python "Rogue_Nanni-v3.py"
```

The game was built and tested on Windows 11.
On Linux, install Tkinter first if it is missing: `sudo apt install python3-tk`.
Other systems are untested.

## Build the exe

The build uses PyInstaller and the included spec file:

```bash
python -m pip install pyinstaller
python -m PyInstaller --noconfirm "Rogue Nanni.spec"
```

The result is `dist/Rogue Nanni.exe`. The spec makes a one-file, windowed, 64-bit build
with the game icon (`game.ico`) and version details (`version_info.txt`).

## Files

| File | What it is |
| --- | --- |
| `Rogue_Nanni-v3.py` | The complete game: art, maps, quests, battles, saves and the updater |
| `Rogue Nanni.exe` | Ready-to-run Windows build of version 3.1 |
| `screenshots/` | 15 pictures of the game and its menus |
| `game.ico` | Program icon, painted by the game |
| `Rogue Nanni.spec` | PyInstaller build recipe |
| `version_info.txt` | Windows version details |

## Notes

- The game does not need an internet connection to play. Only the update check uses it.
- All art is drawn at run time with Tkinter canvas shapes.
- Made by Jello-yellow with Python and Tkinter.
