import os
import sys
import traceback

def show_fatal_error(err_text):
    try:
        import tkinter as tk
        from tkinter import scrolledtext
        root = tk.Tk()
        root.title("Rogue Nanni - Startup Error")
        root.geometry("700x450")
        tk.Label(root, text="The game encountered an error while starting:", fg="red", font=("Segoe UI", 11, "bold")).pack(pady=8)
        box = scrolledtext.ScrolledText(root, width=82, height=22, font=("Consolas", 9))
        box.pack(padx=10, pady=5, fill="both", expand=True)
        box.insert("1.0", err_text)
        box.config(state="disabled")
        tk.Button(root, text="Close", command=root.destroy, width=15).pack(pady=8)
        root.mainloop()
    except Exception:
        print(err_text)
        input("\nPress Enter to exit...")

try:
    import base64
    import hashlib
    import json
    import math
    import queue
    import random
    import struct
    import subprocess
    import tempfile
    import threading
    import time
    import tkinter as tk
    import urllib.request
    import webbrowser
    import zlib
    from tkinter import messagebox
except Exception:
    show_fatal_error(traceback.format_exc())
    sys.exit(1)

TILE_SIZE = 48
MAP_COLS = 16
MAP_ROWS = 12
VIEW_W = MAP_COLS * TILE_SIZE   # 768
VIEW_H = MAP_ROWS * TILE_SIZE   # 576
HUD_H = 144
WIN_W = VIEW_W
WIN_H = VIEW_H + HUD_H          # 720

ENCOUNTER_MIN_STEPS = 5          # minimum steps between random battles

APP_NAME = "Rogue Nanni"
GAME_VERSION = "3.1.0"
GITHUB_SLUG = "Jello-yellow/Rogue-Nanni"
UPDATE_API = f"https://api.github.com/repos/{GITHUB_SLUG}/releases/latest"
UPDATE_PAGE = f"https://github.com/{GITHUB_SLUG}/releases/latest"
UPDATE_CHECK_DELAY_MS = 2000


DIFFICULTY_NAMES = ("Easy", "Normal", "Hard")
DIFFICULTY_COLORS = ("#4ade80", "#fbbf24", "#f87171")
DIFFICULTY_FOE = (0.8, 1.0, 1.25)      # foe HP, attack and defence
DIFFICULTY_REWARD = (1.0, 1.0, 1.25)   # foe gold and EXP

def _save_folder():
    """Saves go beside the game. If that folder is locked, they go to the user profile."""
    here = os.path.dirname(os.path.abspath(sys.executable if getattr(sys, "frozen", False)
                                         else __file__))
    try:
        probe = os.path.join(here, ".rn_write_test")
        with open(probe, "w", encoding="utf-8") as f:
            f.write("ok")
        os.remove(probe)
        return here
    except OSError:
        pass
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    folder = os.path.join(base, "Rogue Nanni")
    try:
        os.makedirs(folder, exist_ok=True)
    except OSError:
        return here
    return folder


BASE_DIR = _save_folder()


def mix_color(c1, c2, t):
    a = [int(c1[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(c2[i:i + 2], 16) for i in (1, 3, 5)]
    m = [int(a[i] + (b[i] - a[i]) * t) for i in range(3)]
    return "#%02x%02x%02x" % tuple(m)


def lighten(color, amount=0.18):
    if amount >= 0:
        return mix_color(color, "#ffffff", amount)
    return mix_color(color, "#000000", -amount)


def format_duration(seconds):
    seconds = int(max(0, seconds))
    hours, rest = divmod(seconds, 3600)
    minutes, secs = divmod(rest, 60)
    if hours:
        return f"{hours}h {minutes:02d}m"
    if minutes:
        return f"{minutes}m {secs:02d}s"
    return f"{secs}s"


def version_tuple(text):
    """Turn a tag like v3.1.0 into (3, 1, 0)."""
    parts = []
    for piece in str(text).strip().lstrip("vV").replace("-", ".").split("."):
        digits = ""
        for ch in piece:
            if ch.isdigit():
                digits += ch
            else:
                break
        parts.append(int(digits) if digits else 0)
    while len(parts) < 3:
        parts.append(0)
    return tuple(parts[:3])


def fetch_latest_release(timeout=10):
    """Read the newest public release from GitHub."""
    request = urllib.request.Request(
        UPDATE_API,
        headers={"User-Agent": "Rogue-Nanni-Updater",
                 "Accept": "application/vnd.github+json"},
    )
    with urllib.request.urlopen(request, timeout=timeout) as answer:
        data = json.load(answer)
    asset = None
    for item in data.get("assets", []):
        if item.get("name", "").lower().endswith(".exe"):
            asset = item
            break
    return {
        "tag": data.get("tag_name", ""),
        "version": version_tuple(data.get("tag_name", "")),
        "page": data.get("html_url") or UPDATE_PAGE,
        "asset": asset,
    }


def download_release_asset(asset, target, progress=None):
    """Download the exe and check the SHA-256 that GitHub gives for it."""
    digest = (asset.get("digest") or "").lower()
    if not digest.startswith("sha256:"):
        raise RuntimeError("GitHub did not give a checksum for this file.")
    request = urllib.request.Request(
        asset["browser_download_url"],
        headers={"User-Agent": "Rogue-Nanni-Updater"},
    )
    hasher = hashlib.sha256()
    total = int(asset.get("size") or 0)
    done = 0
    with urllib.request.urlopen(request, timeout=30) as answer:
        with open(target, "wb") as out:
            while True:
                chunk = answer.read(65536)
                if not chunk:
                    break
                out.write(chunk)
                hasher.update(chunk)
                done += len(chunk)
                if progress:
                    progress(done, total)
    if done == 0:
        raise RuntimeError("The update download was empty.")
    if "sha256:" + hasher.hexdigest() != digest:
        raise RuntimeError("The update download is damaged.")


def write_update_helper(new_exe, live_exe):
    """Write a PowerShell script that swaps the exe after the game exits."""
    helper = os.path.join(tempfile.gettempdir(), "rogue_nanni_update.ps1")

    def ps_path(path):
        return "'" + path.replace("'", "''") + "'"

    lines = [
        "$new = " + ps_path(new_exe),
        "$live = " + ps_path(live_exe),
        "$tries = 0",
        "while ($true) {",
        "    try {",
        "        Copy-Item -LiteralPath $new -Destination $live -Force -ErrorAction Stop",
        "        break",
        "    } catch {",
        "        $tries += 1",
        "        if ($tries -ge 20) { break }",
        "        Start-Sleep -Seconds 1",
        "    }",
        "}",
        "Start-Process -FilePath $live",
        "if (Test-Path -LiteralPath $new) {",
        "    Remove-Item -LiteralPath $new -Force -ErrorAction SilentlyContinue",
        "}",
        "Remove-Item -LiteralPath $PSCommandPath -Force -ErrorAction SilentlyContinue",
    ]
    with open(helper, "w", encoding="utf-8-sig", newline="\r\n") as out:
        out.write("\n".join(lines) + "\n")
    return helper


# Drawn battle scenes: sky top, sky bottom, ground, accent, second accent.
BATTLE_SCENES = {
    "village": ("#10233f", "#7ea2cf", "#3f7a43", "#fbbf24", "#2b5a32"),
    "forest": ("#0a2418", "#4f8a5f", "#255c33", "#86efac", "#123322"),
    "castle": ("#2a0d18", "#6b2a38", "#5b2530", "#fca5a5", "#2a0f18"),
    "field": ("#101c33", "#3a4d75", "#2f6b3f", "#fbbf24", "#24502f"),
    "marsh": ("#0d2b26", "#1f5548", "#24413a", "#6ee7b7", "#0f3f3a"),
    "sea": ("#08172c", "#1d3f63", "#0f2c45", "#fbbf24", "#123a5a"),
    "ruins": ("#141a26", "#38445c", "#3b4354", "#94a3b8", "#64748b"),
    "tower": ("#1b1430", "#3b2a52", "#2a2038", "#c4b5fd", "#fbbf24"),
    "mine": ("#2a1d10", "#4a3218", "#3b2a1a", "#b45309", "#fbbf24"),
    "cave": ("#101a33", "#243b63", "#2b3350", "#67e8f9", "#1e293b"),
    "forge": ("#2b1208", "#5b2410", "#3b1d10", "#f97316", "#fbbf24"),
    "shrine": ("#0f2a1c", "#29503a", "#1f3a2a", "#fde68a", "#134e2a"),
    "graveyard": ("#0b1220", "#1f2a44", "#25304a", "#94a3b8", "#0f172a"),
    "catacombs": ("#0a0f18", "#1c2436", "#1a2130", "#fbbf24", "#334155"),
}


# Maps with no scene of their own borrow one.
DEFAULT_MAP_SCENES = {
    "village": "village",
    "woods": "forest",
    "castle": "castle",
    "harbor": "sea",
    "saltmarsh": "marsh",
    "lighthouse": "sea",
}


MAPS = {
    "village": {
        "name": "Act I: Oakhaven Village",
        "encounter_rate": 0.0,
        "enemies": [],
        "grid": [
            "TTTTTTTTETTTTTTT",
            "TGGGGGGGGGGGGGGT",
            "TGHHHHGGGGHHHHGT",
            "TGHDDHGGGGHDDHGT",
            "TGPPPPPPPPPPPPGT",
            "TGPGGGGGGGGGGPGT",
            "EGPGGGGGGGGGGPGT",
            "TGPPPPPPPPPPPPGT",
            "TGGGGGGPPGGGGGGT",
            "TGGGGGGPPGGGGGGT",
            "TGGGGGGPPGGGGGGT",
            "TTTTTTTEETTTTTTT",
        ],
        "exits": {
            (7, 11): ("woods", 7, 1),
            (8, 11): ("woods", 8, 1),
            (0, 6): ("harbor", 14, 6),
            (8, 0): ("graveyard", 8, 10),
        },
        "npcs": [
            {
                "id": "elder",
                "name": "Elder Rowan",
                "x": 8,
                "y": 3,
                "sprite": ("People1.png", 0, 0),
                "face": ("People1.png", 0),
                "color": "#3b82f6",
                "talk": "elder_talk",
            },
            {
                "id": "smith",
                "name": "Blacksmith Bram",
                "x": 2,
                "y": 4,
                "sprite": ("People1.png", 4, 0),
                "face": ("People1.png", 4),
                "color": "#f97316",
                "talk": "smith_talk",
            },
            {
                "id": "scout",
                "name": "Scout Lyra",
                "x": 12,
                "y": 6,
                "sprite": ("Actor1.png", 1, 1),
                "face": ("Actor1.png", 1),
                "color": "#10b981",
                "talk": "scout_talk",
            },
            {
                "id": "mira",
                "name": "Herbalist Mira",
                "x": 10,
                "y": 5,
                "sprite": ("People1.png", 6, 0),
                "face": ("People1.png", 6),
                "color": "#a855f7",
                "talk": "mira_talk",
            },
            {
                "id": "village_smith",
                "name": "Smith Rilla",
                "x": 5,
                "y": 4,
                "sprite": ("People1.png", 3, 0),
                "face": ("People1.png", 3),
                "color": "#c2410c",
                "talk": "town_smith",
                "shop_kind": "Town Smith",
                "line": "Steel I made myself. Try the edge.",
                "wares": [
                    ("Iron Dirk", "weapon", 9, 90),
                    ("Padded Coat", "armor", 8, 80),
                    ("Crimson Potion x2", "potion", 2, 40),
                ],
            },
        ],
        "chests": [
            {
                "id": "village_chest",
                "x": 14,
                "y": 3,
                "opened": False,
                "reward_type": "potion",
                "reward_amount": 2,
                "text": "Found 2 Crimson Potions inside the supply crate!",
            }
        ],
        "switches": [],
        "pickups": [],
    },
    "woods": {
        "name": "Act II: Whispering Woods",
        "encounter_rate": 0.14,
        "enemies": ["goblin", "wolfman", "matango"],
        "grid": [
            "TTTTTTTEETTTTTTT",
            "TGGGGGGPPGGGGGGT",
            "TGGTTGGPPGGTTGGT",
            "TGGTTGGPPGGTTGGT",
            "TGGGGGGPPGGGGGGE",
            "EGPPPPPPPPPPPPGT",
            "TGPGGTTTTTTGGPGT",
            "TGPGGTTTTTTGGPGT",
            "TGPPPPPPPPPPPPGT",
            "TGGGGGGPPGGGGGGT",
            "TGGGGGGPPGGGGGGT",
            "TTTTTTTBBTTTTTTT",
        ],
        "exits": {
            (7, 0): ("village", 7, 10),
            (8, 0): ("village", 8, 10),
            (7, 11): ("castle", 7, 1),
            (8, 11): ("castle", 8, 1),
            (0, 5): ("mine", 1, 5),
            (15, 4): ("shrine", 1, 6),
        },
        "npcs": [
            {
                "id": "ranger",
                "name": "Wounded Ranger",
                "x": 5,
                "y": 5,
                "sprite": ("People2.png", 2, 0),
                "face": ("People2.png", 2),
                "color": "#22c55e",
                "talk": "ranger_talk",
            }
        ],
        "chests": [
            {
                "id": "woods_dagger",
                "x": 13,
                "y": 6,
                "opened": False,
                "reward_type": "weapon",
                "reward_name": "Shadow Dagger",
                "reward_atk": 11,
                "text": "Found the Shadow Dagger (+11 ATK, +15% Crit)! Equipped automatically.",
            },
            {
                "id": "woods_ether",
                "x": 2,
                "y": 9,
                "opened": False,
                "reward_type": "ether",
                "reward_amount": 2,
                "text": "Found 2 Starlight Ethers! Restores 30 MP when used.",
            },
        ],
        "switches": [],
        "pickups": [
            {
                "id": "herb_a",
                "x": 5,
                "y": 2,
                "item": "moonpetal",
                "icon": "*",
                "text": "You pick a Moonpetal Herb from the shaded ferns. It smells like honey.",
            },
            {
                "id": "herb_b",
                "x": 12,
                "y": 4,
                "item": "moonpetal",
                "icon": "*",
                "text": "A Moonpetal Herb hides under a fallen log. You add it to your satchel.",
            },
            {
                "id": "herb_c",
                "x": 5,
                "y": 10,
                "item": "moonpetal",
                "icon": "*",
                "text": "You find one more Moonpetal Herb near the old trail marker.",
            },
            {
                "id": "bram_hammer",
                "x": 14,
                "y": 10,
                "item": "hammer",
                "icon": "T",
                "text": "Bram's forging hammer lies in the moss. The handle is carved with an anvil.",
            },
            {
                "id": "cargo_crate",
                "x": 14,
                "y": 1,
                "item": "cargo",
                "icon": "C",
                "text": "You drag the stolen cargo crate out of the brambles. The harbor seal is intact.",
            },
        ],
    },
    "castle": {
        "name": "Act III: Demon Castle Ruins",
        "encounter_rate": 0.16,
        "enemies": ["blackknight", "sorcerer", "gargoyle"],
        "grid": [
            "WWWWWWWEEWWWWWWW",
            "WSSSSSSCCSSSSSSW",
            "WSSSSSSSSSSSSSSW",
            "WSSWWSSSSSSWWSSW",
            "WSSWWSSSSSSWWSSW",
            "WSSSSSSCCSSSSSSW",
            "WSSSSSSCCSSSSSSW",
            "WWWWWWGGGGWWWWWW",
            "WSSSSSSCCSSSSSSW",
            "WSSSSSSCCSSSSSSW",
            "WSSSSSSSSSSSSSSW",
            "WWWWWWWWWWWWWWWW",
        ],
        "exits": {
            (7, 0): ("woods", 7, 10),
            (8, 0): ("woods", 8, 10),
        },
        "npcs": [
            {
                "id": "dragon_boss",
                "name": "Ignis, Ancient Dragon",
                "x": 7,
                "y": 10,
                "sprite": ("$BigMonster1.png", 0, 0),
                "face": ("Monster.png", 0),
                "color": "#ef4444",
                "talk": "boss_talk",
            }
        ],
        "chests": [
            {
                "id": "castle_cloak",
                "x": 13,
                "y": 9,
                "opened": False,
                "reward_type": "armor",
                "reward_name": "Nightshade Cloak",
                "reward_def": 8,
                "text": "Found the Nightshade Cloak (+8 DEF)! Equipped automatically.",
            }
        ],
        "switches": [
            {"id": "sw_left", "x": 2, "y": 5, "active": False, "label": "West Rune Switch"},
            {"id": "sw_right", "x": 13, "y": 5, "active": False, "label": "East Rune Switch"},
        ],
        "pickups": [],
    },
    "harbor": {
        "name": "Side Quest: Saltwind Harbor",
        "encounter_rate": 0.15,
        "enemies": ["sahagin", "corsair"],
        "grid": [
            "WWWWWWWWWWWWWWWW",
            "WWWWWWWWWWWWWWWW",
            "WGGGGGGGGGGGGGGW",
            "WGSSSSSSSSSSSSGW",
            "WGSSSSSSSSSSSSGW",
            "WGSSSPPPPPSSSSGW",
            "EGGGPPPPPGGGGGGE",
            "WGGGGGGGGGGGGGGW",
            "WGSSSSSSSSSSSGGW",
            "WGGGGGGGGGGGGGGW",
            "WWWWWWWWWWWWWWWW",
            "WWWWWWWWWWWWWWWW",
        ],
        "exits": {
            (0, 6): ("saltmarsh", 14, 6),
            (15, 6): ("village", 1, 6),
        },
        "npcs": [
            {
                "id": "dockmaster",
                "name": "Dockmaster Gale",
                "x": 7,
                "y": 4,
                "sprite": ("People2.png", 0, 0),
                "face": ("People2.png", 0),
                "color": "#0ea5e9",
                "talk": "dock_talk",
            }
        ],
        "chests": [
            {
                "id": "harbor_ether",
                "x": 13,
                "y": 2,
                "opened": False,
                "reward_type": "ether",
                "reward_amount": 2,
                "text": "Found 2 Starlight Ethers in a salt-stained barrel!",
            }
        ],
        "switches": [],
        "pickups": [],
    },
    "saltmarsh": {
        "name": "Side Area: Saltmarsh Fen",
        "encounter_rate": 0.15,
        "scene": "marsh",
        "enemies": ["sahagin", "matango", "corsair"],
        "grid": [
            "WWWWWWWWWWWWWWWW",
            "WGGGGGGEGGGGGGGW",
            "WGGTTGGGGGGTTGGW",
            "WGGTTGGGGGGTTGGW",
            "WGGGGGGPPGGGGGGW",
            "WGGGGGGPPGGGGGGW",
            "WGGGGGGPPGGGGGGE",
            "WGGTTGGGGGGTTGGW",
            "WGGTTGGGGGGTTGGW",
            "WGGGGGGGGGGGGGEW",
            "WGGGGGGPPGGGGGGW",
            "WWWWWWWWWWWWWWWW",
        ],
        "exits": {
            (15, 6): ("harbor", 1, 6),
            (7, 1): ("lighthouse", 7, 9),
            (14, 9): ("ruins", 1, 9),
        },
        "npcs": [
            {
                "id": "warden",
                "name": "Marsh Warden",
                "x": 5,
                "y": 4,
                "sprite": ("People2.png", 4, 0),
                "face": ("People2.png", 4),
                "color": "#14b8a6",
                "talk": "flavor_talk",
                "dialogue": [
                    "The fen eats careless travelers. Watch the water, not the reeds.",
                    "Keeper Una tends the lighthouse north of here. She trades with anyone who climbs her stairs.",
                ],
            }
        ],
        "chests": [
            {
                "id": "marsh_ether",
                "x": 12,
                "y": 10,
                "opened": False,
                "reward_type": "ether",
                "reward_amount": 2,
                "text": "Found 2 Starlight Ethers in a reed basket!",
            }
        ],
        "switches": [],
        "pickups": [],
    },
    "lighthouse": {
        "name": "Side Area: Gullwatch Lighthouse",
        "encounter_rate": 0.12,
        "scene": "sea",
        "enemies": ["corsair", "sahagin"],
        "grid": [
            "WWWWWWWWWWWWWWWW",
            "WGGGGGGGGGGGGGGW",
            "WGSSSSSSSSSSSSGW",
            "WGSSSSSSSSSSSSGW",
            "WGSSSSSSSSSSSSGW",
            "WGSSSSSSSSSSSSGW",
            "WGSSSSSSSSSSSSGW",
            "WGGGGGGGGGGGGGGW",
            "WGGGGGGGGGGGGGGW",
            "WGGGGGGGGGGGGGGW",
            "WGGGGGGEGGGGGGGW",
            "WWWWWWWWWWWWWWWW",
        ],
        "exits": {
            (7, 10): ("saltmarsh", 7, 2),
        },
        "npcs": [
            {
                "id": "una",
                "name": "Keeper Una",
                "x": 7,
                "y": 4,
                "sprite": ("People1.png", 2, 0),
                "face": ("People1.png", 2),
                "color": "#f59e0b",
                "talk": "flavor_talk",
                "dialogue": [
                    "Ships pass Gullwatch in the dark. My lamp is all that keeps them off the rocks.",
                    "Sahagin crawl up at low tide. Keep your blade close, rogue.",
                ],
            }
        ],
        "chests": [
            {
                "id": "lighthouse_potion",
                "x": 2,
                "y": 3,
                "opened": False,
                "reward_type": "potion",
                "reward_amount": 2,
                "text": "Found 2 Crimson Potions in the keeper's cupboard!",
            }
        ],
        "switches": [],
        "pickups": [],
    },
    "ruins": {
        "name": "Side Area: Sunken Ruins",
        "encounter_rate": 0.17,
        "scene": "ruins",
        "enemies": ["blackknight", "sorcerer", "gargoyle"],
        "grid": [
            "WWWWWWWWWWWWWWWW",
            "WSSSSSSSSSSSSSSW",
            "WSSWWSSSSSSWWSSW",
            "WSSWWSSSSSSWWSSW",
            "WSSSSSSSSSSSSSSW",
            "WSSSSSSCCSSSSSSW",
            "WSSSSSSCCSSSSSSW",
            "WWWWWWGGGGWWWWWW",
            "WSSSSSSSSSSSSSSW",
            "ESSSSSSSSSSSSSSW",
            "WSSSSSSSSSSSSSEW",
            "WWWWWWWWWWWWWWWW",
        ],
        "exits": {
            (0, 9): ("saltmarsh", 13, 9),
            (14, 10): ("tower", 1, 10),
        },
        "npcs": [
            {
                "id": "scholar",
                "name": "Lost Scholar",
                "x": 8,
                "y": 4,
                "sprite": ("People1.png", 7, 0),
                "face": ("People1.png", 7),
                "color": "#38bdf8",
                "talk": "flavor_talk",
                "dialogue": [
                    "These ruins were a temple before the dragon came. Now only stone and echoes remain.",
                    "A stair of wind leads east to the tower. Sage Vell waits at the top.",
                ],
            }
        ],
        "chests": [
            {
                "id": "ruins_potion",
                "x": 13,
                "y": 3,
                "opened": False,
                "reward_type": "potion",
                "reward_amount": 3,
                "text": "Found 3 Crimson Potions in a broken altar!",
            }
        ],
        "switches": [],
        "pickups": [],
    },
    "tower": {
        "name": "Side Area: Tower of Vell",
        "encounter_rate": 0.18,
        "scene": "tower",
        "enemies": ["sorcerer", "gargoyle", "wraith"],
        "grid": [
            "WWWWWWWWWWWWWWWW",
            "WCCCCCCCCCCCCCCW",
            "WCCWWCCCCCCWWCCW",
            "WCCWWCCCCCCWWCCW",
            "WCCCCCCCCCCCCCCW",
            "WCCCCCCCCCCCCCCW",
            "WCCCCCCCCCCCCCCW",
            "WCCCCCCCCCCCCCCW",
            "WCCCCCCCCCCCCCCW",
            "WCCCCCCCCCCCCCCW",
            "ECCCCCCCCCCCCCCW",
            "WWWWWWWWWWWWWWWW",
        ],
        "exits": {
            (0, 10): ("ruins", 13, 10),
        },
        "npcs": [
            {
                "id": "vell",
                "name": "Sage Vell",
                "x": 7,
                "y": 3,
                "sprite": ("People1.png", 5, 0),
                "face": ("People1.png", 5),
                "color": "#a78bfa",
                "talk": "flavor_talk",
                "dialogue": [
                    "I have read every book in this tower. None of them name a way to kill a dragon.",
                    "Steel helps more than wisdom sometimes. Take what waits in my chest.",
                ],
            }
        ],
        "chests": [
            {
                "id": "tower_blade",
                "x": 13,
                "y": 8,
                "opened": False,
                "reward_type": "weapon",
                "reward_name": "Stormfang",
                "reward_atk": 15,
                "text": "Found Stormfang (+15 ATK, +15% Crit)! Equipped automatically.",
            }
        ],
        "switches": [],
        "pickups": [],
    },
    "mine": {
        "name": "Side Area: Old Copper Mine",
        "encounter_rate": 0.15,
        "scene": "mine",
        "enemies": ["goblin", "golem"],
        "grid": [
            "WWWWWWWWWWWWWWWW",
            "WSSSSSSSSSSSSSSW",
            "WSSWWWWSSWWWWSSW",
            "WSSWWWWSSWWWWSSW",
            "WSSSSSSSSSSSSSSW",
            "ESSSSSSSSSSSSSSW",
            "WSSSSSSSSSSSSSSW",
            "WSSWWWWSSWWWWSSW",
            "WSSWWWWSSWWWWSSW",
            "WSSSSSSSSSSSSSSW",
            "WSSSSSSSSSSSSSEW",
            "WWWWWWWWWWWWWWWW",
        ],
        "exits": {
            (0, 5): ("woods", 1, 5),
            (14, 10): ("deepcave", 1, 10),
        },
        "npcs": [
            {
                "id": "dorn",
                "name": "Prospector Dorn",
                "x": 8,
                "y": 4,
                "sprite": ("People2.png", 6, 0),
                "face": ("People2.png", 6),
                "color": "#d97706",
                "talk": "flavor_talk",
                "dialogue": [
                    "The copper ran out years ago. The golems stayed behind.",
                    "Deeper in, the tunnels open into a wide cave. Something glows down there.",
                ],
            }
        ],
        "chests": [
            {
                "id": "mine_potion",
                "x": 2,
                "y": 9,
                "opened": False,
                "reward_type": "potion",
                "reward_amount": 2,
                "text": "Found 2 Crimson Potions in a miner's lunch box!",
            }
        ],
        "switches": [],
        "pickups": [],
    },
    "deepcave": {
        "name": "Side Area: Deepdelving Cave",
        "encounter_rate": 0.17,
        "scene": "cave",
        "enemies": ["golem", "matango", "sorcerer"],
        "grid": [
            "WWWWWWWWWWWWWWWW",
            "WSSSSSSESSSSSSSW",
            "WSSSSSSSSSSSSSSW",
            "WSSWWWWSSSSWWSSW",
            "WSSWWWWSSSSWWSSW",
            "WSSSSSSSSSSSSSSW",
            "WSSSSSSSSSSSSSSW",
            "WSSWWWWSSSSWWSSW",
            "WSSWWWWSSSSWWSSW",
            "WSSSSSSSSSSSSSSW",
            "ESSSSSSSSSSSSSSW",
            "WWWWWWWWWWWWWWWW",
        ],
        "exits": {
            (0, 10): ("mine", 13, 10),
            (7, 1): ("forge", 7, 9),
        },
        "npcs": [],
        "chests": [
            {
                "id": "cave_ether",
                "x": 13,
                "y": 4,
                "opened": False,
                "reward_type": "ether",
                "reward_amount": 3,
                "text": "Found 3 Starlight Ethers in a crystal pocket!",
            }
        ],
        "switches": [],
        "pickups": [],
    },
    "forge": {
        "name": "Side Area: Ashen Forge",
        "encounter_rate": 0.16,
        "scene": "forge",
        "enemies": ["golem", "wraith"],
        "grid": [
            "WWWWWWWWWWWWWWWW",
            "WSSSSSSSSSSSSSSW",
            "WSSSSSSSSSSSSSSW",
            "WSSSSSSSSSSSSSSW",
            "WSSSSSSSSSSSSSSW",
            "WSSSSSSSSSSSSSSW",
            "WSSSSSSSSSSSSSSW",
            "WSSSSSSSSSSSSSSW",
            "WSSSSSSSSSSSSSSW",
            "WSSSSSSSSSSSSSSW",
            "WSSSSSSESSSSSSSW",
            "WWWWWWWWWWWWWWWW",
        ],
        "exits": {
            (7, 10): ("deepcave", 7, 2),
        },
        "npcs": [
            {
                "id": "cinder",
                "name": "Cinder Smith",
                "x": 5,
                "y": 4,
                "sprite": ("People2.png", 7, 0),
                "face": ("People2.png", 7),
                "color": "#f97316",
                "talk": "flavor_talk",
                "dialogue": [
                    "Long ago I forged blades here. Now I only warm my hands.",
                    "Take the plate from my chest. It has waited a long time for a body.",
                ],
            }
        ],
        "chests": [
            {
                "id": "forge_armor",
                "x": 13,
                "y": 8,
                "opened": False,
                "reward_type": "armor",
                "reward_name": "Forge Plate",
                "reward_def": 14,
                "text": "Found the Forge Plate (+14 DEF)! Equipped automatically.",
            }
        ],
        "switches": [],
        "pickups": [],
    },
    "shrine": {
        "name": "Side Area: Whispering Shrine",
        "encounter_rate": 0.12,
        "scene": "shrine",
        "enemies": ["matango", "wolfman"],
        "grid": [
            "TTTTTTTTTTTTTTTT",
            "TGGGGGGGGGGGGGGT",
            "TGGTTGGGGGGTTGGT",
            "TGGTTGGGGGGTTGGT",
            "TGGGGGGGGGGGGGGT",
            "TGGGGGGPGGGGGGGT",
            "EGGGGGGPPGGGGGGT",
            "TGGGGGGPPGGGGGGT",
            "TGGGGGGGGGGGGGGT",
            "TGGTTGGGGGGTTGGT",
            "TGGTTGGGGGGTTGGT",
            "TTTTTTTETTTTTTTT",
        ],
        "exits": {
            (0, 6): ("woods", 14, 4),
        },
        "npcs": [
            {
                "id": "sol",
                "name": "Hermit Sol",
                "x": 7,
                "y": 3,
                "sprite": ("People1.png", 3, 0),
                "face": ("People1.png", 3),
                "color": "#4ade80",
                "talk": "flavor_talk",
                "heal": True,
                "dialogue": [
                    "You look tired, rogue. Rest here. The forest is quiet.",
                    "Whispering Shrine answers those who listen. Do not ask it for gold.",
                ],
            }
        ],
        "chests": [
            {
                "id": "shrine_potion",
                "x": 2,
                "y": 9,
                "opened": False,
                "reward_type": "potion",
                "reward_amount": 2,
                "text": "Found 2 Crimson Potions on the shrine steps!",
            }
        ],
        "switches": [],
        "pickups": [],
    },
    "graveyard": {
        "name": "Side Area: Oakhaven Graveyard",
        "encounter_rate": 0.14,
        "scene": "graveyard",
        "enemies": ["wraith", "goblin"],
        "grid": [
            "TTTTTTTTTTTTTTTT",
            "TGGGGGGGGGGGGGGT",
            "TGGGTTTTTTTTGGGT",
            "TGGGTTTTTTTTGGGT",
            "TGGGGGGGGGGGGGGT",
            "TGEGGGGGGGGGGPGT",
            "TGPGGGGGGGGGGPGT",
            "TGPGGGGGGGGGGPGT",
            "TGGGGGGGGGGGGGGT",
            "TGGGTTTTTTTTGGGT",
            "TGGGGGGGGGGGGGGT",
            "TTTTTTTTEETTTTTT",
        ],
        "exits": {
            (2, 5): ("catacombs", 2, 9),
            (8, 11): ("village", 8, 1),
        },
        "npcs": [
            {
                "id": "toma",
                "name": "Gravekeeper Toma",
                "x": 5,
                "y": 6,
                "sprite": ("People2.png", 5, 0),
                "face": ("People2.png", 5),
                "color": "#94a3b8",
                "talk": "flavor_talk",
                "dialogue": [
                    "The old crypt below is open again. The dead do not sleep well since the dragon woke.",
                    "If you go down, do not read the names aloud.",
                ],
            }
        ],
        "chests": [
            {
                "id": "grave_potion",
                "x": 12,
                "y": 4,
                "opened": False,
                "reward_type": "potion",
                "reward_amount": 2,
                "text": "Found 2 Crimson Potions among the grave flowers!",
            }
        ],
        "switches": [],
        "pickups": [],
    },
    "catacombs": {
        "name": "Side Area: Catacombs",
        "encounter_rate": 0.18,
        "scene": "catacombs",
        "enemies": ["wraith", "blackknight"],
        "grid": [
            "WWWWWWWWWWWWWWWW",
            "WSSSSSSSSSSSSSSW",
            "WSSWWSSSSSSWWSSW",
            "WSSWWSSSSSSWWSSW",
            "WSSSSSSSSSSSSSSW",
            "WSSSSSSCCSSSSSSW",
            "WSSSSSSCCSSSSSSW",
            "WSSSSSSSSSSSSSSW",
            "WSSWWSSSSSSWWSSW",
            "WSSWWSSSSSSWWSSW",
            "WSESSSSSSSSSSSSW",
            "WWWWWWWWWWWWWWWW",
        ],
        "exits": {
            (2, 10): ("graveyard", 2, 6),
        },
        "npcs": [],
        "chests": [
            {
                "id": "catacomb_armor",
                "x": 13,
                "y": 7,
                "opened": False,
                "reward_type": "armor",
                "reward_name": "Boneplate Vest",
                "reward_def": 13,
                "text": "Found the Boneplate Vest (+13 DEF)! Equipped automatically.",
            }
        ],
        "switches": [],
        "pickups": [],
    },
}


ENEMIES = {
    "goblin": {
        "name": "Forest Goblin",
        "file": "Goblin.png",
        "hp": 48,
        "atk": 12,
        "def": 3,
        "exp": 22,
        "gold": 18,
        "color": "#4ade80",
        "skill_name": "Jagged Stab",
        "skill_mult": 1.35,
    },
    "wolfman": {
        "name": "Dire Wolfman",
        "file": "Wolfman.png",
        "hp": 65,
        "atk": 15,
        "def": 4,
        "exp": 32,
        "gold": 25,
        "color": "#a8a29e",
        "skill_name": "Feral Lunge",
        "skill_mult": 1.45,
    },
    "matango": {
        "name": "Spore Matango",
        "file": "Matango.png",
        "hp": 55,
        "atk": 13,
        "def": 5,
        "exp": 28,
        "gold": 22,
        "color": "#c084fc",
        "skill_name": "Toxic Spores",
        "skill_mult": 1.4,
    },
    "blackknight": {
        "name": "Dread Black Knight",
        "file": "Blackknight.png",
        "hp": 95,
        "atk": 21,
        "def": 8,
        "exp": 50,
        "gold": 45,
        "color": "#64748b",
        "skill_name": "Cursed Cleave",
        "skill_mult": 1.5,
    },
    "sorcerer": {
        "name": "Abyss Sorcerer",
        "file": "Sorcerer.png",
        "hp": 80,
        "atk": 24,
        "def": 5,
        "exp": 48,
        "gold": 42,
        "color": "#818cf8",
        "skill_name": "Shadow Bolt",
        "skill_mult": 1.55,
    },
    "gargoyle": {
        "name": "Demon Guard",
        "file": "Demon.png",
        "hp": 105,
        "atk": 22,
        "def": 7,
        "exp": 55,
        "gold": 50,
        "color": "#f87171",
        "skill_name": "Hellfire Claw",
        "skill_mult": 1.5,
    },
    "sahagin": {
        "name": "Saltfang Sahagin",
        "file": "Sahagin.png",
        "hp": 120,
        "atk": 25,
        "def": 7,
        "exp": 60,
        "gold": 55,
        "color": "#38bdf8",
        "skill_name": "Tidal Slash",
        "skill_mult": 1.5,
    },
    "corsair": {
        "name": "Wreck Corsair",
        "file": "Pirate.png",
        "hp": 110,
        "atk": 23,
        "def": 9,
        "exp": 58,
        "gold": 62,
        "color": "#fbbf24",
        "skill_name": "Cutlass Flurry",
        "skill_mult": 1.45,
    },
    "wraith": {
        "name": "Hollow Wraith",
        "file": "Wraith.png",
        "hp": 130,
        "atk": 26,
        "def": 6,
        "exp": 66,
        "gold": 58,
        "color": "#a78bfa",
        "skill_name": "Soul Chill",
        "skill_mult": 1.55,
    },
    "golem": {
        "name": "Copper Golem",
        "file": "Golem.png",
        "hp": 165,
        "atk": 27,
        "def": 13,
        "exp": 72,
        "gold": 64,
        "color": "#b45309",
        "skill_name": "Iron Fist",
        "skill_mult": 1.5,
    },
    "ignis": {
        "name": "Ignis, Ancient Dragon",
        "file": "Dragon.png",
        "hp": 260,
        "atk": 29,
        "def": 10,
        "exp": 250,
        "gold": 200,
        "color": "#dc2626",
        "skill_name": "Ember Cataclysm",
        "skill_mult": 1.65,
        "is_boss": True,
    },
}


# Side quests. kind "item" counts collected items, kind "kill" counts defeats.
QUESTS = {
    "herbs": {
        "title": "Moonpetal Remedy",
        "giver": "Herbalist Mira",
        "kind": "item",
        "item": "moonpetal",
        "goal": 3,
        "desc": "Gather 3 Moonpetal Herbs in Whispering Woods and bring them to Mira.",
        "reward": {"gold": 120, "potions": 2, "exp": 45},
        "reward_text": "120 G, 2 Crimson Potions and 45 EXP",
    },
    "hammer": {
        "title": "The Lost Hammer",
        "giver": "Blacksmith Bram",
        "kind": "item",
        "item": "hammer",
        "goal": 1,
        "desc": "Find Bram's forging hammer on the east trail of Whispering Woods.",
        "reward": {"exp": 60, "weapon": ("Embersteel Dirk", 13)},
        "reward_text": "the Embersteel Dirk (+13 ATK) and 60 EXP",
    },
    "wolfhunt": {
        "title": "Wolves at the Trailhead",
        "giver": "Scout Lyra",
        "kind": "kill",
        "target": "wolfman",
        "goal": 4,
        "desc": "Defeat 4 Dire Wolfmen in Whispering Woods, then report to Lyra.",
        "reward": {"gold": 180, "exp": 80, "crit": 0.05},
        "reward_text": "180 G, +5% CRIT and 80 EXP",
    },
    "silk": {
        "title": "Silk for Bandages",
        "giver": "Wounded Ranger",
        "kind": "kill",
        "target": "gargoyle",
        "goal": 3,
        "desc": "Defeat 3 Demon Guards in the Demon Castle and bring their silk to the Ranger.",
        "reward": {"exp": 90, "armor": ("Silkspun Vest", 11)},
        "reward_text": "the Silkspun Vest (+11 DEF) and 90 EXP",
    },
    "cargo": {
        "title": "The Sunken Cargo",
        "giver": "Dockmaster Gale",
        "kind": "item",
        "item": "cargo",
        "goal": 1,
        "desc": "Recover the stolen cargo crate on the north trail of Whispering Woods.",
        "reward": {"gold": 250, "ethers": 2, "exp": 70},
        "reward_text": "250 G, 2 Starlight Ethers and 70 EXP",
    },
}


# ---------------- EXPANSION WORLD: 100 MAPS, 45 SIDE QUESTS, 4 MAIN QUESTS ----------------

REGION_PLACES = ["Outskirts", "Trail", "Crossing", "Hollow", "Rise",
                 "Fields", "Watch", "Pass", "Depths", "Heart"]

EXPANSION_REGIONS = [
    {"key": "steppe", "name": "Ashen Steppe", "theme": "field",
     "enemies": ["goblin", "wolfman", "matango"], "relic": "Ember Sigil"},
    {"key": "gloamfen", "name": "Gloamfen", "theme": "marsh",
     "enemies": ["matango", "sahagin", "goblin"], "relic": "Fen Lantern"},
    {"key": "ridge", "name": "Ironspine Ridge", "theme": "stone",
     "enemies": ["golem", "wolfman", "gargoyle"], "relic": "Ridge Hammer"},
    {"key": "saltglass", "name": "Saltglass Coast", "theme": "coast",
     "enemies": ["sahagin", "corsair", "wraith"], "relic": "Saltglass Prism"},
    {"key": "thornwake", "name": "Thornwake Wood", "theme": "forest",
     "enemies": ["wolfman", "matango", "wraith"], "relic": "Thorn Crown"},
    {"key": "crypt", "name": "Silent Crypt", "theme": "crypt",
     "enemies": ["wraith", "blackknight", "golem"], "relic": "Pale Urn"},
    {"key": "skyfire", "name": "Skyfire Peaks", "theme": "mountain",
     "enemies": ["gargoyle", "sorcerer", "golem"], "relic": "Skyfire Lens"},
    {"key": "vhal", "name": "Ruined City of Vhal", "theme": "ruin",
     "enemies": ["blackknight", "sorcerer", "corsair"], "relic": "Vhal Seal"},
    {"key": "emberdeep", "name": "Emberdeep", "theme": "cave",
     "enemies": ["golem", "wraith", "sorcerer"], "relic": "Deep Ember"},
    {"key": "ashfall", "name": "Ashfall Throne", "theme": "throne",
     "enemies": ["blackknight", "gargoyle", "wraith"], "relic": "Ash Crown"},
]

# One boss for every region. The dragon stays the final fight.
REGION_BOSSES = [
    {"key": "grukk", "name": "Grukk, Steppe Marauder", "hp": 165, "atk": 21, "def": 6,
     "exp": 110, "gold": 130, "color": "#f59e0b", "skill_name": "Ravager Swing",
     "skill_mult": 1.5, "trophy": ("Steppe Fang", {"atk": 5}),
     "intro": "You walk the steppe like you own it. Grukk owns it. Prove me wrong!"},
    {"key": "mire_chorus", "name": "The Mire Chorus", "hp": 190, "atk": 22, "def": 7,
     "exp": 125, "gold": 150, "color": "#34d399", "skill_name": "Drowning Hymn",
     "skill_mult": 1.5, "trophy": ("Fen Ward", {"def": 5}),
     "intro": "The fen sings for you, little rogue. Sing back, or sink."},
    {"key": "ironpeak", "name": "Ironpeak Colossus", "hp": 240, "atk": 24, "def": 13,
     "exp": 150, "gold": 180, "color": "#94a3b8", "skill_name": "Ridge Slam",
     "skill_mult": 1.55, "trophy": ("Ridge Heart", {"hp": 30}),
     "intro": "Stone wakes when you knock on my ridge. You knocked."},
    {"key": "tidebound", "name": "Tidebound Reaver", "hp": 255, "atk": 26, "def": 9,
     "exp": 165, "gold": 200, "color": "#38bdf8", "skill_name": "Salt Cutlass",
     "skill_mult": 1.5, "trophy": ("Tide Pearl", {"mp": 20}),
     "intro": "The sea keeps what it takes. It will keep you too."},
    {"key": "thornsire", "name": "Thornsire Stag", "hp": 270, "atk": 27, "def": 10,
     "exp": 180, "gold": 220, "color": "#4ade80", "skill_name": "Briar Charge",
     "skill_mult": 1.55, "trophy": ("Thorn Antler", {"atk": 8}),
     "intro": "Every branch of this wood is my antler. Cut me and the wood bleeds."},
    {"key": "pale_bishop", "name": "The Pale Bishop", "hp": 300, "atk": 28, "def": 11,
     "exp": 200, "gold": 240, "color": "#c084fc", "skill_name": "Final Rite",
     "skill_mult": 1.6, "trophy": ("Pale Mitre", {"def": 8}),
     "intro": "The crypt prays for a body. You brought one. How kind."},
    {"key": "cinderwing", "name": "Cinderwing", "hp": 320, "atk": 30, "def": 10,
     "exp": 220, "gold": 260, "color": "#fb923c", "skill_name": "Skyfire Dive",
     "skill_mult": 1.6, "trophy": ("Cinder Feather", {"crit": 0.04}),
     "intro": "I burned a city for a nest. Your bones will line it."},
    {"key": "vhal_king", "name": "The Vhal Warden King", "hp": 350, "atk": 31, "def": 13,
     "exp": 240, "gold": 290, "color": "#818cf8", "skill_name": "Crown of Ruin",
     "skill_mult": 1.6, "trophy": ("Vhal Diadem", {"hp": 40}),
     "intro": "My city fell, but my crown did not. Kneel, and keep your head."},
    {"key": "deep_wurm", "name": "The Emberdeep Wurm", "hp": 380, "atk": 33, "def": 14,
     "exp": 270, "gold": 320, "color": "#b45309", "skill_name": "Magma Crush",
     "skill_mult": 1.65, "trophy": ("Wurm Tooth", {"atk": 10}),
     "intro": "The deep is warm, rogue. Come down and be warm too."},
    {"key": "ash_king", "name": "The Ash King", "hp": 420, "atk": 35, "def": 15,
     "exp": 300, "gold": 360, "color": "#dc2626", "skill_name": "Crown of Ash",
     "skill_mult": 1.7, "trophy": ("Ash Crown", {"crit": 0.05}),
     "intro": "Ignis is my herald, not my king. Show me what a shadow can do."},
]

BOSS_BY_KEY = {b["key"]: b for b in REGION_BOSSES}


def trophy_bonus_text(bonus):
    parts = []
    for key, label in (("atk", "ATK"), ("def", "DEF"), ("hp", "HP"), ("mp", "MP")):
        if bonus.get(key):
            parts.append(f"+{bonus[key]} {label}")
    if bonus.get("crit"):
        parts.append(f"+{int(bonus['crit'] * 100)}% CRIT")
    return ", ".join(parts)


for _b in REGION_BOSSES:
    ENEMIES[_b["key"]] = {
        "name": _b["name"], "file": "Dragon.png", "hp": _b["hp"], "atk": _b["atk"],
        "def": _b["def"], "exp": _b["exp"], "gold": _b["gold"], "color": _b["color"],
        "skill_name": _b["skill_name"], "skill_mult": _b["skill_mult"], "is_boss": True,
    }


# One extra animal for every region, so each region has its own set.
REGION_FAUNA = {
    "steppe": ["dustjackal"], "gloamfen": ["bogtoad"], "ridge": ["cragram"],
    "saltglass": ["brineeel"], "thornwake": ["thornsprite"], "crypt": ["cryptmoth"],
    "skyfire": ["ashharpy"], "vhal": ["ruinstalker"], "emberdeep": ["magmahound"],
    "ashfall": ["cinderknight"],
}

FAUNA = [
    ("dustjackal", "Dust Jackal", "#d97706", 52, 13, 3, 26, 20, "Sand Snap", 1.35),
    ("bogtoad", "Bog Toad", "#84cc16", 62, 14, 4, 30, 24, "Tongue Lash", 1.4),
    ("cragram", "Crag Ram", "#a16207", 80, 19, 9, 38, 30, "Horn Rush", 1.45),
    ("brineeel", "Brine Eel", "#22d3ee", 90, 22, 6, 44, 36, "Salt Shock", 1.5),
    ("thornsprite", "Thorn Sprite", "#4ade80", 96, 23, 7, 50, 40, "Briar Dart", 1.5),
    ("cryptmoth", "Crypt Moth", "#c4b5fd", 108, 24, 8, 56, 44, "Dust Wing", 1.5),
    ("ashharpy", "Ash Harpy", "#fb923c", 120, 26, 8, 62, 48, "Screech Dive", 1.55),
    ("ruinstalker", "Ruin Stalker", "#a78bfa", 128, 27, 10, 68, 52, "Stone Pounce", 1.55),
    ("magmahound", "Magma Hound", "#f97316", 142, 29, 11, 74, 56, "Cinder Bite", 1.6),
    ("cinderknight", "Cinder Knight", "#f43f5e", 158, 31, 12, 80, 60, "Ember Guard", 1.6),
]

for _f in FAUNA:
    key, name, color, hp, atk, dfn, exp, gold, skill, mult = _f
    ENEMIES[key] = {
        "name": name, "file": "Wolfman.png", "hp": hp, "atk": atk, "def": dfn,
        "exp": exp, "gold": gold, "color": color, "skill_name": skill,
        "skill_mult": mult,
    }


FOE_SHAPES = {
    "goblin": "beast", "wolfman": "beast", "matango": "slime", "blackknight": "knight",
    "sorcerer": "wisp", "gargoyle": "wing", "sahagin": "beast", "corsair": "knight",
    "wraith": "wisp", "golem": "brute", "ignis": "dragon",
    "dustjackal": "beast", "bogtoad": "slime", "cragram": "brute", "brineeel": "beast",
    "thornsprite": "wisp", "cryptmoth": "wing", "ashharpy": "wing", "ruinstalker": "beast",
    "magmahound": "beast", "cinderknight": "knight",
    "grukk": "brute", "mire_chorus": "wisp", "ironpeak": "brute", "tidebound": "knight",
    "thornsire": "brute", "pale_bishop": "wisp", "cinderwing": "wing", "vhal_king": "knight",
    "deep_wurm": "beast", "ash_king": "knight",
}
for _key, _shape in FOE_SHAPES.items():
    ENEMIES[_key]["shape"] = _shape

THEME_TILES = {
    "field": ("G", "T"), "marsh": ("G", "W"), "stone": ("S", "W"),
    "coast": ("S", "W"), "forest": ("G", "T"), "crypt": ("S", "W"),
    "mountain": ("S", "W"), "ruin": ("C", "W"), "cave": ("S", "W"),
    "throne": ("C", "W"),
}

THEME_SCENES = {
    "field": "shrine", "marsh": "marsh", "stone": "ruins",
    "coast": "sea", "forest": "shrine", "crypt": "catacombs",
    "mountain": "cave", "ruin": "ruins", "cave": "cave",
    "throne": "forge",
}

QUEST_FIRST = ["Alric", "Bree", "Cael", "Dara", "Edrin", "Fenn", "Greta", "Hask",
               "Ilya", "Joss", "Kara", "Lorn", "Mira", "Ned", "Orla", "Pike",
               "Quin", "Rhea", "Sorn", "Tess"]
QUEST_ROLES = ["Warden", "Scout", "Prospector", "Pilgrim", "Keeper", "Hunter",
               "Sage", "Smith", "Hermit", "Guard", "Trapper", "Scribe",
               "Widow", "Bard", "Cook"]
QUEST_COLORS = ["#38bdf8", "#f472b6", "#facc15", "#4ade80", "#c084fc", "#fb923c"]


def png_bytes(w, h, rows):
    """A tiny PNG writer, so the game needs no image files."""
    def chunk(tag, data):
        return (struct.pack(">I", len(data)) + tag + data +
                struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))
    raw = b"".join(bytes((0,)) + r for r in rows)
    return (bytes((137, 80, 78, 71, 13, 10, 26, 10)) +
            chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) +
            chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))


# Hair and skin tones for the townsfolk. The id of each person picks one, so
# the same villager always keeps the same head of hair.
HAIR_TONES = ("#241a2e", "#33241a", "#4d3320", "#6b4a2e", "#8a8073", "#1b1a22", "#5c2f2f",
              "#3b2f4a", "#7a5c3c")
SKIN_TONES = (("#f0c9a5", "#d9a680", "#b57c56"),
              ("#e6b894", "#cb9468", "#a36a44"),
              ("#c28c62", "#a8714c", "#83502f"),
              ("#8d5f42", "#764c34", "#573323"),
              ("#f6d8bd", "#d8ac86", "#b07b57"))
BLOCKED_TILES = set("THWbtshBG")


def npc_seed(npc):
    """A stable number from the id or the name of a person."""
    h = 2166136261
    for ch in str(npc.get("id") or npc.get("name") or "npc"):
        h = ((h ^ ord(ch)) * 16777619) & 0xFFFFFFFF
    return h


def npc_hair(npc):
    return HAIR_TONES[npc_seed(npc) % len(HAIR_TONES)]


def npc_skin(npc):
    return SKIN_TONES[(npc_seed(npc) >> 7) % len(SKIN_TONES)]


def _reachable(grid, start, wall):
    seen = {start}
    queue = [start]
    while queue:
        x, y = queue.pop()
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nx, ny = x + dx, y + dy
            if 0 <= nx < MAP_COLS and 0 <= ny < MAP_ROWS and (nx, ny) not in seen:
                if grid[ny][nx] != wall:
                    seen.add((nx, ny))
                    queue.append((nx, ny))
    return seen


def _build_expansion_grid(rng, floor, wall, sides):
    grid, exit_tiles, inner, reach = None, {}, {}, set()
    for _attempt in range(40):
        grid = [[wall] * MAP_COLS for _ in range(MAP_ROWS)]
        rooms = []
        for _try in range(80):
            if len(rooms) == 4:
                break
            w = rng.randint(3, 5)
            h = rng.randint(2, 4)
            x = rng.randint(1, MAP_COLS - w - 2)
            y = rng.randint(1, MAP_ROWS - h - 2)
            if any(x < rx + rw + 2 and rx < x + w + 2 and y < ry + rh + 2 and ry < y + h + 2
                   for rx, ry, rw, rh in rooms):
                continue
            rooms.append((x, y, w, h))
            for yy in range(y, y + h):
                for xx in range(x, x + w):
                    grid[yy][xx] = floor
        if len(rooms) < 2:
            continue

        for i in range(1, len(rooms)):
            ax = rooms[i - 1][0] + rooms[i - 1][2] // 2
            ay = rooms[i - 1][1] + rooms[i - 1][3] // 2
            bx = rooms[i][0] + rooms[i][2] // 2
            by = rooms[i][1] + rooms[i][3] // 2
            for xx in range(min(ax, bx), max(ax, bx) + 1):
                grid[ay][xx] = floor
            for yy in range(min(ay, by), max(ay, by) + 1):
                grid[yy][bx] = floor

        exit_tiles, inner = {}, {}
        for side in sides:
            if side in ("west", "east"):
                yy = rng.randint(1, MAP_ROWS - 2)
                if side == "west":
                    for xx in range(1, 6):
                        grid[yy][xx] = floor
                    exit_tiles[side] = (0, yy)
                    inner[side] = (1, yy)
                else:
                    for xx in range(MAP_COLS - 6, MAP_COLS - 1):
                        grid[yy][xx] = floor
                    exit_tiles[side] = (MAP_COLS - 1, yy)
                    inner[side] = (MAP_COLS - 2, yy)
                grid[yy][exit_tiles[side][0]] = "E"
            else:
                xx = rng.randint(1, MAP_COLS - 2)
                if side == "north":
                    for yy in range(1, 5):
                        grid[yy][xx] = floor
                    exit_tiles[side] = (xx, 0)
                    inner[side] = (xx, 1)
                else:
                    for yy in range(MAP_ROWS - 5, MAP_ROWS - 1):
                        grid[yy][xx] = floor
                    exit_tiles[side] = (xx, MAP_ROWS - 1)
                    inner[side] = (xx, MAP_ROWS - 2)
                grid[exit_tiles[side][1]][xx] = "E"

        start = inner[sides[0]]
        reach = _reachable(grid, start, wall)
        for side in sides:
            p = inner[side]
            if p in reach:
                continue
            best = min(reach, key=lambda q: abs(q[0] - p[0]) + abs(q[1] - p[1]))
            for xx in range(min(p[0], best[0]), max(p[0], best[0]) + 1):
                grid[p[1]][xx] = floor
            for yy in range(min(p[1], best[1]), max(p[1], best[1]) + 1):
                grid[yy][best[0]] = floor
            grid[exit_tiles[side][1]][exit_tiles[side][0]] = "E"
            reach = _reachable(grid, start, wall)

        if all(inner[s] in reach for s in sides):
            return grid, exit_tiles, inner, reach
    return grid, exit_tiles, inner, reach


def build_expansion():
    rng = random.Random(91427)
    maps = {}
    exits_all = {}
    inner_all = {}
    reach_all = {}

    for ri, reg in enumerate(EXPANSION_REGIONS):
        key = reg["key"]
        floor, wall = THEME_TILES[reg["theme"]]
        for r in range(2):
            for c in range(5):
                mid = f"{key}_{r}{c}"
                sides = ["north" if r == 1 else "south"]
                if c > 0:
                    sides.append("west")
                elif r == 0:
                    # top-left map of each region links west: to the shrine, then to the region before
                    sides.append("west")
                if c < 4:
                    sides.append("east")
                elif r == 1 and ri < len(EXPANSION_REGIONS) - 1:
                    # only the region's south-east map opens east into the next region
                    sides.append("east")
                grid, ex, inn, reach = _build_expansion_grid(rng, floor, wall, sides)
                maps[mid] = {
                    "name": f"{reg['name']} — {REGION_PLACES[r * 5 + c]}",
                    "encounter_rate": round(0.12 + 0.006 * ri, 3),
                    "scene": THEME_SCENES[reg["theme"]],
                    "enemies": list(reg["enemies"]) + REGION_FAUNA[reg["key"]],
                    "grid": ["".join(row) for row in grid],
                    "exits": {},
                    "npcs": [],
                    "chests": [],
                    "switches": [],
                    "pickups": [],
                }
                exits_all[mid] = ex
                inner_all[mid] = inn
                reach_all[mid] = reach

    # Connect the maps: a 2x5 grid per region, regions chained east to west.
    def link(m, tile, nb, side):
        ix, iy = inner_all[nb][side]
        m["exits"][tile] = (nb, ix, iy)

    for ri, reg in enumerate(EXPANSION_REGIONS):
        key = reg["key"]
        for r in range(2):
            for c in range(5):
                mid = f"{key}_{r}{c}"
                m = maps[mid]
                pos = exits_all[mid]
                if "west" in pos:
                    if c > 0:
                        link(m, pos["west"], f"{key}_{r}{c - 1}", "east")
                    elif ri == 0:
                        m["exits"][pos["west"]] = ("shrine", 7, 10)
                    else:
                        link(m, pos["west"], f"{EXPANSION_REGIONS[ri - 1]['key']}_14", "east")
                if "east" in pos:
                    if c < 4:
                        link(m, pos["east"], f"{key}_{r}{c + 1}", "west")
                    else:
                        link(m, pos["east"], f"{EXPANSION_REGIONS[ri + 1]['key']}_00", "west")
                if "north" in pos:
                    link(m, pos["north"], f"{key}_0{c}", "south")
                if "south" in pos:
                    link(m, pos["south"], f"{key}_1{c}", "north")

    # Chests, quest givers and their quests.
    taken = {mid: set() for mid in maps}
    giver_names = [f"{role} {first}" for role in QUEST_ROLES for first in QUEST_FIRST]
    rng.shuffle(giver_names)
    name_iter = iter(giver_names)
    exp_quests = {}
    region_givers = {}

    for ri, reg in enumerate(EXPANSION_REGIONS):
        key = reg["key"]

        relic_map = f"{key}_14"
        spots = [p for p in sorted(reach_all[relic_map])
                 if maps[relic_map]["grid"][p[1]][p[0]] != "E" and p not in taken[relic_map]]
        if spots:
            x, y = rng.choice(spots)
            taken[relic_map].add((x, y))
            if ri % 2 == 0:
                stats = {"reward_type": "weapon", "reward_name": f"{reg['relic']} Blade",
                         "reward_atk": 14 + ri,
                         "text": f"Found the {reg['relic']} Blade (+{14 + ri} ATK)! Equipped automatically."}
            else:
                stats = {"reward_type": "armor", "reward_name": f"{reg['relic']} Mail",
                         "reward_def": 12 + ri,
                         "text": f"Found the {reg['relic']} Mail (+{12 + ri} DEF)! Equipped automatically."}
            chest = {"id": f"{key}_relic", "x": x, "y": y, "opened": False}
            chest.update(stats)
            maps[relic_map]["chests"].append(chest)

        boss = REGION_BOSSES[ri]
        spots = [p for p in sorted(reach_all[relic_map])
                 if maps[relic_map]["grid"][p[1]][p[0]] != "E" and p not in taken[relic_map]]
        if spots:
            bx, by = rng.choice(spots)
            taken[relic_map].add((bx, by))
            maps[relic_map]["npcs"].append({
                "id": f"{key}_boss",
                "name": boss["name"],
                "x": bx, "y": by,
                "sprite": ("People2.png", 7, 0),
                "face": ("People2.png", 7),
                "color": boss["color"],
                "talk": "region_boss",
                "boss": boss["key"],
                "intro": boss["intro"],
            })

        for mid in (f"{key}_02", f"{key}_12"):
            spots = [p for p in sorted(reach_all[mid])
                     if maps[mid]["grid"][p[1]][p[0]] != "E" and p not in taken[mid]]
            if not spots:
                continue
            x, y = rng.choice(spots)
            taken[mid].add((x, y))
            amount = 2 + ri // 3
            kind = "ether" if ri % 2 else "potion"
            label = "Starlight Ethers" if ri % 2 else "Crimson Potions"
            maps[mid]["chests"].append({
                "id": f"{mid}_supply", "x": x, "y": y, "opened": False,
                "reward_type": kind, "reward_amount": amount,
                "text": f"Found {amount} {label} in a travel cache!",
            })

        n_givers = 5 if ri < 5 else 4
        giver_maps = [f"{key}_01", f"{key}_11", f"{key}_03", f"{key}_13", f"{key}_04"][:n_givers]
        givers = []
        for gi, mid in enumerate(giver_maps):
            spots = [p for p in sorted(reach_all[mid])
                     if maps[mid]["grid"][p[1]][p[0]] != "E" and p not in taken[mid]]
            if not spots:
                continue
            x, y = rng.choice(spots)
            taken[mid].add((x, y))
            giver_name = next(name_iter)
            giver_id = f"{key}_giver{gi + 1}"
            npc = {
                "id": giver_id,
                "name": giver_name,
                "x": x, "y": y,
                "sprite": ("People1.png", (ri * 2 + gi) % 8, 0),
                "face": ("People1.png", (ri * 2 + gi) % 8),
                "color": QUEST_COLORS[(ri + gi) % len(QUEST_COLORS)],
                "talk": "quest_giver",
                "quest": giver_id,
            }
            maps[mid]["npcs"].append(npc)
            givers.append(npc)

            e1, e2, e3 = reg["enemies"]
            if gi == 0:
                kind, target, goal = "kill", e1, 3 + ri
                title = f"Cull the {ENEMIES[e1]['name']}s"
                desc = f"Defeat {goal} {ENEMIES[e1]['name']}s in {reg['name']}."
            elif gi == 1:
                kind, target, goal = "kill", e2, 4 + ri
                title = f"Trouble in {reg['name']}"
                desc = f"Defeat {goal} {ENEMIES[e2]['name']}s for the locals."
            elif gi == 2:
                kind, target, goal = "visit", f"{key}_13", 1
                title = f"Scout the {REGION_PLACES[8]}"
                desc = f"Travel to {maps[f'{key}_13']['name']} and report what you see."
            elif gi == 3:
                kind, target, goal = "chest", f"{key}_relic", 1
                title = f"Recover the {reg['relic']}"
                desc = f"Open the relic cache in {maps[f'{key}_14']['name']}."
            else:
                kind, target, goal = "kill", e3, 5 + ri
                title = f"Break the {ENEMIES[e3]['name']} pack"
                desc = f"Defeat {goal} {ENEMIES[e3]['name']}s in {reg['name']}."

            gold = 90 + 45 * ri + 20 * gi
            exp = 80 + 35 * ri
            potions = 1 + (1 if gi % 2 else 0)
            ethers = 1 if gi == 3 else 0
            reward = {"gold": gold, "exp": exp, "potions": potions}
            parts = [f"{gold} G", f"{exp} EXP", f"{potions} Crimson Potions"]
            if ethers:
                reward["ethers"] = ethers
                parts.append("1 Starlight Ether")
            exp_quests[giver_id] = {
                "title": title, "giver": giver_name, "kind": kind,
                "target": target, "goal": goal, "map": target,
                "desc": desc, "reward": reward, "reward_text": ", ".join(parts),
            }
            npc["offer"] = f"{desc} Will you help?"
            npc["progress"] = f"Still at it? {desc}"
            npc["thanks"] = "You did what I could not. Take this, rogue."
            npc["done"] = "The road is safer with you walking it."
        region_givers[key] = givers

    # Four long main quests, chained after the dragon falls.
    main_quests = []
    groups = [[0, 1, 2], [3, 4, 5], [6, 7], [8, 9]]
    titles = ["The Ember Road", "The Saltglass Prophecy", "The Hollow Crown", "The Last Ember"]
    for gi, group in enumerate(groups):
        steps = []
        for ri in group:
            reg = EXPANSION_REGIONS[ri]
            key = reg["key"]
            e1, e2, e3 = reg["enemies"]
            givers = region_givers.get(key, [])
            steps.append({"kind": "visit", "map": f"{key}_01",
                          "desc": f"Reach {maps[f'{key}_01']['name']}."})
            steps.append({"kind": "kill", "target": e1, "count": 4 + ri,
                          "desc": f"Defeat {4 + ri} {ENEMIES[e1]['name']}s in {reg['name']}."})
            steps.append({"kind": "visit", "map": f"{key}_13",
                          "desc": f"Push on to {maps[f'{key}_13']['name']}."})
            if givers:
                npc = givers[0]
                steps.append({"kind": "talk", "talk": npc["id"],
                              "desc": f"Speak with {npc['name']}."})
            else:
                steps.append({"kind": "visit", "map": f"{key}_10",
                              "desc": f"Cross {maps[f'{key}_10']['name']}."})
            steps.append({"kind": "chest", "chest": f"{key}_relic",
                          "desc": f"Open the relic cache of {reg['name']}."})
            steps.append({"kind": "kill", "target": e3, "count": 6 + ri,
                          "desc": f"Defeat {6 + ri} {ENEMIES[e3]['name']}s."})
        main_quests.append({
            "title": titles[gi],
            "steps": steps,
            "reward": {"gold": 400 + 300 * gi, "exp": 500 + 300 * gi,
                       "potions": 3, "ethers": 2},
        })

    links = {"shrine_entry": inner_all["steppe_00"]["west"]}
    return maps, exp_quests, main_quests, links


EXPANSION_MAPS, EXPANSION_QUESTS, MAIN_QUESTS, EXPANSION_LINKS = build_expansion()
MAPS.update(EXPANSION_MAPS)
MAPS["shrine"]["exits"][(7, 11)] = (
    "steppe_00", EXPANSION_LINKS["shrine_entry"][0], EXPANSION_LINKS["shrine_entry"][1])


# ---------------- GEAR SETS ----------------
# A smith of a region sells a matched blade and mail. Wear both to earn the set bonus.
SET_WORDS = ["Oak", "Steppe", "Fen", "Ridge", "Tide", "Thorn",
             "Pale", "Sky", "Vhal", "Deep", "Ash"]


# ---------------- GUILD, CRAFT AND MATERIALS ----------------
GUILD_RANKS = [(0, "Recruit"), (12, "Runner"), (30, "Blade"), (55, "Warden"),
               (90, "Hound"), (140, "Master of the Hall")]

MATERIALS = {"hide": "Hide", "spore": "Spore", "iron": "Iron Scrap",
             "herb": "Bitterleaf", "ember": "Ember Dust"}

SHAPE_MAT = {"beast": "hide", "brute": "hide", "plant": "spore", "wisp": "herb",
             "knight": "iron", "dragon": "ember", "golem": "iron", "human": "iron"}

RECIPES = [
    {"id": "salve", "name": "Crimson Salve", "need": {"herb": 2}, "gives": ("potion", 1),
     "text": "Two Bitterleaf steeped and boiled down. One potion."},
    {"id": "draught", "name": "Ether Draught", "need": {"ember": 1, "spore": 1},
     "gives": ("ether", 1), "text": "Ember dust cut with spore juice. One ether."},
    {"id": "tonic", "name": "Iron Tonic", "need": {"iron": 3}, "gives": ("max_hp", 3),
     "text": "Three iron scraps boiled in the smith's water. +3 max HP, for good."},
]

LORE_GROUPS = [
    ("beasts", "Beasts", ("a4_", "bestiary")),
    ("herbs", "Herbs", ("a6_", "herbalist")),
    ("trade", "Trade", ("a3_", "saltglass")),
    ("roads", "Roads", ("a5_", "vhal_ruin", "ember_compact", "oakhaven")),
    ("knives", "Knives", ("shadows",)),
]

# ---------------- ROAD EVENTS ----------------
ROAD_EVENTS = [
    {"id": "cart", "title": "A Broken Cart",
     "text": "A carter kneels in the mud beside a snapped axle. Three barrels lean on the "
             "wheel and the light is going.",
     "a": ("Help him lift it", "He digs a Crimson Potion out of a barrel and makes you take it.", {"potion": 1, "exp": 15}),
     "b": ("Take the loose coin", "You lift 24 gold from the hub while he works. He never looks up.", {"gold": 24})},
    {"id": "wounded", "title": "A Wounded Traveller",
     "text": "A woman sits against a milestone with a red bandage on her calf. Her eyes follow "
             "your dagger, not your face.",
     "a": ("Bind the wound", "She teaches you the knot the wardens use, and how to read a bad cut.", {"exp": 30}),
     "b": ("Walk on", "You leave her the road and take the shortcut through the trees.", {"mp": 3})},
    {"id": "toll", "title": "The Toll Keeper",
     "text": "A plank bridge, a rope, and a man with a bell who says the bridge is his and "
             "the price is 25 gold.",
     "a": ("Pay the toll", "The bell rings once and the way is open.", {"gold": -25, "exp": 10}),
     "b": ("Refuse and cross", "He drops the rope and reaches for a club. So this is a fight.", {"fight": "goblin"})},
    {"id": "shrine", "title": "A Shrine at the Crossroads",
     "text": "Four stones and a flat altar with a bowl on it. Someone keeps the bowl clean.",
     "a": ("Pray a while", "The cold leaves your hands. Your mana comes back with it.", {"mp": 12, "exp": 10}),
     "b": ("Take the bowl's coins", "Forty gold, and the stones go quiet behind you.", {"gold": 40})},
    {"id": "well", "title": "An Old Well",
     "text": "The rope is new. The well is older than the road. The water smells of iron.",
     "a": ("Drink", "Cold and clean enough. Your wounds close a little.", {"hp": 18}),
     "b": ("Drop a coin for luck", "The coin turns over twice before it lands. You feel lighter.", {"gold": -10, "exp": 25})},
    {"id": "crows", "title": "Crows Over a Field",
     "text": "Forty crows lift at once and settle again further on, all facing the same way.",
     "a": ("Follow them", "They lead you to a cairn with a warden's mark and a purse in it.", {"gold": 35, "exp": 20}),
     "b": ("Keep to the road", "The crows watch you go and do not follow.", {})},
    {"id": "pack", "title": "A Dead Man's Pack",
     "text": "The pack is under a fallen branch. The man is under the pack. He has been there "
             "some days.",
     "a": ("Search the pack", "A potion and 18 gold, and a wire snare that bites your hand.", {"gold": 18, "potion": 1, "hp": -8}),
     "b": ("Bury him", "You cover him with branches and say the words Elder Rowan says.", {"exp": 40})},
    {"id": "ash", "title": "Falling Ash",
     "text": "Grey flakes drift down from a sky the colour of a knife. The road ahead is a "
             "smudge.",
     "a": ("Shelter under the rock", "You wait it out and eat something. It helps.", {"hp": 14}),
     "b": ("Push on through", "You walk with your sleeve over your mouth and lose your breath.", {"hp": -10, "exp": 30})},
    {"id": "stone", "title": "The Singing Stone",
     "text": "A standing stone hums when the wind passes. Two holes in it look like eyes.",
     "a": ("Listen", "The hum settles in your chest and your mana rises to meet it.", {"mp": 10, "exp": 15}),
     "b": ("Chip out the grey vein", "The stone goes silent. You get 30 gold for the chips.", {"gold": 30})},
    {"id": "child", "title": "A Lost Child",
     "text": "A boy of seven stands in the ruts with no shoes and says he knows the way home.",
     "a": ("Walk him to the village", "His mother fills your hands with bread and 22 gold.", {"gold": 22, "exp": 25}),
     "b": ("Point the way", "He nods and sets off at a run. You hope he is right.", {"exp": 5})},
    {"id": "duel", "title": "A Challenge on the Road",
     "text": "A wolfman stands in the middle of the track with a club over its shoulder, "
             "waiting, the way a hunter waits.",
     "a": ("Meet it", "It grins and comes at you.", {"fight": "wolfman"}),
     "b": ("Take the ditch", "You go around through the wet ground. Slow, but whole.", {"mp": -4})},
    {"id": "snare", "title": "A Snare in the Grass",
     "text": "A wire loop tightens around the ankle of a deer that is still alive and very still.",
     "a": ("Cut it free", "The deer kicks once and is gone. You keep the wire.", {"exp": 20, "gold": 6}),
     "b": ("Leave it for the trapper", "You step around the wire and keep walking.", {})},
]

PHASE_NAMES = ("Dawn", "Day", "Dusk", "Night")
# Steps you walk before the light moves on. A full day is 4 of these.
DAY_STEPS = 72

# ---------------- CITIES AND VILLAGES ----------------
CITY_NAMES = ["Aurelspire", "Ironhaven", "Saltglass", "Highspire",
              "Verdant Gate", "Morrow Keep", "Sunhold", "Emberfall"]
CITY_LINES = [
    "Welcome to the city, rogue. Keep your blades sheathed inside the walls.",
    "The guild pays well for monster pelts these days. The roads are not safe.",
    "Eight great cities stand far apart. Between them there is only wild land.",
    "Rest here. The gates close at dusk, and the wilds own the night.",
    "A merchant caravan left this morning and has not come back yet.",
    "The city guard is stretched thin. Every sword counts.",
    "Travellers speak of a dragon in the east. I say it is a tall tale.",
    "Buy a lantern before you leave. You will want it on the long road.",
]
VILLAGE_NAMES = ["Millbrook", "Thornby", "Hollowmere", "Dunmoor", "Fenwick",
                 "Briar Glen", "Ashford", "Coldwater", "Amberfield", "Greyhollow",
                 "Pinewatch", "Rook's Rest", "Stonecross", "Willowmere", "Marrow",
                 "Kelphaven", "Duskvale", "Fairwind", "Cindertown", "Tallow"]
VILLAGE_LINES = [
    "Our well runs low. The wild things foul the stream upstream.",
    "Mind the road after dark. Goblins have been bold this season.",
    "The city folk forget us out here, but we manage.",
    "Two families left for the city last spring. Only one writes back.",
    "If you find my goat, do not eat it. It is a good goat.",
    "The old shrine path is overgrown. No one walks it now.",
    "We trade grain for city iron when the carts come through.",
    "A wolf took three sheep last night. Three!",
    "The children say they saw lights in the marsh. I believe them.",
    "You look like you can handle a blade. Sleep well, stranger.",
    "Our roof leaks, our fence is down, and the taxes are due.",
    "The road to the city is a long one. Take water.",
    "My brother went hunting in the hills and never came home.",
    "No heroes here. Just farmers with sharp hoes.",
    "The mill wheel broke. We are eating flat bread for a month.",
    "Rest your feet. We have stew, if you have coin or a story.",
    "The elders say the land was kind before the dragon woke.",
    "Every family here keeps a lamp lit for travellers.",
    "We heard a city burned. Was it true, or a tale for children?",
    "Walk safe. The world is wide and the roads are long.",
]


def _ring(grid):
    for x in range(MAP_COLS):
        grid[0][x] = "T"
        grid[MAP_ROWS - 1][x] = "T"
    for y in range(MAP_ROWS):
        grid[y][0] = "T"
        grid[y][MAP_COLS - 1] = "T"


def _city_grid(gate_x=8):
    grid = [["W"] * MAP_COLS for _ in range(MAP_ROWS)]
    for y in range(1, MAP_ROWS - 1):
        for x in range(1, MAP_COLS - 1):
            grid[y][x] = "S"
    # main street and market plaza
    for y in range(1, MAP_ROWS - 1):
        grid[y][gate_x] = "P"
    for x in range(1, MAP_COLS - 1):
        grid[6][x] = "P"
    for y in range(4, 8):
        for x in range(4, 12):
            grid[y][x] = "P"
    # house rows with doors onto the streets
    for bx in (2, 5, 10, 13):
        for yy, door_y in ((2, 3), (9, 10)):
            grid[yy][bx] = "H"
            grid[yy][bx + 1] = "H"
            grid[door_y][bx] = "D"
    grid[0][gate_x] = "E"
    grid[1][gate_x] = "P"
    return ["".join(row) for row in grid]


def _road_grid(rng, gate_x=8):
    grid = [["G"] * MAP_COLS for _ in range(MAP_ROWS)]
    _ring(grid)
    for _ in range(22):
        x, y = rng.randint(1, MAP_COLS - 2), rng.randint(1, MAP_ROWS - 2)
        grid[y][x] = "T"
    # one winding road from the south gate to the north gate
    points = [(gate_x, 10), (gate_x, 8), (4, 8), (4, 4), (11, 4), (11, 2), (gate_x, 2), (gate_x, 1)]
    for (ax, ay), (bx, by) in zip(points, points[1:]):
        if ax == bx:
            for y in range(min(ay, by), max(ay, by) + 1):
                grid[y][ax] = "P"
        else:
            for x in range(min(ax, bx), max(ax, bx) + 1):
                grid[ay][x] = "P"
    grid[0][gate_x] = "E"
    grid[MAP_ROWS - 1][gate_x] = "E"
    return ["".join(row) for row in grid]


def _village_grid(rng, gate_x=8):
    grid = [["G"] * MAP_COLS for _ in range(MAP_ROWS)]
    _ring(grid)
    for _ in range(16):
        x, y = rng.randint(1, MAP_COLS - 2), rng.randint(1, MAP_ROWS - 2)
        grid[y][x] = "T"
    # roads go in after the trees so nothing blocks the gate
    for y in range(1, MAP_ROWS - 1):
        grid[y][gate_x] = "P"
    for x in range(2, MAP_COLS - 1):
        grid[6][x] = "P"
    for bx in (2, 5, 11):
        grid[3][bx] = "H"
        grid[3][bx + 1] = "H"
        grid[4][bx] = "D"
    grid[9][11] = "H"
    grid[9][12] = "H"
    grid[10][11] = "D"
    # clear ground for the villager and the supply shed
    grid[7][6] = "P"
    grid[7][12] = "P"
    grid[MAP_ROWS - 1][gate_x] = "E"
    return ["".join(row) for row in grid]


HOUSE_ROOFS = ["#c0524c", "#b4632a", "#7a4b8f", "#3f6a8f", "#4a7a4a",
               "#a8762a", "#8f3a4a", "#2f6f6a", "#7a6a3a", "#5a4a8f"]
HOUSE_WALLS = ["#ecd9b8", "#e6d2ac", "#d9c6a8", "#efdcc0", "#cdbb9d", "#e8d4b0"]
HOUSE_TRIMS = ["#8f3a36", "#7a4a1e", "#4a3a6a", "#2a4a6a", "#2f5a3a", "#6a4a1a"]
HOUSE_DOORS = ["#7a4a26", "#5f3a1e", "#3f3a52", "#2a3a4a", "#3f2a1a", "#6a3a2a"]
HOUSE_SHAPES = ["gable", "hip", "tall", "flat", "thatch", "twin"]


def build_house_styles(count=29):
    """A different roof colour, wall colour and roof shape for every town."""
    combos = []
    for shape in HOUSE_SHAPES:
        for i, roof in enumerate(HOUSE_ROOFS):
            for j, wall in enumerate(HOUSE_WALLS):
                combos.append({
                    "shape": shape,
                    "roof": roof,
                    "wall": wall,
                    "trim": HOUSE_TRIMS[i % len(HOUSE_TRIMS)],
                    "door": HOUSE_DOORS[(i + j) % len(HOUSE_DOORS)],
                })
    rng = random.Random(5150)
    rng.shuffle(combos)
    return combos[:count]


HOUSE_STYLES = build_house_styles()
MAPS["village"]["house_style"] = HOUSE_STYLES[28]


WEAPON_NAMES = ["Iron Dirk", "Fen Blade", "Ridge Cleaver", "Salt Cutlass", "Thorn Knife",
                "Crypt Fang", "Skyfire Kris", "Vhal Sabre", "Ember Pick", "Ash Shard"]
ARMOR_NAMES = ["Padded Coat", "Fen Cloak", "Ridge Mail", "Salt Jerkin", "Thorn Vest",
               "Crypt Wrap", "Skyfire Plate", "Vhal Cuirass", "Ember Mail", "Ash Plate"]
WEAPON_SMITHS = ["Hale", "Orrin", "Tova", "Breg", "Nell", "Doran", "Pike", "Ivar",
                 "Sorn", "Maud", "Kett", "Rilla"]


def build_settlements():
    rng = random.Random(778211)
    made = {}
    walk_wall = ("T", "H", "W")

    def attach(host_id, dest_id):
        """Open a gate on the host map's free north edge and cut a road to its old exits."""
        host = MAPS[host_id]
        grid = [list(row) for row in host["grid"]]
        gate_col = 8
        grid[0][gate_col] = "E"
        targets = list(host["exits"].keys())
        if targets:
            tx, ty = min(targets, key=lambda p: abs(p[0] - gate_col) + abs(p[1] - 1))
            for x in range(min(gate_col, tx), max(gate_col, tx) + 1):
                if grid[1][x] in walk_wall:
                    grid[1][x] = "P"
            for y in range(min(1, ty), max(1, ty) + 1):
                if grid[y][tx] in walk_wall:
                    grid[y][tx] = "P"
        grid[1][gate_col] = "P"
        host["grid"] = ["".join(row) for row in grid]
        host["exits"][(gate_col, 0)] = (dest_id, 8, MAP_ROWS - 2)
        made[dest_id]["exits"][(8, MAP_ROWS - 1)] = (host_id, gate_col, 1)
        return True

    def attach_road(host_id, road_id):
        """Join a region map's north edge to the top road map's north gate."""
        host = MAPS[host_id]
        grid = [list(row) for row in host["grid"]]
        gate_col = 8
        grid[0][gate_col] = "E"
        targets = list(host["exits"].keys())
        if targets:
            tx, ty = min(targets, key=lambda p: abs(p[0] - gate_col) + abs(p[1] - 1))
            for x in range(min(gate_col, tx), max(gate_col, tx) + 1):
                if grid[1][x] in walk_wall:
                    grid[1][x] = "P"
            for y in range(min(1, ty), max(1, ty) + 1):
                if grid[y][tx] in walk_wall:
                    grid[y][tx] = "P"
        grid[1][gate_col] = "P"
        host["grid"] = ["".join(row) for row in grid]
        host["exits"][(gate_col, 0)] = (road_id, 8, 1)
        made[road_id]["exits"][(8, 0)] = (host_id, gate_col, 1)

    for i in range(8):
        reg = EXPANSION_REGIONS[i]
        cid = f"city_{i}"
        made[cid] = {
            "name": f"City of {CITY_NAMES[i]}",
            "house_style": HOUSE_STYLES[i],
            "encounter_rate": 0.0,
            "scene": "castle",
            "enemies": list(reg["enemies"]) + REGION_FAUNA[reg["key"]],
            "grid": _city_grid(),
            "exits": {},
            "npcs": [
                {"id": f"{cid}_crier", "name": "Town Crier", "x": 6, "y": 6,
                 "sprite": ("People1.png", i % 8, 0), "face": ("People1.png", i % 8),
                 "color": QUEST_COLORS[i % len(QUEST_COLORS)],
                 "talk": "citizen_talk", "line": CITY_LINES[i]},
                {"id": f"{cid}_clerk", "name": "Guild Clerk", "x": 10, "y": 5,
                 "sprite": ("People2.png", i % 8, 0), "face": ("People2.png", i % 8),
                 "color": QUEST_COLORS[(i + 3) % len(QUEST_COLORS)],
                 "talk": "citizen_talk", "line": CITY_LINES[(i + 4) % len(CITY_LINES)]},
            ],
            "chests": [{"id": f"{cid}_cache", "x": 5, "y": 7, "opened": False,
                        "reward_type": "potion", "reward_amount": 2,
                        "text": "Found 2 Crimson Potions in a city storehouse."}],
            "switches": [], "pickups": [],
        }

    for i, vname in enumerate(VILLAGE_NAMES):
        reg = EXPANSION_REGIONS[i // 2]
        vid = f"village_{i}"
        made[vid] = {
            "name": f"Village of {vname}",
            "house_style": HOUSE_STYLES[8 + i],
            "encounter_rate": 0.0,
            "scene": "village",
            "enemies": list(reg["enemies"]) + REGION_FAUNA[reg["key"]],
            "grid": _village_grid(rng),
            "exits": {},
            "npcs": [
                {"id": f"{vid}_local", "name": "Villager", "x": 6, "y": 7,
                 "sprite": ("People1.png", i % 8, 0), "face": ("People1.png", i % 8),
                 "color": QUEST_COLORS[(i + 1) % len(QUEST_COLORS)],
                 "talk": "citizen_talk", "line": VILLAGE_LINES[i]},
            ],
            "chests": [{"id": f"{vid}_cache", "x": 12, "y": 7, "opened": False,
                        "reward_type": "ether" if i % 3 == 0 else "potion",
                        "reward_amount": 1,
                        "text": "Found a travel supply in a villager's shed."}],
            "switches": [], "pickups": [],
        }

    # Every city lies three wild road maps beyond its region, so the gates are far apart.
    for i in range(8):
        reg = EXPANSION_REGIONS[i]
        key = reg["key"]
        roads = [f"road_{i}_{j}" for j in range(3)]
        for j, rid in enumerate(roads):
            made[rid] = {
                "name": f"{CITY_NAMES[i]} Road {j + 1}/3",
                "encounter_rate": round(0.16 + 0.01 * i, 3),
                "scene": THEME_SCENES[reg["theme"]],
                "enemies": list(reg["enemies"]) + REGION_FAUNA[reg["key"]],
                "grid": _road_grid(rng),
                "exits": {},
                "npcs": [], "switches": [], "pickups": [],
                "chests": ([{"id": f"{rid}_cache", "x": 4, "y": 6, "opened": False,
                             "reward_type": "potion", "reward_amount": 1,
                             "text": "Found a Crimson Potion in a traveller's cache."}]
                           if j == 1 else []),
            }
        # region <- road 3 <- road 2 <- road 1 <- city
        attach_road(f"{key}_02", roads[2])
        for lower, upper in ((roads[0], roads[1]), (roads[1], roads[2])):
            made[lower]["exits"][(8, 0)] = (upper, 8, MAP_ROWS - 2)
            made[upper]["exits"][(8, MAP_ROWS - 1)] = (lower, 8, 1)
        city = made[f"city_{i}"]
        made[roads[0]]["exits"][(8, MAP_ROWS - 1)] = (f"city_{i}", 8, 1)
        city["exits"][(8, 0)] = (roads[0], 8, MAP_ROWS - 2)


    # Inns and smiths, placed after the gates so no door is blocked.
    for mid, m in made.items():
        if not mid.startswith(("city_", "village_")):
            continue
        is_city = mid.startswith("city_")
        ri = int(mid.split("_")[1]) if is_city else int(mid.split("_")[1]) // 2
        rank = min(9, ri + (1 if is_city else 0))
        taken = {(n["x"], n["y"]) for n in m["npcs"]}
        taken |= {(c["x"], c["y"]) for c in m["chests"]}
        taken |= set(m["exits"].keys())
        free = [(x, y) for y in range(1, MAP_ROWS - 1) for x in range(1, MAP_COLS - 1)
                if m["grid"][y][x] in ("P", "S") and (x, y) not in taken]
        if len(free) < 2:
            continue
        ix, iy = free[len(free) // 4]
        sx, sy = free[(3 * len(free)) // 4]
        m["npcs"].append({
            "id": f"{mid}_inn", "name": "Innkeeper", "x": ix, "y": iy,
            "sprite": ("People2.png", (ri + 2) % 8, 0), "face": ("People2.png", (ri + 2) % 8),
            "color": "#7dd3fc", "talk": "innkeeper",
            "price": 20 if is_city else 12,
        })
        m["npcs"].append({
            "id": f"{mid}_smith", "name": f"Smith {WEAPON_SMITHS[ri % len(WEAPON_SMITHS)]}",
            "x": sx, "y": sy,
            "sprite": ("People1.png", (ri + 5) % 8, 0), "face": ("People1.png", (ri + 5) % 8),
            "color": "#f59e0b", "talk": "town_smith", "shop_kind": "Town Smith",
            "line": "Steel I made myself. Try the edge.",
            "wares": [
                (f"{SET_WORDS[max(0, min(10, ri + 1))]} Blade", "weapon", 9 + rank * 3, 90 + rank * 75),
                (f"{SET_WORDS[max(0, min(10, ri + 1))]} Mail", "armor", 8 + rank * 2, 80 + rank * 65),
                ("Crimson Potion x2", "potion", 2, 40),
            ],
        })

    # Two villages in every region.
    for i in range(20):
        key = EXPANSION_REGIONS[i // 2]["key"]
        attach(f"{key}_00" if i % 2 == 0 else f"{key}_04", f"village_{i}")

    return made


SETTLEMENT_MAPS = build_settlements()
MAPS.update(SETTLEMENT_MAPS)


HOME_NAMES = ["Ada", "Bram", "Cora", "Dorn", "Ede", "Fen", "Gilda", "Hal", "Ivy", "Jory",
              "Kell", "Lark", "Mira", "Nell", "Odo", "Pella", "Quin", "Rook", "Sable", "Tamsin",
              "Ulla", "Vale", "Wren", "Yara", "Zeke", "Briony", "Cato", "Della", "Emmet", "Faye"]
HOME_SURNAMES = ["Ash", "Bell", "Cobb", "Dun", "Ell", "Fenn", "Gill", "Hobb", "Ive", "Jar",
                 "Kell", "Low", "Mar", "Nett", "Orr", "Pike", "Quill", "Rath", "Sedge", "Thorn"]
HOME_ROLES = ["Baker", "Weaver", "Cooper", "Mason", "Fisher", "Shepherd", "Chandler", "Tanner",
              "Miller", "Carter", "Carpenter", "Brewer", "Scribe", "Herbalist", "Potter",
              "Thatcher", "Roper", "Lamplighter", "Fletcher", "Dyer", "Soaper", "Glover"]
HOME_GREET = ["Welcome in.", "Oh, a guest!", "Mind the step.", "Come in, out of the wind.",
              "You found my door.", "Sit down if you like."]
HOME_WORK = ["I mend nets before dawn", "I bake rye bread for the market", "I keep three hives",
             "I carve spoons from ash wood", "I spin wool from the low fields",
             "I salt fish for the winter", "I keep the town lamps lit", "I cobble boots that last",
             "I brew a dark ale", "I copy old ledgers by candle", "I gather herbs past the fence",
             "I tie rope for the boats", "I fire clay cups in the yard", "I patch the roof thatch",
             "I cut keys for the guild", "I draw maps of the old road", "I keep bees off the jam",
             "I fix cart wheels", "I dry apples on the sill", "I cut peat for the fire",
             "I mend fishing lines", "I paint signs for the shops", "I keep a ledger of debts",
             "I watch the road at dusk"]
HOME_END = ["Take care on the road.", "The stew is nearly ready.", "Rest a moment if you like.",
            "Mind the loose board.", "Come back when the rain stops.", "Do not wake the cat.",
            "Stay off the marsh after dark.", "The kettle is on.", "Safe travels, rogue.",
            "Close the door behind you.", "Keep your purse close in the city.",
            "Winter is close this year."]


MERCHANT_NAMES = ["Sela Voss", "Bram Oduya", "Ilya Pike", "Maren Quill",
                  "Tobin Ashlake", "Kesh Dune"]
MERCHANT_COLORS = ["#f59e0b", "#a78bfa", "#34d399", "#fb7185", "#60a5fa", "#facc15"]
MERCHANT_LINES = [
    "Fine goods from six roads. Coin only, friend.",
    "I walk where the trade is. Today that is here.",
    "Potions stirred this morning. No haggling.",
    "A merchant lives on the road, not in a shop.",
    "Buy now. Tomorrow I am three maps away.",
    "Everything fits in this pack. Have a look.",
]
MERCHANT_WARES = [
    ("Crimson Potion", "potion", 1, 25),
    ("Starlight Ether", "ether", 1, 35),
    ("Two Crimson Potions", "potion", 2, 45),
    ("Two Starlight Ethers", "ether", 2, 60),
    ("Three Crimson Potions", "potion", 3, 62),
    ("Three Starlight Ethers", "ether", 3, 90),
]


def _interior_grid(rng, idx):
    """A small room inside one of the town houses. Every house gets its own layout."""
    grid = [["W"] * MAP_COLS for _ in range(MAP_ROWS)]
    for y in range(2, 10):
        for x in range(3, 13):
            grid[y][x] = "f"
    grid[MAP_ROWS - 2][8] = "D"
    rug_x = rng.choice((6, 7, 8))
    for y in (4, 5):
        for x in range(rug_x, rug_x + 2):
            grid[y][x] = "r"
    zones = [((3, 2), "b"), ((11, 2), "s"), ((3, 8), "t"), ((11, 8), "h")]
    rng.shuffle(zones)
    for (zx, zy), item in zones[:2 + (idx % 2)]:
        for dx in range(2):
            for dy in range(2):
                grid[zy + dy][zx + dx] = item
    return ["".join(row) for row in grid]


def build_interiors():
    """One room behind every house door in the game, each with its own person."""
    rng = random.Random(91357)
    made, homes = {}, {}
    towns = [f"city_{i}" for i in range(8)] + [f"village_{i}" for i in range(20)] + ["village"]
    used_names, used_lines = set(), set()
    for town in towns:
        t = MAPS[town]
        doors = sorted((x, y) for y in range(MAP_ROWS) for x in range(MAP_COLS)
                       if t["grid"][y][x] == "D")
        roles = HOME_ROLES[:]
        rng.shuffle(roles)
        for idx, (dx, dy) in enumerate(doors):
            iid = f"home_{town}_{dx}_{dy}"
            grid = _interior_grid(rng, idx)
            role = roles[idx % len(roles)]
            name = f"{rng.choice(HOME_NAMES)} {rng.choice(HOME_SURNAMES)}"
            tries = 0
            while name in used_names and tries < 80:
                name = f"{rng.choice(HOME_NAMES)} {rng.choice(HOME_SURNAMES)}"
                tries += 1
            used_names.add(name)
            line = (f"{rng.choice(HOME_GREET)} {rng.choice(HOME_WORK)}. "
                    f"{rng.choice(HOME_END)}")
            tries = 0
            while line in used_lines and tries < 80:
                line = (f"{rng.choice(HOME_GREET)} {rng.choice(HOME_WORK)}. "
                        f"{rng.choice(HOME_END)}")
                tries += 1
            used_lines.add(line)
            spots = [(5, 4), (10, 4), (5, 7), (10, 7), (6, 3), (10, 3), (4, 5), (12, 6)]
            rng.shuffle(spots)
            nx, ny = next(((x, y) for x, y in spots if grid[y][x] == "f"), (6, 5))
            made[iid] = {
                "name": f"{t['name']} — {name}, {role}",
                "encounter_rate": 0.0,
                "scene": "village" if town.startswith("village") else "castle",
                "enemies": list(t["enemies"]),
                "grid": grid,
                "exits": {(8, MAP_ROWS - 2): (town, dx, dy)},
                "npcs": [{"id": f"{iid}_host", "name": name, "x": nx, "y": ny,
                          "sprite": ("People1.png", idx % 8, 0),
                          "face": ("People2.png", idx % 8),
                          "color": QUEST_COLORS[idx % len(QUEST_COLORS)],
                          "talk": "citizen_talk", "line": line}],
                "chests": [], "switches": [], "pickups": [],
            }
            t["exits"][(dx, dy)] = (iid, 8, MAP_ROWS - 3)
            homes.setdefault(town, []).append(iid)
    return made, homes


# ---------------- BOOKS ----------------
# Every book is a real read: four pages of lore of this world.
BOOKS = {
    "ember_compact": {
        "title": "The Ember Compact",
        "author": "Archivist Venn of Aurelspire",
        "pages": [
            "The oldest page in this archive is not a chronicle. It is a tally. A narrow strip of "
            "goatskin, stained the colour of weak tea, covered in small marks that count baskets of "
            "ash carried down the river in one autumn. The clerk who kept it wrote no name for "
            "himself and no name for the mountain. He wrote only: from the burning place, ninety "
            "and one baskets.\n\nThat was before Oakhaven had a wall, before the road to the "
            "southern pass was cut, and before any scribe thought to ask why a mountain should burn "
            "for a hundred years and never go out.",

            "Ignis came later, and not as a king. The dragon arrived as weather. Farmers in the low "
            "fields speak of three summers when the ash fell so thick that a man could not see his "
            "own fence post from the doorstep. Sheep died of the dust in their lungs. The river ran "
            "grey and the fish left it.\n\nIt was a rogue named Sable who walked up the pass the "
            "first time, and she did not go to fight. She went to measure. She carried a knotted "
            "rope and a chalk stone and she marked every hundred paces from the gate to the "
            "throne. Six thousand four hundred paces, she wrote. The road is long enough to run "
            "away on. That line is the first joke in the archives and the last one she made.",

            "The Compact itself is short enough to copy on one hand. Four wards promised to keep "
            "the eastern roads open in return for the right to walk them. The castle promised "
            "nothing, because the castle was not asked. The wording matters here: the first rogues "
            "did not swear to kill the dragon. They swore to keep the roads, which is a promise a "
            "living person can keep and a dead one cannot.\n\nCopies of the Compact hang in every "
            "city hall from Aurelspire to Highspire. Most are newer than the paper they are framed "
            "in. The oldest copy sits in this room, in the second drawer, under a cloth, and it "
            "still smells faintly of smoke.",

            "What the archive never explains is the silence after the Compact. For eleven years the "
            "roads were kept and no rogue climbed the pass. The wardens wrote of raids, of "
            "cattle, of a bridge that fell. Not one line mentions the mountain. I have come to "
            "think the silence was the point. A promise kept quietly is still kept.\n\nIf you "
            "have walked to the throne and back, you have done the thing this book was written to "
            "describe, and you have done it hundreds of years late. Set the book down gently. The "
            "shelf has held it longer than you have held a blade.",
        ],
    },
    "vhal_ruin": {
        "title": "Notes on the Ruin of Vhal",
        "author": "Surveyor Kesh, fourth expedition",
        "pages": [
            "Vhal was a city of gates. Not walls, gates: eleven of them, each wide enough for a "
            "cart and a half, each with a name cut into the lintel stone. The names are still "
            "readable if you climb the rubble with a lamp. The Gate of Salt, the Gate of Judges, "
            "the Gate of Small Debts. A city that names the way in by its debts is a city that "
            "expects to be paid.",

            "The ruin is not burned. This is the first thing every visitor gets wrong, because "
            "everything above a man's height is gone and the mind fills the gap with fire. There "
            "is no soot. The upper storeys are simply absent, as if a hand had swept them off and "
            "carried them away. In the second courtyard we found a stair that ends in open air "
            "after nine steps, and the ninth step is worn smooth in the middle, as if it had been "
            "used for a hundred years after the sky opened above it.",

            "The Warden King's hall is the only building with a roof. It is not a good roof. It "
            "leans, and the rain comes through in three places we marked with chalk. Beneath it "
            "stands a throne of grey stone with no cushion and no carving except a ring of small "
            "holes around the seat, each the width of a thumb. The local story is that the crown "
            "was fixed to the throne with eleven pins, and that when the city fell the pins were "
            "pulled out one at a time by people who wanted a piece of it.",

            "We spent nine days in Vhal and left on the tenth because the water ran out. My "
            "recommendation to the guild is short. Send no more expeditions for the seal. Whatever "
            "is buried under that hall has been under it for longer than our maps have existed, "
            "and it has not asked to be found.\n\nIf a young rogue reads this and decides to go "
            "anyway, take rope, take a second lamp, and do not sit on the throne. The holes are "
            "real and they are deeper than a thumb.",
        ],
    },
    "herbalist": {
        "title": "A Herbalist's Almanac",
        "author": "Mira of Oakhaven",
        "pages": [
            "Moonpetal opens at dusk and closes at the first hard frost. The flower is pale gold "
            "with five petals and a dark centre, and it grows where the forest floor is damp but "
            "not wet, which in Whispering Woods means the north side of the old stumps and nowhere "
            "else. Pick it with a sharp knife, never pull, and leave the root. A pulled moonpetal "
            "does not come back and the stump does not forgive you.",

            "For fever, three petals steeped in hot water for the length of one slow song. Strain "
            "it. Sweeten it only if the patient is a child, because honey hides the taste of a "
            "tonic that has gone wrong. If the tea smells of wet hay, throw it out. That smell is "
            "not the flower. It is the mould that grows when the petals were dried in the shade "
            "instead of the sun.",

            "Bitterroot is the other half of my trade and nobody writes about it. It grows along "
            "the fence line of every village in the east, and no one pulls it because it looks "
            "like a weed, which it is. Chewed, it dulls pain for an hour and makes the mouth numb "
            "for two. Do not chew it before a fight. A numb mouth makes a bad shout and a bad "
            "shout makes a dead friend.",

            "A note for travelers, since so many of you read this page standing up in my doorway. "
            "A potion carried in a glass bottle will break. A potion carried in a leather skin "
            "will taste of leather, which is better than a cut hand. Carry two of each and give "
            "one away before you need it. The road pays back a kindness faster than it pays back "
            "a debt.\n\nAnd if you find moonpetal and you are not sick, leave it. Someone in "
            "this village will be.",
        ],
    },
    "saltglass": {
        "title": "The Saltglass Ledger",
        "author": "Dockmaster Gale",
        "pages": [
            "Third month, twelfth day. Two hundredweight of salt in, ninety out. The difference is "
            "the rain and the rats, in that order. Paid the crew in coin and one barrel. The "
            "barrel was a mistake and I will hear about it until the spring tide.",

            "On the corsairs: they are not one crew. There are three, and they hate each other "
            "more than they hate us. The Wreck Corsairs take hulls. The Saltfang take cargo. The "
            "third crew has no name that I have heard twice, and they take people, which is why "
            "the harbour pays for lanterns and why I keep a lamp burning on the north pier even "
            "when the oil is dear.",

            "The glass. Everyone asks about the glass. Saltglass is not glass and it is not salt. "
            "It is the crust that forms where the tide pools dry out on the black rock south of "
            "the harbour, and it is worth what a jeweler will pay, which is either nothing or a "
            "great deal, depending on whether the jeweler has seen it before. I have a pouch of it "
            "in the strongbox. It has been there nine years. I have never once needed it and I "
            "will not sell it.",

            "If you are reading this in the harbour office, the tide table is on the wall behind "
            "you and the strongbox key is not under the inkpot, whatever the boy tells you.\n\n"
            "One last entry, written late. A rogue came through today with a dragon's ash on her "
            "boots and asked for water and nothing else. I gave her the water and a bowl of stew "
            "she did not ask for. She ate it standing up. Some debts are paid in barrels and some "
            "in bowls. I do not keep a ledger for the second kind.",
        ],
    },
    "shadows": {
        "title": "On Shadows and Steps",
        "author": "A rogue, name scratched out",
        "pages": [
            "Every young blade wants the trick before the walk. Here is the walk. Stand where the "
            "light is behind you and the wall is close. Breathe out. Step with the back foot "
            "first, not the front. A front step is a step you can be heard making. Two hundred "
            "paces a day for a season and you will stop sounding like a person on a road.",

            "Shadowstep is not speed. Everyone thinks it is speed, and everyone is wrong, and the "
            "ones who are wrong are the ones who try it in a lit room and wake up on their backs. "
            "Shadowstep is two steps taken at the same time, one in the world and one in the "
            "corner of the eye. The body goes left. The eye goes right. Your enemy has to choose, "
            "and while he chooses you are already behind him. Eight breaths of effort buys you two "
            "cuts. Then you are tired and you had better have won.",

            "The smoke is honest work and no one respects it. A handful of ash and a rag of "
            "oilcloth and a lamp wick, folded twice. Light it, drop it, move three paces sideways "
            "and one back. Not four paces. Four is where they look. Two fights out of three, the "
            "smoke will save your life, and the third fight is the one where the man you are "
            "fighting has seen smoke before. Assume he has. Always assume he has.",

            "Guard, and this is the last thing I will write. Every rogue I have buried died with "
            "the blade in front of them and nothing else. The dagger is small. Your arm is not a "
            "shield, but your shoulder is, if you turn it, and a turned shoulder turns a killing "
            "blow into a long cut. Brace, take the hit, then step. Nothing about this is "
            "dishonourable. The dead have no honour and the living have no time.",
        ],
    },
    "ashfall": {
        "title": "The Ashfall Succession",
        "author": "A herald of the throne, unnamed",
        "pages": [
            "The Ash King does not rule Ashfall. He rules the memory of Ashfall, which is a "
            "different and larger country. When the city burned, the court moved to the seat of "
            "black glass and the herald was told to write that nothing had been lost. He wrote it. "
            "It is the only line in this history that is a lie and it is the first line.",

            "There have been nine kings and eight of them are remembered by the way they died. "
            "The first went into the deep with a lantern and came back as a story. The fourth was "
            "killed by his own guard over a question of salt. The seventh is not in the record at "
            "all, though the herald's ledger shows a gap of four years between the sixth and the "
            "eighth, and the ink is the same ink.",

            "The crown is ash, and it is remade at each succession. This is not a metaphor. The "
            "smiths of Ashfall take the ash of the predecessor's pyre, bind it with resin from the "
            "ironwood, and press it into a circlet that weighs less than a cup and will not break "
            "when struck. Every king of Ashfall has worn the ash of the king before him. It is "
            "said that in a quiet room the crown is warm. It is also said that it whispers, but "
            "the herald has never heard it and the herald sat in the quiet room for six hours.",

            "If a rogue has come this far east and is reading this in the hall of black glass, "
            "then the line above about nothing being lost is finally false, and this book will be "
            "the only herald's record that ends in a doorway rather than a death. Write your name "
            "on the last page. No one has ever written on the last page.\n\nThe herald would "
            "like to know who walked the ash road and came back.",
        ],
    },
    "oakhaven": {
        "title": "Letters from Oakhaven",
        "author": "Elder Rowan",
        "pages": [
            "To the guild at Aurelspire, in the year the barrier was lifted. I am told that a "
            "village of one hundred and nine souls does not merit a letter. I am writing anyway, "
            "because your map has our road drawn through the marsh and the road is not through "
            "the marsh. It goes north of it, past the old stump, and the stump is where the carts "
            "turn. Please send a draughtsman. Ours died and we have not replaced him.",

            "The forge has been quiet since Bram found his hammer. This is a joke, or it would be "
            "if he had found it on the first day. He did not. He looked for it for three weeks, "
            "and every time he came back from the east trail he came back with a story and no "
            "hammer. The rogue found it. Bram has not said thank you, which for Bram is the "
            "closest thing to an apology I have had from him in twenty years.",

            "I am asked what a village does when the sky turns gold. The answer is duller than "
            "the question. We carried the buckets back to the well and we put the linen away and "
            "we counted the children twice. Then Mira opened the door of her house and said we "
            "should all eat, and so we ate, out in the square, long after dark, and nobody could "
            "say what we were celebrating until a boy said the name of the rogue out loud.",

            "To the next village that keeps this book. The pages are a record and records should "
            "travel. Ours has. If you are reading this in a place I have never seen, add a line "
            "below and pass it on, and in ten years it will be a road and in a hundred years it "
            "will be a history.\n\nRowan, elder of Oakhaven. The fire is banked and the door is "
            "shut and the kettle will be on.",
        ],
    },
    "bestiary": {
        "title": "Bestiary of the Ten Lands",
        "author": "Warden Sorn",
        "pages": [
            "Ten lands, and every one of them has at least one thing that will bite you and one "
            "thing that will not. The trick of the job is telling them apart before you are close "
            "enough that it matters.\n\nThe forest goblin carries a knife it has made itself, "
            "which is a poor knife, and the knife is not the danger. The danger is the second "
            "goblin. They do not travel alone and the wandering one is the decoy.",

            "The dire wolfman is a hunter and will not eat a fight it cannot finish. Break the "
            "line, get behind a stump, and it will not chase a target it cannot see. The spore "
            "matango, by contrast, is a plant, and plants do not make choices. Things that do not "
            "make choices are easier. You can always outthink a matango. You cannot outthink a "
            "golem, so do not try. Block it, wear it down, and get out of reach before it swings.",

            "On wraiths. Cold describes them and cold does not explain them. A wound from a "
            "wraith goes grey at the edges and the grey spreads if you leave it. Clean it with "
            "hot water and salt before the grey grows wider than a coin. This is not medicine. "
            "This is a matter of time, and the grey is patient.",

            "Finally, the large ones. A cinder knight does not charge; it walks, and it will walk "
            "through the rubble you put between you. A mire chorus is a sound before it is a "
            "thing, and you will hear your own name in it, and the name is not real. The ash king "
            "is the last entry because the ash king is the last fight.\n\nIf you are reading "
            "this page in the hall, you are on time. Do not read the next chapter. There is no "
            "next chapter.",
        ],
    },
    "a1_crown_of_three_oaths": {
        "title": "The Crown of Three Oaths",
        "author": "Archivist Delwyn of Aurelspire",
        "pages": [
            (
            "Aurelspire was founded three times, and each founding was an oath. The first oath was "
            "sworn in the year that the Ember Compact was nine years old, on a flat stone beside "
            "the river where the wool market now stands. Three houses met there: the house of Vane, "
            "the house of Ottery, and the house of Brule. Each brought a candle and a purse. The "
            "candles were lit and the purses were emptied onto the stone, and the money was counted "
            "by a girl of eleven who had been chosen because no one could accuse her of favouring a "
            "house. The count was ninety-one silver marks and a broken ring. The ring belonged to "
            "Ottery and Ottery wanted it back. Vane said the ring had been given, freely, in front "
            "of witnesses. The argument lasted four days and is the true beginning of the city, "
            "because it is the argument that produced the first court."
            ),
            (
            "The first oath was a promise about water. Below the market the river splits around a "
            "gravel island, and the island holds the best mill site within a day of walking. Vane "
            "owned the north bank, Ottery the south, and Brule the island, which Brule had bought "
            "for two copper pennies and a promise of marriage that was never kept. The oath fixed "
            "the mill. Brule would build it, Vane and Ottery would grind at two parts in nine of "
            "the flour, and no house would dam the water above knee height. That last clause has "
            "been read aloud in the hall every spring for two hundred years. Twice it has stopped a "
            "dam. Once, in the winter of the long frost, it was broken and the ice did what the law "
            "could not, and the miller's son drowned and the matter was quietly settled with a "
            "bell."
            ),
            (
            "By the second oath the town had a wall and could not pay for it. The wall is one "
            "thousand four hundred paces around, and the masons of Ironhaven charged a copper for "
            "every pace laid and refused to lay a pace in the rain. The second oath was a hearth "
            "tax: one silver mark for every hearth in Aurelspire, paid each autumn, with an "
            "allowance for widows and for any house that kept a bell for the watch. The tax worked. "
            "It worked so well that within a generation the city was raising money it did not need, "
            "and a city with money learns quickly to want things. The second oath is why Aurelspire "
            "has a mint and no navy, why the coin carries a mill on one face, and why the eastern "
            "gate has a crown cut into the keystone and nothing else cut beside it."
            ),
            (
            "The third oath is the shortest and the one most often quoted in the courts. It is nine "
            "words: no blade drawn inside the wall is drawn in vain. The clerks of the time added a "
            "commentary of forty pages, but the forty pages are an argument about what vain means, "
            "and the argument has not been settled. What is settled is the guard. The city keeps "
            "two hundred and eleven sworn watchmen, each with a lantern, a club and a badge of tin, "
            "and each paid four silver marks a season out of the harbour dues. A watchman may not "
            "serve two seasons together, because the founders had seen what a permanent guard "
            "becomes. That rule was broken for the first time in the great fire and has been broken "
            "in every emergency since, which is a thing the founders would have called the "
            "beginning of the end and did not live to see."
            ),
            (
            "Three things about the founding the archive cannot prove and I will not pretend "
            "otherwise. First, there is no signature on the stone, only three notches, and the "
            "notches may be mason's marks. Second, the girl who counted the purses is named in one "
            "chronicle as Ede and in another as Elsbeth, and the difference matters because one of "
            "those names belongs to a house that has always denied a connection. Third, the crown "
            "that the city uses on its seal has three points, and no one has ever explained the "
            "third point except by pointing at the three houses, which is an explanation and not a "
            "proof. I have spent thirty years in this room and I will spend the rest of them here. "
            "If a rogue reads this and walks to the eastern gate, look up at the keystone. Count "
            "the points."
            ),
        ],
    },
    "a1_siege_of_morrow": {
        "title": "The Siege of Morrow Keep",
        "author": "Captain Russe of the Keep",
        "pages": [
            (
            "Morrow Keep stands on a spur of black rock above the north road, and it was built to "
            "be looked at rather than lived in. The walls are eleven feet at the base and four at "
            "the top, the gate is oak over iron, and the well is inside. In the spring of a year "
            "the Steppe Marauders came down the road with four hundred riders and a great deal of "
            "confidence, and the lord of the keep had one hundred and nine men, of whom thirty-one "
            "could draw a bow. I was the captain. I am writing this because the lord's own account "
            "of the siege is a fine piece of work and it is wrong in three places that matter. The "
            "siege lasted forty days. We lost nine men to steel and eleven to the flux, and the "
            "marauders lost more than a hundred and buried none of them."
            ),
            (
            "By the sixth day we had eaten the goats. There were nine goats, and the lord had "
            "insisted they were breeding stock, and the lord was not on the wall. A goat in a siege "
            "is a clock: it tells you how long you have. We salted what we could and gave the bones "
            "to the dogs, and the dogs were the next clock. On the tenth day the marauders tried "
            "the north tower with ladders and lost eleven men and a good ladder to boiling water "
            "and a bucket of gravel. On the fourteenth day they stopped shouting. That was worse "
            "than the shouting. A quiet besieger is a besieger doing sums, and the sums were about "
            "our well, which was inside and could not be reached, and about the flour, which stood "
            "at four silver a peck in the market that no longer existed."
            ),
            (
            "The gate sergeant was named Harrow and he had served eleven years and he sold us for "
            "sixty silver and a promise of land. He opened the postern on the twentieth night and "
            "eleven riders came in and nine of them died on the steps of the hall, because the hall "
            "steps were narrow and we had put a cart there and the cart was full of stones. Harrow "
            "did not die. Harrow ran, and I have thought about that for a long time, and my "
            "conclusion is that a man who sells a gate does not intend to be in the courtyard when "
            "the gate opens. He is somewhere with a horse. We found the horse three days later in "
            "the reeds, and the reeds had kept what was left of him and the marauders had not. He "
            "had sold the gate for sixty silver and a promise, and the promise was not kept either, "
            "which is the only justice in the story."
            ),
            (
            "On the thirty-second day we came out. Not a sortie, whatever the lord calls it in his "
            "account: a sortie has a plan. We came out because the flour was gone and the dogs were "
            "gone and there was a thing in the cellar that had been a horse. Forty-one men went "
            "down the spur in the dark, and the marauders were camped in three groups and the "
            "middle group was drunk, and we went through the middle group and did not stop, and "
            "behind us the keep burned because we had fired the stores rather than leave them. I "
            "took a wound in the left forearm that has never closed properly. Nine men did not come "
            "down the spur. I have their names on the last page of this book, in the order they "
            "fell. I have not gone back to Morrow Keep and I do not intend to, and the lord has not "
            "invited me."
            ),
            (
            "The treaty was signed at Thornby in the autumn and it is a good treaty, which is to "
            "say it is short and everyone is slightly unhappy. The marauders kept their horses and "
            "gave up their claim to the road tolls. The lord kept the keep and gave up the mill at "
            "the ford, which he had never owned. In the lord's account, the siege is won on the "
            "thirty-second day by a sortie of forty men under his command. I was there and he was "
            "in the cellar with the horse. I will not call him a liar in writing. But the wall has "
            "a stone with the names of the dead cut into it, and there are twenty of them, not "
            "nine, and if you stand at the gate at dusk you can read them, and the stone does not "
            "lie."
            ),
        ],
    },
    "a1_grey_lanterns": {
        "title": "The Company Book of the Grey Lanterns",
        "author": "Quartermaster Bett of the Grey Lanterns",
        "pages": [
            (
            "This is the book of the Grey Lanterns, a free company of foot and bow, and it is kept "
            "by the quartermaster and read aloud on the first day of every muster. The company was "
            "raised at Thornby in the year of the wet harvest by six men who had been dismissed "
            "from the garrison of Verdant Gate for reasons the garrison does not discuss. The "
            "articles are eleven. The first is that the book is the company and the captain is only "
            "its voice, which sounds like a noble sentiment and has cost us two captains. The "
            "eleventh is that no man may leave while a contract is open, and the punishment is the "
            "loss of his share and his name. Between the first and the eleventh are nine rules "
            "about pay, wounds, theft, drink, women, burial and the keeping of the lantern that "
            "gives us our name."
            ),
            (
            "Rates, as fixed at the Thornby muster and unchanged since. A footman with spear and "
            "shield, three coppers a day. A bowman, five, and a bowman who brings his own arrows, "
            "six. A horseman with his own horse, twelve, and the company feeds the horse. An "
            "engineer, nine, and the company buys the rope. Pay is counted at the end of the "
            "contract and not before, which is the custom and is not kindness: a man paid daily can "
            "leave daily. Loot is divided in six parts, one to the company chest, one to the "
            "wounded, and four among the men by the roll. A man who takes loot before the division "
            "forfeits it and pays the value again. Two men have done this. One paid. The other is "
            "in the ground at Stonecross with his name spelled wrong on the board."
            ),
            (
            "Discipline. Theft from a comrade: the value three times over and a night tied to the "
            "cart. Theft from a village: the value once, and the captain returns it himself, on "
            "foot, without a weapon, because the village will remember the returning longer than "
            "the theft. Cowardice in the line: the man stands the next fight in the front rank with "
            "no share of loot, and if he stands it well the matter is closed. Drunkenness on watch: "
            "a fine of a day's pay and the loss of the lantern for a month. Drunkenness in a "
            "village: the fine is doubled and the captain pays the first half, because a company "
            "that cannot drink in a village cannot buy bread in it. Fighting inside the camp: both "
            "men lose a share, and the man who drew first loses two. These rules are read aloud so "
            "that no man can say he did not know them, and they are enforced unevenly, which every "
            "soldier knows and no quartermaster writes down."
            ),
            (
            "The contract with Verdant Gate was for one season of road duty, nine silver a day for "
            "the company and forage for the horses. We kept the road from the gate to the ford for "
            "one hundred and four days and lost four men to wolves and one to a fall. On the "
            "hundred and fifth day the gate closed and the pay stopped, and the city sent a clerk "
            "to explain that the contract had been for a season of duty and the season, by the "
            "city's calendar, had ended. The captain read the contract aloud in the square, twice, "
            "and the clerk stood in the rain and listened, and the crowd was on our side and the "
            "crowd had no money. We did not storm the gate. We took the ford mill instead, which "
            "the city did not own, and held it for eleven days until the city paid, and that is the "
            "honest history of a contract dispute in the free cities."
            ),
            (
            "The company broke in the winter at Ashford. Not in a fight. The chest was opened at "
            "the end of a contract and there was less in it than the book said, and the "
            "quartermaster, who was me, could not account for eleven silver marks, and the company "
            "decided that a company that cannot account for eleven marks cannot be trusted with a "
            "season. Six men went north, four went to the city guard, two took up farming at "
            "Millbrook and are said to be poor but honest, and the lantern was given to the boy who "
            "had carried the water and never once complained. The articles are still in this book. "
            "If a man finds it and wants to raise the lantern again, he should read the eleventh "
            "article twice and the first article three times, and count the money before he trusts "
            "anyone, including himself."
            ),
        ],
    },
    "a1_field_of_ash": {
        "title": "The Field of Ash",
        "author": "Brother Ilm of the Ashford shrine",
        "pages": [
            (
            "The battle at Ashford was fought on a field that belonged to a widow named Sanna, who "
            "lost two sons in it and a third to the winter after, and who was paid nothing for the "
            "field and complained to the shrine and was told the matter was above her. The armies "
            "met because the road from the ford to the city crosses a shallow valley and neither "
            "side would give up the crossing. The western host numbered nine hundred, of whom three "
            "hundred were horse, and the eastern host numbered seven hundred and fifty, of whom "
            "four hundred were bow. I was at the shrine on the hill with a bell and no weapon, and "
            "I rang the bell at the first charge and the bell was later said to be a signal, which "
            "it was not. The shrine was on the hill and the hill was the only dry ground within a "
            "mile of the crossing."
            ),
            (
            "The morning was fog. The eastern bowmen could not see the western horse and the "
            "western horse could not see the bowmen, and both commanders did the thing that seems "
            "wise in fog, which is to advance. The eastern line came down the slope in three "
            "blocks, and the middle block was a hundred paces ahead of the others, because the men "
            "in the middle were from the city and the men on the wings were hired, and hired men do "
            "not hurry to die for a road. The western horse hit the middle block in the fog at a "
            "place the chronicles now call the Ash Ditch, though there is no ditch, only a fold in "
            "the ground where the stream used to run. The middle block held for the length of a "
            "psalm. Then it did not hold."
            ),
            (
            "The standard fell at the ninth hour and the man who carried it was named Corin and he "
            "was nineteen and he had been given the standard because his father had paid for the "
            "cloth. He did not fall with it; he put it down, because both his hands were needed to "
            "hold his belly, and he lived until evening and asked three times whether the cloth had "
            "been saved. It was saved. A woman of the baggage, whose name the chronicles do not "
            "give and whose name was Bet, rolled it up and carried it to the shrine, and the shrine "
            "kept it eleven years and then sold the gold thread to repair the roof, which I mention "
            "because the roof still stands and the standard does not. That is what a banner is "
            "worth in the end. I have seen the cloth since, up in the roof, and it is a poor roof "
            "and a good memory."
            ),
            (
            "The retreat was through the ford and the ford was a trap, because the eastern horse "
            "had come around in the fog and held the far bank. What saved the western host was not "
            "courage but a wagon: a grain wagon was overturned in the water by a carter who has "
            "never been named, and eleven men held the upstream side of it for an hour, and that "
            "hour was enough for perhaps two hundred to cross. The baggage burned on the near bank. "
            "In the burning were the pay chest, the surgeon's chest, and a box of books that the "
            "shrine had sent to the city for copying. I have wondered for thirty years which of "
            "those was the greater loss and I am no longer sure it was the money. The carter was "
            "from Ashford and he lost his cart and his load and got nothing, and the shrine has his "
            "name in the book as an unnamed man, which is a wrong that I can at least write down "
            "here."
            ),
            (
            "The count was taken at the shrine over two days. Six hundred and forty dead on the "
            "field, of whom ninety were women of the baggage and children of the camp, who are "
            "counted in the shrine's book and in no other. Seven hundred wounded, of whom two "
            "hundred and ten died within the month. The battle has three names in three places: the "
            "Field of Ash in the city, the Ford Fight at the ford, and Sanna's Field in Ashford, "
            "which is the name I use, because she is the only person in this account who lost "
            "everything and asked for nothing. The monument is a stone with six hundred and forty "
            "names, and the stone has room for eleven more and the mason left the room on purpose, "
            "and I have never found out why and I have stopped asking."
            ),
        ],
    },
    "a1_ironhaven_accord": {
        "title": "The Ironhaven Accord",
        "author": "Clerk Ossian of the assay office",
        "pages": [
            (
            "The Accord was made in the eleventh year of the wall at Aurelspire, between the free "
            "cities of Ironhaven and Saltglass, over the question of ore. Ironhaven sits on the "
            "iron and Saltglass sits on the sea, and for nine years Ironhaven sold its bars through "
            "Saltglass and Saltglass took a tenth and Saltglass also took the first pick of every "
            "load, which is a tenth with a knife in it. The mediator was a retired warden named "
            "Perrin who had no city and no interest and a very large tent. The negotiation lasted "
            "nineteen days. The Accord itself is two pages and eleven clauses. The commentary that "
            "follows it in every copy is forty pages, and the forty pages were written by clerks "
            "like me, who are paid by the page. I have written four of those pages myself and I am "
            "not ashamed of the fee, only of the length."
            ),
            (
            "Clause four is the heart and everybody knows it. A standard bar is fixed at eleven "
            "pounds and four ounces, stamped at the end with the city mark and the year, and every "
            "bar that crosses the border must carry both stamps or be weighed again at the buyer's "
            "expense. The weight was not chosen by argument. Perrin took a bar from Ironhaven, a "
            "bar from Saltglass and a bar from a smith at Verdant Gate, weighed all three on a "
            "borrowed scale, and fixed the standard at the average, which is the only honest way to "
            "make a standard and is why smiths still curse his name and merchants bless it. A copy "
            "of the bar is kept in a glass case in the assay office, and the glass has been broken "
            "once, by a smith who wanted to argue with it."
            ),
            (
            "The Accord has a hostage clause and a marriage clause, and they were meant to hold "
            "each other up. Each city was to send the third child of its ruling house to the other "
            "for two years, fed and taught and not harmed, and the two houses were to be joined by "
            "a marriage within five years. The hostage clause worked. Two boys spent two years in "
            "each other's cities and came home with an accent and an affection and one of them "
            "later kept the peace for thirty years on the strength of it. The marriage clause "
            "failed inside four years, because the intended bride was eleven at the signing and "
            "when she was fifteen she said no in front of two courts and no one could make her. She "
            "married a shipwright instead, and the cities have never asked each other for a hostage "
            "since, which is a small mercy and the sort of thing that never gets a clause."
            ),
            (
            "Enforcement is by four wardens, two from each city, who ride the border twice a year "
            "and may open any cart and weigh any bar. Fines are fixed and published: a false stamp "
            "is eleven silver marks and the loss of the bar, a short weight is three times the "
            "difference, and a refusal to be inspected is treated as a false stamp. The wardens "
            "keep a book and the book has been kept without a gap for two hundred and eleven years. "
            "In the case of the Saltglass smith who shaved his bars, the wardens fined him, took "
            "his stamp, and gave the stamp to his apprentice, and the apprentice is the founder of "
            "the family that still stamps bars at that harbour. The book is bound in green and kept "
            "in the harbour office, and any citizen may read it, and almost none do, which is why "
            "the fines still surprise people."
            ),
            (
            "What the Accord did not settle, it did not settle on purpose and Perrin said so in the "
            "tent. It says nothing about fishing off the north point, nothing about the marsh "
            "boundary west of the ford, and nothing about the right to cut timber on the ridge. "
            "Those three silences have produced four wars, one of which was over a fishing net and "
            "lasted eleven days. A copy of the Accord was produced in the court at Highspire in a "
            "case about a drowned field, and the judge read clause four aloud and then said that "
            "the Accord was made for bars and not for water, which is the whole trouble with a "
            "treaty and the whole reason clerks are needed. The Accord has outlived all four of its "
            "signatories and both cities as they were, and it is still read aloud at the border in "
            "the spring, to people who mostly do not listen and would miss it if it stopped."
            ),
        ],
    },
    "a1_roll_of_arms": {
        "title": "A Roll of Arms of the Free Cities",
        "author": "Herald Marrow of the Grey Office",
        "pages": [
            (
            "Arms are a language written on cloth, and like every language they are useful because "
            "they are limited. There are seven tinctures and no more: two metals, gold and silver, "
            "and five colours, red, blue, green, black and purple. The first rule is the oldest and "
            "the simplest. Metal is not laid on metal and colour is not laid on colour, because at "
            "a distance of two hundred paces in bad light a gold lion on a silver field is a grey "
            "smudge, and a smudge on a banner has killed men who could not tell their own company "
            "from the enemy. Every other rule in this roll is a matter of taste. The first rule is "
            "a matter of life. A herald who cannot explain that rule in one breath has not "
            "understood it. A herald learns this rule before he learns to draw, and he learns it by "
            "drawing a smudge."
            ),
            (
            "Aurelspire bears a crown of three points on a mill wheel, gold on blue. Ironhaven "
            "bears a hammer crossed with a bar, silver on black, and the bar is stamped at the end, "
            "which is a detail no one can see at two hundred paces and which every Ironhaven herald "
            "insists upon. Saltglass bears three waves and a crystal, silver and white on blue, and "
            "the crystal is drawn as a lozenge because a crystal drawn properly looks like a "
            "mistake. Highspire bears a tower with a crown above it, and the crown is a recent "
            "addition, added after the city bought its charter and has been argued about by the "
            "older houses ever since. Verdant Gate bears a leaf on a gate, green on gold. Morrow "
            "Keep bears a black spur on red. Sunhold bears a sun with eleven rays, and the eleventh "
            "ray was added after a battle and no one remembers which."
            ),
            (
            "Villages rarely bear arms and should not be forced to. A village mark is a simple "
            "thing cut on a boundary stone or painted on a cart: a bell, a fish, a sheaf, a boot. "
            "Ashford paints a bell on its carts because of the bell at the shrine, and the bell in "
            "the story was not a signal, though the shrine has never corrected the story because "
            "the story brings pilgrims and pilgrims bring bread. Oakhaven uses a leaf and an acorn, "
            "which is not arms and does not pretend to be. When a village asks the Grey Office for "
            "a grant, the honest herald tells them to spend the two silver marks on a new well and "
            "paint the mark themselves. A village mark that another village copies is not theft and "
            "is often a compliment, and the Grey Office has never been asked to rule on it."
            ),
            (
            "The abuses are three and I have seen all of them. The first is a man who quarters arms "
            "he has no right to, which is theft from a family and is punished by the loss of the "
            "shield and a fine of eleven marks. The second is a merchant who puts a charge on his "
            "seal and calls it a mark, which is legal if the charge is not on a shield, and every "
            "merchant knows the difference and pretends not to. The third is the worst: a city that "
            "grants arms to a hired captain, so that his company may carry a banner it did not "
            "earn. In the case of the Grey Lanterns, the captain was granted a lantern on a field "
            "of grey by Verdant Gate, and the grant was revoked after the mill, and the company "
            "carried the banner anyway, and no herald would read it aloud."
            ),
            (
            "A grant costs two silver marks and buys a shield, a description, and a line in this "
            "register. The herald draws the shield three times, once for the petitioner, once for "
            "the register, and once for the church that will copy it in a hundred years, and if the "
            "three drawings do not match the grant is void. I have made two hundred and eleven "
            "grants in my time and I have voided nine. My doubt, which I write here because a "
            "register is a private book, is that half of the families in this roll would be better "
            "served by a good door and a lock than by a lion. But a lion is what they ask for, and "
            "a herald who argues with a family about its own honour does not keep his office long. "
            "The shield does not keep the family, whatever the family believes."
            ),
        ],
    },
    "a1_highspire_law": {
        "title": "The Crown Law of Highspire",
        "author": "Justice Alda of the crown bench",
        "pages": [
            (
            "The Crown Law of Highspire is forty-one clauses and fits on four skins of parchment, "
            "which is why it is copied so often. It was written by a bench of nine after the fourth "
            "riot, and the bench was told to write a law that a guard could carry in his head. That "
            "order is the reason for the shape of the code: no clause is longer than a breath, and "
            "every clause that could be read two ways was cut out and burned. The bench was not "
            "told to be just. It was told to be quick. The code has been in force for one hundred "
            "and sixty years and has been amended eleven times, and every amendment has made it "
            "longer and slower, which the bench of nine would have predicted. The bench wrote a "
            "note to its successors, one line, which is not in the code and ought to be: keep it "
            "short."
            ),
            (
            "On homicide, clause six: a killing inside the wall is tried within nine days, and the "
            "fine is set by the rank of the dead. A sworn watchman, eleven silver marks. A guild "
            "master, nine. A free citizen, seven. A labourer, five. A stranger with no city, three, "
            "and the three go to the city and not to any family. Clause seven adds that a killing "
            "by night, by a man with a covered face, or by a man who ran, is not a fine but a rope, "
            "and the rope is the same for every rank, which the bench put in to answer the "
            "complaint that the rich could buy a life. They could not buy a life by night. They "
            "could buy one by daylight, and still can. Clause eight says a fine is paid in nine "
            "days or the debtor serves, at a penny a day, which will not pay a fine in any lifetime "
            "I have seen."
            ),
            (
            "On land, clause fourteen: every field must be bounded by a mark that a child can find, "
            "and a mark that has been moved is a theft of the ground between the old place and the "
            "new. Clause fifteen: a fence must be kept to the height of a sheep's shoulder, and a "
            "man whose fence is low pays for what his neighbour's animals eat, unless the animals "
            "were driven, in which case the driver pays and the fence is not mentioned. Clause "
            "sixteen: a stray animal is held nine days and fed, and the holder may charge a penny a "
            "day, and after nine days the animal is sold at the market and the money kept by the "
            "city, which is the only clause in the code that everyone has tried to change and no "
            "one has. The holder must give the animal water as well, and the clause says that "
            "twice, which tells you what the bench thought of holders."
            ),
            (
            "On markets, clause twenty-two fixes the price of bread by the price of grain, and the "
            "assize is read out at the market cross every Monday by the town crier. A loaf that is "
            "short of the assize by more than an ounce costs the baker a fine of two pennies and "
            "the loaf. Short by more than three ounces costs the baker his oven for a month, and "
            "the oven is then used by his neighbour, who must bake for him at the assize price, "
            "which is a punishment that has produced more good bread than any fine. Clause "
            "twenty-three: a weight with a hidden hollow is a fraud and the weight is broken in the "
            "square, and the man who made it is fined and the man who used it is fined twice, "
            "because the law has always known who the real thief is."
            ),
            (
            "What the code leaves out is worth a page of its own. There is no clause about the "
            "dragon, though the dragon has been in the east for a hundred years, because the bench "
            "of nine was writing for a city with a wall and could not imagine a thing that would "
            "walk over it. There is no clause about the marsh, because the marsh has no owner and "
            "no tax. There is no clause about a debt owed to a dead man, and the courts have argued "
            "that gap for a century. And there is no clause about mercy, which is the omission I "
            "think about at night. The code is quick and the code is clear and a quick clear code "
            "has no room in it for the one case that matters most, and every judge in this city "
            "knows it."
            ),
        ],
    },
    "a1_nine_letters": {
        "title": "Nine Letters on Succession",
        "author": "Warden Perrin, retired",
        "pages": [
            (
            "First letter, to my nephew at the guild. You ask who rules when the ruler is a child. "
            "The answer is: everyone and no one, in that order. A child on a seat is a door with no "
            "lock, and the men who stand nearest the door decide what the room is for. The law will "
            "tell you the regency belongs to the nearest adult of the blood. The law will not tell "
            "you what to do when the nearest adult is the child's uncle and the uncle has four "
            "hundred men. Write the regency down before the child is born, in front of witnesses, "
            "and make the witnesses men who will be ashamed to forget. Shame is a poor wall and it "
            "is the only one that has ever held. Write it in the guild book too, and not only in "
            "the hall."
            ),
            (
            "Third letter. You ask whether a claim can pass through a daughter. It can, and the men "
            "who say otherwise are quoting a custom and calling it a law. The custom is this: a "
            "daughter's son is a stranger's son, because a daughter leaves the house. That was "
            "sensible in a country of farms, where a daughter did leave and the land went with her. "
            "It is nonsense in a city, where a daughter does not leave and the house stays where it "
            "is. Highspire settled the question in the case of the two Elsbeths: the daughter's "
            "claim was allowed and the cousin's was not, and the reason given was that the daughter "
            "had been born in the hall and the cousin had been born in the marsh, which is a reason "
            "about a house and not about a person. The cousin in the marsh never forgave the city, "
            "and his grandson was at the ford, fighting for the other side, which is how these "
            "things travel."
            ),
            (
            "Fifth letter. On oaths. When the wardens swear to a successor, they swear to a person "
            "and to a seat at the same time, and those two oaths can pull apart. I have sworn four "
            "times and watched two of them pull apart. The warden's oath is to the seat, in my "
            "reading, because the seat is what the city can keep. A man can die and the seat "
            "remains, and a warden who has sworn to a man is free of his oath when the man is in "
            "the ground, and free to serve whatever is in the seat next. Say this out loud at the "
            "swearing. A warden who has said it once cannot be tricked into a war by a cousin with "
            "a good story, and a cousin with a good story is how half of these wars begin."
            ),
            (
            "Seventh letter, the case of the two crowns. At Sunhold the election was held twice in "
            "one month, once in the hall with the guilds and once in the square with the crowd, and "
            "both elections chose a different man, and both men were honest and neither would step "
            "down. The city held two markets, two tax rolls and two courts for eleven weeks. It "
            "ended not by law but by a baker, who refused to sell bread to either man until they "
            "had agreed, and the baker had the only oven in the quarter. I have never told that "
            "story to a lord without being told it was beneath the dignity of the question. It is "
            "beneath the dignity of the question and it is the truest thing I know about "
            "succession. I have been asked to name the baker and I will not. The baker still has "
            "the oven and I still eat bread."
            ),
            (
            "Ninth letter, and the last. I have written eight letters of advice and I will now "
            "write what I actually believe. Succession is not a puzzle to be solved. It is a wound "
            "that a country either heals or keeps open, and the law is only a clean cloth. What "
            "matters is that the losing side keeps its honour and its bread and its place at the "
            "table, because a side that loses everything will come back for it. The Compact does "
            "this better than any crown law I have read: it promises roads, not rulers. A road does "
            "not care who sits on a seat. If you remember one thing from these letters, remember "
            "that, and then go and mend the road. Nine letters, and this one was the hardest, "
            "because it says nothing that a lord would pay me to say. I have mended eleven roads in "
            "my life and only one of them was mended by a lord. The road from the ford to the "
            "shrine was mended by a village because the priest was old and the village wanted him "
            "at the shrine on feast days, and that road is still good."
            ),
        ],
    },
    "a1_watch_memoir": {
        "title": "Memoirs of a Captain of the Watch",
        "author": "Captain Odile, retired, of Highspire",
        "pages": [
            (
            "I served nineteen years in the watch of Highspire and eleven of them as captain of the "
            "north quarter, and I have been asked to write down what the watch actually does, "
            "because the ballads have it wrong. The watch does not catch thieves. The watch walks, "
            "and is seen walking, and a street that is seen walking is a street where a thief does "
            "his work somewhere else. My quarter was four hundred paces of market, two inns, a "
            "slaughterhouse and the houses of nine families who thought the law was for other "
            "people. In eleven years I caught eleven thieves, which is one a year, and I prevented "
            "perhaps four hundred fights by standing in a doorway at the right hour. The ballads "
            "also have the watch in mail with a pike. We had tin badges and a club, and the club "
            "was more use in a doorway than any pike."
            ),
            (
            "The hours matter more than the men. Dusk to the second bell is quiet and the watch is "
            "bored, and a bored watch is a watch that drinks. Second bell to fourth bell is when "
            "the inns empty and the arguments start, and that is where a captain puts his biggest "
            "men. Fourth bell to dawn belongs to the carters and the bakers and the very few people "
            "who are doing something they should not, and a captain who works that hour himself "
            "will learn more about his city than a year of reports. I learned where the gambling "
            "house was by following a baker who was carrying flour to a place with no oven. I never "
            "closed it. I took a share of the fines and left it open, and that is how a city is "
            "actually governed. The gambling house paid its fines for nine years and then the old "
            "man died and his son closed it, which the watch could never have done."
            ),
            (
            "The case of the noble's son is the one I am always asked about. He killed a "
            "lamp-lighter in the market at the fourth bell and there were nine witnesses and the "
            "law was clear and the fine was seven marks. His father paid eleven and the extra four "
            "went to the city and not to the family, and the family complained, and the complaint "
            "was heard by a bench that had dined at the father's house twice that month. I was told "
            "to write that the death was an accident of the dark. I wrote it, because I had a wife "
            "and a pension, and I have thought about that sentence every week since. The "
            "lamp-lighter was named Corin, which is a common name, and there are three Corins in "
            "the shrine book that year. I wrote that sentence in the report and the bench copied it "
            "into the roll, and the roll is in the archive now and anyone may read it, and no one "
            "does."
            ),
            (
            "The fire is the other thing people ask about. It started in a chandler's yard at the "
            "second bell and it took the whole east row in one night, and the watch did what the "
            "watch is trained to do, which is to pull down the houses in front of the fire rather "
            "than fight the fire. We pulled down eleven houses and saved forty. The owners of the "
            "eleven were paid by the city at a rate set in the year of the wall and the rate was a "
            "third of what the houses were worth, and two of those owners are still in the "
            "poorhouse. Every year the guild asks for the rate to be raised and every year the "
            "bench says the city cannot afford it, and the city builds a new fountain instead. The "
            "fountain was built the year after and it has a stone with the names of the fire on it, "
            "and the names of the eleven houses are not on the stone."
            ),
            (
            "I resigned over a boy. He was fourteen and he stole a loaf and I had him by the collar "
            "in the market and the baker wanted him hanged under clause seven, because the boy had "
            "run. I let him go. I wrote in the book that he had escaped, which was a lie in a book "
            "that the bench reads, and the next morning the bench asked me about it and I told the "
            "truth, and I was retired within the month with my pension intact, which is the city's "
            "way of saying thank you and be quiet at the same time. The boy is a carter now and he "
            "carries grain over the ford, and once a year he leaves a loaf at my door, and it is "
            "the only pension I count. The loaf comes on the first of the month and it is a good "
            "loaf, and my wife says I let the boy go for the loaf and I say I let him go for the "
            "boy."
            ),
        ],
    },
    "a1_war_roads": {
        "title": "The Women of the War Roads",
        "author": "Sister Aldith of the field hospital",
        "pages": [
            (
            "Every army that has ever marched has been followed by a second army that does the work "
            "the first army cannot do, and the second army is mostly women. This is not a "
            "sentiment, it is a list. The laundresses, who boil the cloth that keeps a wound from "
            "turning. The sutlers, who sell bread, thread, salt and a little brandy at prices that "
            "would be robbery in a city and are mercy in a field. The nurses, who are usually the "
            "wives of the surgeons and are always better at the work than the surgeons. The cooks, "
            "who turn what the quartermaster could buy into something a man can eat after a fight. "
            "The smiths, and yes, there are women smiths on the roads, and one of them shod my "
            "horse for four years. The smith's name was Alda and she worked at a forge carried on a "
            "cart in three pieces."
            ),
            (
            "The pay is bad and it is paid last. A laundress gets a penny a day and her water, a "
            "sutler pays the company for the right to sell and makes her money on the difference, "
            "and a nurse is usually paid nothing at all and eats from the company pot. When a "
            "contract ends badly the women are paid after the men, which means on the bad contracts "
            "they are not paid. The Grey Lanterns had an article about this, the ninth, which said "
            "that the women of the camp are paid in the same order as the men and not after, and "
            "the article was kept for eleven years and then quietly dropped when a captain needed "
            "the money for horses. The ninth article was written by a woman named Bett who had been "
            "a quartermaster and had seen the other way of doing it. She is the reason this book "
            "exists."
            ),
            (
            "The danger is not only the enemy. A camp is a place with too many men and too little "
            "law, and the articles of most companies say more about theft from a village than about "
            "what a soldier may do to a woman in his own camp. The Grey Lanterns fined a man two "
            "shares for it and put him in the front rank, and that was considered a hard company. "
            "Others did nothing and were considered normal. I have stitched women in three "
            "campaigns and I will say this plainly: the wound is usually not the worst of it. The "
            "worst of it is that she cannot complain to a captain who is drinking with the man, and "
            "so she tells the laundress, and the laundress tells the next camp, and the company's "
            "name goes bad on the roads for a generation. The laundress who told me that is still "
            "on the roads and I will not write her name here, because she told me in confidence and "
            "a book is not a confidence."
            ),
            (
            "At the ford, when the western host broke, it was the baggage that held the bank. Bet "
            "of Ashford, who was a sutler's daughter and could not read, rolled the fallen standard "
            "in a blanket and carried it up the hill to the shrine, and eleven men held a wagon in "
            "the water for an hour while she did it. The chronicles of that battle name three "
            "commanders and no women, and the shrine's book names ninety women and children among "
            "the dead. I have read both accounts. The chronicle is the one that gets copied. The "
            "shrine's book is the only record that names them, so I have copied the ninety names "
            "into the back of this book by hand, and I will copy them again if this one is lost, "
            "because someone should, and a name is a small thing to keep and the only thing the "
            "dead have left."
            ),
            (
            "If a girl asks me whether she should follow an army, I tell her the truth and I do not "
            "soften it. The work is hard, the pay is late, the law is thin, and the roads are cold "
            "in the winter. Then I tell her the other side, because it is also true. A camp is the "
            "only place in this kingdom where a woman can earn her own coin, keep her own tent, "
            "learn a trade from a smith and leave a husband without a priest. Many do. Some come "
            "home with a trade and a strong back and a name that the village respects. The war "
            "roads are not kind. They are, for some, the only road out. I have known four women who "
            "came home with a trade and a strong back, and two who died on the road, and I do not "
            "know which of the six I would have been."
            ),
        ],
    },
    "a1_on_oaths": {
        "title": "On Oaths and Their Breaking",
        "author": "Canon Wilfred of the shrine at Ashford",
        "pages": [
            (
            "An oath is a promise with a witness, and the witness is the whole of it. A promise "
            "made to a man in a room is a matter between two people and can be undone by two "
            "people. A promise made before a witness cannot be undone by the two, because the "
            "witness has an interest in the keeping of it. This is why the church keeps oaths and "
            "why kings want the church to keep them: the church is a witness that cannot be bribed "
            "with land and can be bribed with a roof, which is a distinction that has caused most "
            "of the trouble in this book. The forms differ. The witness does not. The witness is "
            "also why a promise made in a field, with only a cow present, is worth nothing in a "
            "court and everything in a village."
            ),
            (
            "The forms, briefly. The hand oath, sworn on a relic or a book, is the strongest and is "
            "used for land. The word oath, spoken aloud before the company, is used for service and "
            "is nearly as strong. The cup oath, drunk, is used at musters and is worth what a drunk "
            "man's word is worth, which the law pretends is a great deal. The bread oath, broken "
            "and shared, is used between families and is the oldest of the four and the only one "
            "that a village will enforce without a court. I have seen a man refused at a well for "
            "eleven years over a broken bread oath, and the court had nothing to do with it. The "
            "bread oath is the reason a village will lend a stranger a cart and not a horse. A cart "
            "can be watched. A horse can be ridden away."
            ),
            (
            "On the broken oath, the church's position is simple and the courts have never liked "
            "it. An oath broken under duress is still broken, and the man who broke it must do "
            "penance, but the promise itself does not bind, because a promise made with a knife at "
            "the throat is the knife's promise and not the man's. The courts say the opposite, "
            "because a court cannot inquire into knives, only into words. I have given penance to "
            "nine men for oaths broken under duress and I have told every one of them the same "
            "thing: the court will call you an oath-breaker and the church will not, and you will "
            "have to live in a country where both of those are true at once. The nine men were all "
            "from the same company and the same contract and the same knife, and the court fined "
            "all nine alike, which is the only thing that ever made me ashamed of a bench."
            ),
            (
            "Does an oath to a dead man bind? Yes, and this surprises people. The oath is to the "
            "promise and not to the mouth that heard it, and death does not dissolve a promise, it "
            "only removes the one who could release you from it. This is the reasoning behind the "
            "Compact: the first rogues swore to keep the roads, and the men they swore to are dust, "
            "and the roads are still kept. When a young rogue tells me the Compact is a dead "
            "letter, I ask whether the road to the ford is open, and they say yes, and I say then "
            "it is not a dead letter, it is a road, and someone is still keeping it. The Compact is "
            "read at every muster on the eastern roads and the reading is a formality, and a "
            "formality is a road that somebody is still keeping."
            ),
            (
            "The hardest case I know is the oath of a rogue to a village. There is no form for it. "
            "A rogue comes into a village, does a thing that needs doing, and the village offers an "
            "oath in the only form it has, which is bread and a place at the table. No witness, no "
            "book, no relic. The law will not hear it and the church has never ruled on it. Yet I "
            "have seen it kept for forty years by men who would have broken a relic oath by noon. "
            "So my conclusion, which is not doctrine and which my bishop would not sign, is this: "
            "the witness that matters is the one you will have to see again. Choose your witnesses "
            "accordingly, and be careful which villages you eat in. I have eaten at four hundred "
            "village tables and I remember them, and the men who kept their bread oaths are the "
            "ones whose tables I remember."
            ),
        ],
    },
    "a1_gate_would_not_close": {
        "title": "The Gate That Would Not Close",
        "author": "Town clerk Havers of Verdant Gate",
        "pages": [
            (
            "Verdant Gate is not a city that grew. It is a gate that acquired a city, and the "
            "difference is visible from the road. There is one wide street from the north gate to "
            "the south gate and everything of importance is on it, and the lanes to either side "
            "were built later and are narrow because no one planned them. The gate itself is oak "
            "bound in iron with a leaf cut into the lintel, and the leaf is the oldest thing in the "
            "town, older than the wall, older than the charter. The gate has been closed at dusk "
            "for two hundred and forty years. It has been closed in the daytime exactly twice, and "
            "both times were mistakes. The leaf was cut before the charter, and the charter was "
            "granted by a king who had never been north of the ford and did not know the town "
            "existed."
            ),
            (
            "The first time was the year of the open gate, which is a strange name for a year when "
            "the gate was shut, and the name is a village joke that stuck. A fever came up the "
            "south road and the town shut the gate with eleven hundred people outside it, most of "
            "them from the villages, most of them known to somebody in the town. They camped on the "
            "road for nine days. Forty-one died of the fever and nineteen died of the cold and the "
            "town lost no one, and the clerk of that year wrote in the margin of the roll: this was "
            "done by order and I record it. That sentence is the most honest thing in this archive "
            "and I have never been able to read it aloud without stopping. The forty-one died of "
            "the fever and the nineteen of cold, and the town buried none of them, and the shrine "
            "at Ashford sent a priest who buried them in the field and was not paid."
            ),
            (
            "The second time was a siege that never happened. A company of hired foot came up the "
            "road to collect a debt the town disputed, and the gate was shut against them for four "
            "days, and the captain of the company turned out to be a reasonable man who settled for "
            "the ford mill instead. The town was proud of the closing for a generation. The truth "
            "is that the gate could not have held four days against a determined company, because "
            "the north wall is nine feet and the gate hinges are original, and every captain of the "
            "watch since has known it and none has said it in the council chamber. The hinges are "
            "original and the smith who made them is named on the iron, and his name is Ottery, and "
            "the Ottery family has been asked for hinges twice and has sent a bill twice."
            ),
            (
            "The wall was paid for by the leaf. This is not a figure of speech. Verdant Gate sits "
            "at the only crossing of the marsh road where timber can be floated, and for a hundred "
            "years the town took a toll of one leaf per cart in the summer, which meant one log per "
            "cart, and the logs built the wall. The toll was abolished after the riot of the "
            "woodcutters, and the wall has not been repaired since, and there is a stretch behind "
            "the slaughterhouse where the wall is a hedge with stones at the bottom. The hedge is "
            "older than I am and it has stopped nothing, and it is still called the wall in every "
            "roll of the town. The hedge has a name in the rolls, the low wall, and the low wall is "
            "nine inches high in the wet season and a rumour in the dry."
            ),
            (
            "I write this in the clerk's room above the gate with the door open, which the rules do "
            "not allow, because I like to hear the road. The town has eleven hundred souls, a "
            "garrison of forty-one, a market on Thursdays and a debt to Ironhaven that will outlive "
            "me. It also has a gate that has been open every morning for two hundred and forty "
            "years, which is not a small thing in a country where most towns have been burned at "
            "least once. If a rogue comes through and asks what we need, the honest answer is "
            "hinges. Not a hero. Hinges, and a mason for the hedge. The mason came in the spring "
            "and looked at the hedge and the slaughterhouse and said he would need eleven hundred "
            "stones and a cart, and the council voted for the cart and not the stones."
            ),
        ],
    },
    "a1_sunhold_muster": {
        "title": "The Muster Roll of Sunhold",
        "author": "Muster clerk Edwin of Sunhold",
        "pages": [
            (
            "The summons went out on the first day of the dry month and required every household "
            "within the liberty of Sunhold to send one man with spear, shield and nine days of "
            "bread to the market square by the ninth day. The obligation is forty days of service a "
            "year and no more, and it has been forty days since the charter and will be forty days "
            "when the charter is dust. Nine hundred and eleven men came. I counted them at the gate "
            "with a tally stick because I did not trust the captains, and the captains did not "
            "trust me, and the tally stick has a notch for every man and the notches do not lie. "
            "Eleven of the nine hundred and eleven had no spear. Forty-one had no bread. Nine had "
            "both and were sent home. The eleven without spears were given spears from the city "
            "store and the cost was put on their households, which is the custom."
            ),
            (
            "The roll is kept by household and not by name, which is the old fashion and is a "
            "mistake. A household of eleven sends its eldest son and the roll says only the "
            "household, and when the eldest son dies at the ford the household sends the second son "
            "and the roll does not change, and after three years the household has sent three sons "
            "and the roll shows one man and the widow gets one pension. I have argued this with "
            "three stewards. The answer is always that the roll is a tax roll and the tax is on the "
            "household, and a tax roll does not care how many sons a house has spent. There is a "
            "great deal of the world in that sentence and none of it is kind. I keep a private list "
            "of the households that have sent three sons. There are nine of them in this liberty "
            "and their names are on the back page of this book."
            ),
            (
            "The substitutes are the part of this office I dislike most. A man may send another in "
            "his place if the other is fit and willing, and the price is set by custom at eleven "
            "pennies and a pair of boots. A rich household pays and stays home. A poor household "
            "cannot pay and goes. The widow at the mill sent her son, who was thirteen, and the boy "
            "was fit enough by the standard written in the charter, which says only that a man must "
            "be able to carry a spear for a day. He carried it. He came back in the winter with a "
            "cough that did not leave him. The steward's view was that the charter was obeyed. My "
            "view is that a charter is a floor and not a ceiling, and I have written that in the "
            "margin and been told twice to stop writing in the margin."
            ),
            (
            "The march is not in this roll and ought to be. We mustered nine hundred and eleven and "
            "we arrived at the ford with eight hundred and forty-one. Seventy men left in the nine "
            "days of the march and none of them were cowards in the ordinary sense: they were men "
            "whose harvest was standing in the field, or whose wife was near her time, or who had "
            "been told the contract was over at the market square and believed it. Desertion is "
            "punished by a fine of four marks and the loss of the next year's pay, and the fine is "
            "collected from the household, which means the household pays twice for a man who left "
            "once. I have collected eleven such fines and I remember every name. Nine of the "
            "seventy left in the first three days, and those nine I would call cowards, and I have "
            "never been asked to explain the difference to a court."
            ),
            (
            "The roll was used again in the year of the pension, when the city decided that every "
            "man who had served at the ford should have two pennies a day for life. Seven hundred "
            "and ninety names were read out. Two hundred and eleven men came forward to claim, and "
            "the difference is the whole story of a muster roll. Some had died, some had moved, "
            "some had no household left to vouch for them, and one, whose name was Corin, came "
            "forward twice with different households and was caught by my notches. He was fined, "
            "and I gave the fine back to him in the yard a week later because his second claim was "
            "for a brother who had died at the ford and the roll had never had a place for a "
            "brother. The roll is in the chest in the clerk's room and the chest has two locks and "
            "one key, and the key is on a nail by the door, which is a security I have never "
            "understood."
            ),
        ],
    },
    "a1_emberfall": {
        "title": "Emberfall: A City That Burned",
        "author": "Glassmaster Ivo of the east quarter",
        "pages": [
            (
            "Emberfall was built for glass and it was built in the wrong place for every other "
            "purpose. The sand came down the river from the ridge, the wood came up the river from "
            "the low forest, and the furnace heat came from the mountain whether we wanted it or "
            "not. At its height the city had eleven furnaces, four thousand souls, a charter, a "
            "mint and a guild of glassmasters so proud that they refused to sell a window to the "
            "crown unless the crown sent a man to fetch it. The windows were green because the sand "
            "had iron in it and everyone in the city knew that green was a flaw and sold it to the "
            "crown as a virtue, and the crown bought it for a hundred years. The green was called "
            "Emberfall green and it is in nine churches in the east and one in the west, and the "
            "west one was a gift and the gift was refused twice."
            ),
            (
            "The first ash year was not the year of the burning. It was a year when the snow came "
            "grey and the river ran slow and a fine dust settled on the roofs and got into the "
            "furnaces and spoiled nine batches in a month. We blamed the sand at first, then the "
            "wood, then a new apprentice, and then a woman from the ridge came down with a story "
            "about the mountain and we sent her away because the guild did not pay for stories. The "
            "second year the ash was thick enough to sweep. The third year the east quarter began "
            "to empty. I have the guild's own book in front of me and the entry for that year is "
            "four lines and no mention of ash at all. The woman from the ridge was named Sanna and "
            "she was right, and the guild's four lines do not name her, and I have named her here "
            "because the book is mine now."
            ),
            (
            "The city did not fall in a night. There was a year of wardens and ash roads: men with "
            "scarves over their faces who swept the streets in shifts and were paid by the guild at "
            "two pennies a day and a loaf. There were water carts, because the wells were being "
            "covered and the river was silting. There was an order that every house keep a wet "
            "cloth by the door, which was sensible and unenforceable, and a fine of a penny for a "
            "dry cloth, which was neither. The glass held. That is the thing the chronicles never "
            "say: the glass held, and the furnaces burned through the worst of it, and the guild "
            "made more windows in the ash years than in the ten before them. The scarf was green, "
            "like the glass, and for a year the colour of the wardens' scarves was the colour of "
            "the city's pride and then it was the colour of the ash."
            ),
            (
            "The burning came in the ninth year and it came from the north, and it was not the "
            "dragon. A furnace cracked at the second bell and the fire went through the drying "
            "sheds and the drying sheds were full, and the east quarter burned for two days because "
            "there was no water and no one to carry it. We saved the north furnaces and the guild "
            "hall and the charter. We lost the east quarter, the library, and four hundred and nine "
            "people, of whom one hundred and eleven were children. The guild met that night in the "
            "yard and voted to stay. I voted with the majority. I have never been certain it was "
            "courage and I have never been certain it was not greed. The library held the guild's "
            "records and the records of the eleven furnaces, and everything before the burning is "
            "known from copies kept at the shrine at Ashford, which is why this account has gaps I "
            "cannot fill."
            ),
            (
            "Emberfall today is one hundred and forty souls, a charter nobody enforces, three "
            "furnaces and a great deal of broken green glass in the streets. The crown bought the "
            "charter in the year after the burning for a sum that was small and paid late. Our "
            "windows hang in a palace in the east where nobody looks at them. If you come up the "
            "ash road you will find a guild hall with a roof and a table and eleven chairs, and the "
            "chairs are for the masters and there are no masters. Sit in one. We do not stop "
            "people. The city has nothing left to protect except the habit of keeping the furnaces "
            "lit, and that habit is the whole of us now. The three furnaces are lit on the first of "
            "the month and the glass is green and the guild sells it to pilgrims as a relic of the "
            "burning, a trade that would have disgusted the masters and keeps the hall standing."
            ),
        ],
    },
    "a1_quartermaster": {
        "title": "The Quartermaster's Complaint",
        "author": "Master of stores Hal of the western host",
        "pages": [
            (
            "Nobody writes about the carts and everybody writes about the charge. I am the master "
            "of stores for the western host and I have kept nine hundred men in bread, boots, salt "
            "beef, arrows and clean water for eleven campaigns, and I have never once been "
            "mentioned in a chronicle. This is my complaint and it is a technical one, so I will "
            "put the numbers first and the bitterness after, and the readers who only want the "
            "bitterness may skip to the last page. A host of nine hundred men eats nine hundred "
            "loaves a day if the loaves are good and eleven hundred if they are not, because a bad "
            "loaf is half eaten and the rest is thrown. That is the whole of my profession and "
            "every lord I have served has thought it beneath him. The bitterness, then, is that a "
            "bad loaf costs the same as a good one and nobody counts the difference but me."
            ),
            (
            "A wagon holds sixty loaves, or forty if the road is bad and the axles are older than "
            "the wagon. Nine hundred men therefore need fifteen wagons a day, which means a train "
            "of fifteen wagons leaving the depot every day and arriving every day, which means the "
            "depot must be a day behind the army and the road between them must be held. When a "
            "lord says he will march quickly, what he means is that he will outrun his bread, and "
            "in three days his men will begin to eat the seed grain of the villages he passes, and "
            "in nine days the villages behind him will be unable to feed the next army. This is not "
            "a moral failing. It is arithmetic, and arithmetic does not care about courage. I have "
            "watched three lords outrun their bread and I have written the same letter to the same "
            "guild three times, and the guild has answered each time with a wagon and a note of "
            "complaint."
            ),
            (
            "Boots are worse than bread because boots cannot be foraged. A campaign of forty days "
            "costs eleven hundred pairs, because a pair lasts nineteen days on a dry road and "
            "eleven on a wet one, and a man with wet feet is a man with the flux within a week and "
            "the flux costs more than boots. The cobbler at Stonecross held the contract for four "
            "years and then refused to renew, not over money, over the leather: he could not get "
            "oak-bark tanned hide in the quantity we needed and would not use the quick-tanned "
            "stuff that falls apart in the rain. I respected him for it and I have never told a "
            "lord that story, because a lord hears a cobbler refusing a contract and draws a "
            "conclusion about discipline that is nothing to do with the facts."
            ),
            (
            "The salt beef went missing in the third month and the investigation took eleven days "
            "and cost more than the beef. Eleven barrels, worth four silver each at the depot and "
            "nine at the camp. It was the wagon master, and the wagon master was the brother of a "
            "captain, and the captain sat on the board that heard the case, which is how these "
            "things are done in every army that has ever marched. I recovered two barrels and a "
            "grudge, and I lost a good wagon master who had kept eleven wagons on the road through "
            "a wet spring, and the lord's report says the stores were short and does not say why. I "
            "have kept my own book, in my own hand, and it says why. The captain is dead now and "
            "the wagon master is a carter at Saltglass, and I buy my salt beef from him, which is "
            "either forgiveness or the closest thing to it that men of our trade manage."
            ),
            (
            "So here is the bitterness. An army does not run on courage. It runs on carts, and "
            "carts run on roads, and roads run on the villages that are expected to mend them for "
            "nothing. Every victory in the chronicles was paid for by a man like me counting loaves "
            "in the dark, and every defeat began with a lord who said the stores would keep. If you "
            "are a young officer reading this, learn the arithmetic before the sword drill. Count "
            "your wagons before you count your men. And if a master of stores tells you that the "
            "road is bad, do not ride ahead to look for yourself. Believe him. He has already been "
            "there. I have kept nine hundred men fed through eleven campaigns and never lost a man "
            "to hunger, and there is no stone anywhere with my name on it, and I have decided that "
            "the bread was the stone."
            ),
        ],
    },
    "a1_young_standard": {
        "title": "Letters to a Young Standard-Bearer",
        "author": "Standard-Bearer Bet of Ashford, retired",
        "pages": [
            (
            "First letter. The cloth is not a flag. A flag is a piece of cloth that says whose "
            "field you are standing on. The standard is a promise that the line will not move, and "
            "the men behind you look at it and not at the enemy, because a man can see the cloth "
            "from anywhere and he cannot see the enemy past the man in front. So when the line is "
            "steady, hold the pole still, and when the line is not steady, hold it stiller, and let "
            "them look. Anything you do with the cloth that is not stillness is a message, and the "
            "only message you have is this: we are still here. Learn to send it without moving your "
            "feet. The pole is nine feet of ash and the cloth is two yards of wool, and the whole "
            "promise is carried on one shoulder, which is why a standard-bearer is chosen for his "
            "shoulders and not his voice."
            ),
            (
            "Second letter. Where to stand. Not in front, whatever the songs say. Stand in the "
            "second rank, at the centre of the block, with your left shoulder behind the man in "
            "front of you, so that the cloth is above the line and the pole is out of the way of "
            "the spears. The pole is nine feet and it will catch on everything. When you carry it "
            "on the march, carry it at the balance and not at the butt, because a pole carried at "
            "the butt will find every branch and every low doorway in the country. When you are "
            "tired, put the butt on the ground and lean it, and never lay it down. A standard on "
            "the ground is a rumour, and a rumour travels faster than any messenger. The pole has a "
            "spike at the butt for the ground and a ferrule at the top for the cloth, and the spike "
            "has gone into more feet than any enemy blade in the company."
            ),
            (
            "Third letter. What to say. Nothing. You are the loudest man in the company by position "
            "and the least heard by voice, and a standard-bearer who shouts orders is a "
            "standard-bearer who has decided he is a captain, which is a decision that gets other "
            "men killed. If the line breaks and you must speak, say the name of the company and "
            "nothing else, twice, and then lead. Leading means moving and being seen moving, at a "
            "walk and not a run, toward the place where the line should be. Do not look back to see "
            "whether they follow. They follow the cloth. Looking back is for the men behind you. "
            "The one order I ever gave as a standard-bearer was to a boy who had lost his spear, "
            "and I told him to pick up a stone, and he did, and he is a captain now and tells the "
            "story badly."
            ),
            (
            "Fourth letter. The third battle is the hard one. In the first battle you are "
            "frightened and quick and you do what you are told. In the second you are confident and "
            "you do what you remember. In the third you are tired, and the cloth is heavy, and the "
            "whole trade looks like what it is: a pole and a piece of wool and a great many men who "
            "will die if you put it down. At Ashford the standard fell at the ninth hour, and the "
            "boy who carried it was named Corin and he put it down to hold his belly, and I picked "
            "it up and carried it up the hill, and I have been asked a hundred times whether I was "
            "brave. I was not brave. I was angry that the wool was on the ground."
            ),
            (
            "Fifth letter, and the last. When the war ends, give the cloth back to whichever hall "
            "paid for it and keep the pole. The pole is a piece of ash with a spike and no one "
            "wants it and it fits a hay rake. I have had mine for thirty years and it has been a "
            "rake, a fence post, a walking stick and once, in a bad winter, the bar of a door. The "
            "cloth goes into a roof or a chest and the story of the battle gets told wrong by men "
            "who were not there, and the pole goes on being useful. If a young rogue asks me what a "
            "standard is for, I tell her the truth: it is a promise that somebody will still be "
            "standing, and after the war the promise is a rake."
            ),
        ],
    },
    "a2_hours_of_the_bell": {
        "title": "The Hours of the Bell",
        "author": "Sister Aldwyna, bell-keeper of the Grey Chapel in Aurelspire",
        "pages": [
            (
            "People believe a monastery is kept by a rule, and a rule is kept by a book, and the "
            "book is kept by an abbot. I have kept the bell of the Grey Chapel for thirty-one years "
            "and I will tell you plainly that the bell is the rule and the abbot is only the man "
            "who argues with the bell. Our constitutions say eight offices, beginning at the second "
            "hour after midnight and ending at the fall of dark. They do not say what a second hour "
            "is. The city keeps its own hours by the water clock at the guild hall. Our clock froze "
            "in the ninth winter and we never replaced it. So the bell is rung when the brother on "
            "watch can read the carved marks on the cloister wall, which he cannot do on a cloudy "
            "night, and on those nights he rings by the count of his own breath. Two hundred "
            "breaths is Matins. It is not accurate. It is faithful, which is a different thing, and "
            "better for the purpose."
            ),
            (
            "Lauds is the office I love and the one that nearly killed us. It falls at first light, "
            "and in the deep of winter first light is close enough to Matins that the bell hardly "
            "rests. In the year of the long frost we rang Lauds at the third hour and then found "
            "the sun still an hour below the ridge, and the brothers stood in the cold chapel for "
            "the length of two psalters, and Brother Anselm lost the tip of a finger to the frost "
            "and never once complained, only asked whether we might move the office to the kitchen. "
            "We did not move the office. We moved the kitchen. The old refectory has stood empty "
            "since, and the brothers call it the cold room, and I have never heard a man say a word "
            "against it. A rule that cannot bend to a frost will break at a frost, and a broken "
            "rule is worse than a bent one, because a bent rule can be straightened and a broken "
            "one must be rewritten by someone with less sense than the last writer."
            ),
            (
            "In the siege year the city watch came to me and asked that the bell be rung only at "
            "the hours of guard change, because a bell tells an enemy the shape of a town's day. I "
            "said no. They said they would take the clapper. I said the clapper is in the wall "
            "behind the altar and the wall is older than the watch. They went away and came back "
            "with a writ, and the writ had the count's seal on it, and I read it twice and found "
            "the count had written that the bell should be silent from dusk to dawn only. So I rang "
            "Matins at the gate of dawn and let the whole city hear that we were still a place with "
            "hours in it. The watch never forgave me. Three men of the watch came to Vigils for a "
            "year after, which I count as a better treaty than the one the count signed."
            ),
            (
            "A bell tower is also a roster, and the roster is the true history of a house. I keep "
            "it in the cupboard with the oil and the spare rope. Twenty-two names when I came. "
            "Eleven when the fever passed through in the spring of the seventh year. I rang for "
            "nine of them in one week and my arms were so sore I could not lift the rope by the "
            "Sunday and had to have the youngest novice pull it while I counted. Novices pull too "
            "fast. A bell pulled too fast is only noise with a rope on it. You must let the bell "
            "fall and catch it at the top, and the waiting is the whole art, and the waiting is "
            "also the whole of the life, and I did not understand that until I had been ringing for "
            "fifteen years and could not explain it to the boy who was pulling too fast except to "
            "say: wait. Wait. He is prior now and he still pulls too fast."
            ),
            (
            "I am asked by visitors what the bell is for, as if it were a tool with a use. It marks "
            "the hours, they say, and I say no, the water clock marks the hours and it is wrong. "
            "The bell tells the town that the hours are being kept by someone. That is all it does "
            "and it is not a small thing. A town that hears a bell at Matins knows there is a "
            "person awake in the dark who has agreed to be awake for the sake of everyone asleep. "
            "When I am too old to pull the rope I will sit in the tower and count the breaths for "
            "whoever pulls, and when I cannot do that I will be carried up on the feast of Saint "
            "Orra and set by the window, and the bell will be rung over me, and I hope it is rung "
            "slowly."
            ),
        ],
    },
    "a2_saints_of_the_grey_road": {
        "title": "Saints of the Grey Road",
        "author": "Brother Corin, shrine keeper of the road chapel at Greyhollow",
        "pages": [
            (
            "There are four saints on the Grey Road and only one of them is in the calendar. The "
            "other three are local, which means the church has not examined them, which means their "
            "shrines may be pulled down by any bishop with an idle afternoon. I keep this book so "
            "that the record is older than the bishop. Saint Orra of the Bell is the calendar one, "
            "and her story is short and true: she rang a chapel bell through a fire so that the "
            "people of a drowned village would know which way the water was not, and she died in "
            "the bell tower, and the bell was found unbroken and is now in the Grey Chapel at "
            "Aurelspire. The rest of her story is invention. She did not calm the flood by prayer; "
            "she was a bell-keeper and she rang a bell."
            ),
            (
            "The second is the Cowherd of Millbrook, whose name is lost and whose shrine is a stone "
            "in a field with a hole worn in it by the hands of people who touched it while asking "
            "for rain. He is said to have driven his cattle into the Gloamfen to lead a village "
            "away from a raiding band, and to have been killed for it, and the raiders took the "
            "cattle and left the people. The priests of the city say he is not a saint but a good "
            "man, and I say a good man who is dead and asked for by name is a saint whether the "
            "church has written it down. The stone is still there. It is the only stone in that "
            "field and the plough turns around it, and no one has ever told a ploughman to do that."
            ),
            (
            "The third is the Widow of Coldwater, and her case is the hardest, because she is said "
            "to have worked three miracles and one of them was a healing and the other two were "
            "curses. The healing was a fever in the year of the long frost. The curses were on two "
            "men who took her grain in the levy, and both men died within the year, one of a bad "
            "tooth and one in a fall from a cart. I have read the parish roll. The levy was legal "
            "and the deaths were ordinary and the fever went through the whole village and killed "
            "nine people she did not touch. I do not say she is a saint. I say the people who pray "
            "at her grave have not been told the difference between a miracle and a coincidence, "
            "and that the difference is the whole work of my office, and that I have never once "
            "been able to explain it in a way that a grieving village would accept."
            ),
            (
            "The fourth is the Grey Walker, who is not a person at all and this is the one that "
            "worries the bishop. Travelers on the road between Highspire and the coast leave a "
            "stone on a cairn at the ford and say the Walker's name. The cairn is nine feet high "
            "now and has been added to by every generation since the road was cut. I have asked a "
            "hundred travelers who the Walker is. They say a man who walks the road at night and "
            "helps those who are lost. They do not know his face. They do not know his century. Two "
            "of them claimed to have met him and gave me descriptions that did not agree, one grey "
            "cloak and one no cloak at all. This is either the best-attested saint on the road or "
            "the oldest story in the region, and I am not certain those are different things."
            ),
            (
            "A note on the road chapel, since whoever reads this may be standing in it. The roof is "
            "the third roof; the first fell in the year of the fever, the second was taken for the "
            "siege works, and the third I paid for with the sale of a horse that was given to the "
            "shrine and that I could not in conscience keep. The stones on the left wall are from "
            "Vhal and were carried here by a pilgrim who said he was told to bring them in a dream, "
            "and I have no reason to doubt him and no way to check. If you have come to ask for "
            "something, ask at the cairn and leave a stone, and do not take a stone away, because "
            "the cairn is a promise and a promise that is taken back is worse than one never made."
            ),
        ],
    },
    "a2_trial_of_cinders": {
        "title": "The Trial of Cinders",
        "author": "Clerk Ottoline, recorder to the court of Ironhaven",
        "pages": [
            (
            "I record what is said in this room and not what is true, and I say that at the front "
            "so that no one mistakes this book for a judgment. In the spring of the eleventh year "
            "the court of Ironhaven tried a smith named Halvard of Emberfall on a charge of heresy, "
            "specifically the heresy of cinders, which holds that the dragon Ignis is not a devil "
            "but a fire that was lit by human hands and has been kept burning by human neglect. The "
            "charge was brought by the guild of iron, who had lost two contracts to Halvard's "
            "cheaper nails and who found his doctrine inconvenient to their own. Both facts are in "
            "the roll and neither is in the indictment. I have kept the roll of that spring in a "
            "separate folder ever since, and I have read it at least once a year, and each year the "
            "folder is thinner in my mind and the fact of it is heavier."
            ),
            (
            "Halvard spoke for himself and spoke well, which is the worst thing a defendant can do "
            "in a court that has already decided. He said: there is ash in the river and ash in the "
            "field and ash on the roof of my workshop, and no devil makes ash, devils make smoke "
            "and lies. He said: if the mountain were a god it would not need our charcoal, and it "
            "does need our charcoal, and we carry it up the pass, and we have been carrying it up "
            "the pass for so long that we have forgotten we are the ones carrying it. The court "
            "asked him how he explained the gold light in the eastern sky. He said he did not "
            "explain it and had never claimed to. The court took this as a refusal. He was not a "
            "learned man and he had no book in his house, and the court took this as proof that his "
            "doctrine was his own invention, which is the one point in the whole proceeding on "
            "which I would defend him."
            ),
            (
            "The witnesses were three. A wool merchant who said Halvard had called the feast of "
            "Saint Orra a waste of a working day. A priest of the Grey Chapel who said Halvard had "
            "not come to Vigils in two years, which was true and which is not heresy and which he "
            "said anyway. And a boy of nine, the smith's apprentice, who was asked what his master "
            "had taught him and said: that fire is a servant and a bad master, and that you must "
            "never leave a forge burning when you go to bed. The court asked whether the boy "
            "understood what he was saying. The boy said no. The boy is the only witness in this "
            "roll who told the truth about himself. I have wondered since whether the boy was "
            "frightened or honest, and I have decided that at nine years old there is no difference "
            "worth arguing about."
            ),
            (
            "The verdict was guilty and the sentence was the forfeiture of the workshop and a year "
            "of penance at the shrine of the ford, with the charge of cinders to be abjured "
            "publicly. Halvard abjured it. He read the words from a paper because he could not read "
            "and the clerk read them to him line by line and he repeated them, and when he came to "
            "the line that said the fire in the east is a devil he stopped and said the line again "
            "in a different voice, and the court pretended not to hear. I wrote it down. I wrote "
            "both readings, because I record what is said and both were said, and if a later court "
            "wants to know what happened in this room it will have my two lines and no opinion. The "
            "workshop was sold in the autumn and became a stable, and the forge is still there, "
            "cold, in the corner of a stable, and the horses will not stand near it."
            ),
            (
            "In the margin, in my own hand and not part of the record: I have been clerk of this "
            "court for nineteen years and I have seen forty-one heresy trials. Thirty-eight ended "
            "in abjuration and two in the pyre and one in an acquittal that cost the judge his "
            "seat. In none of them did the question turn on what the accused believed. The question "
            "turned on whether the accused could be made to say the words the court had already "
            "written. Halvard said them and stopped in the middle, and the stopping is the only "
            "free act I have seen in nineteen years, and I have written it down twice so that it "
            "cannot be lost by the loss of a single page. I have asked the keeper of the rolls "
            "whether the abjuration is still in the archive. He says it is, in the fourth box, and "
            "that no one has asked for it in eleven years, and that he will show it to me if I "
            "bring a lamp, and I have not brought a lamp."
            ),
        ],
    },
    "a2_calendar_of_ash": {
        "title": "The Calendar of Ash",
        "author": "Deacon Wulfric of Ashford",
        "pages": [
            (
            "Our year has four seasons and thirteen feasts and one of them is not a feast at all. "
            "The Calendar of Ash begins on the first day of the thaw, which is not a fixed day, "
            "which is the first trouble, because a calendar that begins when the ice breaks cannot "
            "be printed in advance and a calendar that cannot be printed is kept by old women and "
            "farmers, which is to say kept correctly. The thaw of the ninth year came on the "
            "nineteenth of the second month. The thaw of the tenth came on the second. In the "
            "eleventh it came twice, once in the first month and again after a hard frost in the "
            "third, and the second thaw took the bridge at Ashford and the priest with it, and we "
            "have not replaced either, and the ford is now the crossing and the feast is now kept "
            "at the ford."
            ),
            (
            "The feasts are these. Saint Orra of the Bell on the first day of the thaw, for the "
            "ringing. The Feast of the Nine Lamps on the longest night, when every house sets a "
            "lamp in the window and the lamps are counted from the ridge to see whether the village "
            "is whole, and the count is public and the number is written in the parish roll. The "
            "Feast of the Compact on the day the eastern road was opened, which the cities keep and "
            "the villages do not, because the road was opened for carts and the villages have no "
            "carts. The Feast of the Dead at the first frost. The rest are local and I will not "
            "list them, because a local feast that is written in a book stops being local and "
            "becomes a rule, and the whole value of a local feast is that it is the one day a year "
            "a village may do as it likes."
            ),
            (
            "The season of ash is not a season. It is the name we give to the weeks when the wind "
            "comes from the east and the mountain puts its grey on everything. It has no fixed "
            "length. In the fourth year it lasted from the middle of the fifth month to the end of "
            "the seventh and the grain came up grey and the bread was gritty and the children "
            "coughed until the first rain. The church keeps no office for it, so the village keeps "
            "one: on the first grey morning the oldest woman in the village goes to the well and "
            "draws a bucket and sets it on the step, and if the water is clear the ash season has "
            "not begun, and if it is grey it has, and everyone in the village knows the answer by "
            "noon without being told. This is not superstition. The well is fed from the north and "
            "the wind from the east does not reach it for a day, so a grey bucket means the ash has "
            "come far enough to fall on the far side of the hill, and it is the earliest warning we "
            "have."
            ),
            (
            "The count of the lamps is the one number in this parish that I trust. It is taken by "
            "the same three men every year and they walk the ridge in the same order and count by "
            "rote, aloud, in pairs, one counting and one listening. If the counts differ they walk "
            "again. In the year of the fever the count was one hundred and nine at dusk and one "
            "hundred and four at midnight, and the five missing lamps were found in the houses of "
            "five families who had died that week and whose lamps had been lit by neighbors who "
            "then went home. The men did not adjust the number. They wrote both, and the roll says: "
            "one hundred and nine lit, five without a hand to tend them. I have copied that line "
            "into three books now and I will copy it into a fourth if this one is lost."
            ),
            (
            "A word on the reckoning of years, which the cities do differently. Aurelspire counts "
            "from the founding of the guild hall, Ironhaven from the great fire, Saltglass from the "
            "first tide record. We count from the thaw, which means our years begin at different "
            "times and our records cannot be set beside theirs without arithmetic. I have done the "
            "arithmetic in the back of this book for the years that overlap my own life and I will "
            "say only this: the three reckonings disagree by as much as four years, and every "
            "chronicle that sets them side by side without saying so is telling a story rather than "
            "keeping a record. If you find a history that begins in the year one and never says one "
            "of what, put it down. I have set the arithmetic out in three columns and the fourth "
            "column, which is where I put the years I could not reconcile, has eleven entries in "
            "nineteen years, and I have given up pretending that a fourth column is a proper way to "
            "keep a calendar."
            ),
        ],
    },
    "a2_pilgrim_road_to_vhal": {
        "title": "The Pilgrim Road to Vhal",
        "author": "Hessa of Thornby, who walked it twice",
        "pages": [
            (
            "I walked to Vhal twice and I am writing this because both times I met people on the "
            "road who had been told the way by someone who had never been. The road does not start "
            "at the city gate as the maps show. It starts at the ford below Highspire and it starts "
            "with a ford because the first thing every pilgrim must learn is that the water does "
            "not care what you are walking to. Cross at the shallows by the three flat stones and "
            "not at the bridge, because the bridge is a toll bridge and the toll keeper has no "
            "interest in pilgrims. I paid him twice before I understood that the road does not go "
            "over his bridge at all. It goes under it, along the bank, and comes up on the far side "
            "where the nettles are, and after the nettles there is a stile nobody mentions."
            ),
            (
            "The second day is the long day and there is no water on it. Everyone who walks the "
            "pilgrim road learns this the hard way, and the hard way is a dry mouth and a bad "
            "decision at the fork above the burn. Carry two skins, not one. Fill both at the burn "
            "even if you are not thirsty, because the burn is the last water until the ruined mill, "
            "and the ruined mill is a day and a half on. The mill is not ruined. It has a roof and "
            "a miller and he will sell you bread at twice the city price and it is worth it, and he "
            "will tell you that the road ahead is worse than it is, because the people who buy "
            "bread from him are the people who come back and buy more bread. This is not "
            "wickedness. It is the road teaching him what the road is like."
            ),
            (
            "On the third day you will meet the cairns. There are nine of them and they are not "
            "graves, or the church says they are not graves, and the church has never dug into one. "
            "Every pilgrim adds a stone and says the name of the Grey Walker, and the custom is old "
            "enough that the stones are packed hard and the top ones are worn round. I asked a "
            "priest at the shrine why the Walker and not a saint, and he said the Walker is for the "
            "road and the saints are for the church, and the road is where you need somebody. I "
            "have thought about that answer for eleven years. I think he was telling me that the "
            "church is a building and the road is a fact, and that a person who has walked a "
            "hundred miles in the rain will pray to whatever is nearest."
            ),
            (
            "The city of Vhal is visible from the fourth day and you will not reach it on the "
            "fourth day. This is the cruelty of the road. The towers sit on the plain like teeth "
            "and the plain is flat and the distance lies to you. I made camp within sight of the "
            "east gate and woke to find I had covered four miles in a day of walking. The next "
            "morning I reached the gate in three hours. Do not trust the plain. Do not walk into it "
            "at dusk thinking you will be at the gate by dark, because the gate is a hole in a wall "
            "and the wall is not lit and the last mile is over broken stone that will take your "
            "ankle. Stop when the light goes. The pilgrims who did not stop are the ones the "
            "scavengers found."
            ),
            (
            "What I will say about the city itself is not what the shrine wants said. The shrine "
            "says a pilgrim who reaches the gate has made a journey of the soul. I reached the gate "
            "twice and both times what I felt was tired, and hungry, and glad, in that order, and "
            "none of those is a journey of the soul. The city is empty and quiet and the quiet has "
            "a weight to it, and a person alone in that quiet will hear their own footsteps and "
            "think they are being followed. They are not. Bring someone. Walk in pairs. Sit in the "
            "second courtyard in the afternoon sun, which is warm and clean, and eat your bread "
            "there, and then come home, and tell the truth about the road when you are asked, "
            "because the next pilgrim will need the truth more than the poetry."
            ),
        ],
    },
    "a2_skyfire_tables": {
        "title": "The Skyfire Tables",
        "author": "Astronomer Vell of the Skyfire Peaks",
        "pages": [
            (
            "These tables were made over nineteen years on a ridge above the tree line, in a hut "
            "with a stone floor, with a brass ring and a plumb line and no instrument I did not "
            "build myself. I say that first because the guild at Aurelspire has published tables "
            "that were copied from older tables, and copied tables are a rumour with numbers on it. "
            "Mine are observations. Where I have guessed I have marked the guess with a dagger so "
            "that you may skip it. There are ninety-one daggers in these tables and I am not "
            "ashamed of any of them. A table with no daggers in it is a table that has never looked "
            "at the sky on a bad night. The hut is at the height of four thousand feet by my own "
            "reckoning and I have never been able to check that reckoning, and it carries a dagger "
            "like everything else."
            ),
            (
            "The first thing to know is that the sky over the peaks is not the sky over the coast. "
            "The air is thin and the stars are sharp and there are stars visible here that no one "
            "in Saltglass has ever seen, and this is not because the coast is blind but because the "
            "air between is wet. A star low on the horizon over the sea is four times as thick as "
            "the same star overhead. I measured it. The measurement is in the fourth table and the "
            "method is: pick a star, follow it up the sky through the night, and count how many "
            "times the ring must be shifted to keep it on the mark. The shifting is the thickness. "
            "Anyone with a steady hand can repeat this and I invite them to, and to write down the "
            "number they get, because mine is one number and one number is not a fact, it is a "
            "claim."
            ),
            (
            "On the comet of the ninth year. It came up out of the east where the mountain is and "
            "crossed the ridge in eleven nights and went out below the western shoulder. I have its "
            "path in the seventh table to the width of a finger at arm's length. The priests of "
            "Ashfall sent a letter asking what it meant and I answered that it meant a stone was "
            "falling through the sky at a great distance and that the distance was the only "
            "interesting thing about it. They did not like this. They wrote back that a comet is a "
            "sign. I wrote back that a sign is a thing made to be read and a stone is a thing that "
            "falls, and that if the stone were a sign then the reading of it would be the same for "
            "everyone, and it was not, and therefore it was a stone. That was the end of the "
            "correspondence and I kept the letters."
            ),
            (
            "For those who wish to use these tables for the reckoning of seasons and not for omens, "
            "the use is this. Take the rising of the bright star in the shoulder of the Hunter, "
            "which is in the first table for every month of nineteen years. Count the nights from "
            "that rising to the first frost. In my nineteen years the count was never less than "
            "forty-one and never more than fifty-three, and the mean is forty-six. A farmer who "
            "plants by that count will be wrong one year in five, and a farmer who plants by the "
            "moon will be wrong one year in three, and a farmer who plants by the old saying will "
            "be wrong whenever the saying is old. I am not offering certainty. I am offering a "
            "smaller error, which is the whole of what astronomy can give a man with a field."
            ),
            (
            "A last word on the hut, in case anyone climbs up to see whether these tables are real. "
            "The hut is still there. The door is not. The brass ring is gone, taken by someone who "
            "thought it was gold, and I hope they were disappointed and I hope they were cold. "
            "Everything in the tables can be redone with a plumb line and a marked stick and a "
            "great deal of patience. That is the honest inheritance of this book. You do not need "
            "my ring. You need nineteen clear nights a year for nineteen years and the discipline "
            "to write down what you saw even when what you saw was nothing, because the nights when "
            "nothing happens are the nights that make the other nights mean something. In the "
            "margin of the last table I have written the date of the last observation and beside "
            "it: the sky is clear, the ring is true, and I am sixty-one years old."
            ),
        ],
    },
    "a2_scriptorium_rules": {
        "title": "The Rules of the Scriptorium",
        "author": "Abbot Marcan of the Grey Chapel",
        "pages": [
            (
            "A scriptorium is not a room with desks in it. It is a set of prohibitions with desks "
            "in it. Ours are fifteen and I will give you the four that matter, because the other "
            "eleven are about candle ends and the washing of hands and no one has ever broken them "
            "in a way that mattered. First: no copying from a copy when an original is in the "
            "house. A copy carries the errors of the copy before it and a scribe who copies a copy "
            "is not a scribe, he is a rumour in ink. Second: no correcting in the margin without a "
            "mark in the text showing where the margin note belongs. Third: no finishing a line in "
            "a hurry. A hurried line is a lie about the speed of the work and the next scribe will "
            "believe it."
            ),
            (
            "The fourth rule is the one that has cost me the most sleep. No scribe copies a book he "
            "does not understand. This sounds like pride and it is not. A scribe who does not "
            "understand a passage will smooth it, because a hand that is copying nonsense slows "
            "down and a slow hand makes a small change to make the sentence go, and that small "
            "change is how a book loses its meaning over two hundred years. I lost a chapter of the "
            "Vhal survey this way. The original said the hall floor was cold to the hand and the "
            "third copy says the hall floor was cold, and the fourth copy says the hall was cold, "
            "and by the time it reached the guild it was a note about the weather. One scribe, one "
            "small kindness to a sentence, and a measurement is gone."
            ),
            (
            "Our materials, since the guild asks every year and I answer every year. The ink is oak "
            "gall and iron and gum, made in the second month and left to stand until it smells of "
            "nothing, which takes six weeks in a dry year and nine in a wet one. Ink that still "
            "smells of the gall will eat the page in forty years. The parchment is calf and the "
            "good calf is the one that died in the winter, because the winter hide is tight and the "
            "summer hide is loose and a loose hide takes the ink unevenly. The quills are goose and "
            "the third feather from the wing is the best and every goose in this valley has been "
            "looked at by a man with strong opinions. None of this is poetry. A book is a machine "
            "made of dead animals and patience and it will outlive the man who made it if he is "
            "careful and outlive his reputation if he is not."
            ),
            (
            "A word on the copying of books that are wrong. We have three in the house: a treatise "
            "on the tides that claims the sea rises because it breathes, a chronicle of Ironhaven "
            "that puts the great fire in the wrong century, and a herbal that recommends a poison "
            "for a cough. My predecessor ordered all three copied because a library that holds only "
            "true books cannot be checked against anything. I have kept that order and I will "
            "defend it. A man who has read a wrong book and knows it is wrong is a better man than "
            "one who has never seen a wrong book, because the first has learned to hold a claim up "
            "to the light and the second has learned to trust the shelf. Copy them. Mark them. Do "
            "not burn them. A wrong book that has been read is a tool, and a wrong book that has "
            "been burned is a rumour, and the whole of a library is the difference between those "
            "two."
            ),
            (
            "The last thing I will write is about the silence. A scriptorium is quiet and people "
            "think the quiet is holy. It is not. The quiet is the sound of eleven people not "
            "talking about the thing they are copying, and it is a hard discipline and it is not "
            "always good for the work. Twice a week we break it: after the noon meal every scribe "
            "must read aloud a passage he has copied and say what he thinks it means, and the "
            "others may argue with him. The arguments are the best part of the house and I have "
            "heard better theology at that table than in the chapel. If I am remembered for one "
            "thing I hope it is that rule, and not the ink. Brother Anselm, who has the best ear in "
            "the house, argues with me most often. He is right about half the time, and half the "
            "time is a very good rate in this trade."
            ),
        ],
    },
    "a2_prophecies_of_the_thaw": {
        "title": "The Prophecies of the Thaw",
        "author": "An anchoress of the Silent Crypt, name withheld by her own order",
        "pages": [
            (
            "I have been walled in this cell for twenty-six years and I have written four hundred "
            "and eleven prophecies and perhaps nine of them were true and I would like to talk "
            "about the nine. The custom is to keep the true ones and burn the rest, and I have "
            "refused, because a prophet who keeps only his hits is a liar with a good memory. The "
            "four hundred and eleven are in this book in the order I wrote them, with the date and "
            "the weather, and the nine that came true are marked in red by a priest who came here "
            "to argue with me and stayed to do the marking. He marked them after the fact. He is an "
            "honest man and he knows what that means and so do I. The priest has marked them in red "
            "and written beside each one the date he marked it, and every date is after the fact, "
            "and that is the most honest thing written in this cell."
            ),
            (
            "The first true one, in the fourth year: I wrote that the bridge at Ashford would go in "
            "the thaw and that the priest would go with it. I wrote it in the eleventh month and it "
            "happened in the third. People say this is a miracle. It is not. I had watched that "
            "bridge for four years from a cell with one window that looks at the river. The east "
            "pier was undercut and the stone was green and the priest crossed it twice a day "
            "because he was proud of his legs. I did not see the future. I saw the pier. The only "
            "thing I did that a fisherman could not do was write it down, and writing it down is "
            "not prophecy, it is attention with a date on it. A fisherman told me the same thing in "
            "the fourth year and I did not believe him, because he was a fisherman and I was a "
            "woman in a wall, and I have thought about that snobbery more often than about the "
            "flood."
            ),
            (
            "The second true one is the one that frightens me. In the ninth year I wrote: a fire "
            "will come out of the east and the sky will be gold and the city will send for its wise "
            "men and the wise men will have nothing. I wrote it in the summer. The gold sky came in "
            "the autumn and the city sent to the guild and to the shrine and to me, and I had "
            "nothing, and I said so, and the prior wrote in the margin that the prophecy had been "
            "fulfilled. This is the trick of my whole trade and I will say it plainly: a prophecy "
            "broad enough to be true is broad enough to be useless. I have four hundred and eleven "
            "of them. Nine fit. The other four hundred and two are the same sentence in different "
            "weather."
            ),
            (
            "People come to the window. They ask about the dragon and I tell them I do not know and "
            "they do not believe me, because a woman in a wall is supposed to know. They ask about "
            "their children and their cows and the harvest and I have learned to answer with a "
            "question, which they take for wisdom and which is only cowardice. One girl came in the "
            "spring and asked whether her brother would come back from the eastern road, and I said "
            "I did not know, and she wept, and I have thought about that weeping for eleven years. "
            "If I had said he would come back she would have slept that night. He did not come "
            "back. I do not know whether I saved her anything by being honest, and I am not certain "
            "honesty is a virtue in a cell with a window."
            ),
            (
            "This is the last page and I will use it for the thing I actually believe, which is not "
            "a prophecy. I believe that the world is not telling us anything. There is a mountain "
            "that burns and there are stones that fall and there are rivers that change their beds "
            "and none of it is addressed to us, and the whole industry of signs is a way of "
            "pretending that the flood was about our sins. It was about the pier. If a person wants "
            "to know what will happen they should look at what is happening, closely, for a long "
            "time, and write it down, and not put a date on it until they are sure. I have been "
            "walled in for twenty-six years and this is all I have to give, and it is worth more "
            "than the four hundred and eleven, and nobody will copy it because it is not exciting."
            ),
        ],
    },
    "a2_rites_of_the_pyre": {
        "title": "Rites of the Pyre",
        "author": "Ysolde of Emberfall, who lays out the dead",
        "pages": [
            (
            "In the east we burn our dead and the cities think this is because of the dragon. It is "
            "older than the dragon. My grandmother burned her grandmother and she could not have "
            "told you why, except to say that the ground under Emberfall is thin and the ground "
            "under the villages is thinner still. A body put in this soil comes up in the spring. I "
            "have seen it. I will not describe it. So we burn, and we burn at the edge of the field "
            "and not in a holy place, because a pyre in a holy place makes the holy place a place "
            "where people burn, and the living have to walk past it. The city buries its dead and "
            "does not understand why we do not, and I have stopped explaining it to city people, "
            "who hear a custom and think they have heard a reason."
            ),
            (
            "The rite is four parts and the order matters. Wash. The body is washed by two people "
            "of the same sex, with water from the house well and not from the river, because the "
            "river is where everything goes and a person should not be sent out with the water that "
            "carries the village away. Then the dress. The clothes are the best the family has and "
            "they are not burned new; they are worn once by the dead and given to the pyre, and if "
            "the family has nothing the village finds something, and no household in this village "
            "has ever been buried in rags while another had a good shirt. Then the laying out, face "
            "up, hands crossed, a coin on each eye. The coins are not for a ferryman. The coins are "
            "so the eyes stay shut in the heat, and the story about the ferryman was invented by a "
            "priest who wanted a reason."
            ),
            (
            "The fourth part is the speaking and it is where the trouble is. Anyone may speak. In "
            "the old rite only the family spoke and the priest said the office and the family said "
            "nothing, and I have seen that rite and it is like watching a door close. Now we let "
            "anyone speak who has something to say, and people say strange things, and some of them "
            "are drunk, and one man last winter spoke for nine minutes about a cart he had bought "
            "from the dead woman, which was not about her at all, and his wife pulled him away, and "
            "afterwards three people told me it was the best speech of the year because it was the "
            "only one that was true. I have thought about that. I think the dead do not need the "
            "eulogy to be about them. I think the living need to speak and the dead are the only "
            "occasion we give them."
            ),
            (
            "The ash we keep. Not all of it. A handful, in a jar, on the shelf by the door, and the "
            "rest goes on the field. A family that keeps the whole of a person in a jar keeps a "
            "person in a jar, and a family that keeps a handful keeps a memory they can carry. The "
            "jar is opened on the feast of the dead and the ash is touched and the jar is closed "
            "and it goes back on the shelf. I have a shelf with nine jars on it now, my mother and "
            "my father and a brother and a husband and five others I will not name, and my "
            "granddaughter asks which one is which, and I tell her the truth, which is that I have "
            "forgotten two of them and I am not going to open the jars to find out."
            ),
            (
            "A word to whoever reads this in a city. You will be offered a stone and a plot and a "
            "wall with names on it and it is a good custom and I do not sneer at it. But if you are "
            "ever in the east when a pyre is lit, stand back and keep your mouth shut and do not "
            "turn away from the heat. The heat is the point. A person who stands at a pyre and "
            "feels it on their face understands something that a person at a grave does not, which "
            "is that the body was a fire that has gone out and the fire was borrowed and has been "
            "given back. That is not a comfort. It is a fact, and the facts are the only things I "
            "have ever been able to give a grieving family that did not turn out to be a lie."
            ),
        ],
    },
    "a2_letters_of_the_heresiarch": {
        "title": "Letters of the Heresiarch",
        "author": "Vall the Younger, condemned at Ironhaven",
        "pages": [
            (
            "These letters were written in a cell under the guild hall at Ironhaven over eleven "
            "months and they were carried out by the woman who brought my meals, whose name I will "
            "not write here for her sake. I am told the court has burned the copies it found and "
            "that this is the only set. I am also told that no one will read them, which is the "
            "sort of thing a court says about a book it has not been able to burn. Read them in "
            "order. The first is angry and the last is not, and the change between them is the only "
            "argument I have that is worth anything, because an argument cannot be made in a cell "
            "and a person can, slowly, over eleven months. The first two letters are about the "
            "compact. The third is about the bread. The fourth is about my mother. After that they "
            "are about the cell, which is a subject that does not run out."
            ),
            (
            "To my brother, first letter. You have heard that I said the compact of the roads is a "
            "fraud. I did not say fraud. I said that a promise made to a man who cannot refuse is "
            "not a promise, it is a demand with better manners, and the compact was made with the "
            "rogues and not with the villages, and the villages are the ones who keep the roads "
            "clear when the rogues are in the cities being paid. You will tell me this is a small "
            "point. It is the only point. Every law in Ironhaven rests on the fiction that the "
            "people who were not asked agreed, and I have been a clerk for nine years and I have "
            "written that fiction four hundred times in the words freely and of their own will. "
            "Four hundred times I have written freely and of their own will, and not once have I "
            "seen a man asked whether it was true. A clerk who writes a fiction four hundred times "
            "is not a clerk. He is a witness who has been paid to forget."
            ),
            (
            "To my brother, fifth letter. They have brought the charge and it is not about the "
            "compact. It is about the words I used in the market, and the words were that the guild "
            "of iron has bought the court and that a man with two hundred nails can be ruined by a "
            "man with two thousand. I said it in front of witnesses because I wanted witnesses. If "
            "I had said it quietly I would be a grumbler. Said loudly, it is a heresy, and a heresy "
            "gets a trial, and a trial gets a record, and a record outlives the judge. This is what "
            "I tell myself in the dark. Some nights it works. Some nights I think I was simply a "
            "tired man who wanted to be heard and dressed it up as a strategy, and both of those "
            "things can be true at once, which is the great inconvenience of being a person."
            ),
            (
            "To my brother, ninth letter. The priest came again. He is a decent man and he wants me "
            "to abjure and he has offered me the words in advance so that I may practise them. I "
            "told him I would not practise a sentence I had not written. He said this is pride. I "
            "said it may be, and pride is not heresy, though I notice that in this court they are "
            "tried together. He asked me what I believe and I said I believe that a man should be "
            "able to say what he thinks in a market and be answered with an argument rather than a "
            "rope. He said that is not a belief, that is a politics. I said then I have no beliefs "
            "and only a politics, and he went away sad, and I was sorry to make him sad, and I did "
            "it anyway."
            ),
            (
            "To my brother, last letter. The sentence is known and I will not write it. What I will "
            "write is this: I have been in this cell long enough to stop being angry and what is "
            "left is not calm, it is attention. I notice the light on the wall in the afternoon and "
            "I notice that the bread is better on the days the woman with the limp brings it and I "
            "have stopped wondering what that means. A man who is about to be made an example of "
            "should probably have a great thought and I do not. I have only this, which I would say "
            "to the crowd if they let me, and they will not: you are not being governed by gods or "
            "by dragons. You are being governed by people who want the road kept clear, and they "
            "will be reasonable with you as long as being reasonable is cheap. Watch for the day it "
            "stops being cheap. Do not be surprised by it. Write it down."
            ),
        ],
    },
    "a2_school_of_stonecross": {
        "title": "The School of Stonecross",
        "author": "Master Odo, who taught in it for forty years",
        "pages": [
            (
            "The school at Stonecross is one room with a stove and eleven benches and it has taught "
            "the children of this village for a hundred and forty years, which is longer than the "
            "city has had a university. I say that with no bitterness. The university teaches men "
            "who will be paid to argue. We teach children who will be paid to plough, and the "
            "plough does not care whether you can decline a noun, and yet we teach the declining of "
            "nouns, and I have been asked why for four decades and my answer has changed three "
            "times. When I was young I said it was so they could read scripture. In the middle of "
            "my life I said it was so they could not be cheated by a contract. Now I say it is "
            "because a child who has learned one hard thing knows that hard things can be learned."
            ),
            (
            "Our day. We begin at first light with the horn, which is a real horn and belongs to "
            "the school and not to the watch, and we begin with the letters because the letters are "
            "best learned when the mind is still slow. Reading aloud until the second hour. Then "
            "numbers, which I teach with stones on a board, four rows, and the stones are the same "
            "stones my predecessor used and one of them is a piece of Vhal marble and the children "
            "fight over it. Then the noon meal, which the school provides for six children whose "
            "families cannot, and which is bread and a soup that is mostly turnip and which I have "
            "eaten for forty years and which I will defend against any city cook. The soup is "
            "turnip, onion and whatever the mothers send, and in a good week there is a bone in it, "
            "and the children can tell a good week from the smell at the gate."
            ),
            (
            "We do not beat the children. This is new and it cost me a great deal. The village "
            "expects a schoolmaster to have a stick and when I put the stick away in my ninth year "
            "the fathers came to the school and told me the boys would run wild and I said let them "
            "run, and they did run, for a month, and then they came back because their friends were "
            "here. I have never struck a child since. I have shouted, and I have been ashamed of "
            "shouting, and I have apologised to a boy of nine in front of his class, which the "
            "fathers found stranger than anything else I did. A child who has seen a man admit an "
            "error has learned something no horn and no bench can teach. The stick is on the wall "
            "of my house now, above the door. A former pupil asked me why I kept it, and I said: so "
            "that I remember what I was and do not become it again."
            ),
            (
            "What we teach beyond letters. The map of the ten lands, drawn on the wall in charcoal "
            "and renewed each spring by the oldest class, because the eldest child should leave the "
            "school having put his hand on the world. The names of the plants Mira of Oakhaven says "
            "are safe and the four she says are not, and I make them say the four out loud, "
            "together, twice, every year. The counting of the lamps at the longest night, which the "
            "children do in pairs with one counting and one listening, because the parish roll "
            "needs two voices. And the reading of a contract, in the last year, slowly, out loud, "
            "with the master asking who benefits at each line. I have had three fathers object to "
            "that lesson. I have had eleven former pupils, now grown, come back and thank me for "
            "it."
            ),
            (
            "The school has no name on the door and no seal and no charter. In my father's time a "
            "bishop came and offered us a charter, which would have given us a bell and a right to "
            "teach and a tax, and my father refused it and the bishop asked why. My father said: a "
            "charter can be taken away. The bishop said that is not how charters work. My father "
            "said it is exactly how charters work, and he was right, and the bishop went away and "
            "the school is still here, with a stove, eleven benches, one piece of Vhal marble, and "
            "a horn that is blown at first light by whichever child is foolish enough to want to. "
            "The horn is blown by whichever child reaches the school first, so there is a race in "
            "this village every morning that nobody organised and that I have never once tried to "
            "stop."
            ),
        ],
    },
    "a2_hymn_of_the_nine_lamps": {
        "title": "The Hymn of the Nine Lamps",
        "author": "Cantor Briony of Highspire, with notes on how it is sung",
        "pages": [
            (
            "This book is the hymn and the notes together, because the hymn without the notes has "
            "been sung badly in every city I have visited and I am tired of hearing my own work "
            "murdered by a well-meaning choir. The hymn is old. The words are older than the tune "
            "and the tune is older than me and the whole thing is sung on the longest night, at the "
            "lighting, when every house sets a lamp in the window and the count is taken from the "
            "ridge. It has nine verses, one for each lamp of the old story, and the ninth verse is "
            "not sung. The ninth verse is spoken by one voice into the dark after the last lamp is "
            "lit, and if a choir sings it you may leave the church, because they have not read this "
            "book."
            ),
            (
            "The tune is in the second mode and it does not resolve. This is the first thing a new "
            "cantor must accept. Every verse climbs and stops a step below where the ear wants it "
            "to go, and the stopping is the point, because the hymn is sung while it is dark and "
            "the light has not yet been counted. A choir that resolves the tune is a choir that has "
            "decided the night is over. Keep the ear waiting. On the fourth verse the bass drops "
            "out for two measures and comes back on the repeat, and the dropping out should be done "
            "by the oldest singer in the room, whose voice will not be missed, so that the young "
            "ones learn that a hymn is made of people and people go quiet. A choir that resolves it "
            "is telling the dark that the dark is over, and the dark is not over, and a "
            "congregation that has been told a lie in music will believe it for a year."
            ),
            (
            "The words of the first verse, so that there is no excuse. Nine lamps in the valley and "
            "one hand to light them. The hand is not mine and the lamps are not mine and the valley "
            "is not mine. That is the whole verse and it is repeated once, quietly, and then the "
            "second verse begins on the same note, which is why the first verse cannot be rushed. I "
            "have heard it sung in Aurelspire in eleven measures and in Thornby in nineteen, and "
            "the nineteen was better, and the eleven had a paid choir, and I have thought about "
            "that for thirty years and I still do not have a rule for it. Slow is not holy. Fast is "
            "not wicked. The verse wants the length of a long breath and a good cantor feels it and "
            "a bad one counts it."
            ),
            (
            "The ninth verse, spoken, and not written out in the missals, which is why it is being "
            "lost. It is: the lamps are counted and the count is short and the short is not a "
            "fault, it is a hand that is not here. Then silence for the length of one lamp burning "
            "down, and then the ordinary blessing, and then everyone goes home. I have heard it "
            "spoken by a girl of twelve who did not understand it and it was correct, and I have "
            "heard it spoken by a bishop who understood it perfectly and it was wrong, and the "
            "difference was that the girl said it to the dark and the bishop said it to the "
            "congregation. Say it to the dark. There is no one to impress and that is the whole "
            "reason the verse works. The bishop has twice asked me to write the ninth verse out so "
            "that it may be printed, and twice I have refused, and he takes this for obstinacy. It "
            "is the only thing I know about how the verse works."
            ),
            (
            "A note for the villages that keep the hymn without a church. You do not need a "
            "building. You need a room, a lamp, one voice for the ninth verse and enough people to "
            "sing the other eight. Do not let the singing become a performance. If a stranger comes "
            "and stands at the back and does not sing, that is correct and you should not make him "
            "welcome too warmly, because a person who has come in out of the cold to hear a hymn "
            "has come for the hymn and not for you. And when the last lamp is lit and the verse is "
            "spoken, go home. Do not stand about in the road afterwards being sociable. The night "
            "is for going home. There will be a whole year for being sociable and there will only "
            "be one longest night."
            ),
        ],
    },
    "a2_relics_of_the_coast": {
        "title": "Relics of the Saltglass Coast",
        "author": "Anselm, relic-keeper to the shrine at Saltglass",
        "pages": [
            (
            "I keep eleven relics and I will tell you which of them are real before I tell you "
            "anything else, because a relic-keeper who begins with the wonders is a merchant with a "
            "better vocabulary. The true ones are four: a piece of the bell of Saint Orra, which is "
            "bronze and has the founder's mark on the inside of the lip and is therefore checkable "
            "against the chapel inventory; a finger bone of the Cowherd of Millbrook, which is a "
            "finger bone and might be anybody's; a stone from the cairn at the ford, which is a "
            "stone and is honest about it; and a splinter of the mast of the ship that brought the "
            "first tide record to this harbour, which has been carbonised by salt and is the most "
            "valuable thing in the room and nobody ever asks to see it. The other seven are "
            "forgeries and I keep them in a case with a label that says so. I have shown the case "
            "to four bishops. Three of them laughed and one of them prayed, and the one who prayed "
            "is the one I trusted least."
            ),
            (
            "Why keep the forgeries. This is the question the bishop asks and I have answered it in "
            "writing four times and he has not read it once. I keep them because a pilgrim who has "
            "walked two hundred miles to see a relic will not be turned away by a label, and a "
            "forged relic that is plainly labelled a forgery still gives the pilgrim the thing he "
            "came for, which is a reason to have walked. I know what that sounds like. I have "
            "thought about it for nineteen years. But consider the alternative: the pilgrim "
            "arrives, I say there is no relic, he goes home, and on the road home he tells everyone "
            "that the shrine at Saltglass has nothing. He is not lying. He is telling the truth "
            "about a place he was in for one hour, and the truth he tells is worse than the label "
            "he did not read."
            ),
            (
            "On the custody of relics. A relic is not kept for the relic. It is kept because a town "
            "with a relic has a reason to exist that is not fish, and fish is a bad reason, because "
            "the fish leave. Saltglass has been a harbour for nine hundred years and the fish have "
            "left three times. What did not leave was the shrine, and the shrine did not leave "
            "because the town believed that a piece of bronze in a box was owed something. I am not "
            "a believer in the way the bishop means the word. I am a keeper, and a keeper notices "
            "that the town feeds the shrine and the shrine holds the town, and that neither of "
            "those is a miracle and both of them are load-bearing. The fish have left three times "
            "and the shrine has fed the town three times, once with bread bought out of the "
            "shrine's own box, and no bishop has ever asked where the bread came from."
            ),
            (
            "The rule against selling. There is one and it is absolute and it was made after a "
            "shrine in the north sold a reliquary to a lord and the town burned down within four "
            "years and everyone said the relic had cursed them. I have read the account. The town "
            "burned because the lord who bought the reliquary had a grudge against the town and the "
            "money he paid for it paid for the men who burned it. A relic sold to an enemy is not a "
            "curse, it is a purchase. Keep the rule anyway. A rule that is right for a stupid "
            "reason still works, and the men who make rules do not always know why the rule is "
            "right, and it is a mistake to repeal a rule simply because you have found a better "
            "reason for it."
            ),
            (
            "To the pilgrim reading this in the shrine, standing in front of the case. The bell "
            "bronze is on the left, the bone in the middle, the cairn stone is outside by the door "
            "because it is heavy, and the mast splinter is in the drawer and you may ask and I will "
            "show you. Touch the bronze if you like; it is allowed and it does not wear out. Do not "
            "touch the bone. Not for holiness. The bone is old and the salt has made it soft, and I "
            "have had to reattach two pieces of it in my time and the second time I cried, and I am "
            "not a man who cries at bones. Leave what you brought for the poor in the box by the "
            "door and not on the case. The saints do not need bread."
            ),
        ],
    },
    "a2_on_dreams_and_omens": {
        "title": "On Dreams and Omens",
        "author": "Confessor Miren of Morrow Keep",
        "pages": [
            (
            "I have heard the dreams of this parish for thirty years and I will tell you the two "
            "things I have learned. The first is that almost every dream is about the day before "
            "it. The second is that the dreams people bring to a confessor are not the dreams they "
            "had; they are the dreams they decided to have, chosen from the night and dressed for "
            "the telling. I do not say this to shame anyone. I say it because the whole trade of "
            "omens rests on the fact that a person who has dreamed something will look for it in "
            "the world, and will find it, because the world is large and full of things that fit. A "
            "man who dreams of a grey horse will see a grey horse within the week and call it a "
            "sign, and he will not remember the eleven black ones."
            ),
            (
            "There are three dreams in my book that I cannot explain and I keep them separate. The "
            "first: a woman of the north quarter dreamed of her brother standing in water to his "
            "waist and woke and told her husband and was laughed at, and four days later the "
            "message came that her brother had drowned at the ford. The second: a boy dreamed of "
            "the school bell ringing at night and the school burned in the morning and the bell was "
            "the only thing saved and was rung at the funeral. The third: I dreamed of a door in a "
            "wall I did not know, three times in one winter, and in the spring I was called to a "
            "house I had not been in and there was the door. I do not offer these as proof of "
            "anything. I offer them as the reason I do not tell people their dreams are nothing, "
            "which is what I used to tell them, and which is comfortable and false."
            ),
            (
            "The practice. When someone brings a dream I ask three questions and nothing more. When "
            "did you have it. What was the first thing you saw. And what did you do in it. The "
            "third question is the one that matters and it is the one no one expects. A dream in "
            "which you stand still is a different dream from one in which you run, and a person who "
            "dreams of standing still in a burning house is telling you about the week before, when "
            "they stood still in a burning argument. Half the work of a confessor is helping a "
            "person hear what they already said. The other half is knowing when to be quiet, and I "
            "am not good at the other half, and I have been told so by three bishops and one very "
            "old woman."
            ),
            (
            "On omens of the ordinary sort. A crow on the roof, a hare crossing the road, a candle "
            "guttering when a name is spoken. I do not forbid them and I do not encourage them. "
            "They are the small coin of a village's hope and a person who is forbidden small coin "
            "will spend large coin badly. But I do say this: an omen that costs nothing to believe "
            "is worth nothing. If the crow on the roof means a death, then the crow will be right "
            "about once in every village, because every village has a death. Ask the crow about "
            "something particular. Ask it whether the frost will come before the fair. Then write "
            "down the answer and check it. I have done this for eleven years and the crow has been "
            "wrong six times out of seven and the seventh time I wrote down that the crow had been "
            "lucky."
            ),
            (
            "The last thing, and then you may put this book down and go to bed. A dream is not a "
            "message from outside. It is the mind doing its housekeeping with the doors open, and "
            "the reason a dream sometimes fits the world is the same reason a key sometimes fits a "
            "lock in a house you have never been in: there are fewer shapes than there are locks. "
            "If you are frightened by a dream, tell it to someone in the morning in plain words "
            "with no poetry in it, and you will find that it shrinks. If it does not shrink, come "
            "to me and I will listen, and I will not tell you it is nothing, and I will not tell "
            "you it is a sign, and I will ask you what you did in it, and we will go on from there."
            ),
        ],
    },
    "a2_rule_of_the_anchorites": {
        "title": "The Rule of the Anchorites",
        "author": "Elder Sabra of Fenwick, who kept the fen cells",
        "pages": [
            (
            "There are nine cells in the fen and there have never been more, and the reason there "
            "have never been more is that a tenth cell would be a house, and a house is not a cell. "
            "The cells are built of reed and mud on the nine hummocks that stand above the winter "
            "water, and each cell has one window, one door, one bed and one shelf. The shelf is "
            "where the rule lives. A cell with two shelves becomes a room, and a room becomes a "
            "house, and I have seen it happen twice in my time and both times the anchorite was "
            "gone within five years and the cell was taken by the water. This is not a punishment. "
            "It is what the fen does to houses. The water comes up twice a year, at the thaw and "
            "after the autumn rains, and a cell built for the summer must be rebuilt every spring, "
            "and I have rebuilt mine nine times."
            ),
            (
            "The rule is seven lines and I will give them all, because a rule that is too long to "
            "remember is a rule that has been replaced by the person who interprets it. One: rise "
            "with the light and not before. Two: one meal, at noon, of what the fen gives and of "
            "nothing brought from the village. Three: speak to no one between the evening bell and "
            "the morning bell, and speak to no one at all on the seventh day. Four: work with the "
            "hands, every day, on something that is not the cell. Five: keep the window open in "
            "fair weather. Six: when a person comes to the hummock, hear them, and give them "
            "nothing but hearing. Seven: leave when the water rises past the third step. The "
            "seventh day is for the cell and the hands and not for the soul, which needs no day set "
            "aside. A person busy with a roof has no time to be holy in the way that people mean "
            "when they say holy."
            ),
            (
            "The sixth line is the one that people misunderstand and it is the one I have spent my "
            "life defending. Hear them, and give them nothing but hearing. This means no advice, no "
            "blessing, no coin, no bread. It is not cruelty. A person who comes to a fen cell has "
            "usually come because everyone in the village has already given him advice and it has "
            "not worked. What he has not been given is an hour in which no one tells him what to "
            "do. I have heard men talk for that whole hour and stop in the middle of a sentence and "
            "say: I did not know I thought that. That is the work. It looks like nothing and it is "
            "the hardest thing I have ever done, because the urge to advise is like the urge to "
            "scratch and I have had thirty years of practice and I still fail at it in the fourth "
            "hour of a hard day."
            ),
            (
            "The seventh line is the one that has kept me alive. The water rises, and a cell that "
            "is flooded is a cell that is gone, and an anchorite who stays to defend a cell has "
            "stopped being an anchorite and become a man with a house. I have left the fourth "
            "hummock twice. The first time I was thirty-one and I argued with the water for two "
            "days and I lost my books and very nearly my life, and the elder at that time said "
            "nothing to me for a month, which was the correct correction. The second time I was "
            "fifty-two and I left at dawn with the shelf under my arm and the water came in at noon "
            "and I sat on the fifth hummock and watched the roof go under and I was not sad. That "
            "is the whole of the rule, really. Leave when the water rises. Everything else is "
            "practice for it."
            ),
            (
            "A note for the villages that keep us. You do not owe us bread and we do not owe you "
            "blessings, and the moment that becomes an exchange the cells become a service and the "
            "anchorites become servants, and a servant hears nothing because a servant is busy. "
            "Send no one to us to be made better. Send no one to be watched for signs. If a young "
            "person wants a cell, tell them to come and sit on the ninth hummock for a year and do "
            "nothing, and if they are still there at the end of the year, we will talk. Most are "
            "not. That is not a failure. The fen is not for everyone and a person who discovers "
            "that in a year has saved themselves a lifetime of pretending, and there is no better "
            "use of a hummock than that."
            ),
        ],
    },
    "a2_martyrs_of_the_moor": {
        "title": "Martyrs of the Moor",
        "author": "The chronicler of Dunmoor, fourth of that office",
        "pages": [
            (
            "Dunmoor has seven martyrs and I have looked into all seven and I will give you the "
            "count as it stands. Two are well attested. Two are probably real and have been much "
            "improved by telling. Two are almost certainly invented by a priest who wanted a shrine "
            "on the moor road, and one is a confusion with a man of the same name who died at Vhal "
            "and whose story was brought home by a pilgrim. I write this in a book kept in the "
            "church, which is a strange place to keep an argument against the church, and I have "
            "decided that a chronicler who keeps his doubts in a separate drawer is a chronicler "
            "who will be believed and not trusted, and I would rather be trusted. The last "
            "chronicler wrote his doubts in the margin and a later hand cut two of them out with a "
            "knife. The knife marks are still visible on the page, and I have left them visible."
            ),
            (
            "The two attested. Wulf of the Moor, a shepherd, killed in the ninth year by raiders on "
            "the eastern road. The record is a parish roll entry in the same ink as the rest of the "
            "year and it says: Wulf, shepherd, killed on the moor, two sheep taken. That is all. "
            "Everything else about him, the vision, the four days of preaching, the refusal to "
            "deny, is from a life written ninety years later by a monk who was not born when Wulf "
            "died. And Elspeth of the Mill, who was drowned in the mill pond by a lord's men for "
            "hiding grain, and whose case is better because the lord's own steward wrote a letter "
            "complaining about her, and the letter survives, and it is the only document in this "
            "church that was written by someone who wanted her dead. He was a shepherd, and the "
            "sheep were worth more in the roll than he was, and the roll does not say so. It says "
            "two sheep taken. The order of those words is the whole of the grief."
            ),
            (
            "The two improved. A girl called Tamsin who is said to have been burned for heresy. "
            "There is no record of a burning at Dunmoor. There is a record of a Tamsin who died of "
            "a fever at seventeen and whose family kept her grave and visited it and told stories "
            "about her, and the stories grew a fire in them in about the fourth generation. I do "
            "not think anyone lied. I think a family that has lost a daughter and a village that "
            "has lost a shrine will, over a hundred years, put the two things together, and by the "
            "time it is written down nobody in the village has any memory that they were ever "
            "apart. This is how most martyrs are made and it is not wickedness, it is grief with a "
            "long memory. I have counted the generations in the parish roll and there are enough of "
            "them for a fire to grow in a story and still be told by people who believe they are "
            "repeating what their grandmother said."
            ),
            (
            "The invented one. Saint Corin of the Moor, who has a stone, a feast and a story about "
            "a wolf. The story is a copy of a story from the coast about a different saint and a "
            "dog, and I can show you both texts side by side and the sentences match for four "
            "lines. I have said so in three letters to the bishop. The bishop has not replied. The "
            "stone stays. The feast is kept in the fourth month and the whole village comes and "
            "there is a fair and a wrestling match and the young people meet and marry, and if I "
            "pulled the stone down I would be a man who was right about a story and had ruined a "
            "fair, and I have decided that I am not that man. The wolf in our story is a grey dog "
            "in the coastal version, and the dog was real, and the man who wrote the coastal "
            "version had seen it. The man who wrote ours had seen a wolf in a wood and needed a "
            "saint to put beside it."
            ),
            (
            "So this is my rule, and it is the only thing in this book I would ask another "
            "chronicler to take. Write down what the documents say. Write down what the village "
            "says. Keep the two apart on the page and never let the second pretend to be the first. "
            "Then leave the stone standing, because the stone is not a claim about history, it is a "
            "place where a village goes once a year to be a village, and a chronicler who cannot "
            "tell the difference between a false claim and a true gathering has not understood his "
            "own trade. I have been at this forty years. The documents are few and the gatherings "
            "are many. Both are worth keeping and they are not the same kind of thing. That is the "
            "whole of my trade, and I have kept it forty years, and I will keep it until someone "
            "with a better memory and less patience is given the book."
            ),
        ],
    },
    "a3_gild_book": {
        "title": "The Ironhaven Gild Book",
        "author": "Orla Stonehand, master of the forge gild",
        "pages": [
            (
            "This book belongs to the forge gild of Ironhaven and to no one smith, though every "
            "master would like it to. It was begun in the year the gild was chartered, when forty "
            "smiths of the city put their marks on a sheet of iron and hung it above the common "
            "anvil. The dues are two pennies a month from a master, one from a journeyman, and "
            "nothing from a striker, because a striker has nothing. In return the gild keeps the "
            "coal house full, the roof sound, and a purse of nine silver marks for the widow of any "
            "smith who dies at the anvil. The gild does not pay for a smith who dies in a tavern "
            "brawl. That is written in the margin in a different hand, which tells you how the "
            "argument went. Orla has carried this book to the gild bell three times in her life and "
            "read the dues aloud each time, and no one has yet asked her to read them twice."
            ),
            (
            "There are three ranks and no fourth. A striker sweeps, hauls coal, and holds the "
            "tongs, and may not touch the hammer head to iron for the first year. A journeyman has "
            "made a hundred nails that will not bend and one blade that will, and has served four "
            "years. A master has made the gild blade, which is a short sword of seven hands with a "
            "full tang, and has kept a fire of his own for a year without borrowing heat. The gild "
            "blade is judged by three masters who do not speak to each other before the judging. "
            "Where all three agree, the smith is made. Where two agree, he waits a season and tries "
            "again, and no one in this city has ever waited three times. The judges sit in the "
            "small room behind the bell and the blade is left on the table between them, and when "
            "they come out no one can tell from their faces which way it went."
            ),
            (
            "The common forge stands at the east end of the gild hall, and its charcoal is counted. "
            "A master may draw four baskets a week for his own work, a journeyman two, and a "
            "striker one that he carries for his master. The great bellows belong to the hall and "
            "not to any smith, and the rule is that no one may keep the great bellows for a whole "
            "day unless the work is a wheel tyre or a ship's chain. There was a row about this in "
            "the winter when Master Vane held the bellows for three days to make a gate for a lord. "
            "The gild fined him six pennies and a basket of coal, and the gate is very fine, and "
            "everyone says so through their teeth. Vane paid the fine without a word and then made "
            "a second gate for nothing for the widow at the end of Mill Lane, which the gild has "
            "never written down and never forgotten."
            ),
            (
            "On disputes. If a master takes a customer who has already given a token to another "
            "master, the first master is owed the token and half again in coin, and the second "
            "master must return the work unfinished. If a journeyman spoils a piece through drink, "
            "he pays the iron. If he spoils it through ignorance, the master pays, because the "
            "master should have taught him better. No smith of this gild may sharpen a blade for a "
            "man he knows to be a murderer, and no smith may refuse work to a woman on the ground "
            "of her sex, and both of those rules were argued over for a year and a half before they "
            "were written. The black list at the back of this book has eleven names in it, and two "
            "have been crossed out, and one of the crossings out is mine. The list is kept in iron "
            "ink, which is the only ink that does not fade, and a name once written there is read "
            "out at every meeting until three masters agree to strike it."
            ),
            (
            "Last, the vow, which every master speaks with his hand on the iron sheet. I will not "
            "put a flaw in a blade for coin. I will not sell iron as steel. I will teach the "
            "striker who sweeps my floor. I will answer the gild bell. The gild bell is rung when "
            "the city is in danger, and it was rung when word came from the east of the dragon at "
            "Ember Peak, and every smith in Ironhaven came to the hall with a hammer in his hand, "
            "which is the one time in my life I have been proud of a room full of people who argue "
            "about coal. If a rogue reads this and needs a blade, come to the bell and ask for "
            "Orla. Do not ask for a discount. She keeps a striker of her own now, a girl from the "
            "coast with burned hands and a good ear, and the girl will be a master before Orla is "
            "too old to swing."
            ),
        ],
    },
    "a3_weights_scales": {
        "title": "Of Weights and Honest Scales",
        "author": "Examiner Pell of Aurelspire",
        "pages": [
            (
            "The city keeps eight brass weights in the weighing house and they are the truth of "
            "every market from the gate to the river. The marks are a quarter ounce, a half, an "
            "ounce, four ounces, a pound of twelve, a stone of fifteen pounds, a hundredweight, and "
            "the great stone that no one lifts without two men and a bar. Every merchant who sells "
            "by weight must bring his scales to the house four times a year, at the turning of the "
            "seasons, and set them against the brass. A scale that is found light by more than a "
            "hair is taken apart on the spot. The merchant pays two pennies for the taking apart "
            "and four for the putting back together, and the second fee is the one that stings. The "
            "great stone is chained to its cradle and the chain is longer than the room is wide, "
            "which is a joke the masons made and the examiners have never found funny."
            ),
            (
            "Coin is a weight problem wearing a face. A penny of the free cities is cut to "
            "thirty-two to the ounce, and eleven pence and one third make a silver mark, and twenty "
            "marks make a gold crown of Aurelspire. A crown is a beautiful thing and I have never "
            "seen one that weighed what it should. Men clip the edges and men sweat the silver out "
            "with a hot pan, and a purse of forty pennies may be short by three and no one the "
            "wiser. So we weigh. A penny under weight is refused, a penny on a foreign die is "
            "weighed twice, and a penny with a hole in it is worth what a jeweler will give, which "
            "is very little. A clipped penny is not refused outright if the clipping is small, "
            "because a market that refuses half the coin in the city is a market that stops, and a "
            "stopped market is worse than a light one."
            ),
            (
            "A false scale is the commonest cheat in the market and the easiest to find. The cheat "
            "is rarely a magnet, whatever the ballads say. It is a false bottom in the pan, a short "
            "arm on the beam, or a hook filed thin so the pan hangs nearer the pivot. My men carry "
            "a small glass level and a wire gauge and they check the arm at both ends. Last market "
            "day we found a fishmonger with a pan that weighed nine ounces when empty. His fine was "
            "a silver mark, his fish went to the poorhouse, and he sat in the pillory from noon "
            "until the bell rang for vespers, which is three hours in the cold and enough to make a "
            "man honest for a season. He wept in the pillory, which is allowed, and he was back at "
            "his stall on the next market day with new scales and a smaller stall and a face that "
            "people remembered."
            ),
            (
            "Grain, salt and wool have weights of their own because the trade is old and old trades "
            "do not obey new rules. Grain is sold by the quarter of eight bushels and a bushel is "
            "levelled with a strickle, not heaped, and I have watched a farmer argue about a heaped "
            "bushel for a quarter of an hour when the whole heap was worth less than his temper. "
            "Salt is sold by the barrel of two hundredweight, and the coast barrels are stamped by "
            "the Saltglass collector. Wool is sold by the tod of twenty-eight pounds, and the wool "
            "merchants of Highspire will tell you a tod is thirty, and they will tell you this with "
            "a straight face and a friendly hand on your shoulder. The truth is that a tod has been "
            "twenty-eight pounds for two hundred years and the merchants of Highspire know it, and "
            "the hand on the shoulder is there to see whether you know it too."
            ),
            (
            "So here is what I tell every buyer who asks, and I tell them standing under the brass "
            "weights so they can look at them. Weigh what you buy if the shop has scales and the "
            "shop must let you. Ask the price of a full measure and of a short one, because a short "
            "measure at a lower price is how the market takes from people who cannot count. Keep "
            "your pennies in a purse of leather, not of cloth, because cloth wears at the corner "
            "and a hole in a purse is a hole in your week. And if a merchant will not set his goods "
            "on the city scales, walk on. There is always another stall, and the honest ones are "
            "never the loudest. The brass weights are polished on the first day of each quarter by "
            "the youngest clerk in the house, and he is told that if he ever drops one, the city "
            "will have to be weighed again from the beginning."
            ),
        ],
    },
    "a3_toll_roads": {
        "title": "The Toll Roads of the East",
        "author": "Warden-Clerk Hess of Stonecross",
        "pages": [
            (
            "There are four roads out of Stonecross and each one has a toll stone at its mouth, and "
            "the stones are older than the charter that pays for them, which is the sort of thing "
            "that causes trouble in a court. The north road goes to the pass and the pass goes to "
            "Ashfall. The east road runs to Rook's Rest and the marsh beyond it. The south road is "
            "the city road and the busiest, forty carts on a good day. The west road goes nowhere "
            "in particular and is kept up anyway, because a road that is not kept up stops being a "
            "road in two winters and then the land beyond it is lost, and that is a thing the crown "
            "has learned at great cost. The west road ends at a gate that leads into a field, and "
            "the field belongs to a farmer who has been offered money for it twice and has refused "
            "twice, out of spite or sentiment."
            ),
            (
            "The rates are posted on the stones and I will copy them here so that no warden can "
            "invent his own. A cart with two wheels and one horse pays two pennies. A cart with "
            "four wheels pays three. A packhorse pays one. A herd of cattle pays a penny for every "
            "ten beasts, and a herd of sheep a penny for twenty, and the shepherd goes free because "
            "otherwise he would be paid nothing at all. A person on foot pays a halfpenny, except "
            "that the halfpenny is not minted, so the warden keeps a tally stick and takes a penny "
            "on the second crossing. A corpse on its way to burial goes free, and so does the "
            "priest who walks with it, and no warden has ever been foolish enough to test that rule "
            "twice. The tally stick is split down the middle, half for the warden and half for the "
            "traveller, and the two halves are joined at the gate, which is a neat thing and the "
            "only neat thing about the toll."
            ),
            (
            "The exemptions fill a page and a half. Soldiers of the crown on the crown's business "
            "go free, and so do the messengers of any free city, and so do pilgrims with a shrine "
            "token, and so do the poor, and the poor are the hardest to judge. My instruction to "
            "the wardens is this: if a man has no shoes and a sack on his back, he is poor and he "
            "goes through. If he has no shoes and a horse, he pays for the horse. And in a famine "
            "year, grain goes free on every road I have authority over, because a toll that stops "
            "grain is a tax on hunger and the crown has hanged a warden for it once, in the year of "
            "the long rain, and the story is still told at the gate. The hanged warden was named "
            "Corrin and his stone is still at the north gate with the rates cut fresh beneath it, "
            "and the mason who cut them was careful to cut them small."
            ),
            (
            "The bridge at Stonecross takes the largest share of the money and gives the most "
            "trouble. It is eleven arches of grey stone, and the fourth arch went down in the "
            "flood, and the repair took two summers and cost nine hundred marks. The bridge toll is "
            "a penny a cart on top of the road toll, and the townspeople hate it, and they are "
            "right to hate it, and the bridge still has to be mended. The accounts for the mending "
            "are in the chest under my desk and any townsman may look at them on the first market "
            "day of the month. Two men have looked. Both of them came back the next month with "
            "friends, which I take as a good sign and my clerk takes as a threat. The two men who "
            "came back with friends now come back with a written list of questions, and I answer "
            "them at the desk with the chest open, and the questions get shorter every year."
            ),
            (
            "On robbers. The toll pays for four road wardens, and four is not enough for four "
            "roads, and the crown will not pay for six. So the wardens ride the south road in the "
            "morning and the north road in the afternoon and the east road when there is a report, "
            "and the west road is left to God. A merchant who carries more than twenty marks in "
            "coin should wait at the gate for company and travel with it, and I will hold the gate "
            "open for a merchant with company and close it on a merchant without, which is a rule I "
            "made myself and have never regretted. The last warden who chased a robber alone into "
            "Thornwake Wood came back with his horse and not his purse, and he was lucky at that. A "
            "warden's pay is nine pennies a day and a horse, and the horse is worth more than the "
            "warden, and every warden knows it and every warden rides as though he does not."
            ),
        ],
    },
    "a3_smith_daybook": {
        "title": "A Smith's Daybook",
        "author": "Bram of Oakhaven, forge-master",
        "pages": [
            (
            "The fire is lit before the birds and goes out after the lamps, and in between there is "
            "not a dull hour. The charcoal comes from the coppice north of the stump and it is good "
            "charcoal, hard and ringing, and I pay two pennies a basket in the dry season and three "
            "in the wet, because wet charcoal is a cheat that costs a fire and a morning. The bloom "
            "comes from Ironhaven in bars of nine pounds and the price has gone up twice this year "
            "and I have not raised my own prices, which is either patience or foolishness depending "
            "on which of my neighbours you ask. A bar of nine pounds makes twelve horseshoes or "
            "four plough irons or one good knife and a bad temper. The price of iron is set at the "
            "gild in Ironhaven and the price of charcoal is set by whoever owns the coppice, and a "
            "village smith lives between those two numbers with a hammer."
            ),
            (
            "The heat is the whole trade and no one can teach it with words, but I will try. A "
            "blade wants a dull red for the drawing out and a bright orange for the shaping, and if "
            "it goes to yellow you have burned the skin and the edge will crumble in the quench. "
            "Watch the colour in the shade, never in the sun, because the sun lies about heat the "
            "way a landlord lies about a roof. When the blade is shaped I bring it to a cherry red "
            "and quench it in water that has stood in the trough overnight, and then I temper it in "
            "the low heat until the steel shows straw, and then blue, and then I stop, and the "
            "stopping is the hard part. A blade taken to blue is soft and a blade taken past it is "
            "a nail with ambitions. I have burned three blades in nineteen years and I can tell you "
            "the colour of each one, and two of them I saw in my sleep for a month afterwards."
            ),
            (
            "Shoes and nails pay the bread. A horseshoe is fourpence and a set of four is a "
            "shilling and I will not do a set for less, and the farmers grumble and pay, and I shoe "
            "three horses on a good day and one on a bad. Nails are a penny a score and I make them "
            "in the winter when the road is bad and the farmers stay home, and a winter's nails "
            "fill a barrel and a barrel of nails is a month of flour. The miller's boy comes for a "
            "hoop, the cooper for a band, the elder for a hinge, and none of them has coin on the "
            "day, so the book at the back of this one is a book of who owes what, and half of it is "
            "settled in eggs and one entry is settled in a goat. The goat was a good goat and I ate "
            "it at midwinter with the miller and his family and we said nothing about the debt, "
            "which is how a debt should end."
            ),
            (
            "I lost my hammer three winters back and it is the worst thing that has happened to me "
            "that did not involve a person dying. It was a cross-peen of four pounds that my father "
            "made and it was in my hand every day for nineteen years. I looked for it for three "
            "weeks, along the east trail, in the barn, in the well, and I came home each time with "
            "a story and no hammer, and my neighbours were kind about it in the way that neighbours "
            "are, which is to say they told everyone. The rogue found it. It was in the old stump "
            "where I had set it down to help with a cart, and I have not said thank you, and I will "
            "not, and she knows why. She set it on the anvil without a word and walked out, and I "
            "stood there with my hand on it for a while, and then I put it back in the same place I "
            "always put it."
            ),
            (
            "The winter work is the honest work. Plough irons, cart bands, a hinge for a door that "
            "has hung crooked since before I was born, a chain for a well bucket, and the mending "
            "of every pot in the village that can be mended with a rivet and a little tin. A forge "
            "in winter is the warmest room in Oakhaven and half the village finds a reason to be in "
            "it. I do not mind. A smith alone with his fire talks to himself and the talk gets "
            "strange. If you inherit this forge, keep the trough clean, keep the coal dry, keep the "
            "book of debts in your own hand, and put the hammer back in the same place every night. "
            "That last one is the whole of my wisdom and it cost me three weeks. If the roof leaks "
            "over the forge, mend it in summer, because in winter the water comes down the chimney "
            "and the fire goes out and the whole village is cold and cross."
            ),
        ],
    },
    "a3_indenture": {
        "title": "The Apprentice's Indenture",
        "author": "Clerk Aveline of the Verdant Gate gild",
        "pages": [
            (
            "This indenture is made between a master of a craft and the parent or guardian of a "
            "child, and it is written twice on one sheet and cut apart along a wavy line so that "
            "the halves may be fitted together if either party is ever doubted. The term is seven "
            "years, and the seven are counted from the first Monday after the feast of harvest, and "
            "no master may take a child under eleven years or over sixteen without the consent of "
            "the city court. The child is bound to serve, to keep the master's secrets, to be "
            "obedient and honest, and to work no craft of the same trade for any other person "
            "during the term. That last clause is the whole of the bargain and every other sentence "
            "exists to protect it. The cut line is the clerk's pride and his only decoration, and "
            "he cuts it with a small blade warmed over a candle."
            ),
            (
            "The master's side is shorter and heavier. The master shall feed the apprentice at his "
            "own table, house him under his own roof, teach him the whole of the trade as far as "
            "the child is able to learn it, and not lend him out for wages to another. The master "
            "shall not strike the child above the shoulders, and shall not keep him from the church "
            "on a feast day, and shall not send him on errands after dark in a town where the gates "
            "are shut. If the master's household has bread, the apprentice has bread. If the "
            "master's household has none, the apprentice has none and is not to blame for it, and "
            "the clerk who writes this has seen both of those tables in one year. The clerk has "
            "written this clause nine hundred times and each time he writes it he thinks of the boy "
            "who was lent out for wages and came back with a limp and no answer to any question."
            ),
            (
            "There is a fee, and it goes the wrong way for most trades and the right way for one. "
            "The parent pays the master three silver marks at the binding and one mark at the end "
            "of each year of the first three, and the master pays nothing at all. But a master of "
            "the finer trades, the goldsmiths and the apothecaries, is paid nine marks at the "
            "binding by a parent who is buying a future for a son. A girl bound to a seamstress "
            "pays two marks and the seamstress buys the cloth. No ward of the city pays a fee at "
            "all, because the city pays it, and the city keeps a list of the trades that will take "
            "a ward and the smiths have been on that list for forty years. The list of trades that "
            "will take a ward is read aloud at the city court each spring, and the gilds that are "
            "absent from it send a man to explain why, and the explanation is always remembered."
            ),
            (
            "The indenture may be broken, and there are only four ways. By the death of the master, "
            "in which case the apprentice goes to the gild and the gild finds him a new master "
            "within a season. By the death of the apprentice, in which case the book is closed and "
            "the fee is not returned and no one has ever asked for it. By the judgment of the "
            "court, where the master is proved cruel or the apprentice is proved a thief. And by "
            "running away, which is the way that fills the last page of this book. A runaway is "
            "advertised at the market cross for three market days and after that any master may "
            "take him, and the second binding is for nine years and the fee is doubled. The "
            "advertisement at the cross gives the boy's name and his trade and the mark of the "
            "master, and it is left up for three days and then burned, and the burning is done by "
            "the clerk."
            ),
            (
            "At the end of the term the master gives the freedom gift, and the gild fixes what it "
            "is. For a smith: a hammer, a set of tongs, an apron and a penny. For a joiner: a "
            "chisel, a saw and a rule. For a weaver: a shuttle and a bolt of the master's own "
            "cloth. The gift is not charity, it is evidence. A journeyman walking the road with a "
            "good hammer and no money is a journeyman who finished, and a man with money and no "
            "tools is a man who ran. Two masters of this city have tried to give a bad hammer with "
            "the mark filed off, and both were fined the price of a good one, and one of them is "
            "still not spoken to. A good hammer has the master's mark struck on the cheek of the "
            "head, and a journeyman on the road can show it at any gild hall and be given a night's "
            "lodging and a meal."
            ),
        ],
    },
    "a3_grey_court": {
        "title": "Judgments of the Grey Court",
        "author": "Justice Marrow of the assize",
        "pages": [
            (
            "The court sits in the grey hall on the first and third market days, and it hears every "
            "matter that is not a matter of blood, and the matters of blood it hears in the morning "
            "before the hall is full. There are eleven judges for nine towns and no judge sits on a "
            "case from his own town, which is the one rule that everyone agrees on and the one rule "
            "that has never been broken. A case begins with a complaint spoken aloud, not written, "
            "and the clerk writes it down afterwards and reads it back, and if the complaint has "
            "changed by the time it is read back, the judge asks why, and the answer is usually "
            "interesting and never helpful. The clerk writes with a reed and a pot of oak-gall ink, "
            "and at the end of each session he reads the whole day back to the judges, who pretend "
            "to listen and mostly do."
            ),
            (
            "A thief of a sheep pays the value twice and stands in the stocks for a day. A thief of "
            "a horse is a different animal altogether, because a horse is a man's work, and the "
            "penalty is the value four times and a branding on the thumb if he cannot pay, and "
            "exile from the town for a year if he can. A thief taken with the goods still on him "
            "will usually confess at once, and the court prefers it, because a confession costs the "
            "court an afternoon and a trial costs the court a week. A thief who confesses is not "
            "branded. That mercy is written in the margin of the statute and has saved eleven "
            "thumbs in my time on this bench. A thief who can pay the fourfold value and the costs "
            "walks out of the hall a poorer man and a free one, and he is watched for a year by the "
            "town, which is a punishment the statute does not mention."
            ),
            (
            "The mill cases are the worst. A miller keeps a tithe of the flour and the tithe is "
            "fixed by custom at one thirteenth, and every farmer in the valley believes the miller "
            "takes a twelfth and the miller believes the farmer brings dirty grain. In the case of "
            "Hollowmere against the mill, we sent two judges and a clerk to watch the grinding for "
            "a whole day, and they weighed the grain in and the flour out and found a discrepancy "
            "of one part in ninety, which is inside the custom and outside the farmer's patience. "
            "We ordered the mill to be marked with a brass plate showing the tithe, and the plate "
            "was stolen within a month, and the case is still open. The miller paid for the brass "
            "plate and for a second one, and the second one is bolted through the post with four "
            "bolts and has not moved since, and the farmers watch it being bolted."
            ),
            (
            "A woman may hold a house and a shop and sue in this court in her own name, and this "
            "has been so since the charter of Highspire, and the towns that grumble about it are "
            "the towns that have never read the charter. In the case of the widow Senn against her "
            "husband's brother, the brother claimed the yard behind the shop as his by inheritance, "
            "and the widow produced a deed with her own name on it and a witness who was ninety "
            "years old. The witness was carried into the hall in a chair and gave his evidence "
            "sitting down, which the court allowed, and the widow kept the yard. The brother was "
            "fined two marks for the trouble and the costs, and he has not spoken to the widow "
            "since, and she says the yard is quieter now. The witness died the following winter and "
            "the deed is still in the chest of the court, and the widow keeps a copy in her own "
            "hand above the shop door."
            ),
            (
            "Punishments, in the order the court uses them. A fine, which is the commonest and the "
            "best, because it costs the town nothing and the man something. The stocks, for "
            "drunkenness and for cheating, and the pillory for false weights and false oaths. The "
            "branding iron for the fourth theft, and the thumb only, so that the mark is seen when "
            "a man raises his hand to swear. Exile for a year, which is a death sentence in winter "
            "and a holiday in summer. And the rope, for murder and for treason, and it is done at "
            "the north gate at dawn, and the judge who passes the sentence must attend, and I have "
            "attended nine times and I remember the name of every one of them, and I will not write "
            "the names here because the page is not the place. The rope is bought from the harbour "
            "and the hangman is paid ninepence and a jug, and the jug is not in the statute and is "
            "the oldest part of the custom."
            ),
        ],
    },
    "a3_salt_tax": {
        "title": "The Salt Tax Ledger",
        "author": "Collector Sallow of the Saltglass Coast",
        "pages": [
            (
            "The tax on salt is a penny on the barrel at the pan and a penny on the barrel at the "
            "quay, and the two pennies are called the white penny and the grey penny, and no one "
            "has ever explained why and no one has ever needed to. The pans run from the third "
            "month to the ninth, and the salt is raked into cones and left to drain, and a good pan "
            "makes four hundred barrels in a season and a bad pan makes ninety. The crown's share "
            "of a good pan is eight hundred pennies, which is three marks and a few coins short, "
            "and the crown's share of a bad pan is one hundred and eighty, and the collector is "
            "expected to explain the difference to a clerk in Aurelspire who has never seen the "
            "sea. The clerk in Aurelspire sends a form with four columns and a seal, and the form "
            "has no column for rain and no column for corsairs, and both of those things happen "
            "every year."
            ),
            (
            "Smuggling is the whole trade in a bad year. A barrel of salt is worth sixpence inland "
            "and a penny at the pan, and the difference is a road and a risk, and men will always "
            "walk a road for a risk that size. The smugglers run at night along the black rock "
            "south of the harbour, where the tide pools dry and the crust forms, and they take the "
            "crust in sacks instead of the salt in barrels, and a sack of crust is not a barrel and "
            "is not taxed, and the law has never decided what it is. I have decided, in practice, "
            "that a sack of crust under six pounds is a man gathering for his own kitchen and is "
            "not worth the walk down the rock in the dark. The crust is grey and gritty and will "
            "cure a fish and will not sit on a lord's table, and the men who gather it are the same "
            "men who rake the pans in the season and are known to me by name."
            ),
            (
            "The corsairs take more than the tax ever did. In the year of the third raid they "
            "burned the north pan house and took nine hundred barrels that were already counted and "
            "already written in this ledger, which is the worst thing that can happen to a "
            "collector, because the barrels existed on paper and do not exist in the world. The "
            "crown asked for the money anyway. I paid it, from the harbour fund, and wrote in the "
            "margin that I had done so, and the clerk in Aurelspire wrote back asking where the "
            "harbour fund had come from, and I have not answered that letter and it is four years "
            "old. The pan house was rebuilt the next spring with stone on the seaward side, and the "
            "stone came from the ridge in eleven cartloads, and the carts were paid for out of the "
            "harbour fund, which was then three marks lighter than it had been."
            ),
            (
            "A bad year, written plainly so that whoever reads this can see the shape of it. Third "
            "month, two hundred and ten barrels, white pennies paid. Fourth month, three hundred "
            "and forty. Fifth month, one hundred and ninety, and the reason in the margin is rain, "
            "because salt will not dry in rain and a pan in the rain is a pond with a wall around "
            "it. Sixth month, four hundred and eleven, the best month I have had. Seventh month, "
            "sixty, and the reason is a corsair sail seen off the point. Eighth month, one hundred "
            "and two. Ninth month, ninety and the pans shut early. The year ends with eleven marks "
            "in the crown's chest and a debt of four in the harbour fund, and the two numbers do "
            "not sit well together on a page. The pan men are paid a penny a barrel and their food, "
            "and a pan man who cannot work in the rain is a pan man who is fed anyway, and that is "
            "written in the margin as charity and is not charity, it is the price of having men "
            "next year."
            ),
            (
            "The audit comes every third year and the auditor is a thin man from the inland who "
            "counts barrels in a book and has never smelled a pan. He counts what is written and he "
            "does not count what was burned, and so the burned year looks like theft, and I have "
            "been asked three times whether I took the crown's salt. I did not. The proof is in the "
            "harbour fund, in the nine hundred barrels that were paid for twice, once by the sea "
            "and once by me, and the auditor reads that page and says nothing and signs the book "
            "and goes back to his hills. If you are ever asked to keep a ledger on this coast, keep "
            "two. One for the crown and one for the truth, and never let them be the same book. The "
            "auditor's name is Wen and he has a cold handshake and a good memory, and he has never "
            "once asked me a question that I could not answer from the book I keep for the truth."
            ),
        ],
    },
    "a3_shipwright": {
        "title": "Shipwright's Notes",
        "author": "Kelp of Kelphaven, boatwright",
        "pages": [
            (
            "A boat is a promise that the sea will not be worse than you expect, and every boat I "
            "build is a wager on that, and I have lost the wager twice. The keel goes down first, "
            "one piece of oak, straight grained, no knots larger than a thumbnail, and the keel is "
            "the spine and if it is wrong nothing above it can be right. Then the stem and the "
            "sternpost, scarfed and bolted with copper, and the bolts are dear and worth it because "
            "an iron bolt in salt water will be gone in three years and the boat will still be "
            "floating and will no longer be a boat. Oak for the keel, larch for the planking, pine "
            "for the spars, and elm for anything that must stay wet, and no shipwright in this "
            "harbour has ever grown rich explaining that to a merchant who wants it all in oak. A "
            "copper bolt is fourpence and a boat of twenty-four feet takes three hundred of them, "
            "and that is eleven months of a boatwright's own wages lying under the waterline."
            ),
            (
            "The ribs are steamed, not cut, and this is the thing that separates a boat from a box. "
            "A green larch rib goes into the steam box for the length of a slow prayer, and comes "
            "out soft enough to bend and hot enough to take the skin off your hands, and it is bent "
            "onto the keel and clamped and left for two days. A cut rib has a short grain and will "
            "split at the turn of the bilge, and the split will not show until the boat is loaded "
            "and the sea is up. I have taken a cut-rib boat apart on the slip and shown the buyer "
            "the splits, and he paid me to build him another and did not argue, and that was the "
            "best advertisement I ever had and I did not have to pay for it. The steam box is a "
            "hollowed log with a canvas lid and a fire under it, and it has scalded two apprentices "
            "and taught both of them to respect a lid."
            ),
            (
            "The seams are caulked with oakum and paid with pitch, and the pitch comes from the "
            "south in barrels of two hundredweight and costs four marks, and the price has not "
            "moved in nine years, which is the only price on this coast that has not moved. A boat "
            "of twenty-four feet takes two men six weeks and about eleven marks in materials, and "
            "sells for thirty, and the thirty looks like profit until you count the rent of the "
            "slip and the twelve weeks in winter when there is no work at all. I build four boats a "
            "year and I mend forty, and the mending pays the rent and the building pays the pride, "
            "and a man needs both or he stops being a boatwright and becomes a man who mends. The "
            "pitch is paid on with a mop of twisted rags and the mop is kept in a bucket of water "
            "so it does not catch, and a yard that forgets the bucket burns."
            ),
            (
            "A sea trial is not a ceremony, it is an argument. We take her out past the point with "
            "two men and a bucket of stones for ballast and we put her about into the wind and back "
            "and we watch the lee rail. If the lee rail goes under, she is tender and the ballast "
            "goes forward. If she will not come about, the sail plan is wrong and the mast goes "
            "back a hand. If she slaps at the bow, the forefoot is too full and it is too late to "
            "change it without taking the planking off, and the buyer is told that this is a "
            "characteristic of the design. I have told two buyers that and one of them believed me, "
            "and the one who did not is now a friend and a very good customer. A trial that ends "
            "with the buyer silent is a good trial, and a trial that ends with the buyer talking "
            "about the wind is a boat that will be sold next spring to somebody else."
            ),
            (
            "The worst wreck I built was the Grey Wren, twenty-eight feet, built for a man from "
            "Verdant Gate who wanted her fast and would not hear about ballast. She was fast. She "
            "went out past the point in the third month with four men and a cargo of wool and she "
            "capsized a mile from the harbour mouth and two men were lost. I went to the inquest "
            "and I said what I had said to the buyer and what he had not written down, and the "
            "court found the loss was by the sea and I went home and did not build for a season. I "
            "keep her name in this book on the first page, above the keel sizes, so that I read it "
            "before every laying down. Fast is not a design. Fast is what a boat does when "
            "everything else is right, and if a buyer wants fast and nothing else, send him to "
            "another yard. The Grey Wren is still on the bottom a mile out and the fishermen will "
            "not set nets there, and they say her name in a low voice, and I have heard them."
            ),
        ],
    },
    "a3_mill_miller": {
        "title": "The Mill and the Miller",
        "author": "Tamsin of Millbrook, miller",
        "pages": [
            (
            "The mill at Millbrook is a water mill and the water is the brook, and the brook is not "
            "much of a river in the eighth month and is a great deal of a river in the third, so "
            "the wheel turns slowly when everyone wants flour and quickly when nobody does. The "
            "wheel is eighteen feet across and made of oak, and it has been repaired so many times "
            "that no two spokes are the same age, and the oldest spoke has a nail in it that my "
            "grandmother drove. The stones are French burr and they came up the road in two carts "
            "and cost nine marks, and one of them cracked in the fourth year and was banded with "
            "iron and has ground every loaf in this village since. The sluice gate is opened by a "
            "rack and a pinion and a boy, and the boy is paid in flour and is the only person in "
            "Millbrook who is happy when the brook is high."
            ),
            (
            "The corn comes in on the cart and is weighed at the door and the weight goes in the "
            "book, and the tithe is one thirteenth of the flour and not of the corn, which matters "
            "because a bushel of corn makes about three quarters of a bushel of flour and the "
            "farmers never do that sum the same way twice. I keep the tithe in a bin with the "
            "farmer's mark on the sack, because a farmer who cannot see his own flour in a bin will "
            "believe it went into my kitchen, and my kitchen is not that good. Twice a year a "
            "farmer counts the bins with me and signs the book, and the two farmers who have never "
            "asked to count are the two who complain the loudest at the alehouse. The bin has a "
            "hasp and a padlock, and the padlock is a courtesy and not a lock, because every farmer "
            "in the valley owns a key that will open that hasp and none of them has ever used it."
            ),
            (
            "The mill dust gets into everything, and I mean everything, and a miller's wife will "
            "tell you that flour in the bed is the first sign that a man has stopped changing his "
            "clothes at the door. It is also the first sign of a fire, because dust in the air over "
            "a turning stone will light from a spark and take the roof off in a breath. So we keep "
            "the hopper covered, we sweep twice a day, and we do not carry a lamp into the stone "
            "room, and the rule about the lamp has been kept for thirty years and was made in the "
            "week after the fire at the mill at Fenwick, which killed two men and stopped that "
            "village grinding for a year. The sweepings go to the pigs, and the pigs of a miller "
            "are the fattest pigs in the parish, and that is the only visible sign of a trade that "
            "people distrust."
            ),
            (
            "The flood of the year before last took the footbridge and half the millrace and left "
            "the wheel standing in mud to the axle. We were three weeks without grinding and the "
            "village ate bread baked from hand-ground meal, which is a thing every person should do "
            "once so that they never again say the miller takes too much. The crown's tax on the "
            "mill is four marks a year and it was not forgiven for the flood, and I paid it, and "
            "the reeve wrote a letter to the crown about it, and the crown wrote back that a mill "
            "is a mill whether or not the water comes, which is either good law or no law at all. "
            "The millrace was dug out by hand in the spring with four men and a barrel of beer, and "
            "the beer was the larger expense, and the men were the better bargain."
            ),
            (
            "A miller is not liked and I have made my peace with that. The farmers think I steal "
            "flour, the baker thinks I sell to the wrong village, and the priest thinks I work on "
            "feast days, and all three of them are wrong and all three of them are my customers. "
            "What I would say to a young miller is this. Keep the book honest and let anyone read "
            "it. Grind a small sack without charge for a widow in a hard month, and write it in the "
            "book as charity so nobody thinks you are soft. Do not argue at the door with a man "
            "about his own corn, argue at the bin with the sack in your hand. And when the brook is "
            "low, tell the truth about the waiting list, because a lie about a queue is the one "
            "thing a village will not forgive. My daughter will have the mill and she will be the "
            "third woman to run it, and the gild has had no objection to that for eleven years, and "
            "the farmers have had objections that they no longer say aloud."
            ),
        ],
    },
    "a3_charters": {
        "title": "Charters of the Free Cities",
        "author": "Archivist Corbin of Aurelspire",
        "pages": [
            (
            "A charter is a sheet of parchment with a seal on it, and it is worth more than any "
            "five men in the city that owns it, because a charter is the reason the city is a city "
            "and not a village with a wall. The charter grants five things: a market, a toll, a "
            "court, a wall, and the right to hold land in the city's own name. Everything else in "
            "the parchment, and there is a great deal else, is an argument about who may take money "
            "from whom. Aurelspire holds the oldest charter and keeps it in an iron chest with "
            "three keys, and the three keys are held by the mayor, the gild master and the priest, "
            "and no two of them trust the third. The chest is banded with iron and stands in a "
            "stone room with a lamp that is never lit, because a lamp in a room full of parchment "
            "is a fire waiting for an excuse."
            ),
            (
            "The market grant is the one that made the cities rich. A market is a place where a man "
            "may sell without asking his lord, and a man who may sell without asking will travel a "
            "day to do it, and a day of travel is a road, and a road is a town. The grant fixes the "
            "market day and the market cross and the space of the market, which is measured in "
            "paces from the cross, and the space is the reason the old market squares of the free "
            "cities are wider than they need to be. Highspire's square is ninety paces across and "
            "half of it is empty on most days, and the other half is worth more per foot than any "
            "land in the city. The paces are counted by the clerk of the market each year with a "
            "cord, and the cord is kept on a peg in the market house and is the most fought-over "
            "object in the city after the key."
            ),
            (
            "The toll and the court go together because both are the same thing, which is the right "
            "to charge. A city that holds a court may fine a man, and a city that holds a toll may "
            "charge a cart, and a city that holds both may do it without a lord's share. The "
            "charter of Saltglass adds a harbour due and a wreck right, which is the right to claim "
            "a ship that comes ashore, and the wreck right has caused more letters to the crown "
            "than every other clause in the book. Verdant Gate holds a charter with no wreck right "
            "and a great deal of forest, and the forest is worth more than the wreck right, and "
            "both cities know it and neither will say so. The wreck right is worth a ship and a "
            "cargo and a lawsuit, and Saltglass has had all three in one year and would rather have "
            "had the ship."
            ),
            (
            "The wall is the expensive clause. A charter that grants a wall does not pay for a "
            "wall; it permits one, and the city must find the money itself, and a stone wall of the "
            "length that Aurelspire needs costs about eleven thousand marks and takes twenty years. "
            "Morrow Keep built its wall in eleven years by taxing ale, and the tax was a farthing "
            "on the gallon and it was hated and it worked, and the wall has never been breached. "
            "Sunhold built its wall in the same way and ran out of money at the north gate, and the "
            "north gate has stood unfinished for sixty years with a wooden gate in a stone arch, "
            "and the townspeople call it the door and pretend it is a joke. The unfinished gate at "
            "Sunhold is a joke that has outlived three mayors, and the last one proposed finishing "
            "it and was told the money had been spent on the wall before it, which is true and not "
            "an answer."
            ),
            (
            "A city may lose its charter, and the way it loses it is by failing to hold a court for "
            "three years, or by letting its market fall to another town, or by treason. Emberfall "
            "lost its charter for a year in the reign before this one and got it back by paying "
            "nine hundred marks and hanging two men, and the record of that year is missing from "
            "this archive, which is the only page I have ever looked for and not found. If you are "
            "reading this in a city hall, the copy in the chest is a copy. The original is in the "
            "crown's keeping and goes out to no one, and a man who says he has seen the original is "
            "either a liar or a clerk with a very short career ahead of him. The missing year was "
            "cut out with a blade along the gutter, neatly, by someone who knew how a book is made, "
            "and I have looked at the cut edge with a lens and I know the hand."
            ),
        ],
    },
    "a3_bread_price": {
        "title": "On the Price of Bread",
        "author": "Baker Ossa of Thornby",
        "pages": [
            (
            "The price of bread is not set by bakers. It is set by the assize, which is a table of "
            "prices fixed by the town and posted at the cross, and the table says what a farthing "
            "loaf must weigh when wheat sells at this price and what it must weigh when wheat sells "
            "at that. When wheat is cheap the loaf is heavy and the baker makes his penny on the "
            "weight. When wheat is dear the loaf is light and the baker makes his penny on the "
            "number, and if the assize were not posted, a baker with a family would sell a small "
            "loaf and call it large in a dear month, and everyone knows it, and that is why the "
            "table is posted. The table is nailed up, and the nails are the town's, and a baker may "
            "not take it down to read it in the shade. The table is read aloud by the clerk at the "
            "cross on the first market day of each month, and a baker who is not there hears about "
            "it from his customers before nightfall."
            ),
            (
            "A farthing loaf is the loaf of the poor and it must be sold at every baking, and a "
            "baker who sells only the twopenny loaf in a hard month will be called before the "
            "court. The twopenny loaf is the loaf of the market and it weighs twice and four ounces "
            "over, and the four ounces are not a gift, they are the margin that lets a baker argue "
            "with a farmer in the morning and still sell bread in the afternoon. A penny bun is a "
            "vanity and no one is required to make it, and I make four hundred on a feast day "
            "because a feast day is a good day and a bun is a small happiness that costs a penny. "
            "The four ounces of margin are a matter of much argument in the gild, and the bakers "
            "who argue for three are the bakers whose customers have stopped counting."
            ),
            (
            "The oven is a brick dome of nine feet and it is fired with faggots for two hours and "
            "then swept and then filled, and a full oven bakes nine batches of a hundred loaves and "
            "takes the whole of a morning. The heat is read by putting a hand inside and counting, "
            "and no baker in this valley counts past eight, and the ones who count past eight bake "
            "bread with a black bottom. The faggots come from the coppice in bundles of forty and "
            "cost a penny a bundle, and a batch uses three bundles, and that is the price of the "
            "fire and it goes into the price of the loaf before anything else does. The faggots are "
            "stacked against the north wall of the bakehouse and covered with a hurdle, and a wet "
            "faggot is a slow oven and a slow oven is a bad day."
            ),
            (
            "In the famine year the wheat went to nine shillings the quarter and the assize table "
            "had no line for a price that high, and the town held a meeting and decided that the "
            "farthing loaf would be sold at the weight of the six-shilling line and the bakers "
            "would be paid the difference from the town chest. The chest had enough for eleven "
            "weeks. In the twelfth week the bakers baked together in one oven and sold one loaf "
            "each to a household, and it was a bad month, and no one in Thornby starved, and I have "
            "never been so tired in my life and never slept so well. Two men from the next village "
            "came over and asked how we did it. I gave them the table and the record of the meeting "
            "and they went home and did none of it. The eleven weeks are written on the wall of the "
            "bakehouse in chalk, one mark for each week, and the marks are still there and the town "
            "has not painted over them."
            ),
            (
            "What I would tell a young baker. Weigh everything and write the weights in a book, "
            "because the day will come when a customer says your loaf is short and the book is the "
            "only friend you will have. Bake the small loaf before the big one, so the poor get "
            "theirs while the oven is hot. Do not sell yesterday's bread as today's; make it into a "
            "pudding and sell the pudding, and people will buy it twice. And when the wheat is "
            "dear, say so out loud at the cross, because a baker who explains the price is a baker "
            "the town will protect, and a baker who hides it is a man the town will blame for the "
            "weather. A baker is trusted in proportion to how often he is seen weighing, so I weigh "
            "in the doorway where the market can watch, and I do not mind being watched at all."
            ),
        ],
    },
    "a3_coin_lands": {
        "title": "The Coin of Ten Lands",
        "author": "Moneyer Gildas of the Aurelspire mint",
        "pages": [
            (
            "A coin is three things at once: a weight of silver, a picture, and a promise, and the "
            "promise is the part that breaks first. The mint of Aurelspire strikes pennies at "
            "thirty-two to the ounce and the die is cut by hand and a die lasts about nine thousand "
            "strikes before the face goes soft and the letters run together. There are three dies "
            "in use at any time and each has a small mark under the bust, a cross, a star and a "
            "pellet, and a collector will pay a great deal for a penny with the pellet mark because "
            "the pellet die was used for one year only and the reason is a fire that took the die "
            "room. The die room is a stone room with one door and no window, and the door has two "
            "locks and one key is kept by the warden of the mint and the other by the crown's "
            "clerk."
            ),
            (
            "The silver comes from the ridge in bars of nine pounds and is cut and weighed and "
            "alloyed, and the alloy is the whole argument. A penny of pure silver is too soft to "
            "use; it wears flat in a purse in ten years. A penny of three parts silver and one of "
            "copper is hard and rings true and looks a little dull. A penny of two parts silver "
            "looks grey and the market knows it, and this mint struck such pennies for two years in "
            "the war and the city is still finding them and still refusing them, and the refusal is "
            "done with a look and not a word, which is worse. The war pennies are called greys and "
            "a merchant on the coast will take them at nine to the dozen, and the rate is a small "
            "cruelty that everyone understands."
            ),
            (
            "False coin is the moneyer's war and it is fought with a touchstone and a small pair of "
            "shears. A touchstone is black basalt and a mark of the coin is drawn across it and a "
            "drop of acid is put on the mark, and a good coin leaves a bright line and a bad one "
            "leaves a line that fades to green. The shears are for cutting a suspect coin in half, "
            "which is done in front of the man who offered it, and the look on his face when the "
            "cut shows a copper core is the reason moneyers are not invited to parties. We cut "
            "eleven coins last year and eight were false and the three that were good were paid for "
            "at full value out of my own purse, and the men who brought them were angry, and they "
            "were right to be. The acid is sour wine and the stone is basalt from the ridge, and "
            "the stone is worth nine marks and is carried in a leather bag like a jewel, which it "
            "is."
            ),
            (
            "The coin of other lands circulates here and must be taken by weight and not by face. "
            "The crown of Highspire is heavier than the crown of Aurelspire by a quarter of a grain "
            "and the difference is invisible and worth a fortune over a thousand coins. The pennies "
            "of the coast are struck thin and wide and are called plates, and three plates make two "
            "of ours, and the market will take them at that rate and the tax collector will not. "
            "The gold of the east comes in small squares stamped with a tree and is not a coin at "
            "all but a lump with a promise on it, and a jeweler will buy it and no tavern will take "
            "it, and a traveller should know that before he orders a meal he cannot pay for. A "
            "traveller should carry two purses, one with a day's money and one with the rest, and "
            "should never open the second in a room where he has been asked his business."
            ),
            (
            "If you find a coin in the road that looks too good, it is too good. A coin that is "
            "bright and sharp and has no wear is a coin that was made last week by a man in a shed, "
            "because a real coin of any age has been in a hundred purses and shows it. Take it to a "
            "moneyer and let him cut it. And if a man offers to change a silver mark for you at a "
            "rate that is better than the market, thank him and walk on, because the rate is his "
            "profit and the coin is your loss. The mint at Aurelspire has burned two sheds and "
            "hanged one man in forty years, and the man was very good at his trade, and that is "
            "exactly why he was hanged. The hanged man was named Hob and his shed is a stable now, "
            "and the stirrup in it is iron and the rest of him is a story that moneyers tell to "
            "apprentices on their first day."
            ),
        ],
    },
    "a3_quarry_rolls": {
        "title": "The Ironspine Quarry Rolls",
        "author": "Quarry-Master Brunn of the ridge",
        "pages": [
            (
            "The quarry on the ridge has been worked for one hundred and forty years and it will be "
            "worked when the cities are rubble, because the ridge is stone and stone does not care "
            "who is king. The face is fifty feet high at the north end and twelve at the south, and "
            "the stone is grey with a grain that runs level, which is why the blocks come out in "
            "flat beds and why the ridge stone is wanted for walls and not for carving. A block of "
            "eight feet by three by two weighs about three tons and needs six men and a cart with "
            "four wheels and a good horse, and the cart is the expensive part and the horse is the "
            "treasure. The gild of masons in Ironhaven takes every block we cut above the second "
            "grade, and the second grade goes to the roads, and the third grade is rubble and is "
            "sold by the cartload to farmers who want a wall that will not fall down in a wind. The "
            "quarry office is a hut with a slate roof and a book on a chain."
            ),
            (
            "The work is done by pick and wedge and no fire. A fire in a quarry is a way to crack "
            "granite and the ridge stone does not need cracking, and a fire on a face with men "
            "below is a way to kill somebody. So we cut a line of holes with a jumper bar, one man "
            "holding and one man striking, and the bar turns a quarter turn between blows, and a "
            "good pair will cut nine inches in an hour in the grey and six in the harder seam at "
            "the north end. Then the wedges go in, flat iron feathers and a key, and the key is "
            "struck until the stone talks. When the stone talks you stop and listen, and if the "
            "sound is dull you go home, because a dull sound is a crack running somewhere you "
            "cannot see."
            ),
            (
            "The men are paid by the block and not by the day, and a pair will make three blocks in "
            "a good week and one in a bad one, and the rate is ninepence a block for the second "
            "grade and fourteen for the first. A man who is hurt is paid half for six weeks out of "
            "the quarry fund, and the fund is a penny in the shilling of every block, and the fund "
            "has paid out eleven times in my time. Two of the eleven were killed. One was a fall "
            "from the second gallery, and his name was Tam and he had a wife and three children, "
            "and the fund paid her nine marks and the gild paid four, and it was not enough and it "
            "was what there was. The other was crushed by a block that rolled off a cart on the "
            "road, and that is not the quarry's fault and the fund paid anyway, because a man who "
            "has been in the quarry for nineteen years is a quarry man whether he is on the face or "
            "on the road. The fund's book lies open in the office."
            ),
            (
            "The contracts are simple and they are written twice. The mason buys the block at the "
            "pit head and pays half on the order and half on delivery, and the quarry carries the "
            "stone to the road and not to the city. If the block breaks on the cart, the quarry "
            "makes it good, and if it breaks on the mason's scaffold, the mason pays, and the "
            "difference between those two sentences has cost me more arguments than the price of "
            "the stone. The crown takes a royalty of a penny a block and sends a clerk once a "
            "quarter to count the beds, and the clerk counts the beds from the top gallery with a "
            "tally stick and never comes down, and I have often wondered what he thinks we do with "
            "the stone we do not report. The page is short and the hand that wrote it is not "
            "steady."
            ),
            (
            "The accident I remember is the winter the gallery went. It was the second gallery on "
            "the north face and it had been worked for forty years, and the props were old larch "
            "and one of them had been cut short by a man who wanted a beam for his own roof. Nine "
            "men were on the gallery and eight got out and the ninth was under it for two days and "
            "came out alive with a leg that never worked again. The inquest found no fault because "
            "the prop was not in the drawings, and the drawings are on the wall of the office and "
            "were made by a mason who has been dead for sixty years, and the prop was not in them "
            "because the prop was put in later by a man whose name nobody wrote down. We keep every "
            "prop now and we write every prop in a book, and the book is the only thing on this "
            "ridge that has ever saved a life."
            ),
        ],
    },
    "a3_market_rules": {
        "title": "Rules of the Market Cross",
        "author": "Market-Warden Ilse of Highspire",
        "pages": [
            (
            "The market is held on the first and third days of the week and it opens when the bell "
            "rings for the third hour and it closes when the bell rings for vespers, and between "
            "those two bells the market belongs to the town and not to the stalls. A stall is a "
            "space of eight feet by four and there are one hundred and twelve of them and they are "
            "let for a penny a market day, and the letting is done at the market house on the "
            "morning, first come first served, and a stall that is let and not used is let to the "
            "next person at the second bell. The best stalls are along the north side where the sun "
            "comes over the guildhall roof and the worst are by the drain, and the drain stalls are "
            "a penny too and no one has ever asked me to lower the price of a stall by the drain."
            ),
            (
            "A trader must stand at his own stall or send a person who can answer for the goods, "
            "and if he sends a child he must send a child who can count, because I will ask the "
            "price of two and a half pounds and I expect the answer without a pause. Goods must be "
            "set out where they can be seen and handled and not kept in a basket under the table, "
            "and a trader who keeps his wares hidden is either a thief or a fool and in either case "
            "I will look in the basket. Scales must be brought to the weighing house four times a "
            "year, and a trader who has not got the brass mark on his scale is not permitted to "
            "sell by weight, and the mark is a small stamp of a tower and it is put on the beam and "
            "not on the pan because the pan can be changed. A trader who has a complaint about a "
            "stall does not shout at the warden in the market; he comes to the market house after "
            "the bell and says it once and I write it down."
            ),
            (
            "There is no selling before the bell and no selling after it, and this rule is broken "
            "every market day by the fishwives and I have decided not to make a war of it. A fish "
            "is better sold at a quarter to the hour than thrown in the river, and the fishwives "
            "know that I know, and the arrangement is that they keep to the north end and do not "
            "shout the bell down. It works. It works because both sides would rather have a fish "
            "than an argument, and because the fishwives of Highspire are the most formidable body "
            "of people in this city and I have no wish to be the warden who tried to stop them "
            "selling a fish. The bell is rung by the same man who rings it for the church, and he "
            "is paid a penny a market day and is the most punctual person in Highspire."
            ),
            (
            "The fines are posted on the cross and I will copy them. Trading without a stall, "
            "twopence. Selling after the bell, a penny. Short measure, a silver mark and the goods. "
            "False weight on the scale, a silver mark and the scale broken. Selling a rotten fish, "
            "the fish and a penny, and the fish goes to the poorhouse if it is only a day old, "
            "which is a judgment I make with my nose. Abuse of a warden, two pennies, which is a "
            "low fine on purpose, because a warden who cannot be insulted is a warden who has not "
            "been doing his work. I have been fined twice under that rule myself, once by my own "
            "mother, who had a stall at the north end, and the clerk had a great deal of pleasure "
            "writing it down. The pillory and the stocks both stand at the south end of the cross, "
            "and the stocks have a stone base so that a man cannot be tipped out by his friends, "
            "which was tried twice in one winter."
            ),
            (
            "The stranger's rule is the oldest and the most important. A stranger who comes to this "
            "market with goods may sell on the same day as a townsman and at the same stall rent, "
            "and no one may charge him more because he is from out of the town, and no one may "
            "refuse him a stall because he does not know the mayor. This rule was made after a year "
            "of trouble with the wool men of the coast, and it cost the town a great deal to "
            "enforce, and the town is richer for it. A market that is open is a market that grows "
            "and a market that is closed is a market that has been kind to eleven families and has "
            "starved the rest. I have that written above my desk and I read it on the mornings when "
            "a townsman has come to complain about a stranger, and I read it out loud, and the "
            "townsman goes away and the stranger sells his goods. The wool men came back with nine "
            "carts and a letter and have come every year since."
            ),
        ],
    },
    "a3_wool_dye": {
        "title": "The Wool and Dye Book",
        "author": "Draper Ysolde of Verdant Gate",
        "pages": [
            (
            "Wool is bought by the tod, which is twenty-eight pounds, and sold by the cloth, which "
            "is a length of twenty-four yards and a width of two yards, and the difference between "
            "a tod and a cloth is five months of somebody's work. A fleece from the lowland sheep "
            "is soft and short and makes a good cloth for a shirt and a poor cloth for a cloak. A "
            "fleece from the hill sheep is long and coarse and hard wearing, and a cloak made of it "
            "will outlive the man who bought it and will be worn by his son and hated by his son. A "
            "draper who does not know his sheep is a draper who will be sold a mixed lot, and a "
            "mixed lot is the oldest trick in the trade because it cannot be seen until the cloth "
            "is woven and then it is everywhere."
            ),
            (
            "The cloth is woven on a loom of four heddles and the weaver is paid by the yard and "
            "the rate is twopence for plain and fourpence for twill, and a twill is the same wool "
            "with a different pattern and takes twice the time, which is the whole of the "
            "difference between a farmer and a merchant. I have eleven weavers and eight of them "
            "are women and the best of them is a woman called Bett who can do a herringbone that no "
            "one else in the gate can do and who will not teach it, and I have stopped asking, "
            "because a secret is a small thing to grant a person who makes you money. When Bett "
            "dies the herringbone dies with her and I have made my peace with that, and I have also "
            "made a drawing of it in the back of this book in case the drawing outlives the peace."
            ),
            (
            "The dyes are the cost that surprises people. Woad makes blue and needs a vat and a "
            "warm room and three weeks, and a blue cloth costs a shilling more than a white one and "
            "people will pay it, because blue does not show the dirt and a white cloak in a town is "
            "a boast and a burden. Madder makes red and comes from the south in bricks and a pound "
            "of madder to a pound of wool gives a good red and a half pound gives a pink that fades "
            "in the sun in one summer. Weld makes yellow and is cheap and is used with woad to make "
            "green, and the green of a poor draper is a yellow cloth dipped twice in a weak vat, "
            "and you can see it in the market and you should not buy it. A vat of woad smells like "
            "a stable and a bad one and the dye house is downwind of the town for a reason that "
            "everyone in the town agrees with."
            ),
            (
            "A cloth is finished by fulling and the fulling mill is at the ford and the fuller "
            "takes a tenth of the cloth, which is a great deal and is the custom and is not worth "
            "arguing about. Fulling beats the cloth in water with clay and the clay takes the "
            "grease out and the beating makes the fibres lock and the cloth shrinks by a fifth and "
            "comes out thick and soft and warm. A cloth that is not fulled will go through in a "
            "season at the elbow and the knee, and a customer does not blame the fuller, he blames "
            "the draper, and the draper has to stand in front of him and say nothing. So we full. "
            "We have always fulled. A draper in the next town tried to sell a cloth unfinished and "
            "he was a rich man for two years and is now a man with a cart."
            ),
            (
            "The trade is not what it was and I will say why. The roads are better than they were "
            "and that is good for the cities and bad for the small draper, because a man in a city "
            "can buy a cloth from three towns away for less than I can sell him one from my own "
            "loom. The answer is not to sell cheaper, because I cannot. The answer is to sell a "
            "cloth that the city cannot get, and the city cannot get a herringbone, and the city "
            "cannot get a green that holds its colour, and the city cannot get a cloak cut to a "
            "man's own back. That is my trade now and it is a smaller trade and a better one, and "
            "if a young draper reads this, learn the loom before the ledger, because a ledger "
            "cannot make a cloth and a cloth will always make a ledger."
            ),
        ],
    },
    "a3_drowned_debts": {
        "title": "Debts of the Drowned",
        "author": "Notary Cael of the Saltglass quay",
        "pages": [
            (
            "When a ship is lost, three things happen in the same week: the owners grieve, the "
            "creditors queue, and the crew's families come to the notary's office and stand in the "
            "rain because they do not know where else to stand. My business is the third of those "
            "and the second. A ship is a thing that can be owned in shares, eight or sixteen or "
            "thirty-two, and a share is a piece of paper that says a man owns a plank of a ship and "
            "is liable for a plank of her debts, and a plank is not a metaphor when the ship is at "
            "the bottom. The first thing I do after a loss is find the shares and write to every "
            "holder and tell them what they owe, and the letters are the worst part of the work "
            "because half of them are written to widows of the last holder. The office is one room "
            "over the chandlery and it smells of tar and ink, and the queue of widows on the stair "
            "is the reason I keep a bench there and a jug of water."
            ),
            (
            "Freight is paid on delivery and not on loading, and this is the rule that ruins small "
            "merchants. A merchant who loads a hundred marks of wool and loses the ship loses the "
            "wool and is owed nothing by the ship, because the freight was never earned. But the "
            "ship owes him the value of the cargo if the loss was by the fault of the master, and "
            "the fault of the master is the hardest thing in maritime law to prove, and it is "
            "proved by the crew, and the crew are either drowned or working for another ship by the "
            "time the case is heard. I have won four such cases in nineteen years and lost eleven, "
            "and the four were won because the mate lived and was angry. The mate who lived was a "
            "man called Orrin and he gave his evidence with his arm in a sling and did not once "
            "look at the owners."
            ),
            (
            "Salvage is the one part of this trade that men fight over with pleasure. A ship "
            "aground on the black rock is worth what a salvor can get off her, and the salvor is "
            "entitled to a third if he saves her, a quarter if he saves the cargo only, and nothing "
            "but his costs if he saves nothing. Those numbers are custom and not law, and the "
            "custom is argued at the quay and at the tavern and occasionally with a boat hook. The "
            "rule everyone agrees on is that a salvor may not refuse to save life to save cargo, "
            "and the rule is agreed on because a salvor named Toller refused once, in the year of "
            "the big storm, and eleven men drowned, and Toller left the coast and his name is still "
            "used as a curse by the fishermen of the point."
            ),
            (
            "Wreck is different from salvage and the difference is a corpse. A wreck is a ship that "
            "comes ashore with nothing living on her, and the right to a wreck belongs to the lord "
            "of the shore, which on this coast means the city of Saltglass, which sells the right "
            "to a contractor who pays four hundred marks a year for it. The contractor is entitled "
            "to the hull and the cargo and must pay the crown a tenth and must bury the dead at his "
            "own cost. This is a bad bargain in a good year and a very good bargain in a bad one, "
            "and the contractor in my time has been a decent man who keeps a cart and a priest on "
            "the shore and who has buried forty-one people and has never once been thanked by a "
            "family."
            ),
            (
            "The creditors queue in an order that is fixed and old and no one likes. First the "
            "crew's wages for the voyage, then the salvage, then the pilot and the harbour dues, "
            "then the crown, then the cargo owners, then the ship's own creditors, and last the men "
            "who lent money on the hull. A widow of a crew man is paid before a merchant of nine "
            "hundred marks, and every merchant in this city has argued against that order at some "
            "dinner and not one has ever argued it in front of a judge. If you lend money on a "
            "ship, write it down and take a share and do not take a promise, because a promise is a "
            "thing that sinks with the ship and a share is a thing that comes up again when the "
            "next ship is built, and both of those sentences are the whole of my trade. The judge "
            "who hears these cases sits at Saltglass twice a year and reads the file before him and "
            "asks two questions, and the two questions are always the same and are always the right "
            "ones."
            ),
        ],
    },
    "a4_cold_that_walks": {
        "title": "On the Cold That Walks",
        "author": "Surgeon Halden, Ironhaven field hospital",
        "pages": [
            (
            "The first case came in on a cart from the fen road with a blanket over its face, which "
            "is how most of my cases arrive. The driver said the man had been cold for three days "
            "and had not died of it, which I did not believe until I put my hand on his chest. He "
            "was cold the way a cellar wall is cold in August, cold that does not come from "
            "weather. His pulse was there. His breath was there. There was a wound on his forearm, "
            "a long shallow cut, and the cut had gone grey at the edges the way bread goes grey "
            "before the mould. He told me he had been fighting something in the mist and that it "
            "had not touched him, or so he thought, and that it had seemed to be wearing a coat. I "
            "write this down plainly because I want the reader to understand that the first thing a "
            "wraith takes from a man is his certainty about what happened. The grey spreads. This "
            "is the whole of what I know for certain and it took me nine patients to learn it."
            ),
            (
            "Measure the grey with a coin each morning. If it has spread less than the width of the "
            "coin, clean the cut with hot water and salt and pack it with linen and say nothing "
            "cheerful. If it has spread more than the coin, the man has perhaps a week and the week "
            "will be bad. The grey does not hurt, which is the cruelty of it. The flesh goes quiet, "
            "then it goes stiff, then it stops being flesh in any sense a surgeon can use. I have "
            "cut into grey flesh twice and both times it did not bleed and both times it smelled of "
            "wet stone. Do not let anyone tell you this is a poison. Poisons move with the blood. "
            "This moves against it, outward from the wound, as if the wound were a door and "
            "something were standing in it. Where they gather: the fen above Gloamfen village, the "
            "lower galleries of the Silent Crypt, and any battlefield that has been left uncleared "
            "for a season."
            ),
            (
            "They keep to the cold hours and they do not cross moving water, which is why the fen "
            "folk build their paths on stilts and why a man with a boat is safer than a man with a "
            "sword. They make a sound. I have heard it four times and I will describe it badly: a "
            "soft chiming, like a spoon drawn along a wet glass, always from the left. Everyone I "
            "have asked says from the left. I do not know why and I have stopped guessing. The "
            "sound comes before the wound by perhaps ten breaths, which is enough time to leave if "
            "you have kept your back to a road. Two men I trust have told me the chiming comes from "
            "the left even when they turn their heads, which suggests the sound is not in the air "
            "at all but in the bone. I record it and I do not explain it. The fen folk say a wraith "
            "will not follow you onto stilted boards, and I have watched that hold true twice, "
            "though whether the water frightens it or the height I cannot say."
            ),
            (
            "What kills them is iron, and iron is not enough. Fire passes through. Water they will "
            "not cross, but water will not end one. A blade of plain iron in the chest will hold "
            "one still for as long as you can keep the blade in it, and the moment you pull the "
            "blade out it resumes, so that the trick is not the strike but the standing. I knew a "
            "hunter named Cresse who tried the clever thing, which was to pin a wraith to a door "
            "with three iron nails and leave it, and she came back at dawn to find the door gone "
            "soft as paper and the nails on the ground and the cold in her own shoulder where she "
            "had leaned. She is alive. She does not go to the fen. The nameless dead are the ones "
            "who tried to fight fair. The only clean kill I have seen was in the Silent Crypt, done "
            "with a cold chisel and a mallet by a mason who did not know what he was fighting and "
            "simply kept striking the thing in the chest until the chiming stopped."
            ),
            (
            "Ignorance is not a plan and I do not recommend it, but I note the mason is alive and "
            "the two hunters who knew better are not. The church in Highspire will tell you the "
            "cold is a soul kept from its rest and that a name spoken over it will send it on. I "
            "have tried a name twice. Once nothing happened, and once the thing went thin and "
            "laughed. I have a grey mark on my left hand now, the width of a thumbnail, from the "
            "second winter. It has not spread in six years, which my colleague Vesh says proves "
            "nothing and which I say proves that salt and hot water and a dry house will hold the "
            "door shut for a long while, though not forever. So I keep the hand dry, I keep the "
            "fire in, and I write this so that the next surgeon does not have to learn the coin "
            "rule from nine patients. Measure the grey. Clean the cut. Leave the fen to the fen."
            ),
            (
            "And if you are the sort who must go anyway, take iron, take a lamp, and take a friend "
            "who will pull you out by the collar when the chiming starts, because you will not be "
            "able to decide it yourself. One more thing for the record. The cold does not cross "
            "salt and it does not cross a line of iron laid on a threshold, so every fen house has "
            "a bar of old iron over the door and no scholar has ever explained why and no fen "
            "household has ever taken theirs down. I have had mine up for nine years. It is a plain "
            "bar, a hand wide, cut from a cart axle, and it cost me two pennies and a morning with "
            "a hammer, and I would not sell it for the price of my whole practice."
            ),
        ],
    },
    "a4_dragon_anatomy": {
        "title": "The Dragon's Anatomy",
        "author": "Scholar Ovin of Aurelspire, sixth chair",
        "pages": [
            (
            "I have never measured the dragon and I want that said on the first page, because a "
            "book of anatomy that begins with a lie is worse than no book. What follows is gathered "
            "from six witnesses, four of them dead, and from a great deal of ash. The witnesses "
            "agree on the shape and disagree on the size, which is what you would expect: a thing "
            "seen once at night is remembered as twice its length and half its weight. The lowest "
            "honest figure I have is forty feet from jaw to tail tip. The highest is ninety. I have "
            "chosen to write forty and to put the ninety in a footnote, where the hopeful can find "
            "it. What the witnesses do agree on is worth more than their numbers. All six say the "
            "same thing about the eyes: that the dragon looked at them and not past them, and that "
            "the look was not hunger and not anger and not anything a man has a word for."
            ),
            (
            "Two of the six were soldiers who had been in three battles each, and both described "
            "the same flat attention. A beast that looks at you with attention is a beast with a "
            "mind, and a mind can be spoken to, which is the only hopeful sentence in this chapter. "
            "The ash is the part that can be measured, and I have measured it for eleven years. It "
            "falls from the peak in three grades. Coarse grey ash drifts down the east slope and "
            "settles on the roofs of Emberfall, and it is harmless, and the farmers plough it into "
            "the fields where it does some good. Fine white ash stays in the air for days and takes "
            "the breath out of the old and the young, and this is the grade that kills quietly. The "
            "third grade is the one the guards call glass, small hard beads the colour of a bruised "
            "plum, and it is found only within a half mile of the throne. Beads of that sort form "
            "when something burns hotter than a forge fire. That is not a guess."
            ),
            (
            "I have had them in my furnace and they did not soften. On the second heart. Every "
            "witness who has been close speaks of a movement under the left wing that is not the "
            "movement of breathing, and two of them use the word second, though neither could have "
            "read the other. The old Vhal survey notes a beast with two hearts in the ruined city, "
            "and the church of Highspire has held for two hundred years that a dragon keeps its "
            "soul in the lesser heart so that the greater may be spent on flight. I record this as "
            "a belief and not as an anatomy. What I will say is that a hunter who plans a single "
            "killing blow to the chest is planning against the ordinary arrangement of a body, and "
            "the ordinary arrangement has never been the dragon's habit. There is a related "
            "question I cannot settle."
            ),
            (
            "Every witness also speaks of a warmth in the chest and the throat before the fire, a "
            "warmth they feel in their own chest at some distance, and one of them, a baker from "
            "Emberfall, said it was like standing too near the oven door, that particular ache. If "
            "the beast heats before it burns, then a hunter would have warning, and ten breaths of "
            "warning is the whole difference between a burnt man and a man with a scar. I have "
            "written to the church at Highspire about the throat twice and they have not answered. "
            "The road to the throne is six thousand four hundred paces and it is not a road. It is "
            "a stair of black glass that begins above the tree line and it is warm underfoot at "
            "every hour of the day, warmer the higher you go, so that a man in good boots will feel "
            "the heat through the sole a mile before the gate. Ash lies on the stair in drifts and "
            "the drifts are deeper on the left, which tells you which way the wind comes off the "
            "peak."
            ),
            (
            "Water will not stay in a skin on that stair; it goes warm and then it goes flat and "
            "then it tastes of iron. I have sent three parties to the gate. Two turned back at the "
            "third mile for want of water and one turned back at the fifth for want of nerve, and I "
            "have their reports and their names and I do not think less of any of them. To whoever "
            "goes up next: carry more water than sense says, carry it in clay and not in leather, "
            "and rest in the lee of the drift on the right side of the stair where the wind is "
            "broken. Do not sleep on the stair. Do not take the beads home in a pocket. If the "
            "mountain is quiet, that is not peace, it is attention, and the difference has cost me "
            "two good students."
            ),
            (
            "And if you come back, come and find me, because I have six questions about the wing "
            "movement and I have run out of witnesses who can answer them, and I am not the man to "
            "climb six thousand paces to ask a dragon my questions politely. I will add one "
            "practical instruction and then I will stop. Take a chisel, a hammer and a nib of lead, "
            "and when you find a bead of the third grade that is still warm, cut a shallow mark "
            "into it and write down where you found it and how deep the drift was. In eleven years "
            "I have had only four such beads and every one of them came from a different floor of "
            "the stair. If the beads can be counted and placed, then the mountain has a shape, and "
            "a shape can be argued with. That is the whole of my scholarship and it is not much, "
            "but it is a rope laid down in the dark for the next man."
            ),
        ],
    },
    "a4_note_on_golems": {
        "title": "Notes on Making a Golem",
        "author": "Stonecutter Bethe, Ironspine Ridge",
        "pages": [
            (
            "I made my first golem for a miller at the foot of the ridge and it was a bad one. It "
            "was six feet of dressed granite with a clay core and a word cut into the core before "
            "the halves were closed, and it worked the wheel for eleven months before it walked "
            "into the millpond and stood there. The miller was angry until I explained that a golem "
            "that stops is cheap and a golem that keeps going is a widow. Every maker on this ridge "
            "has a story of the second kind and none of them tell it as a joke. The word in the "
            "core is a command and a command does not know when the work is done. It only knows the "
            "work. I have thought about that millpond a great deal. A golem has no eyes worth the "
            "name, only two flat stones set in the head to catch a shadow, and yet it went to the "
            "water in a straight line across the yard and through a gap in the fence that was not "
            "the shortest way and was the only gap a stone body could pass."
            ),
            (
            "So it had made a map of a sort. The guild says a golem cannot map, and the guild has "
            "never watched one at a fence. A thing that can find its way around a fence can find "
            "its way home, and a thing that finds its way home has an opinion about home. The core "
            "is clay, river clay, kneaded with ash and a spoon of the maker's blood, and I will not "
            "write which river. The word is cut with a bone tool and not with iron, because iron "
            "makes the clay fight the cut. Keep the word short. A word of one syllable will hold "
            "for years; a phrase will hold for a season and then the clay dries and the joints "
            "begin to argue. Mine are all one syllable and I have eleven of them standing in the "
            "yard and every one of them still answers."
            ),
            (
            "The word must be a verb. A noun core makes a thing that waits. A waiting golem is a "
            "stone in the road with a temper. Choose the verb carefully for a second reason: the "
            "golem takes the verb literally and it takes it always. I made one for a well digger "
            "with the word DIG, and it dug the well in nine days and then dug two more holes in the "
            "yard before we got the core out, and one of those holes is still there and the "
            "children of Rook's Rest use it as a cold store. The ridge smiths keep a list of safe "
            "words and the list is short: LIFT, TURN, CARRY, HOLD. Hold is the safest of the four, "
            "because a golem that holds a door will hold it forever and can be left holding it "
            "while you go and eat."
            ),
            (
            "They turn in three ways and all three are the maker's fault. First, the work ends and "
            "the golem does not, and it finds new work; the mill golem went to the pond because the "
            "water was turning and it had been made for turning. Second, the core dries and the "
            "word cracks, and a cracked word is not silence but babble, and babble in a body of "
            "granite is a very bad neighbor. Third, and worst, someone else speaks the word. Any "
            "mouth can wake a golem whose core word is known, which is why the guild charges twelve "
            "silver for a lock-word and why the millers grumble and pay. My lock-word is four "
            "syllables of my grandmother's village name and I will not write it here. In a fight, a "
            "golem is slow and it is not stupid, which surprises people. It will walk through a "
            "fence because a fence is cheaper to replace than a golem, and it will not walk into a "
            "fire, because fire was never part of its work."
            ),
            (
            "Look at the joints. The elbow and the knee are packed with clay and the clay is the "
            "only soft part of it, and a pick or a crowbar driven into the clay will make the limb "
            "drag. Do not aim at the head. The head is the thickest stone in the whole body because "
            "every fool who ever fought one aimed at the head. Aim at the hip. Break a hip and the "
            "thing must crawl, and a crawling golem can be walked away from, and walking away is "
            "the whole of the craft. The guild of makers here has one rule and it is a good rule, "
            "though I have broken it twice. Do not make a golem that can leave the yard. The second "
            "time I broke it was for a widow in Rook's Rest whose well had gone dry, and the thing "
            "I made walked to the well and drew water for nine days and then sat down in the yard "
            "and has not moved since, and the widow sweeps its shoulders every spring."
            ),
            (
            "The guild fined me eleven silver and I paid it smiling. There is a difference between "
            "a tool and a servant and the difference is whether anyone says thank you to it, and I "
            "would rather be fined for the second than praised for the first. One last note for the "
            "young makers who keep coming up the ridge to ask me for a core. I will not give you "
            "one, and it is not the guild fine I am afraid of. A core in the hands of someone who "
            "has not yet buried a bad golem is a stone in the hands of someone who has not yet been "
            "hit by one. Make your first three with a master standing behind you. Make your fourth "
            "alone, and let it be something small and dull and useful and slow. If you are lucky it "
            "will fail quietly in a yard. If you are unlucky it will work perfectly, and then you "
            "will understand what the rest of this book is about."
            ),
        ],
    },
    "a4_poisoners_book": {
        "title": "A Poisoner's Honest Book",
        "author": "Apothecary Senn of Saltglass, no other name given",
        "pages": [
            (
            "I sell poisons and I will not pretend otherwise, because the pretence is what makes "
            "the trade ugly. A man who bought nightshade from me last spring told the magistrate he "
            "thought it was a sleeping draught, and the magistrate believed him, and I lost a "
            "customer and gained a reputation for a fool. So: this book names the herbs, the doses, "
            "the signs, and the reasons people come to my door. I have kept the back room of the "
            "shop for nineteen years and I have sold to wives and husbands and guild collectors and "
            "one bishop, and I have refused four people and three of them were honest about their "
            "reasons, which tells you something about honest men and nothing good. The four "
            "refusals were these. A boy of fourteen who wanted it for a dog, and I gave him a "
            "whistle instead. A guild collector who wanted a quantity and would not say of what, "
            "and I told him to come back with a name and he did not."
            ),
            (
            "A woman who had been beaten for six years and had the bruises to show and wanted it "
            "for her husband, and I told her where the magistrate sat and she went. And a priest, "
            "who is the fourth, and I will not write what he wanted, because the bishop of "
            "Highspire reads books and I have a shop to keep. Nightshade, in the leaf, dried and "
            "crumbled into wine, three pinches for a grown man to sleep past dawn and five to sleep "
            "past everything. The signs are the mouth going dry and the pupils wide and a pulse "
            "that runs like a horse and then stops like one. Lead, boiled in vinegar to a syrup, "
            "slow, three months of it in a cup, and it takes a man's wits before it takes his life, "
            "which is why the courts see so much of it and the graves see so little."
            ),
            (
            "The saltglass crust, ground fine, is a purgative in one grain and a murder in twenty, "
            "and it is a murder that leaves no sign I have ever found except the salt taste in the "
            "mouth of the dead, and the dead do not complain about taste. Note the dose and note "
            "that a dose is a matter of the man. Three pinches of nightshade in wine will put a "
            "grown farmhand under for a night, and the same three pinches in a woman of sixty will "
            "stop her breathing before dawn, and no apothecary who writes otherwise has ever "
            "watched a patient go grey and then go quiet. I weigh my pinches. I ask the age of the "
            "drinker. And I have still been wrong once, and once is the number that follows a man "
            "through nineteen years of trade. The antidotes are mostly a comfort sold to the "
            "frightened. Charcoal, beaten to a paste in water, will bind a good deal of what is "
            "still in the stomach and it is the only thing in my shop I give away."
            ),
            (
            "Milk coats and does nothing else, though a frightened patient will swear it saved "
            "them. Emetics are a race and if the poison moves faster than the race you have made a "
            "mess and given the patient a second injury. There is no antidote for lead and anyone "
            "who sells you one is selling you powdered chalk and a story. Time is the only true "
            "antidote and it wants a strong heart and a quiet room, and both of those are more than "
            "I can bottle. There is one more thing that works and nobody wants to hear it: a great "
            "deal of water, then vomit, then more water, and a firm hand on the patient's forehead "
            "while they are sick. I have pulled two men back from a bad draught of the saltglass "
            "crust with nothing else, and I have lost one with all of it. If you are the sort who "
            "wants a rule, here is mine. Everything in the second hour belongs to the patient's "
            "body and not to you."
            ),
            (
            "Your work is the first hour and the third day, and if you have done the first hour "
            "properly the third day may arrive. The case of the judge of Highspire is the one they "
            "still ask about, so here it is. He was a large man with a bad stomach who took a tonic "
            "of my making every evening for his stomach, and his wife took a lover who worked in "
            "the vinegar trade. The tonic was gentian and honey and it did no harm. The vinegar in "
            "his salad did the harm, and it did it over four months, and when he died the physician "
            "wrote an ulcer and the wife wept and the lover bought a horse. Did I know? I knew "
            "something. I had sold no poison to that house and I have told myself that for eleven "
            "years and it is true and it is not the same as innocent, and any apothecary who cannot "
            "hold both those facts at once should sell cloth."
            ),
            (
            "My rule, for what it is worth to whoever reads a poisoner's book in a house full of "
            "books: poison is a door, not a blade. A blade is honest and stupid and can be answered "
            "in the moment. A door is opened in a room you are not standing in, and whatever comes "
            "through it does not care who you meant it for. I have seen a child take a cup meant "
            "for a father. I have seen a man poison his own well by mistake and sit on the rim of "
            "it for two days. I still sell. I am not proud and I am not sorry, and if you are "
            "reading this with a purpose in mind, put the book down and go and shout at the person "
            "instead, because a shouting match ends and a cup does not."
            ),
        ],
    },
    "a4_goblin_wars": {
        "title": "The Goblin Wars of the Ashen Steppe",
        "author": "Captain Ordwin, third banner, Highspire",
        "pages": [
            (
            "People who have never fought goblins write about them as vermin, and vermin is the "
            "wrong word for a creature that keeps a knife, a tally and a grudge. I have fought them "
            "for eleven seasons on the steppe and I will set down what I saw. A goblin band is "
            "between four and nine, never more, and the number matters because the ninth is always "
            "the quiet one who does not shout. Our sergeants call that one the keeper and the men "
            "call it something ruder. The keeper is the one who counts the dead afterwards and "
            "remembers which banner was there. Kill the keepers and the bands stop finding us. That "
            "is the whole of my strategy and it took nine years and four hundred men to learn. I "
            "have the tally bag of one keeper in my quarters and it holds two hundred and six "
            "teeth, and I have never counted them sober."
            ),
            (
            "A goblin knife is a bad knife and it is not the danger. The danger is the second "
            "goblin, and the third, and the way they will give ground in the middle to draw you "
            "out. In my first season I chased a band across a dry wash and lost nineteen men in a "
            "gully that had been prepared, with stakes at the bottom and a fire at the far end to "
            "make the smoke blow toward us. They had dug that gully in one night with their hands "
            "and a bone shovel. I have never seen a sapper company of any civilised army dig so "
            "quietly or so deep. After that I stopped chasing and started watching where the ground "
            "had been turned, and the war got duller and the men got older, which is what a captain "
            "wants. The gully is still there and the stakes are still there and the grass has not "
            "grown back over the turned earth."
            ),
            (
            "Their speech is not a language in the sense the scholars mean, and the scholars should "
            "come out here and say so themselves. It is perhaps two hundred words and a great deal "
            "of pointing, and the pointing is more exact than any word we have. A goblin can tell "
            "four of its fellows to go around the left of a barn, take the goats, and leave the "
            "door for the farmer, in the time it takes me to say go left. The church of Aurelspire "
            "holds that they have no souls, and the church has never had to bury a man who was "
            "killed by a plan, which is what I would say at the synod if the synod ever asked a "
            "soldier anything. I learned forty words of it myself in two seasons, mostly the words "
            "for bread, goat and wait, and I have never once used them to make peace."
            ),
            (
            "Tactics that work, in order of how much blood they cost. First, hold a line on high "
            "ground with a ditch in front, and let them come, because they will come and they will "
            "come at the ditch and not around it if you leave the middle of the line looking weak. "
            "Second, send two men wide with bows and have them shoot the keeper first, which wins a "
            "fight for the price of a quarrel. Third, and worst, if you have no high ground, put "
            "your back to water and make them come at you wet, and understand that some of your men "
            "will not be able to swim and will drown if the line breaks. I have done all three and "
            "I prefer the first and I have ordered the third twice. I have also learned that a line "
            "of men who are frightened will hold if they are told exactly when to step back, and "
            "will break if they are told to be brave."
            ),
            (
            "What I would tell a young officer. Do not burn the camps, because a burned camp means "
            "a new camp and a new camp is one you have not seen. Do not take prisoners, not because "
            "I like it but because the two I took in my fourth season were traded back to their "
            "band and the band learned my order of march from them. And do not believe the stories "
            "about goblin gold, because there is no goblin gold; what they hoard is teeth, and the "
            "teeth are worth nothing to us and everything to them, and I have seen a band go back "
            "into a burning gully for a bag of them. Take the bag and you have a weapon that costs "
            "no blood at all. There is no goblin king and no goblin banner, and any report that "
            "says otherwise is a report written by a man who wants a war to make sense."
            ),
        ],
    },
    "a4_mire_chorus": {
        "title": "What the Fen Sings",
        "author": "Ferryman Tol of Gloamfen, written for his children",
        "pages": [
            (
            "I have poled a boat through Gloamfen for thirty-one years and the water has never once "
            "frightened me. The sound is another matter. It starts as a hum below hearing, the way "
            "a wasp in a wall is felt before it is heard, and then it becomes a chord, and then it "
            "becomes a word that is almost your name. People who hear it the first time always say "
            "the same thing afterwards, which is that it was beautiful, and they always look "
            "embarrassed when they say it. I tell them the beauty is not the trap. The trap is that "
            "you stop poling to listen, and a boat that stops in the fen moves whether you pole it "
            "or not. The pole is the only honest instrument in the fen and it tells you the depth, "
            "the weed and the drift all at once."
            ),
            (
            "The chorus does not come from one throat. I have poled past the place where I heard it "
            "strongest and found nothing but reeds and a drowned cart, and I went back at noon with "
            "six men and a dog and the dog would not get in the boat. Whatever makes the sound is "
            "spread through the water and the reeds and perhaps the mud, and it speaks with all of "
            "that at once. My grandfather said the fen keeps a tally of everyone who ever drowned "
            "in it and sings that tally back at us. I do not know if that is true. I know that on "
            "the bad nights I can hear in the chord the voices of two men I pulled out too late, "
            "and I am not a man who invents things. The dog's name was Pella, she was a good dog, "
            "and she sat in the doorway of the boat shed for three days afterwards, watching the "
            "water."
            ),
            (
            "The rules of the fen, which every child in the village learns before they can read. "
            "Never pole alone. Never pole after the third bell. Keep a lamp lit and keep it low, "
            "because a high lamp makes a long shadow and the sound follows long shadows. If the "
            "chord starts, do not answer it, not with a word and not with a whistle, and do not say "
            "the name of anyone who is dead. If a man in the boat begins to hum along, put the pole "
            "in his hands and make him work, because a working man cannot hum and pole at the same "
            "time, and I have saved three that way and lost one who would not take the pole. A "
            "child who can recite these rules is allowed on the water and a child who cannot is "
            "not, and I have kept to that with my own children, including the one who swims well."
            ),
            (
            "The creature itself, when it comes, comes out of the water close to the boat and it is "
            "not large. Six feet, perhaps seven, with a flat face and no eyes that I could find and "
            "a mouth that keeps moving after the head is off. The village calls it the chorus "
            "because the sound is what you notice, but the thing in the water is only the mouth of "
            "it. It does not chase and it does not swim fast. It waits for the boat to stop, which "
            "is why the rules are what they are, and it will follow a drifting boat for a mile "
            "without touching it, singing, patient, until the drift takes you into the reeds and "
            "the reeds hold you. It has never once come into a boat, and I have wondered about that "
            "every year for thirty-one years, and I have no answer I would put in a book."
            ),
            (
            "How to kill one, if you must. Iron in the mouth and then get the head away from the "
            "water, because a head in the water will keep the song going and the song is the whole "
            "of the creature. Two men at the oars and one with the blade, and the one with the "
            "blade must not look at the face, which is the hardest order I have ever given and I "
            "have given it eleven times. Burn the head on dry ground. Then pole home by the stilted "
            "path and say nothing about it until morning, because the sound gets into a man's sleep "
            "and a man who talks about the fen at night will hear it again before dawn. The blade "
            "should be long and plain and not a knife, because you need reach more than edge, and "
            "the man holding it should be the one least afraid of the song."
            ),
        ],
    },
    "a4_gargoyle_roosts": {
        "title": "Roosts: A Study of Gargoyles",
        "author": "Cliffsman Harrow of the Ironspine Ridge",
        "pages": [
            (
            "A gargoyle is a stone that has decided to be a bird, or a bird that has decided to be "
            "a stone, and after twenty years of climbing I still cannot say which came first. I "
            "have watched a roost on the third ledge of the ridge for nine seasons. There are "
            "eleven of them, always eleven, and when one falls there are ten for a month and then "
            "eleven again, and I have never seen the eleventh arrive. The ridge folk say they are "
            "cut from the mountain and the mountain replaces what is taken, and I have no better "
            "answer than that, and I have looked at the ledge with a glass. The ledge faces the "
            "sunrise and the eleven sit with their backs to the ridge and their faces to the low "
            "country, which is where the sheep are."
            ),
            (
            "They hunt at dusk and they do not hunt far. A gargoyle will fly a mile and a half and "
            "no more, because stone is heavy and the wings are thin and a long flight costs them "
            "something I cannot measure. This is the fact that keeps shepherds alive. If you are "
            "more than two miles from a known roost at dusk, you are safe, and if you are under the "
            "ledge at dusk you are not. I have seen a ewe taken from forty feet below the roost by "
            "a gargoyle that dropped rather than flew, and it made no sound at all on the way down, "
            "and the ewe made one sound, and then there was the noise of a stone settling on a "
            "hillside, which is the worst sound in the world when you are alone. The guild pays "
            "four silver a season for a roost counted and witnessed, and I have claimed it every "
            "year for nine years and never once lied on the count."
            ),
            (
            "Their bodies are stone and stone is a poor material for a hunter, which is why they "
            "are patient and why they are stupid. A gargoyle cannot turn quickly in the air. It "
            "commits. Get behind it, or get under an overhang, or run at an angle and not straight "
            "away, and it will overshoot and must climb back, and the climb takes it nine or ten "
            "breaths. Nine breaths is enough to get a flock through a gate. The shepherds of "
            "Coldwater have a whistle for this that sounds like a hawk, and the sheep have learned "
            "it, which is either very clever or very sad depending on how you feel about sheep. The "
            "shepherds of Amberfield keep their flocks within a mile and a half of the village "
            "green, and the grass there is eaten to the root by the first of August."
            ),
            (
            "In a fight, a gargoyle is a wall that has opinions. Blades skitter and arrows are a "
            "waste unless you get the eye, which is a small target and the only soft part of the "
            "head. A maul will break a wing joint and a broken wing joint ends the fight because a "
            "gargoyle on the ground is a statue with a temper and can be walked around. The danger "
            "is the tail, which is longer than it looks and moves faster than the rest of it, and "
            "the danger is the second one, which will be sitting on a rock behind you pretending to "
            "be a rock, and will have been pretending since before you arrived. I have seen a "
            "gargoyle overshoot a running goat by twenty feet and strike a wall hard enough to "
            "bring down a lintel, and then sit in the rubble for a quarter of an hour before it "
            "climbed again."
            ),
            (
            "One thing more, for the climbers. The roost ledge is marked with a white stain that is "
            "not guano and not lime, and it smells of hot iron. I have touched it once with a "
            "gloved hand and the glove came away warm. The ridge smiths say the stain is what is "
            "left when a gargoyle is made and not what is left when one dies, and the guild in "
            "Ironhaven pays four silver for a scraping of it. I have sold them two and I have kept "
            "one, and the kept one has not cooled in five years, and it is in the box under the "
            "bench, and I do not open the box in winter because in winter it is warm enough to "
            "notice and that is a thing I would rather not notice. The maul men of Stonecross get "
            "nine silver a season for the work, and they earn it in one night a year and spend the "
            "rest being laughed at by people who have not been on the ledge."
            ),
        ],
    },
    "a4_sorcery_theory": {
        "title": "On Sorcery Without Masters",
        "author": "The hedge-sorcerer Vell of Fenwick",
        "pages": [
            (
            "Every book of magic I have been allowed to hold begins with a lineage, as if a craft "
            "were a family and a family were a proof. The tower at Aurelspire claims descent from "
            "the Vhal school. The college at Highspire claims the same descent through a different "
            "door. Both of them burn hedge-sorcerers, or would if they could find us, and the "
            "reason they cannot find us is that we do not have a tower to burn. I write this in a "
            "cottage in Fenwick with the door barred, and I write it not because I am brave but "
            "because three of my teachers died with everything they knew in their heads and nothing "
            "on paper, and that is a waste I will not add to. There is no tower in Fenwick and no "
            "college and no lineage, and there are four of us who can start a fire without flint, "
            "and every one of us learned from a book that had been hidden in a roof."
            ),
            (
            "Here is what magic is, in the only terms I trust. A spell is an agreement between a "
            "mind and a thing that has no mind, and the agreement is made of attention and "
            "repetition and a small amount of the caster's own heat. The words matter less than the "
            "tower would have you believe. What matters is that the words are the same words every "
            "time, spoken at the same speed, in the same order, and that the caster believes them "
            "without reservation. Belief is not faith. Belief is the absence of a question in the "
            "moment of speaking, and a man who has one question in him will get a spark and no "
            "fire, and a man with none will get fire and no control, and the second man is the "
            "reason villages have fire laws. The tower will tell you that the words are the spell. "
            "The tower is selling something."
            ),
            (
            "Fire is the easiest thing to start and the hardest to stop, and every hedge-sorcerer "
            "learns it first because it is the only spell that will feed you. Cold is harder. Light "
            "is a lie: it is not a thing you make, it is a thing you persuade the air to do, and "
            "the air forgets quickly, which is why a magelight gutters and why the tower's lanterns "
            "are always cheaper than they look. Wards are the most useful and the least understood. "
            "A ward is a repetition that has been given a place to stand, and it will hold a "
            "wraith, a goblin and a curious dog, and it will not hold a determined man with an axe, "
            "because a ward is a rule and a man can decide to break a rule. I have never seen a "
            "ward that survived its caster's death, and I have looked at eleven old wards in this "
            "village, and all eleven are cold."
            ),
            (
            "What sorcery cannot do, since the tower will not write this down. It cannot bring back "
            "the dead, and every story you have heard about a sorcerer who did is a story about "
            "something else wearing the face of the dead. It cannot make a man love you; the best "
            "it can do is dull his caution, and a man with dulled caution is not a lover, he is a "
            "hazard. It cannot tell you the future, though it can tell you what a thing is likely "
            "to do next if you give it enough of the thing to read. And it cannot be done tired. I "
            "have seen a hedge-sorcerer try a cold spell after two nights without sleep and he put "
            "his own hand out, and the hand is still cold eleven years later, and he is still my "
            "friend, and he still will not talk about it. That is the part the young ones never "
            "believe until they have tried it tired."
            ),
            (
            "So: find a word you can believe, say it the same way three hundred times in a place "
            "where nothing will catch fire, and write down every failure in a book with a lock. "
            "Keep the book dry. Do not show it to a priest and do not show it to a tower and do not "
            "show it to a student, because a student will copy it badly and a tower will copy it "
            "well. Teach one person at a time and teach them the failures first, since the "
            "successes teach themselves. And if you ever find a spell that works every time without "
            "cost, put it down and walk away, because in twenty years of this craft I have met "
            "exactly one thing that costs nothing, and it was not a spell. There is no spell that "
            "costs nothing. There is only a cost that will be paid by someone you have not met yet."
            ),
        ],
    },
    "a4_wolfman_at_door": {
        "title": "The Wolfman at the Door",
        "author": "Hunter Maud of Thornby, four winters of the watch",
        "pages": [
            (
            "A wolfman is not a wolf and it is not a man and the mistake people make is to think it "
            "is a wolf with a man's cunning. In four winters I have put down nine of them and I "
            "have learned that a wolf hunts to eat and a wolfman hunts to be seen doing it. It "
            "takes sheep from inside a pen and leaves the gate open. It walks a track the length of "
            "our lane and stops where the lamp reaches. Once it took a dog off the step of the "
            "smithy and left the bowl untouched beside the door. A man who thinks of it as a wolf "
            "will set snares. A man who thinks of it as a man will set a watch. You need the watch. "
            "The pen gate is still open in my memory and it will be open until I die, and I have "
            "told that story in eleven villages and every one of them asked about the gate first."
            ),
            (
            "They are made, not born, and I will say what I know and not what the church says. The "
            "two I have seen dead both carried a white scar across the palm, the same shape, a cut "
            "that had been kept open with something. The hedge-sorcerer Vell of Fenwick told me the "
            "scar is an agreement and the agreement is made in a wood at the dark of the moon and "
            "the man walks out of the wood on four legs and cannot say afterwards what he has done. "
            "I do not know if that is true. I know the scar was there on both and I know the third "
            "fellow with that scar, a tanner from Millbrook, put his own hand in the river in the "
            "spring, and the river took him, and the parish buried a man and not a beast. The "
            "tanner's name was Ollo. He had a wife and she still lives in Millbrook and she still "
            "says he drowned, and I do not argue with her."
            ),
            (
            "The watch. Two men, a lamp, a horn and a dog that will bark at a shape and not at the "
            "wind. Stand at the gate end of the lane and not the field end, because the field end "
            "has three ways out and the gate end has one. Keep the lamp low and behind you so the "
            "light goes out into the dark and not into your own eyes. The horn is for the village "
            "and not for the wolfman, and the sound of it will send the thing off nine times in "
            "ten, because it does not want to be seen as much as it wants to be fed. The tenth time "
            "it comes at you, and the tenth time is what the pole is for. Practise the pole in "
            "daylight until your hands know it, because in the dark your hands are all you have, "
            "and trust the dog over the lamp every time."
            ),
            (
            "The pole. Six feet of ash with a crossbar at the top, held at the shoulder, and a man "
            "behind it who has practised three seasons and not three evenings. A wolfman comes in "
            "low and it comes in straight, and it will take the crossbar in its jaws, and the bar "
            "is there to be taken. What kills it is not the pole, it is the second man with the "
            "hatchet who is standing at your shoulder and who has been told exactly one thing: the "
            "throat, now. I have done this with a man named Osk who is slow and steady and does not "
            "talk, and I would not do it with a clever man who wants to be brave. The hatchet man "
            "does not shout and does not step forward and does not look at the pole. He waits for "
            "the bar to be taken, and then he goes."
            ),
            (
            "What I would not do. I would not hunt one alone in the dark, and I have done it twice "
            "and I am not proud. I would not trust a story that says a wolfman cannot cross running "
            "water, because the one that took the smithy dog came over the brook at the ford and "
            "left prints in the mud on both banks. I would not shoot it with an arrow unless the "
            "arrow is in the heart, because they do not stop for pain and a wounded one comes back "
            "to the same lane for a month. And I would not, at any price, tell a child that the "
            "scar on a neighbour's palm is nothing, because it is something, and the village that "
            "pretends otherwise buries a tanner in the spring. Those two nights alone cost me a rib "
            "and a good coat, and I would sell them back for a fraction of what they cost."
            ),
        ],
    },
    "a4_spores_and_matango": {
        "title": "On Spores and the Walking Fungus",
        "author": "Gladesman Osric of the Thornwake",
        "pages": [
            (
            "The matango is the only creature in the Thornwake that I have never once felt sorry "
            "for, and I have felt sorry for a wolfman with a broken leg. It is a fungus that has "
            "learned to walk, six feet of pale stalk and a cap the colour of a bruised plum, and it "
            "moves in a rolling shuffle that looks drunk and covers ground faster than a tired man. "
            "What makes it a monster and not a curiosity is the cloud. It carries a fine white "
            "powder under the cap, and the powder comes off in a puff when it is struck, and the "
            "puff is what kills people, and the puff does not care who it was aimed at. I have cut "
            "four of them this season, and every one of the four put its powder into the air as it "
            "fell, and I was ready each time."
            ),
            (
            "The spores work slowly and that is the cruelty of it. A man breathes a little and "
            "feels fine and walks home and eats his supper and sleeps. On the second day his chest "
            "feels tight and he coughs a dry cough and thinks he has taken a chill in the damp. On "
            "the fourth day the cough brings up threads, fine as cobweb, and he is tired in a way "
            "that sleep does not touch. On the sixth or seventh day, if he has not been treated, "
            "the threads are in his lungs and the surgeon in Ironhaven can do nothing but keep the "
            "fire in and the window shut. I have carried two men to that surgeon. One walked out in "
            "three weeks. One did not. The surgeon's name is Halden, he keeps a book of these "
            "cases, and he will show it to anyone who asks politely."
            ),
            (
            "So: do not strike it in the cap. This is the whole of the craft and it took the "
            "gladesmen two generations to learn it. Strike the stalk below the cap and cut it "
            "upward, and then step back at once and to the side, because the cap falls and the fall "
            "makes the cloud. Better still, do not fight it at all. A matango is rooted to a patch "
            "of wet ground and it does not leave the patch, and if you have met one on the path the "
            "sensible thing is to walk around the patch and let the village know where it is. We "
            "mark the patches with a white rag on a stick and there are eleven rags out this "
            "season, which is more than I have ever seen. A rag on a stick costs nothing and saves "
            "a life, and I cannot think why we did not do it fifty years ago."
            ),
            (
            "A mask of wet cloth will stop perhaps half the powder and half is a great deal better "
            "than none. Vinegar in the cloth is better than water, and the reason is not known to "
            "me and I have stopped asking. Do not bring a matango into a house, do not put one in a "
            "cart, and do not let a curious boy poke one with a stick, which is how the son of the "
            "miller in Millbrook spent a fortnight in a dark room with a bowl of steam and a great "
            "deal of praying. Burn the body where it falls, on dry ground, downwind of nothing, and "
            "stay until it is ash, because a cap that is only singed will open in the night and put "
            "its powder into the air a second time. Vinegar is cheap, and the barrel in my shed has "
            "paid for itself many times over."
            ),
            (
            "There is a market for the caps and I will not pretend otherwise. The alchemists of "
            "Aurelspire pay nine silver for a whole cap brought in a sealed jar, and the powder is "
            "used in a purge that the physicians swear by and that I would not give to a dog. Three "
            "men in my village have taken that money. Two of them now cough in the wet weather. The "
            "third is a widow and she took the money for her son's apprenticeship and I have never "
            "said a word to her about it and I do not intend to. But if you are young and strong "
            "and the purse looks light, remember that the thing you are selling is the thing that "
            "is killing you, and the alchemist in the city will not be at your funeral. Nine silver "
            "is more than a gladesman earns in a month, and I understand why they take it. I still "
            "would not."
            ),
        ],
    },
    "a4_corsair_articles": {
        "title": "The Articles of the Saltfang",
        "author": "Taken down by a clerk of Saltglass from the crew's own reading",
        "pages": [
            (
            "The Saltfang are not lawless and that is the first thing a landsman gets wrong. They "
            "are tiresomely lawful. The articles are read aloud on the deck at the joining of a "
            "crew and every man puts his hand on the rail and says the words, and the words are "
            "eleven and they have not changed in forty years. I have heard them read twice, once as "
            "a prisoner and once as a clerk taking them down for the harbour office, and the second "
            "time I was surprised to find that I already knew most of them. A crew that keeps its "
            "articles is a crew you can trade with. A crew that has lost them is a boat full of "
            "frightened men with knives, and there is nothing worse on the water. The harbour "
            "office has a copy of these articles, and the navy has a copy, and neither has ever "
            "used them for anything."
            ),
            (
            "The eleven, as near as I could take them down. One: every man shares in the prize by "
            "his post and his post is written on the list. Two: no man strikes another aboard, and "
            "disputes go to the captain and the quartermaster together. Three: the lamp is kept by "
            "the man on watch and no man takes the lamp. Four: no fire below the deck. Five: a man "
            "wounded in the taking of a prize gets double share until he is well, and a man who "
            "loses a limb gets a full share for life. Six: no woman aboard. Seven: no man signs "
            "twice. Eight: the surgeon is paid before the captain. Nine: a man who hides a coin "
            "from the prize loses his whole share. Ten: the ship is left before the cargo. Eleven: "
            "the articles are read again at the turn of the season. The list is nailed inside the "
            "chest on the Saltfang, and the chest is opened at the joining of a crew."
            ),
            (
            "Number six is the one the songs leave out. I asked the quartermaster about it, a big "
            "quiet man from Kelphaven with a scar through one eyebrow, and he said it was not about "
            "superstition and not about decency, it was about a fight in a small space. He said a "
            "crew that has a woman aboard argues about her and a crew that argues does not sail "
            "well, and he said the rule costs them more good sailors than any storm, and he said it "
            "in a flat voice and looked at the rail. I have thought about that answer for nine "
            "years. It is a bad rule made by a man who had thought carefully, and the sea is full "
            "of those. I have not written his name, because he is still sailing and the harbour "
            "office reads what I write."
            ),
            (
            "The prize shares, since the harbour office asks every year and I keep telling them the "
            "same thing. A prize is valued by the quartermaster and the captain together and a "
            "tenth goes to the ship's chest before anything is shared, and the chest pays for the "
            "surgeon, the powder, the lamp oil and the widows. The widows are not in the articles. "
            "The widows are a habit, and the habit is why the Saltfang can put into Kelphaven for "
            "water when the Wreck Corsairs cannot. A crew that pays its widows is a crew that the "
            "harbour will lie for, and lying for a crew is worth more than a chest of coin when the "
            "navy comes asking. The widows are paid in the village and not in the city and the "
            "harbour knows it, and that small thing has kept a large boat afloat."
            ),
            (
            "What happens to a man who breaks the articles. He is put ashore at the next land, with "
            "a bottle of water and a knife, if the breach was small. If the breach was the hiding "
            "of a coin he is put ashore with nothing and his name is spoken to every crew on the "
            "coast, which is worse. If the breach was a killing aboard, the captain and the "
            "quartermaster hear it and the crew decides, and I have seen the crew decide, and I "
            "will not write what I saw. This is the part the city folk find hard to believe: the "
            "Saltfang are more careful of a man's life aboard than the navy is, because a dead "
            "sailor is a share unpaid and a ship that has to be sailed short. The navy would hang a "
            "man for less, and the harbour would look away."
            ),
        ],
    },
    "a4_black_iron_oath": {
        "title": "The Oath of Black Iron",
        "author": "An exiled knight of Morrow Keep, signing only as the Ninth",
        "pages": [
            (
            "I took the oath at nineteen in the chapel at Morrow Keep and I broke it at forty-one "
            "and I am writing this so that the breaking is on paper in my own words. The oath has "
            "four parts and I can still say all four without stopping. I will keep the road. I will "
            "keep the wall. I will keep the name. I will not be the last. The first three are what "
            "you would expect of any knight in any keep. The fourth is the one nobody outside the "
            "order understands, and the fourth is the reason the black knights are what they are, "
            "and the fourth is why I left. The chapel at Morrow Keep is cold and it has no window "
            "and the oath is said in the dark. There were six of us that night and I am the only "
            "one still breathing."
            ),
            (
            "I will not be the last means that the name must go on and the name is not a family. "
            "The order takes a man's family from him at the door and gives him the name of the "
            "order, and the name is carried by the armour, and the armour is carried by whoever can "
            "lift it. When a black knight dies the armour is taken from him and given to another "
            "and the new man takes the name and the dead man is buried under a stone with no name "
            "at all. I have worn a dead man's name for twenty-two years and I have never once been "
            "permitted to write down what his own name was, and I did know it, because I buried "
            "him. I have carried his name like a coin in a pocket for twenty-two years, and I will "
            "not write it here either."
            ),
            (
            "The wall is the second part and it is the honest part. A black knight holds a gate. "
            "Not a battle, not a charge, a gate, and he holds it until he is relieved or until he "
            "is dead, and the order does not consider the second a failure. There are nine gates in "
            "the east that have been held by the order for two hundred years and the men in the "
            "villages behind them do not know the order's name and sleep well. This is what I was "
            "good at. I have held a gate for four days on water and hard bread and I would do it "
            "again tomorrow, and when I say the order is rotten I do not mean the wall, I mean the "
            "fourth part. The gate at Ashford Cross is the one I held, and the lintel has a mark on "
            "it where my shoulder went."
            ),
            (
            "What the fourth part does to a man. It makes him careful of his own death in a way "
            "that is not courage and not cowardice and is worse than both. A knight who cannot be "
            "the last will not go first through a door. He will send a soldier and call it "
            "judgment. He will hold a gate for four days and then withdraw in good order when the "
            "gate could have been held a fifth, because the fifth day is the day he might be the "
            "last. I have done both of these things. I have sent men through doors and I have "
            "counted the reasons afterwards until the reasons sounded like reasons. They were not "
            "reasons. They were the fourth part of an oath, working on me quietly for twenty-two "
            "years. The reasons came easily, they came at night, and they were good reasons and "
            "they were lies."
            ),
            (
            "So I broke it and the order sent no one after me, which is its own kind of insult, or "
            "perhaps they have sent someone and I have not noticed. If a young knight reads this: "
            "the wall is worth your life and the name is not. Take the armour off before it takes "
            "you. Speak the dead man's name out loud in a room with a fire in it and let somebody "
            "hear you. And when you are old and the gate is behind you and the road is open, do not "
            "look back at the keep and count the years. Count the men you sent through doors and go "
            "and find their widows, and if you cannot find them, do the next best thing and hold a "
            "gate that nobody has asked you to hold. That is the whole of my counsel and it is "
            "worth what you paid for it. I am old, I have a fire, and I have an hour to spare for "
            "anyone who asks."
            ),
        ],
    },
    "a4_cinder_knight": {
        "title": "The Cinder Knight of Emberdeep",
        "author": "Forgehand Ilse, ninth gallery, Emberdeep",
        "pages": [
            (
            "There are eleven of them in the deep gallery and we know the number because we count "
            "them every morning the way other trades count stock. A cinder knight is a man who was "
            "burned inside his own armour and did not stop, and the shell of him is black iron with "
            "a red seam down the chest where the fire comes out. They do not speak and they do not "
            "run and they do not tire, and the worst thing about them is the walking. A man can "
            "fight a charge. No one knows what to do with a thing that simply keeps walking down a "
            "gallery at the pace of a tired ploughman, through the carts and the rubble and the "
            "men, until it reaches whatever it has decided to reach. The gallery has a name for "
            "each of them and the names are not respectful and I will not write them down."
            ),
            (
            "We learned the number eleven from the tally the old smiths kept cut into the doorpost "
            "of the lower forge, and the tally has been kept for ninety years, and in ninety years "
            "the number has been eleven or lower and never once higher, and this is the only "
            "comfort the gallery has. They do not breed and they do not make one another and no one "
            "has ever found a way to make a new one, though the guild has tried twice and both "
            "attempts ended in a fire that took the gallery and one attempt took a man. So we kill "
            "one when we can, and we count what is left, and the count goes eleven, ten, eleven "
            "again, and no one has ever seen the eleven arrive. The old smiths would not say what "
            "the two attempts cost beyond the fire and the man."
            ),
            (
            "The seam is the answer and it is a hard answer to take. A blade will skid off black "
            "iron and a hammer will ring it and hurt the arm that swings it. The red seam down the "
            "chest is not decorative and it is not armour; it is a door that the fire keeps open, "
            "and a spear driven into the seam and left there will make the thing stop and fold, "
            "slowly, over the shaft, like a man sitting down. I have seen it done twice. Both times "
            "the man who did it lost the hand that held the spear, because the fire comes out along "
            "the shaft the moment the seam is opened, and both times the gallery agreed the trade "
            "was fair, and I am not sure I agree and I have never said so out loud. The spear is "
            "six feet, ash and iron, and the ash matters, and I do not know why."
            ),
            (
            "Do not fight one in a gallery if you can fight it in a doorway. The deep galleries are "
            "wide enough for a cart and a half and a cinder knight will use all of it, and there is "
            "no ground to give. The doorways of the lower forge are narrow and a knight must come "
            "through side-on, and a side-on knight shows the seam to a man standing at the hinge "
            "and hides its own arm from him. We have killed two that way with a spear and a great "
            "deal of shouting and no burned hands, and both times we dragged the body into the ash "
            "pit and both times the body was still warm in the morning, and we do not talk about "
            "that part. The hinge side is the secret, and every forgehand on the ninth learns it in "
            "the first week or does not come back."
            ),
            (
            "What I would tell a new hand on the ninth gallery. Keep the water barrels full and "
            "keep them between you and the deep. Touch nothing black that is warm. If you hear the "
            "walking, do not run for the stairs, because the stairs are where everyone runs and the "
            "knight knows the stairs by now; go for the forge door and stand at the hinge and let "
            "it come to you side-on. And when it is done, put the spear down and let somebody else "
            "hold it, because the fire in the shaft will find your hand through the wood if you "
            "hold it too long, and I have seen it happen to a man who was only trying to be "
            "helpful. That is all I know after eleven years, and it has kept me alive and two of my "
            "friends are not, and I am not sure that is a recommendation."
            ),
        ],
    },
    "a4_stag_of_thornwake": {
        "title": "The Stag of Thornwake",
        "author": "Woodward Perrin, Thornwake Wood, warden of the green road",
        "pages": [
            (
            "The stag is not a monster and I will not have it called one in my wood. It is an old "
            "animal with an old grudge and it keeps to the deep thickets where the briar is as high "
            "as a man's chest, and it has killed nine people in my lifetime, and eight of the nine "
            "were in the thicket and had no business being there. The ninth was a charcoal burner "
            "who had cut briar for a season and had taken a young stag in a snare, and he knew "
            "exactly what he was doing. I have no pity for the nine and I have a great deal of "
            "respect, and the two are not the same thing. Nine names are cut on the doorpost of the "
            "wardens' hut and the ninth was cut last spring, and the briar takes the rest of us "
            "often enough."
            ),
            (
            "The antlers are the danger and the antlers are not what people think. A stag does not "
            "gore the way a bull does. It comes in low with its head turned and hooks upward, and "
            "the hook is meant to lift a wolf off its feet, and it will lift a man the same way and "
            "throw him into the briar. The briar is the second half of the killing. A man thrown "
            "into the thicket with a wound in his belly will be found three days later by the briar "
            "cutters, and the story in the village will be that the stag ate him, which is not "
            "true, and the truth is worse because the stag did not have to do anything at all after "
            "the throw. The village children are told the briar eats men and they believe it, and "
            "it keeps them on the road."
            ),
            (
            "The green road is the answer and the green road is a very old agreement. There is a "
            "path through the Thornwake that is cut twice a year and kept clear to the width of two "
            "carts, and the stag does not cross it. This is not superstition; I have kept a tally "
            "for nineteen years and the stag has never been seen on the road, not once, and the "
            "road is used by every woodward in the wood and the road has never been closed by the "
            "guild. Why the stag keeps off it I cannot say. The old wardens say the road is older "
            "than the stag and the stag knows it. I say the road is clear ground and the stag is a "
            "creature of cover, and both of those things can be true at once. The road is older "
            "than the guild, the guild knows it, and the guild has never said so."
            ),
            (
            "If you must go into the thicket. Go in from the east and not the west, because the "
            "wind comes off the ridge in the afternoon and the stag quarters into the wind and will "
            "hear you a hundred paces off from the west. Go in with two and not alone, and let the "
            "second man carry the long hook, which is a pole with a curve of iron at the end, and "
            "the hook is not for fighting but for pulling a man out of briar. Do not wear red. I do "
            "not know why and I have never tested it and I am not going to test it with a man's "
            "life. And come out before the light goes, because the stag is bolder at dusk than at "
            "any other hour and every woodward in this wood will tell you the same. Do not wear "
            "white either, for that matter."
            ),
            (
            "The one thing I will not do is hunt it. The guild has offered nine silver for the "
            "antlers and the guild has offered it three times and the third offer came with a man "
            "from Ironhaven who had a crossbow and a great deal of talk. The stag took the crossbow "
            "man in the thicket by the old charcoal hearth and left the crossbow on the path, "
            "unbroken, and I found it and I carried it back and I put it on the guild's table "
            "without a word. The green road is worth more than nine silver. If the guild wants the "
            "antlers they can cut their own road through the briar and I will come and watch, and I "
            "will bring a hook. The antlers are still in the thicket and the thicket is still where "
            "it was, and that is the end of my report to the guild."
            ),
        ],
    },
    "a4_saltbound": {
        "title": "Saltbound: The Reaver and the Deep",
        "author": "Pilot Cresse of the Saltglass Coast, harbour reader",
        "pages": [
            (
            "A tidebound reaver is a drowned corsair that has not agreed to be drowned, and the "
            "sahagin are what the sea makes when it has a great deal of time and no one to argue "
            "with. I have piloted for thirty years along this coast and I will set down what the "
            "water teaches, because the harbour office will not print it and the navy will not read "
            "it. The reaver comes up at the turn of the tide and it comes up where the water is "
            "shallow and broken, over the black rock south of the harbour, and it walks out of the "
            "surf with a cutlass and no hurry at all. It is not fast. What it is, is patient, and "
            "patience on a beach with one road off it is worse than speed. The tide table is the "
            "only book I have ever read twice."
            ),
            (
            "The sahagin are the other thing and they are not the same and the mistake of treating "
            "them alike has cost crews. A sahagin is a fish that has learned to use a spear and it "
            "lives in water and it must return to water, and it will not follow a man above the "
            "tide line for more than a hundred paces. A reaver has no such limit. I have seen a "
            "reaver walk a mile inland and stand in the road at the top of the harbour steps until "
            "the sun came up, and I have seen it turn and walk back into the sea at the first "
            "light, and I have no explanation for the last part and neither does the priest and "
            "neither did the old pilot who taught me. I have buried three pilots who were quicker "
            "than me and not one of them learned the tide."
            ),
            (
            "What works. Salt in the eyes, which sounds like a joke and is not, and which the salt "
            "gatherers use because they have nothing else. Iron in the throat and then get the head "
            "away from the water and keep it away, because a reaver's head in the surf will call "
            "the body back and I have watched a body stand up again on the third wave. Fire is "
            "useless and I wish the guild would stop selling lantern oil to frightened villages as "
            "if it were a weapon. And do not fight one on wet sand. Fight it above the tide line "
            "where the sand is dry and gives under a boot the same way for both of you. The "
            "difference between the two creatures is the whole reason the harbour keeps two kinds "
            "of lamp. I have carried a spear on that beach and I would rather have carried a lamp."
            ),
            (
            "The deep is the real thing and the reaver is only its doorman, and every pilot on this "
            "coast knows it and none of us will say it in the harbour office. There is a place off "
            "the black rock where the water does not follow the tide, and the salt gatherers will "
            "not go there and the fishing boats give it a wide berth and have done for longer than "
            "anyone can remember. Twice in my life I have seen something rise there that was not a "
            "reaver and not a boat and not a whale, and both times the sea went flat for a mile "
            "around it, and both times every man on my boat went silent without being told. I do "
            "not know what it is. I know the reavers come up after it, in the weeks after, in "
            "greater numbers. The salt gatherers work at the low tide and know more about reavers "
            "than the navy does, and they are paid less."
            ),
            (
            "So the rule for a young pilot is this. Learn the tide and not the moon, because the "
            "tide is what matters and the moon is only what the priests talk about. Keep the boat "
            "off the black rock at the turn. If a reaver comes up, put the boat between it and the "
            "harbour steps and give it something else to look at, because it will follow a moving "
            "thing before a still one. And if the sea goes flat, do not row for the shore and do "
            "not shout and do not ask the crew what they think. Put the tiller over, take the long "
            "way home, and say nothing to the harbour office, and if they press you say the wind "
            "was wrong, because the wind is always wrong somewhere and a pilot who tells the truth "
            "about the flat water does not get hired again. The salt gatherers will not go near the "
            "flat water and I would not take a boat there for the price of the boat."
            ),
        ],
    },
    "a4_wards_and_sigils": {
        "title": "A Working Book of Wards and Sigils",
        "author": "Ward-carver Edda of Stonecross",
        "pages": [
            (
            "A ward is not a prayer and it is not a picture and it does not care whether you are a "
            "good person. It is a rule given a place to stand, and it works because it is repeated "
            "exactly, and it fails because a man's hand shook on the seventh stroke. I have cut "
            "wards for forty-one years on door lintels, wells, granaries, boats and one coffin, and "
            "the whole of my craft is in the count and the order and the patience, and the rest of "
            "this book is the count and the order and the patience written down in case I fall off "
            "a roof. The board is oak or ash and never pine, and the chisel is a quarter inch and "
            "never a knife. If this book is found in a house with no carver in it, give it to a "
            "young one with steady hands."
            ),
            (
            "The count first. A ward needs an odd number of strokes and the number must be the same "
            "every time it is cut for the same purpose. A lintel takes nine strokes and a well "
            "takes seven and a granary takes five and a boat takes three, and I have seen a boat "
            "ward cut with four strokes by a man from Aurelspire who had a fine education, and the "
            "boat went down in the first autumn and took two men, and I am not saying the four "
            "strokes did it and I am saying I would not have cut four. That is a hard thing to "
            "write about a man who was polite and had a fine education. An even count makes a ward "
            "that holds and lets go and holds and lets go, and a thing that holds and lets go is "
            "worse than no ward at all, because it teaches people to trust a door."
            ),
            (
            "The order next. Every ward begins and ends at the same point, which is the point that "
            "faces the ground, and the ground point is cut first and closed last. Between them the "
            "strokes go in the direction of the sun and never against it. If your hand goes against "
            "the sun you stop, and you do not go back over the stroke to fix it, because going back "
            "is the one thing that ruins a cut ward beyond repair; you take the chisel out of the "
            "wood and start again on a new board. I have thrown away eleven boards this year and "
            "every one of them was cheaper than the apology I would have had to make. Boards are "
            "cheap and apologies are not, and the sun direction is the direction you face and not "
            "the direction the wall faces."
            ),
            (
            "What a ward will do and will not do, plainly. It will hold a wraith from a threshold "
            "and it will hold a goblin from a granary door and it will hold a matango's powder from "
            "a window, and it will not hold a determined man with an axe and it will not hold fire "
            "and it will not hold a promise. It works on a thing that cannot decide. That is the "
            "whole theory and I have never needed another. A man can decide to break a rule and a "
            "ward is a rule; a wraith has no deciding in it and a goblin will look at the same door "
            "every time and turn away. That is why a granary ward is worth the money and a gate "
            "ward is not. The granary cannot decide and the gate can, so cut the ward that fits the "
            "thing."
            ),
            (
            "How to learn it. Apprentice to a carver for four years and cut nothing but boards for "
            "the first two, and cut the same ward two hundred times on scrap until your hand does "
            "the count without your eye. Keep a book of your own failures and do not let anyone "
            "copy it. Charge what the work is worth and no more, because a cheap ward is a ward the "
            "village does not trust and a village that does not trust the door will leave it open. "
            "And when you are old and a young carver comes to you with a neat little board and a "
            "clever new count, look at it properly and cut it once yourself before you say no, "
            "because I have been wrong about a clever count twice in forty-one years, and both "
            "times the young carver was right and I was the one who had to go and apologise to a "
            "granary."
            ),
        ],
    },
    "a5_kings_road": {
        "title": "The King's Road, Measured",
        "author": "Halden Pike, journeyman surveyor",
        "pages": [
            (
            "I walked the King's Road from Oakhaven to the Aurelspire gate with a knotted rope and "
            "a counting stick, and this is the plain record of it. The road begins at the old stump "
            "where the carts turn, not at the square, and any guide who says otherwise has never "
            "pushed a barrow. From the stump to the first waystone is nine hundred paces. The stone "
            "is grey, waist high, and split down the middle by frost, and somebody has carved a "
            "fish on it that no one can explain. The road is dry here even after rain, which is "
            "worth knowing, because the field to the north is not. Keep to the crown of the road "
            "and your boots will thank you before Millbrook. The stump is oak and it is four feet "
            "across and the carts turn at it because the ford below it is the only crossing the "
            "wool wagons can use without a toll, and the wool wagons have been turning there since "
            "before there was a road at all."
            ),
            (
            "From the first waystone to Millbrook is two thousand and eighty paces, a little more "
            "than two miles, and the road runs downhill the whole way. There is a gate at the "
            "village end that is open by day and barred at dusk, and the gatekeeper will ask where "
            "you are bound. Say Aurelspire plainly; a long answer makes him suspicious. Past "
            "Millbrook the road forks at the three elms. Take the left fork. The right fork is "
            "shorter by four hundred paces and ends in a flooded quarry, and the men of Thornby "
            "have stopped putting up signs because travelers keep taking it anyway. The left fork "
            "crosses the Thornby bridge, which is stone and sound, and charges no toll. The mill "
            "race runs beside the road for a quarter mile and the water wheel throws a spray across "
            "the stones when the wheel is working, and on a cold morning the spray freezes and the "
            "road goes like glass."
            ),
            (
            "The long rise to Hollowmere is the hard part of the road and the part every guide "
            "skips. It is six miles of slow climb with no shade, and the wind comes from the east "
            "at your face the whole way. There is a spring a mile before the crest, on the right, "
            "under a shelf of rock, and the water is cold and clean. Fill every skin there. From "
            "the crest you can see the towers of Hollowmere on a clear day, and on a misty day you "
            "can see nothing at all, which is when the robbers work. Two wardens ride this stretch "
            "in summer and one in winter, and they are not paid enough to chase anyone across a "
            "field. The wardens keep a hut on the crest with a stone chimney and no window, and "
            "they will give you hot water for nothing and a place by the fire for a penny, and they "
            "will not talk, which after a long climb is a kindness."
            ),
            (
            "Dunmoor is the only place on the road where you must pay to pass, and the ford is the "
            "reason. The ford is wide, shallow in July and chest deep in April, and the moor men "
            "keep a plank causeway across it that they mend every spring. The charge is two copper "
            "for a person, four for a cart, and a penny for a goat, and they will argue about the "
            "goat. Do not cross the ford after dark. The causeway planks shift, and the water below "
            "is colder than it looks and full of reeds that hold a boot fast. Take the ferry at the "
            "mill instead if the ferryman is sober, and he usually is. The moor men say the ford "
            "was a stone bridge once and that the bridge is still down there under the gravel, and "
            "the expensive thing about the ford is not the toll, it is the price of a new axle on "
            "the far side."
            ),
            (
            "The last stretch to the Aurelspire gate is eleven miles of good stone road with a "
            "milestone every mile, and the milestones count down to the city, which is a comfort. "
            "At the gate you will be asked for your name, your trade and your business, and the "
            "guard writes all three in a book. The toll is one silver for a person on foot and "
            "three for a horse, and there is no toll for a rogue carrying a guild token, which is "
            "the only good thing the guild ever did for travelers. Inside the wall the inns on the "
            "first street are dear and the inns on the third street are honest. Now you know the "
            "road. The inns on the third street are cheaper by half and they ask for your name at "
            "the door instead of your purse, and the food is plain and hot, and the beds are straw "
            "and the fleas are the same fleas you have met before."
            ),
        ],
    },
    "a5_three_cups": {
        "title": "The Sign of the Three Cups",
        "author": "Bess Oakhollow, innkeeper of Millbrook",
        "pages": [
            (
            "The Three Cups has kept a book of its guests since my grandmother's day, and this is a "
            "fair copy of the interesting parts. A bed is four copper, a bed with a door is six, "
            "and a bed with a door and a fire is nine. Supper is two copper and it is what is in "
            "the pot, and if you ask what is in the pot I will tell you, but do not then ask for "
            "something else. The stable is a penny a night and the boy is honest, which is why the "
            "stable costs a penny and not a halfpenny. We do not keep a dog. The dog on the step "
            "belongs to the miller and he will not move for you. The pot is on the hook from the "
            "sixth hour and it comes off at the ninth, and what is in it is mutton or bacon or "
            "both, with barley and a root, and a bowl is a bowl and there is no second helping "
            "before the first is finished."
            ),
            (
            "Travelers ask me the same four questions, so here are the four answers. Yes, the road "
            "north is safe by day. No, do not take the right fork at the elms, it goes to a quarry "
            "and the quarry is full of water. Yes, the wardens ride in summer. No, I will not wake "
            "you before dawn unless you pay for the early call, which is a penny, because I have "
            "been shouted at by too many men who asked to be woken and then did not want to be. The "
            "room at the top of the stairs is the warmest and the loudest. The room at the back is "
            "the quietest and the coldest. Choose with your ears, not your eyes. The stable boy is "
            "my sister's son and he sleeps in the loft and he will brush your horse for a halfpenny "
            "and steal nothing, and if a saddle goes missing in this yard it went missing before "
            "you arrived, which is a thing I have proved twice with a lamp and a length of rope."
            ),
            (
            "A word on the guests, since a house is made of them. The wool merchants come in the "
            "last week of the month and they drink and they sing and they pay. The drovers come in "
            "the first week and they smell of the road and they pay badly. The guild men come "
            "whenever they like and they ask for the best room and then complain about the price of "
            "the best room. And once a season a rogue comes through with a blade and a torn cloak "
            "and no money, and eats standing up, and leaves before the fire is out. My grandmother "
            "said a house is judged by how it treats the fourth kind. We feed them. The wool "
            "merchants sing the same three songs and they are not good songs, but they are loud and "
            "the house is warm and the night passes faster for it, and in the morning they are "
            "quiet and grey and they tip the girl and not the house."
            ),
            (
            "The cellars are older than the house. There is a stone arch down there that my father "
            "bricked up and my mother unbricked twice, and the argument about it lasted longer than "
            "either of them. The arch leads to a stair, and the stair leads to a passage, and the "
            "passage goes toward the mill and stops in a wall of good cut stone that is not the "
            "mill's wall and not ours. I keep the ale in front of it. If you are the sort of guest "
            "who pokes at bricks, do it sober, and put them back, because the draught from that "
            "passage will take the roof off in a hard winter and I have no money for a roof. There "
            "is a well in the yard, not a pump, and the rope is sound and the water is sweet enough "
            "for ale and too hard for tea, and in a dry summer the well is the reason this house is "
            "still standing and the mill across the road is not."
            ),
            (
            "One last thing, and then the book goes back under the counter. Do not pay me in "
            "foreign coin. I will take it, because I am not a fool, but I will weigh it and I will "
            "give you a poor rate and you will feel cheated and I will feel tired. The coin of the "
            "eight cities is good everywhere between the mountains and the coast. The coin of the "
            "far east is not, and I cannot spend it, and the smith cannot spend it, and the only "
            "person who will take it is the man who comes through in the autumn with a cart of "
            "strange goods and no name. Ask yourself why he takes it. The foreign coin I will take "
            "and weigh on the brass scales behind the bar, and the rate is what I say it is, and "
            "the man in the autumn cart takes it at a rate of his own, and neither of us will "
            "explain the difference to your satisfaction."
            ),
        ],
    },
    "a5_pilot_notes": {
        "title": "Pilot's Notes for the Saltglass Coast",
        "author": "Old Rennick, harbour pilot",
        "pages": [
            (
            "Forty years I have brought ships into this harbour, and every captain who drowned did "
            "it by trusting the chart instead of the water. The approach from the north is safe in "
            "any wind but a northeaster, and in a northeaster it is not safe at all. Keep the black "
            "rock off your port bow and the white spire off your starboard and you will find the "
            "channel. The channel is deep at the mouth, shoals in the middle, and deep again at the "
            "quay, which is the opposite of what a stranger expects, and the shoal in the middle "
            "has taken nine hulls that I know of. The black rock is called the Widow and the white "
            "spire is the chapel on the point, and between them the channel is a hundred and ten "
            "paces at low water and twice that at high, and a good helmsman keeps to the middle and "
            "lets the tide do the arguing."
            ),
            (
            "The tide here runs six hours in and six hours out and there is no slack worth the "
            "name. A ship that waits for slack waits forever. Come in on the flood with the wind "
            "behind you and you will have water under the keel and a fair push to the quay. Go out "
            "on the ebb and you will be past the black rock before the sun is over the ridge. Do "
            "not attempt the bar at half tide in a south wind. The swell stands up on the bar like "
            "a wall and I have watched a good ship break her back on it in four minutes while the "
            "whole town stood on the pier and watched and could do nothing. The bar is sand over "
            "clay and the sand moves with every storm, and the harbour office has a chart of the "
            "bar that is redrawn each spring and is wrong by midsummer, which is why I sound the "
            "channel myself twice a season with a line and a lead."
            ),
            (
            "The lamps. There are four on the north pier and eleven round the harbour and they are "
            "lit by the harbour office and not by the town, and the office is not generous. In "
            "winter the lamps burn until the last boat is in. In summer they are lit late and I "
            "have argued about it every year for thirty years. If you are coming in dark, send a "
            "boy ahead with a lantern and a coin for the lamp man, and your lamp will be lit and so "
            "will the pier. That is how business is done here. Nobody will write it in the "
            "ordinance but everybody knows it. The lamp man is called Tobias and he is deaf on the "
            "left and he keeps the oil in a shed behind the chapel, and a coin in his hand at dusk "
            "is worth three in the office at noon, and the office knows it and looks the other way."
            ),
            (
            "The corsairs are three crews and they do not share. The Wreck Corsairs work the "
            "northern reefs and want hulls and cargo; they are the ones who will parley, and a "
            "parley costs a tenth of the cargo and your word that you will not fight. The Saltfang "
            "work the southern channel and want coin and will take a ship if the coin is light. The "
            "third crew has no name and I will not describe their sail, because a captain who "
            "thinks he has seen them and has not will run his ship onto the bar to get away from a "
            "fishing boat. Keep a lamp burning on the north pier and keep your crew awake. A parley "
            "with the Wreck Corsairs is held on the sand spit at the north end and they send two "
            "men and you send two men and nobody carries a blade longer than a knife, and the tenth "
            "is counted off the manifest before anything is unloaded."
            ),
            (
            "On cargo and coin: salt goes out, glass comes in, and both are heavier than they look. "
            "A ship that takes salt to the southern ports and returns with glass will make money in "
            "a good year and lose it in a bad one, and the difference is the weather and not the "
            "merchant's cleverness, whatever he tells you in the tavern. Water is the thing that "
            "kills crews, not storms. Fill at the harbour spring, not the town well, because the "
            "town well is brackish in the autumn. And if a man offers you a barrel of water cheap "
            "at the quay, open it and smell it before you pay, because the last captain who did not "
            "is still remembered here, and not kindly. The glass comes from the inland works and it "
            "is packed in straw in boxes the size of a chest, and a box that has been dropped is a "
            "box that rattles, and a merchant who buys a rattling box in this harbour has bought "
            "himself a lesson."
            ),
        ],
    },
    "a5_skyfire_seven_days": {
        "title": "Seven Days Up Skyfire",
        "author": "Edda Varr, climber of the ridge",
        "pages": [
            (
            "Day one begins at the last shepherd's hut on the ridge path, three hours above the "
            "tree line, where the old woman will sell you hard bread and a bundle of dry wood and "
            "tell you not to go. She is right and you will go anyway. Carry water for two days from "
            "the hut. There is meltwater above, but it runs under the snow in the morning and it is "
            "a gamble. The path is marked with cairns to the first shoulder and then it is marked "
            "with nothing at all. Rope up at the third cairn. Not because the ground needs it yet, "
            "but because the habit needs to start before the ground asks. The old woman's name is "
            "Hesk and she has sold bread to every party that has gone up that path for thirty "
            "years, and she keeps a tally of the ones who came back, and the tally is short and she "
            "does not show it unless you ask."
            ),
            (
            "Day two is the long traverse under the black wall, and it is dull and it is dangerous "
            "in a dull way. The path is a ledge the width of a cart and the drop is a thousand feet "
            "and the wind comes over the wall in gusts with no warning. Do not stop on the ledge to "
            "rest. Rest where the ledge widens, which is twice, and mark the second place in your "
            "mind because you will want it on the way down in worse weather. The stone here is "
            "slate and it flakes. Test every hold before you weight it and never trust a handhold "
            "that another climber has chalked, because chalk means a hold that someone was afraid "
            "of. At the third cairn the ledge narrows to the width of a door and there is a drop on "
            "the right that has no bottom worth describing, and this is where a rope stops being a "
            "nuisance and becomes the difference between a story and a stone with a name on it."
            ),
            (
            "Day three you camp at the shelf and you should camp early. The shelf is flat, dry and "
            "out of the wind, and above it the mountain changes: the rock turns from black to grey "
            "and the grey rock is rotten and rings hollow when you strike it. Men have died here "
            "thinking a hollow ring meant a good hold. It means a loose one. Cross the grey band in "
            "the morning when the frost still holds the stones together. By midday the sun loosens "
            "them and they come down without warning, small ones first and then the big ones, and a "
            "helmet does not help against a stone the size of a chest. The widening is marked with "
            "a broken cairn and a flat stone you can sit on, and the wind there comes in bursts "
            "from the left, and the trick is to sit with your back to the wall and your knees up "
            "and to keep your hands inside your sleeves."
            ),
            (
            "Day four to day five is the chimney, and the chimney is the reason most parties turn "
            "back, which is no shame. It is a crack in the face wide enough for a man's shoulders "
            "and it goes up for six hundred feet in two pitches and a squeeze. There is ice in it "
            "until midsummer. Take the left branch where it splits; the right branch ends in a roof "
            "of rock that looks like a hand. Above the chimney there is a ledge with a view of the "
            "whole eastern ridge and the sea beyond it, and every climber who has stood there has "
            "said the same foolish thing, which is that it was worth it. It was. The black wall "
            "above the traverse is where the sun never lands before noon, and the snow lies in it "
            "until midsummer, and the snow hides the loose stone, and a party that crosses it in "
            "the afternoon is a party that is crossing it blind."
            ),
            (
            "Day six and seven are the summit and the descent, and the descent is where the "
            "mountain collects its debts. Go down the way you came, not by the north face, whatever "
            "the old charts say; the north face route fell away in a winter that nobody now "
            "remembers and the charts were never corrected. Rope down the chimney rather than "
            "climbing down it. On the grey band, move one at a time and keep the rope tight, and if "
            "the weather turns, sit still and be cold rather than be quick. The mountain has no "
            "interest in you. That is not a comfort. It is the whole of the lesson, and you paid "
            "seven days for it. From the ledge above the chimney you can see the whole eastern "
            "ridge and the sea beyond it, and on a clear day the towers of Saltglass, and every "
            "climber who has stood there has sat down and said nothing for a moment, which is the "
            "closest thing to prayer this mountain gets."
            ),
        ],
    },
    "a5_fen_road": {
        "title": "The Fen Road: A Crossing Guide",
        "author": "Tamm the drover, who has lost three carts",
        "pages": [
            (
            "The fen road is not a road. It is a line of planks with an opinion, and the opinion "
            "changes with the water. It starts at the last gate of Fenwick where the sheep pens end "
            "and the ground goes soft, and it runs three miles to the island of dry ground the fen "
            "men call the Hump. Count your planks from the gate. There are four hundred and "
            "sixty-two when the water is low, and the fen men take up eleven of them in the spring "
            "and put them back in June, and nobody tells the map makers, which is why the maps are "
            "wrong every summer. The gate at Fenwick is a hurdle and not a gate and the sheep pens "
            "beside it are the last dry ground, and the fen men charge a penny at the gate for the "
            "use of the planks and call it a mending penny and it is not mended as often as it is "
            "collected."
            ),
            (
            "Cross in the morning. This is not superstition. The fen breathes at dawn and the mist "
            "lies flat and low, and by noon the mist has gone up into the sky and the wind with it, "
            "and a plank that was steady at eight o'clock will be floating at two. Walk with a "
            "pole, and put the pole down ahead of you, not beside you. If the pole goes in more "
            "than a forearm's length without a bottom, the plank is adrift and you must go back to "
            "the last one and take the other branch. There is almost always another branch. The fen "
            "is generous that way and stingy in every other. The branch is a Y and the left arm is "
            "older and the right arm is drier, and the fen men take the left arm in spring and the "
            "right arm in autumn, and both arms end at the same island, which is why nobody has "
            "ever bothered to mark them."
            ),
            (
            "The Hump is the only dry ground between Fenwick and the far shore, and it holds a "
            "stone hut that the fen men keep for travelers, with a fire stone in the middle and no "
            "door, because a door would be stolen. Sleep there if you must and sleep light. The "
            "water rises at night and the Hump loses a yard of edge on a wet night. What you do not "
            "do under any circumstance is take the short line south of the Hump in the dark. The "
            "short line saves eight hundred paces and costs men every year, and the fen men will "
            "not go and look for them until the water drops. The hut on the Hump has a stack of dry "
            "wood under a hide and a rule chalked on the wall that says replace what you burn, and "
            "the rule has held for forty years because the fen is a small place and a man who "
            "breaks it is known before he is dry."
            ),
            (
            "The will-o-lights are a fire in a jar. I have said this in three villages and been "
            "called a liar in all three, so I will say it here and let the book be the fool. A fen "
            "man with a lantern and a jar of oil can set a light on a pole at the end of a false "
            "branch and walk away, and the light will sit there all night and look like a house. If "
            "a light does not move, it is not a person. If a light does move, follow it only if you "
            "can see the lantern and the hand holding it. The fen men do not rob travelers. Other "
            "people rob travelers and pay the fen men to look away. The false light is set on a "
            "pole in a jar of oil with a wick and a stone lid and it will burn for nine hours, and "
            "the fen men sell the jars in Fenwick market for a penny and will not say what they are "
            "for, and the buyers are not fen men."
            ),
            (
            "On the far shore the planks end at a toll stone and a man with a boat hook, and he "
            "charges a penny a head to step off the fen, which is robbery and is also the custom. "
            "Pay it and be civil. If you are crossing with a cart, take the middle line, which is "
            "wider and older, and expect to unload twice at the two bad spots, the one with the "
            "leaning post and the one where the planks run at an angle. If your horse will not "
            "cross, do not force it. A frightened horse in a fen will kill itself and you and the "
            "cart, and there is a paddock at Fenwick where it can wait for a week for two copper. "
            "The toll man on the far shore is called Hob and he has one eye and a boat hook and a "
            "stool, and he will tell you the state of the road to the city and he will be right, "
            "and he will not remember your face and will charge you again on the way back."
            ),
        ],
    },
    "a5_ironspine_survey": {
        "title": "Survey of Ironspine Ridge",
        "author": "Oona Dray, guild surveyor",
        "pages": [
            (
            "The ridge runs northeast for sixty miles and it is the wall of the eastern world, "
            "which is a poetic way of saying that nothing crosses it in winter. The survey party "
            "walked it in the dry season with a chain and a level and a boy who carried the stakes, "
            "and this is what we found. The ridge has three passes that a cart can use and eleven "
            "that a goat can use and forty that a man can use if he is young and has no load. The "
            "passes are named for what they look like from the west, which is unhelpful, because "
            "travelers see them from the east. The chain is twenty links of iron and each link is a "
            "foot long and the whole thing is a surveyor's life, and it is carried in a bag and "
            "cleaned with oil after every wet day and never, under any circumstance, lent to a "
            "drover to pull a cart out of a ditch."
            ),
            (
            "The southern pass, called the Gate of Horns, is the lowest and the most used and the "
            "worst. It climbs for four miles through a gully that fills with water in a storm, and "
            "the water comes down that gully in a wall, not a stream. Two drovers died there in the "
            "year of the great rain and their names are cut on the rock above the narrow place. The "
            "middle pass is the Shoulder, and it is longer, drier and duller, and it is the one the "
            "guild recommends. The northern pass, the Needle, is a slot between two towers of rock "
            "where the wind will take a cart and put it in the valley below. The narrow place is a "
            "slot of rock a cart's width across with a wall on the left and a drop on the right and "
            "a stone bench cut into the wall where a man can sit and let a loaded mule pass, and it "
            "is the only sensible piece of road building on the ridge."
            ),
            (
            "Stone of the ridge is grey and hard on the west face and rotten on the east. This "
            "matters to anyone building or climbing. On the west you may cut a stair and it will "
            "stand a hundred years. On the east you may cut a stair and it will stand a season, "
            "because the sun hits the east face in the morning and the frost comes off it at noon "
            "and the freeze and the thaw take the rock apart joint by joint. The golem folk of the "
            "ridge know this. They build on the west and they quarry on the east, and I have "
            "watched them work and I will not pretend to understand it. The golem folk cut their "
            "stone in blocks the size of a chest and stack them without mortar, and the joints are "
            "so close that a knife will not go in, and the guild has offered money for the method "
            "and the golem folk have offered nothing back but a long look."
            ),
            (
            "Water on the ridge is scarce and dishonest. There are springs marked on the old charts "
            "at the second cairn and the fifth cairn, and both are dry now, and have been dry since "
            "before my father's time. The reliable water is the melt pool under the Shoulder, which "
            "is green in July and drinkable if you boil it, and the cistern at the ruined "
            "watchtower, which is roofed and holds rain and is the best thing the old builders left "
            "behind. Fill there. Do not fill at the standing pool by the Gate of Horns no matter "
            "how clear it looks, because the gully drains a dead sheep pasture. The watchtower on "
            "the Shoulder is round and roofless and the cistern under it is roofed, and the roof is "
            "a stone slab and the slab is cracked and the crack lets in rain and leaves, and the "
            "water is brown and it is the best water on the ridge."
            ),
            (
            "The ridge is not empty. There are shepherds in summer above the tree line and they are "
            "worth knowing, because they see everything and they sell nothing and they will tell "
            "you the weather before it arrives. There are golems in the high scree that do not care "
            "about you until you are on their ground, and their ground is marked with rings of "
            "standing stones, so keep out of the rings. And there is the colossus, which the "
            "shepherds will not name and call only the one on the ridge. If you see a shape on the "
            "skyline that does not move when the clouds move, turn around. You are already too "
            "close. The standing stones are nine and they are set in a ring forty paces across and "
            "the ring is not a circle, it is an egg, and the shepherds say the golems built it for "
            "a reason and will not say what, and the golems do not answer questions at all."
            ),
        ],
    },
    "a5_vhal_approach": {
        "title": "Approach to the Ruined City",
        "author": "Corin Vale, cartographer",
        "pages": [
            (
            "Vhal is visible from nine miles away on a clear morning, because the eleven gate "
            "towers still stand and there is nothing between them and the horizon but flat ground. "
            "That is the first trap. The city looks near and it is not near, and the flat ground is "
            "not flat, it is a shallow basin of cracked clay that will take a wheel to the axle in "
            "the wet season and crack your boots in the dry. Come at Vhal from the southwest, on "
            "the old road, which is still paved for most of its length. The paving is worth the "
            "extra three miles. Trust me on the three miles. The basin clay is grey and cracked in "
            "a pattern like a dried river bed, and in the dry season it will take a horse at a walk "
            "and in the wet season it will take a cart to the axle and a boot to the knee, and "
            "there is no way to tell which from the road."
            ),
            (
            "The old road ends at the Salt Gate, which is the third gate from the west and the only "
            "one with its lintel intact. The lintel stone is eleven feet long and carved with a "
            "scale that no one has ever explained. Beneath it the road continues into the city for "
            "two hundred paces and then stops at a wall of rubble that is twelve feet high and "
            "loose. Do not climb it. The rubble shifts and there is a drop on the other side that "
            "you cannot see from the top. Walk the wall line instead, west to east, until you find "
            "the gap where a cart has been through, and there always is one within a hundred paces. "
            "The scale on the lintel is carved deep and it has eleven marks and the marks are not "
            "even, and a mason of the guild has measured it twice and written that it is not a "
            "scale at all but a tally of something, and then he stopped writing about it."
            ),
            (
            "Inside, the city is a grid and the grid is honest, which is more than can be said for "
            "most ruins. Every street runs north to south or east to west and they are graded from "
            "wide to narrow as you go inward, so a wide street takes you toward the centre and a "
            "narrow one takes you away from it. Use that. If you become lost, walk until you find a "
            "street wider than the one you are on and follow it. The centre holds the hall with the "
            "roof, and the hall is where every expedition camps, and the hall is where you should "
            "camp too, even if you mean to be gone by dark. The gap on the wall line is where a "
            "cart went through in the last century and the rubble there is packed and solid and "
            "there is a track worn into it, and the track is the best guide in Vhal because it is "
            "the way everybody goes."
            ),
            (
            "Water in Vhal comes from two places. The first is the cistern under the second "
            "courtyard, which is deep and cold and holds rain, and the hatch is a slab you must "
            "drag aside with a rope. The second is the well in the eastern quarter, and the well is "
            "dry. Every year someone writes in a journal that they found water in the eastern well. "
            "Every year they are describing the cistern and have their directions wrong. Take a "
            "rope, take a bucket, and take a lamp that will burn for six hours, because the cistern "
            "stair is long and the air at the bottom is thick. The hall has a roof of stone slabs "
            "that lean and three of the slabs are cracked, and the rain comes through on the north "
            "side, and the dry corner is the southeast, and that is where every expedition puts its "
            "bedroll and its lamp."
            ),
            (
            "The last thing to know about Vhal is that it is quiet, and the quiet is not empty. "
            "There are birds in the gates and rats in the streets and once, in the hall, in the "
            "middle of the night, the sound of a chair being moved. My party left the next morning "
            "and I have been asked what we heard and I have told the truth every time, which is "
            "that we heard a chair. The guild has filed my report under weather. Go to Vhal if you "
            "must. Camp in the hall. Do not sit on the throne, do not dig in the cold hole in the "
            "floor, and do not, under any circumstance, answer a voice that knows your name. The "
            "cistern hatch is under a slab in the second courtyard and the slab has an iron ring, "
            "and the rope for it is rotted and should be replaced by every party that means to "
            "drink, and the stair below is forty steps and the air at the bottom is thick and "
            "sweet."
            ),
        ],
    },
    "a5_emberdeep_descent": {
        "title": "Descent into Emberdeep",
        "author": "Marda of the lantern guild",
        "pages": [
            (
            "The way into Emberdeep begins at a crack in the hillside that a child could walk past, "
            "and the crack breathes warm air, which is how you know it is the right crack. Take "
            "three lamps, not one, and take oil for six days. The first two hundred paces are tight "
            "and dry and then the passage opens into a chamber the size of a cathedral, and the "
            "chamber is where parties lose their nerve, because the floor is a slope of loose stone "
            "going down into the dark and there is no rail and no ledge and nothing to hold. Rope "
            "up here. Everyone. This is the rule that saves lives. The crack in the hillside is "
            "three feet wide at the mouth and it narrows inside and then opens again, and the warm "
            "air pours out of it in a steady breath that you can see on a cold morning, and a local "
            "shepherd will point it out for a copper."
            ),
            (
            "The descent is a spiral, and it is not a natural spiral, whatever the scholars say. "
            "The walls are cut. There is a groove in the outer wall at shoulder height that runs "
            "the whole way down, and the groove is worn smooth, and the only thing that wears stone "
            "smooth like that is rope, thousands of years of rope. There are iron rings set in the "
            "wall every forty feet and most of them will hold a man and a few of them will not. "
            "Test each ring with a hard pull before you trust it. Count the rings as you pass them. "
            "Three hundred and ten rings to the bottom landing, and if you pass more than three "
            "hundred and twenty you have missed the landing and you are on the lower spiral, which "
            "does not come back up. The chamber floor is a slope of loose stone at a grade that is "
            "easy to walk and impossible to stop on, and the rope is fixed to a pillar at the top "
            "and run through the rings to the bottom landing, and the party ropes up here or not at "
            "all."
            ),
            (
            "The air changes at the fifth gallery. Below that the warm air is dry and it smells of "
            "hot stone, and above it the air is wet. This is a good sign, because the wet air is "
            "what carries sound and the dry air carries nothing, and in the dry air a man can shout "
            "for help for a day and be heard by no one. If you are hurt on the lower spiral, do not "
            "shout. Strike iron on iron three times and wait, and strike again. The deep grows "
            "quiet when it hears a pattern. I do not know why. I know that it does. The groove in "
            "the wall is a hand wide and a hand deep and it runs unbroken from the top to the fifth "
            "gallery, and there is no groove below the fifth gallery at all, which is the strongest "
            "argument I have seen for the deep being built rather than found."
            ),
            (
            "The ember field is the reason people come and the reason people do not come back. It "
            "lies at the seventh gallery, a chamber of cracked floor with fire in the cracks, and "
            "the fire is not steady, it pulses. The heat at the edge will dry your eyes in a minute "
            "and your throat in five. Take water, take a wet cloth for your face, and stay at the "
            "edge. The deep ember that the guild wants is in the cracks at the far side, and the "
            "far side is a hundred paces across broken ground with fire under it. Men have crossed "
            "it. Men have also run across it and fallen in and there is nothing to bury, so the "
            "guild pays for a stone with a name and no grave under it. The lower spiral is a second "
            "groove and a second set of rings and it turns the other way, and a party on it will "
            "pass rings with rust on them and no lamp soot, and the way out is to climb back to the "
            "landing where the two spirals meet and not to follow the new one down."
            ),
            (
            "Coming up is worse than going down and every guide will tell you so, and every party "
            "that ignores the warning camps on the third gallery with legs that will not lift. Go "
            "up slowly, in short stages, and rest at the rings rather than on the open spiral. Do "
            "not sleep below the fifth gallery; the warm air makes you sleepy and the sleep is "
            "deeper than it should be, and men have lain down for an hour and been carried out. At "
            "the crack in the hillside, when you see daylight, sit down before you walk out. The "
            "light will make you dizzy and the dizziness at the mouth of a shaft is how the last "
            "mile gets its dead. The guild pays two silver for a piece of deep ember the size of a "
            "thumb and the smith in Ironhaven pays three and asks nothing, and the men who bring it "
            "back walk bent over for a week, and the reason is not the weight of the stone."
            ),
        ],
    },
    "a5_wayhouse_ordinance": {
        "title": "Ordinances of the Wayhouses",
        "author": "The Warden of the North Road",
        "pages": [
            (
            "A wayhouse is not an inn and a traveler who treats it as one will be put out into the "
            "rain. There are forty-one wayhouses on the roads of the eight cities and every one of "
            "them is built to the same plan, which is a hall, a hearth, a cistern, a stable and a "
            "room with a locked door for the sick. There is no kitchen. There is no bed. There is a "
            "stone bench along two walls and a floor of swept clay and a rule, written over the "
            "door in letters a hand wide, that the bench is for the old and the hearth is stoked by "
            "whoever is nearest the wood. The forty-one houses are marked on the warden rolls by "
            "number and not by name, and the number is cut into the lintel over the door, and a "
            "traveler who writes the number in his own book can tell a warden where he has been "
            "without a single word about the weather."
            ),
            (
            "The duties of a traveler at a wayhouse are short and every warden recites them in the "
            "same order. Feed your own animal and water your own animal before you sit down. Do not "
            "take another man's bench when he has gone to the well; his cloak on the stones is his "
            "claim for the hour. Do not light a fire in the hall if a fire is already lit; add to "
            "the one you find. Do not sleep with your boots off unless you have a companion to keep "
            "watch, and do not keep watch badly, because the door has no bar and the roads are long "
            "and the wardens are three days away on foot in either direction. A fire needs one "
            "armful at dusk and one before dawn and no more, and the wood store is behind the house "
            "under a lean-to, and the lean-to is always the first thing to go in a hard winter, "
            "which is why the rule is written in stone and not in paint."
            ),
            (
            "The locked room is for the sick and for the dying, and the decision belongs to the "
            "senior traveler present, not to the sick man's friend. This is a hard rule and it has "
            "saved more villages than any sword. If a man is coughing blood or has a fever that "
            "makes him speak to people who are not there, he goes in the room, and his companion "
            "brings water to the door and does not sleep beside him. A wayhouse is a place where "
            "one bad night becomes one bad road, and the ordin-ance exists because a warden in the "
            "last century buried eleven travelers who had shared a bench with the twelfth. The room "
            "has no window and the door has a hatch at the height of a knee, and the water is "
            "passed through the hatch in a jug and the jug comes back out again, and there is a "
            "bell in the room and the bell is rung by the traveler with the fever and not by the "
            "warden."
            ),
            (
            "Wood, water and lamp oil are kept in the wayhouse and are paid for by the cities, and "
            "the cities are not generous. Take one armful of wood for the night and no more. Fill "
            "your skins and the cistern refills from the roof. Trim the lamp wick and leave the "
            "lamp burning low, because the door has no bar and a light in the doorway tells a night "
            "traveler that the house is not empty. If the cistern is dry or the wood is gone, cut a "
            "mark on the doorpost with your knife. The warden reads the marks and does not read "
            "letters, and a clean post after three dry weeks tells him that no one is using that "
            "road. The oil is kept in a stone jar with a wooden lid and the measure is a cup, and a "
            "traveler who takes more than a cup is a traveler who has decided that his lamp matters "
            "more than the next man's dark, and the wardens have a word for him that I will not "
            "write here."
            ),
            (
            "The wayhouse code is the same in every language of the eight cities, and it is this. A "
            "person at the door in the rain is let in. A person who comes to the door asking for "
            "the wayhouse by another name is not. A person who will not come into the light is not. "
            "A person who comes in and sits and says nothing is left alone, and if he is gone "
            "before dawn nobody asks where. The north road has held to that code for two hundred "
            "years and the road is still open, and the roads that changed the code are not, and the "
            "difference is not luck. The code is chalked above the door in the old letters and it "
            "has not changed in two hundred years, and a warden who adds a line to it is dismissed, "
            "and a warden who takes a line away is dismissed, and the last man who tried to do both "
            "is remembered in the rolls by a blank space."
            ),
        ],
    },
    "a5_steppe_trail": {
        "title": "The Ashen Steppe Trail",
        "author": "Bayar of the horse camps",
        "pages": [
            (
            "The steppe has no roads and no fences and this makes travelers think it is easy, and "
            "the steppe collects them every year. The trail I describe is the one the horse camps "
            "use, and it is a trail of water, not of ground. From the eastern gate of Ironhaven go "
            "northeast for a day and a half until you reach the standing stones, four of them, "
            "leaning, with a fifth one down. That is the first water. There is a pool behind the "
            "stones that you cannot see until you are three paces from it, and the pool is spring "
            "fed and it does not dry until the worst summer. The four standing stones are grey and "
            "the fifth is toppled and half sunk and it is the best landmark in the country, because "
            "the sun on it at morning throws a shadow that points at the pool, and the shadow is "
            "worth more than any map of the steppe that has ever been drawn."
            ),
            (
            "Between the stones and the second water is two days of grass and nothing else, and the "
            "grass is taller than a horse's knee in June and knee high and dry in August. Go by the "
            "sun and the wind. The wind on the steppe comes from the west nine days in ten and the "
            "tenth day will kill you if you are walking with your face up and your eyes shut. The "
            "second water is the camp of the grey riders, and they are not bandits but they are not "
            "friendly either, and the rule with them is simple. Stop at the edge, put your weapons "
            "on the ground, sit down and wait to be spoken to. Do not walk into their circle and do "
            "not water your horse before they offer. The grey riders are twelve in summer and five "
            "in winter and they move with their herds and their herds move with the water, and a "
            "party that arrives at their camp in the rain is let in and a party that arrives in the "
            "sun is made to wait, which is a rule about the horses and not about the people."
            ),
            (
            "The grass fire is the great danger and it is a danger of your own making. A fire will "
            "run faster than a horse on a windy day, and it runs uphill and it will not run over a "
            "road or a river but there is neither on the steppe. If you see smoke on the horizon, "
            "look at the colour. Grey smoke means grass and it is coming and you have perhaps an "
            "hour. Black smoke means a camp and it is not your concern. If grass fire comes, burn a "
            "patch yourself, stand in the burnt ground and let the fire pass either side of you. "
            "This is the only thing I know that works and I have done it twice. The burnt patch "
            "should be the size of a room and no bigger, and you must stand in the middle of it and "
            "not at the edge, and the fire will pass on both sides with a noise like a river, and "
            "after it has passed the ground is black and hot and the air smells of iron and you are "
            "alive."
            ),
            (
            "Water discipline is the whole of the trade. One skin a day for a person walking, two "
            "for a person riding, and no water at midday, and no argument about either. Drink at "
            "dusk and at dawn, and in the middle of the day keep your mouth shut and your head "
            "covered. A man who says he is not thirsty at noon is a man who will be raving by "
            "evening. If your water runs out, do not walk faster. Walk slower, travel at night by "
            "the stars, and follow the bird lines, because the birds go to water in the morning and "
            "come away from it in the evening, and every bird you see going the same way is a bird "
            "going home. A skin is a skin and no two of them hold the same, and the way to know "
            "your own is to weigh it in your hand at the start of the day and to drink from only "
            "that one, and a man who shares a skin with three others never learns how much water he "
            "has and always thinks it is more."
            ),
            (
            "The steppe beyond the second water is the marauder country and I will not draw a map "
            "of it, because a map of it in the wrong hands is a map of where people sleep. If you "
            "must cross to the far edge, take a horse camp guide, pay him in iron or in salt and "
            "not in coin, and do what he says even when it seems foolish. He will take you around "
            "the dry lake and the salt pan and the place where the ground rings hollow. He will "
            "also take your money and leave you at the far gate with a full skin and a wave, which "
            "is the mark of a good guide. The bad ones leave you earlier and with less. The far "
            "edge of the steppe is a line of broken hills and the hills are the border and the "
            "border is not marked, and the horse camps will not take you past the second hill, and "
            "the men who go past the second hill come back with stories and the stories are always "
            "about the same three things: a bell, a wall and a road that runs north."
            ),
        ],
    },
    "a5_ashfall_pilgrim": {
        "title": "A Pilgrim's Road to Ashfall",
        "author": "Sister Aveline, of the grey order",
        "pages": [
            (
            "Pilgrims go east to Ashfall Throne to look at a crown and a burned hall, and they come "
            "back either quiet or angry, and the road is the same for both. The pilgrim road begins "
            "at the last shrine of the middle lands, which is a stone with a roof and no walls, and "
            "it is marked with cairns of black stone from there to the throne. The cairns are the "
            "only sign. They are built by pilgrims, one stone each, and a cairn that has been "
            "robbed of stones is a cairn that has been robbed by the ash walkers, who do not like "
            "visitors and do not like the crown. A cairn is five stones when it is new and a heap "
            "when it is old, and the rule is that you add one and take none, and the cairn at the "
            "eleventh mile is the height of a man because it is the last one before the glass and "
            "every pilgrim who has ever walked this road has stopped there and put a stone down and "
            "looked back."
            ),
            (
            "The first three days are through country that has been burned and has grown back thin, "
            "and the thin growth is the hardest walking in the east, because the ground is soft ash "
            "under a crust of moss and your foot goes in and comes out grey to the ankle. Carry a "
            "scarf for your face and a second pair of socks. Wash your feet at every water and dry "
            "them before you sleep, because the ash between the toes will take the skin off in four "
            "days and then you will not walk at all. The shrine at the end of the third day has a "
            "well and a keeper, and the keeper will not take coin, only bread. The keeper at the "
            "third shrine is called Mother Senn and she has kept it for twenty-two years and she "
            "keeps bees and a garden of grey beans and she will feed a pilgrim and ask nothing, and "
            "she will also tell you plainly that the road ahead is worse than the road behind, and "
            "she is never wrong about that."
            ),
            (
            "The fourth and fifth days cross the black glass, which is a flow of old stone so "
            "smooth that it shines and so sharp at the edges that it will cut a boot. It is not "
            "glass and it does not break like glass, but it does cut. Walk on the flow only in the "
            "morning when the dew makes it grey and visible, and walk with a stick out in front of "
            "you. At noon the flow shines and the shine hides every crack. Men have gone down "
            "cracks on this flow and been pulled out with a rope and a broken leg, and one was not "
            "pulled out, and his cairn is the one at the ninth mile with the flat top. The flow is "
            "black and it shines and the shine is a lie, because the black is not smooth at all "
            "when you are standing on it, it is a crust of small ridges that cut through a leather "
            "sole in a morning, and the flow is nine miles across at its widest and four at the "
            "narrowest and the crossing is at the narrow place."
            ),
            (
            "The sixth day is the ash road itself, which is a raised way of packed ash and broken "
            "stone running straight to the throne, and it is the only straight road in the east. It "
            "was built by the kings and it is maintained by no one and it is still better than "
            "most. Walk it in the middle. The edges are undermined and the sides fall away in a wet "
            "year. You will meet ash walkers here. They are not hostile if you keep to the road and "
            "do not stray to the cairns, and they will not speak to you, and if one of them stops "
            "and looks at you for longer than a breath, stand still until he goes on. The ash "
            "walkers keep to the cairns and they do not use the road, and they are tall and grey "
            "and they walk in a line, and a pilgrim who counts them will always count one more than "
            "there are, and the herald's book says that this is the reason they are called walkers "
            "and not people."
            ),
            (
            "At the throne the gates are open and the hall is cold and the crown is on its stand at "
            "the far end, and the pilgrim is expected to walk to it and look and then walk back "
            "out, and that is all. Do not touch it. Do not kneel to it. Do not, whatever you have "
            "heard, speak your name aloud in that hall, because the herald's book says the crown "
            "remembers names and the herald's book is the only record we have and it has not been "
            "wrong yet. Come out before dark, camp at the ninth cairn, and go home the way you "
            "came. A pilgrim who takes the southern road home is a pilgrim who has not listened. In "
            "the hall the floor is black glass and the walls are black stone and the crown is on a "
            "stand of grey wood at the far end and there is no altar and no guard and no herald, "
            "and the silence is the loudest thing in the east, and a pilgrim who has walked six "
            "days to see it will stand in it for a while and then leave quickly."
            ),
        ],
    },
    "a5_mapmaking": {
        "title": "On the Making and Mending of Maps",
        "author": "Corin Vale, cartographer",
        "pages": [
            (
            "A map is a promise and most maps are lies, and they are lies for a reason that no one "
            "writes down, which is that a map is drawn by a person who wants to be paid. The guild "
            "pays by the mile. Therefore every road on a guild map is longer than the road, every "
            "marsh is smaller than the marsh, and every mountain is drawn from the west because the "
            "west is where the guild lives. A traveler who knows this can read a guild map "
            "correctly by adding a day to every crossing and subtracting a mile from every straight "
            "line. The guild pays a silver for every ten miles of road and a copper for every "
            "bridge and nothing at all for a marsh, and that is why the marshes of the east are "
            "drawn as a single grey smear on every guild map of the last forty years, and why a man "
            "with a barge and a pole knows more about Gloamfen than the guild does."
            ),
            (
            "The instruments of the trade are few and cheap. You need a chain of twenty links, a "
            "level, a counting stick, a compass in a wooden box, and a boy with good eyes and no "
            "opinions. The chain measures and the level settles and the compass argues. Do not "
            "trust the compass in the mountains. There is iron in the rock of Ironspine Ridge and "
            "it will pull a needle three fingers off north without warning, and a survey that "
            "trusts the needle on that ridge will put the whole valley in the wrong place, which "
            "has happened twice. The compass is a needle on a pin in a box of dry wood and the box "
            "is kept shut and the needle is checked against the north star on every clear night, "
            "and if the needle will not settle the pin is worn and a worn pin will put a whole "
            "day's survey half a mile east before anyone notices."
            ),
            (
            "Measure the road, not the country. A cart goes where a road goes and a traveler goes "
            "where a cart goes, and the country between the roads is a matter for shepherds and "
            "soldiers. Pace out the road with the chain, note every bridge, ford, gate, mill, inn "
            "and standing stone, and note the ones that have gone, because a map that shows a "
            "bridge that fell is a map that will kill someone. Write the date on the map in ink and "
            "on the back in pencil. Maps live longer than the people who make them and a map "
            "without a date is a trap for a stranger. Note the trees as well as the road, because "
            "trees are landmarks to a local and the local is the only person who will ever correct "
            "your map, and a map with three named elms and a hollow oak on it will be corrected by "
            "every man who reads it, and a corrected map is a map that stays alive."
            ),
            (
            "Mending a map is a craft of its own. Never scrape the old line away. Draw the new line "
            "in a different colour, in ink, and write beside it who made the change and when. A map "
            "that carries three generations of corrections is worth ten clean maps, because the "
            "corrections are the record of what the country did. If a river has moved, draw both "
            "channels and mark the old one dry. If a village has gone, leave the name and cross it "
            "through, because the name is still a landmark to a man who remembers it and a crossed "
            "name tells him the place is empty. A map is mended at the fold and not in the middle, "
            "because the fold is where it breaks, and a strip of linen pasted on the back of a fold "
            "will outlast the paper on either side of it, and the guild keeps a pot of flour paste "
            "and a roll of linen in every survey chest for exactly this reason."
            ),
            (
            "Copy with a light hand and never from memory. A copyist who has seen the country will "
            "correct the map and the correction will be wrong, because his country is one valley "
            "and the map is not. Take the paper, damp it, lay it over the original against a window "
            "in the morning light, and trace. Trace the water last, because the water is the part "
            "that moves and the part you will be blamed for. And sign your copy, with your own name "
            "and the year, in the corner where the fold creases. When the map outlives you, someone "
            "will want to know who to curse. Copy in the morning and never by candle, because "
            "candle light makes a fine line look heavy and a heavy line on a copied map is a road "
            "where there is a stream, and the stream will be crossed by a cart in the spring and "
            "the cart will be lost, and the map maker will be blamed and the map maker will deserve "
            "it."
            ),
        ],
    },
    "a5_river_barges": {
        "title": "Barges of the Middle River",
        "author": "Perrin Tallow, barge master",
        "pages": [
            (
            "A barge is a slow argument with a river and the river usually wins by a length. My "
            "family has run the middle river for four generations, from the mill weir above "
            "Millbrook down to the tidewater below Saltglass, and the run is ninety-one miles and "
            "takes six days down and eleven days up, and any man who tells you it takes four has "
            "never pulled a pole in April. The cargo is grain down, salt and iron up, and the money "
            "is in the up run if the wind is fair and in the down run if the river is high and in "
            "neither if the toll men are awake. The mill weir at Millbrook is the top of the run "
            "and the tidewater at Saltglass is the bottom, and between them there are eleven "
            "bridges and four fords and one lock that nobody has ever repaired, and the lock is why "
            "the barges are flat and why a deep hull cannot make the run at all."
            ),
            (
            "The river has three moods and a barge master learns them in his first season or he "
            "loses a boat. The high river after the spring melt is fast and full of trees and it "
            "will take a barge under a bridge beam if you are a hand too wide, and the beam at "
            "Thornby is the one that catches strangers. The low river in late summer is a chain of "
            "pools and you will drag the barge across the gravel at the second bend above the mill, "
            "and the dragging is four hours of work and cold legs. The middle river, in autumn, is "
            "the one you want, and every barge master in the valley is on the water then. The high "
            "river is called the flush and it lasts eleven days after the melt and it is the only "
            "time a barge can make the whole run in four, and every barge master in the valley "
            "tries it, and two of them go under a bridge beam every year, and the beam at Thornby "
            "is the one that does it."
            ),
            (
            "Tolls are the trade and the trade is a matter of knowing who asks. The mill weir "
            "charges a penny a barge and is honest. The bridge at Millbrook charges two and is "
            "honest and slow. The lord's toll at Hollowmere charges a tenth of the cargo if he "
            "remembers and a penny if he does not, and he remembers when his steward is sober. The "
            "tidewater guild charges by the ton and takes a list. Write every toll in the log with "
            "the name of the man who took it, because if the cargo arrives light in Saltglass you "
            "will be asked to explain the difference, and a log with names in it is a better "
            "defense than a good memory. The toll men are written in the log by name and by the "
            "mark they use, and a mark is worth more than a name because a name can be denied and a "
            "mark cannot, and the guild at Saltglass has a wall of marks in the counting house and "
            "every one of them belongs to a man who took money on the river."
            ),
            (
            "The boat itself: flat bottom, forty feet, ten wide, a cabin at the stern the size of a "
            "cart and a hold that will take eight tons if the water is high and five if it is not. "
            "The pole is nineteen feet of ash and you will break one a season. The rudder is a "
            "plank and it is the thing that fails, and when it fails the barge goes sideways and "
            "sideways on a river with a bridge ahead is how barge masters die. Carry two spare "
            "planks, a bag of nails and a hammer, and learn to beach the bow in a hurry, because "
            "the beach is your brake and the river has no other. The pole is ash and it is shaved "
            "square at the foot and it is used on the upstream side and never the downstream, and "
            "the reason is simple and it took me four years to learn it, which is that a pole on "
            "the downstream side pulls the barge into the bank and a pole on the upstream side "
            "pushes it off again."
            ),
            (
            "On the crew and the night. Three hands is a crew, four is a comfort, and five is a "
            "fight. The night watch is one man and a lamp at the bow and the rule is that the barge "
            "ties up before dark and not after, and the tie is to a living tree and never to a "
            "post, because posts in this valley are old and the river takes them. And when a barge "
            "ahead of you has gone aground, you stop and you help, and you do not ask for payment, "
            "and the reason is not kindness. It is that the river is the same river for all of us "
            "and the next one aground will be yours. The night tie is to a living tree and the rope "
            "is a barge line and not a cart line, and the barge line is tarred and it floats and it "
            "will not rot in a wet season, and a barge tied with a cart line will part in the night "
            "in a rising river, and the barge will go down the river without you and you will walk "
            "home."
            ),
        ],
    },
    "a5_thornwake_paths": {
        "title": "Paths of Thornwake Wood",
        "author": "Nell of the woodcutters",
        "pages": [
            (
            "Thornwake Wood is not one wood, it is four woods that grew into each other, and the "
            "paths change at the seams. The northern wood is pine and open and you can walk it by "
            "any line you like and come out where you meant. The middle wood is oak and holly and "
            "it is dark and it is full of old coppice stools that look like stumps and are not "
            "stumps, they are the shoulders of a wood that has been cut for a thousand years and "
            "grown back every time. Walk the middle wood on the lines of the charcoal burners, "
            "which are wide and clear and go somewhere. The four woods are pine to the north, oak "
            "and holly in the middle, thorn to the south and alder along the stream that cuts the "
            "whole lot from east to west, and a traveler who knows which wood he is in knows more "
            "about his chances than a man with a map, because the map does not show the alder."
            ),
            (
            "The charcoal lines are marked with flat stones set in the ground at the bends, and the "
            "stones are the size of a plate and they are nearly black and they are hard to see in "
            "leaf fall. Walk with your eyes down for the first mile of any new line. There are "
            "eleven established lines and they cross at three places, and the crossings are the "
            "only places in the middle wood where you can be sure of your direction, so count them "
            "as you pass. From the second crossing, the line that runs southwest goes to the salt "
            "road in four hours and the line that runs northeast goes to the deep wood and to "
            "nothing. A charcoal line is cleared to the width of two carts and the ground on it is "
            "black and soft and it holds a boot print for a month, and a man who reads the prints "
            "on a charcoal line can tell you how many have passed and how long ago and whether one "
            "of them was carrying something heavy, which is the whole of woodcraft in one sentence."
            ),
            (
            "The southern wood is thorn and it is the wood that gives the place its name and it is "
            "a wall. Nobody walks the southern wood on purpose. The thorns grow in tangles the "
            "height of a man and the tangles join, and a path through them closes in a season. If "
            "you must go south, go along the stream instead, because the stream cuts its own way "
            "and the thorns stay off the water, and the stream comes out at the mill below Thornby "
            "and it is nine hours of wet boots and a fair chance of a twisted ankle on the stones. "
            "Take a stick, take a lamp, and do not go in the afternoon. The southern thorns are "
            "called the Wall by the woodcutters and the Wall runs eleven miles along the south edge "
            "and it has three gaps and the gaps are called the Gate, the Needle and the Hole, and "
            "the Gate is the wide one and the Needle is the one a person can use and the Hole is "
            "for dogs and fools."
            ),
            (
            "The wood carries game and the game carries teeth. Wolves work the middle wood in "
            "winter and they are bold in a hard frost and they will follow a lone walker for a mile "
            "without showing themselves, which is a thing that men describe badly and remember "
            "well. Do not run. Walk on and keep to the open lines and make noise, because a wolf "
            "that hears you singing has lost the advantage of being quiet. The boar in the southern "
            "wood is worse than the wolf, and the boar does not follow, it charges, and the only "
            "advice worth giving is to be somewhere else and to be there early. A boar will not "
            "charge uphill and will not charge into a fire and will not charge a man who stands "
            "still with a pole, and all three of those things are worth knowing at the same time, "
            "and the third one is the one that has kept me alive, and it is also the one that "
            "nobody believes until they have tried the other two."
            ),
            (
            "Last, the rule of the woodcutters, which every child in Thornby learns before the age "
            "of six. Mark your way in. Cut a blaze on the bark at every turn, two cuts and a third "
            "across, and cut it at eye height on the side you came from, so that coming back the "
            "marks face you. A man lost in the middle wood with no blazes has about two days before "
            "the cold and the dark and the thirst finish arguing over him. The wood is not cruel. "
            "It simply does not care, and the marks are how a person who cares makes an arrangement "
            "with it. The blaze is two cuts and a third across and it is cut at eye height on the "
            "side you came from, so that going home the marks face you, and a blaze cut on the "
            "wrong side is worse than no blaze at all, because a lost man who finds a backwards "
            "blaze will follow it away from the village and he will follow it quickly."
            ),
        ],
    },
    "a5_eight_gates": {
        "title": "The Eight Gates: A City Primer",
        "author": "Tobias Reeve, gate clerk of Aurelspire",
        "pages": [
            (
            "Every city has a gate and a gate has a clerk and the clerk has a book, and the book is "
            "the city's memory of who came in. I have kept the book at the east gate of Aurelspire "
            "for nineteen years and this is what a traveler should know before he stands in the "
            "line. The line moves fastest an hour after dawn and slowest at dusk, and the guards "
            "are patient in the morning and tired at night, and a tired guard will ask you three "
            "questions where a patient one asks one. Come in the morning and have your answers "
            "ready and be brief. The book is a ledger of names and trades and the roll of the gate, "
            "and it is kept in the gate house in a chest with two locks, and the clerk has one key "
            "and the captain has the other, and every evening the two of them open the chest and "
            "sign the day and argue about the number of carts, and the argument has never been "
            "settled."
            ),
            (
            "The questions are always the same four and they have been the same four since my "
            "grandfather's day. What is your name. What is your trade. What is your business in the "
            "city. How long will you stay. The fourth question is the one that trips people, "
            "because a traveler who says a week and stays a month is remembered and a traveler who "
            "says a month and stays a week is not. Say the longer number. Nobody has ever been "
            "fined for leaving early. The toll is one silver on foot, three with a horse, six with "
            "a cart, and a rogue with a guild token pays nothing and is written in the book anyway. "
            "The toll is counted in silver and the silver is counted twice, once by the guard and "
            "once by the clerk, and the counting is done aloud so that the traveler can hear it, "
            "and a traveler who watches his coin go into the box is a traveler who does not write "
            "to the guild about the gate, and the guild has a form for that and the form is long."
            ),
            (
            "The other seven cities are not the same and it is worth knowing how they differ. "
            "Ironhaven asks for your guild mark and will not let you in without one after dark. "
            "Saltglass has no gate at all, only a chain across the quay road and a man who takes a "
            "penny and asks nothing, which is either the best or the worst arrangement in the east "
            "depending on the tide. Highspire charges by the height of your load and has a scale at "
            "the gate and a quarrel with every carter in the world. Verdant Gate closes at dusk and "
            "means it, with a bell and a barred road. Ironhaven is the city of the guild and its "
            "gate is a guild matter, and a traveler without a mark is put in a room with a bench "
            "and asked to wait for a man who will arrive in an hour and be called a clerk and be a "
            "captain, and the wait is the point of the whole arrangement, and a patient traveler is "
            "through in two hours."
            ),
            (
            "Morrow Keep is a garrison and the gate is a military matter, and a traveler is "
            "expected to state his business twice, once to the guard and once to the captain, and "
            "to wait in a room with a bench and no window while the two of them compare. Sunhold "
            "asks for a name and a trade and nothing else and is the fastest gate in the eight. "
            "Emberfall is the eastern gate and the eastern gate asks a fifth question, which is "
            "where you are going after, and it asks it kindly, and the clerk writes your answer in "
            "a separate book that he keeps under the other one. Highspire's scale is a beam and a "
            "stone weight and the beam is checked at every market day, and a carter who argues with "
            "the weight is a carter who is fined, and the fine is the toll of the load plus a penny "
            "for the argument, and the beacon at the top of Highspire can be seen from the gate, "
            "and on a clear day from the gate of Verdant Gate."
            ),
            (
            "A last word on the line itself. Do not talk to the clerk about the weather, the road "
            "or the taxes. Do not offer the guard a coin in your hand; a coin on the counter is a "
            "toll and a coin in your hand is a bribe and the difference is the whole of the law. Do "
            "not come to the gate with a weapon drawn, a hood up or a dog off the lead. And when "
            "you are through and the book is closed, walk twenty paces before you stop to look "
            "around, because a traveler who stops in the gate arch is a traveler who is about to be "
            "told to move. The line at any gate is a line of people and not a queue, and the "
            "difference is that a line has no rule about who goes first and a queue does, so the "
            "rule at the gate is that the old, the sick and the loaded cart go before the young, "
            "and a young man who pushes past an old woman at a gate will be remembered by the clerk "
            "and the clerk writes in the book."
            ),
        ],
    },
    "a5_winter_roads": {
        "title": "Travel in Winter",
        "author": "Old Marda, road warden",
        "pages": [
            (
            "Winter does not close the roads, it changes them, and the change begins in the last "
            "week of the eleventh month when the first hard frost takes the mud and makes the going "
            "fast and the nights long. A road that is four days in summer is four days in winter if "
            "the weather holds and nine if it does not, and the warden's rule is that you plan for "
            "nine and are grateful for four. Carry food for one more day than the road takes, and "
            "carry it dry, and do not eat it on the second day because you are bored. The frost "
            "comes to the valley in the last week of the eleventh month and it comes at night and "
            "it comes without warning, and the road that was mud at dusk is iron at dawn, and a "
            "horse that has not been shod for ice will go down on it before the first mile, and a "
            "horse with ice shoes will go down more slowly and be no less hurt."
            ),
            (
            "Cold kills in three ways and all three are quiet. The first is the wet, which takes "
            "the heat out of a body faster than wind and is why a stream crossing in winter is a "
            "serious business and not a splash. The second is the wind, which does not cool a "
            "person so much as remove the layer of warm air that a body makes for itself, and a dry "
            "cold with a wind is worse than a wet cold without one. The third is the ground, which "
            "pulls heat out of a person lying down and will do it through a good blanket in an "
            "hour. Never sleep on the ground. Sleep on pine boughs, on a cart, on a stone, on "
            "anything. A wet cold comes through the boots and a dry cold comes through the coat, "
            "and the wet cold is worse in the valley and the dry cold is worse on the ridge, and a "
            "traveler who has crossed the valley in a wet cold and thinks he knows winter will meet "
            "the dry cold on the ridge and be surprised by it in a way that costs him a finger."
            ),
            (
            "Frostbite begins in the fingers, the toes, the ears and the nose and it begins without "
            "pain, which is the trap. Check your fingers by touch every hour and not by feel, "
            "because a frozen finger feels like a warm finger for the first while. If a hand goes "
            "white and hard, do not rub it and do not put it near a fire. Put it under your arm, "
            "against your belly, inside your shirt, and keep it there for an hour and let it hurt "
            "when it comes back. A man who warms a frozen hand at a fire loses the hand and a man "
            "who warms it slowly loses a week. A frostbitten nose goes white at the tip and the man "
            "himself cannot feel it and will not believe you, and the way to make him believe is to "
            "show him his own face in a blade, and the shock of it will do more than an argument, "
            "and then hold his face in your hands for a quarter hour and do not rub it."
            ),
            (
            "The road itself in winter: the ice on the north slopes is the danger and the ruts are "
            "the help. Walk in the ruts, because the ruts are where the carts have packed the snow "
            "and the packed snow holds a boot. The verges are soft and the softness hides the "
            "ditch. On a frozen river, cross where the water is shallow and the ice is grey, and "
            "never where the ice is black and clear, because black ice over deep water is thin ice "
            "over deep water. Ask a local before you cross a river in winter and pay him a penny if "
            "he walks ahead of you, which he will. The ice on the north slopes is called the black "
            "run by the carters and it forms where the spring water crosses the road, and it forms "
            "in a sheet the width of the road and twenty paces long, and the way across it is to "
            "walk on the verge in the snow and not on the ice, and the verge is soft and the "
            "softness is safer than the shine."
            ),
            (
            "And the last rule, which I have never seen written in any ordinance and which every "
            "warden knows. If the weather closes and you cannot see the next waystone, stop. Dig "
            "in, make a windbreak of your pack and a wall of snow, put your back to the wind and "
            "wait. The men who die in winter are almost never the ones who stopped too early. They "
            "are the ones who thought the wayhouse was only a mile more, in the dark, in the wind, "
            "with the snow filling their tracks behind them, and the mile turned out to be four and "
            "the fourth one was one too many. The waystone rule is this: if you cannot see the next "
            "stone, you are not on the road, you are near it, and near the road in a white wind is "
            "a place where men walk in circles, and the circles are the reason the wardens find "
            "bodies a hundred paces from the stones in the spring, and the bodies are always found "
            "with their eyes open."
            ),
        ],
    },
    "a6_seed_almanac": {
        "title": "The Seed Almanac of Millbrook",
        "author": "Old Tam, field warden of Millbrook",
        "pages": [
            (
            "Turn the soil when the oak shows its first leaf, and not before. If the oak is late, "
            "the spring is late, and you are late with it. In my father's time we sowed barley on "
            "the ninth of the third month and lost half of it to a frost that came down off Ember "
            "Peak like a hand over a candle. Since then Millbrook sows by the oak and not by the "
            "priest's calendar, and the priest has complained about it twice. Old Wend keeps a "
            "tally on his door of the day the oak opens. Last year it was the seventeenth. The year "
            "before, the fourth. Any man who says he can tell you the day a month ahead is selling "
            "something, and it is usually seed. Buy the seed, keep the oak, and do not argue with "
            "the man in the market who says the frost is finished. It is finished when the beans "
            "come up twice."
            ),
            (
            "For rain, watch three things and trust the third. The first is the smoke from the "
            "chimney: if it falls straight down and stays low, the air is heavy and rain is coming "
            "within a day. The second is the swallow, which flies low when the insects are low, and "
            "the insects are low when the air is wet. The third is the well rope. A rope that is "
            "slack and dark in the morning means the water has risen in the night, and water that "
            "rises in the night has come from somewhere above. My mother called the rain by the "
            "rope for forty years and was wrong four times that I counted. Four times in forty "
            "years is a better record than the temple has. If the rope is slack in the morning, "
            "bring the hay in before noon and do not stop for the noon meal."
            ),
            (
            "The moon matters more than the sun and nobody in the city believes it. Cut your timber "
            "in the waning moon and it will not warp. Cut it in the waxing moon and the boards will "
            "cup inside a year, and the carpenter will blame the carpenter. Plant your roots in the "
            "waning moon and your leaves in the waxing. Shearing: waning, always waning, and the "
            "wool grows back thicker. Do not kill a pig in the waxing moon unless you mean to eat "
            "it inside a week, because the meat will not keep and the flies find it sooner. This is "
            "not magic. It is a habit of the world that a farmer learns the way a sailor learns a "
            "wind, by being wrong in the same direction often enough to notice. Write down the days "
            "you do a thing and the thing that came of it, and in ten years you will have a book "
            "better than this one."
            ),
            (
            "A field rests or it does not, and the difference is whether you eat in ten years. "
            "Millbrook fields take three crops and then a year of clover, and the clover is not for "
            "the clover, it is for the ground. A man who plants wheat on the fourth year will get a "
            "fine crop and a poor fifth, and he will say the weather turned. The weather did not "
            "turn. He took the fat out of the ground and did not put it back. Put the dung back, "
            "put the lime back, and put the sheep on it in the wet months. The Steppe men burn "
            "their fields and move on; we cannot move, so we feed ours. The one thing nobody writes "
            "down is how long a field takes to forgive. I have seen one take nine years. I have not "
            "seen one that refused forever."
            ),
            (
            "Harvest by the dry week, not by the saint's day. If the grain is ripe and the sky is "
            "open, cut it, even on a feast day, and let the priest be angry. A ripe field standing "
            "through a wet week is bread that walks away. Stack the sheaves in the field with the "
            "ears inward and the butts out so the rain runs off, and do not stack them in the "
            "shade, because the shade holds the damp. Millbrook lost a third of its oats two years "
            "back by stacking in the shade of the old wall. Every child in the village was sent out "
            "to turn the sheaves with forks and half of them came home wet to the shoulders. We ate "
            "thin bread until the spring and nobody complained at the table, which is the only good "
            "thing that came of it. When the last cart is in, the field warden gets the first loaf "
            "and the dog gets the heel."
            ),
        ],
    },
    "a6_greyhollow_taproom": {
        "title": "Brews of the Greyhollow Taproom",
        "author": "Bess, tapkeeper of Greyhollow",
        "pages": [
            (
            "There are four drinks in this house and they are all ale, because the word beer makes "
            "the tax man curious. Small ale is for the field and for children and for anyone who "
            "has to work after noon: two parts water to one part wort, no hops worth the name, four "
            "days and it is ready. Table ale is what I sell to carts: one to one, a handful of hops "
            "to the barrel, ten days. Black ale is for winter and for funerals: the barley roasted "
            "in the oven until it is the colour of a horse chestnut, and it will put a grown man on "
            "his back like a calf. And the fourth is the one my father called the widow, which is "
            "the first runnings of the mash, unwatered, and which I sell only to two men in this "
            "village and one of them is the smith."
            ),
            (
            "Hops come from Amberfield by the cart and cost six pennies the pound in a good year "
            "and eleven in a bad one, and any year the road is closed they cost whatever the carter "
            "says. Do not use hops that smell of cheese. Do not use hops that have gone brown at "
            "the edges unless you have nothing else, and if you have nothing else, use less and "
            "boil longer. The water matters as much as the grain. Greyhollow well water is hard and "
            "makes a clear, bitter ale that keeps six weeks. The water out of the stream by the "
            "mill is soft and makes a cloudy ale that is ready sooner and dies in a fortnight. I "
            "have brewed with both for twenty years and I keep two barrels of each at all times "
            "because a cart that wants a drink wants a drink now."
            ),
            (
            "The yeast is the whole of it and the yeast is where I have lost the most sleep. My "
            "mother kept a jar of it on the shelf and fed it with a spoon of flour every Sunday, "
            "and that jar went to her mother and to hers, and when it spoiled we lost four barrels "
            "and a month of trade. Now I keep three: one working, one resting in the cold, and one "
            "dried on a board in the loft in case the roof comes off. A yeast that smells of apples "
            "is good. A yeast that smells of vinegar is finished; throw it out and do not weep. "
            "Start every brew warm and let it cool as it works, and if it works too fast, the ale "
            "will taste of pear drops and the carters will notice before I do."
            ),
            (
            "Food, since the house sells it and the ale is the reason they come back. Brown bread, "
            "thick, with the crust on the bottom because the oven floor is hotter at the back. "
            "Cheese from Coldwater, salted and pressed, which keeps through the summer and which "
            "the city men call peasant cheese and buy two of. Pottage in the pot from the third "
            "hour: barley, onions, a bone if there is a bone, and whatever the garden gives that "
            "day. I do not put turnip in it in the wet months and I will not explain why. On feast "
            "days, a pie of mutton and apple with the fat sealed under a lid of hard dough, and the "
            "dough is a dish, not a crust, and it is eaten with a spoon by people who know what "
            "they are doing. Salt is the whole of the keeping and the whole of the cost, and I buy "
            "it by the barrel from the coast carts and hide it in the cellar from the boy who sells "
            "it on."
            ),
            (
            "The rules of this house, written on the beam where a man can read them when he is "
            "standing: no blades on the tables, no settling of debts after the second barrel, no "
            "songs about the dragon, and no talk of the war in the east while the fire is lit. A "
            "taproom is not a court. If two men have a quarrel they take it to the green and I keep "
            "their ale warm. If a rogue comes in with ash on her boots, she eats first and pays "
            "after. Nanni of Oakhaven ate here in the winter and told us about the throne, and I "
            "will tell you what I told her: everyone in this village has a story about the dragon "
            "and not one of them has been within a hundred miles of Ember Peak. That is why the "
            "fourth drink exists."
            ),
        ],
    },
    "a6_long_road_songs": {
        "title": "Songs of the Long Road",
        "author": "Collected by Halden the carter, sung badly",
        "pages": [
            (
            "THE CARTER'S MORNING. Sung to a walking pace, one line per step, and the whole point "
            "is that a man forgets he is walking. First verse: Up before the sun, up before the "
            "bread, / six wheels on the road and a fifth wheel in my head. / Greyhollow to the "
            "crossing is a day and a half, / and the nag knows the way better than the staff. "
            "Second verse: If the axle holds and the tariff's low, / I will be in Amberfield before "
            "the crows. / If the axle breaks I will sit and swear, / and mend it with a strap and a "
            "length of hair. The last line is nonsense and every carter in the east sings it, and "
            "no two of them agree on what the length of hair is. I have asked. I have been lied to."
            ),
            (
            "THE WIDOW'S LAMENT. A funeral song, and it is sung on the walk to the ground, not at "
            "it. Slow, and the second line is always lower than the first: The house is swept and "
            "the fire is low, / and the chair by the door will not know. / I have set the bread and "
            "I have set the salt, / and the one who would eat it has called a halt. There are nine "
            "verses in the full song and only four are ever sung, because the fifth is about the "
            "debts of the dead and the family does not want it sung in front of the neighbours. My "
            "mother knew all nine. She sang the fifth once, at the burial of a man who owed her "
            "father money, and the whole village stood in the rain and did not say a word, and the "
            "widow paid the debt within the week."
            ),
            (
            "RIDDLES FOR THE ROAD. A carter who cannot sing a riddle is a carter who rides alone. "
            "First: I have a mouth and never speak, a bed and never sleep, and I carry men who "
            "never walk. What am I? Answer: a river. Second: The more you take from me, the bigger "
            "I get. What am I? Answer: a hole. Third: I go up the hill and down the hill and never "
            "move. What am I? Answer: the road. Fourth: My father has a son who is not my brother. "
            "Who is it? Answer: me. The fourth one has started three fights that I have seen. Warn "
            "the young men before you ask it, and if a man answers all four before the ford, he has "
            "been on the road before and is probably a deserter. My father told me the fourth one "
            "at the ford when I was nine, and I have never once heard it asked without a man going "
            "quiet and looking at his boots."
            ),
            (
            "THE SALTGLASS HAULING SONG. Only sung on the coast road, because it is about the sea "
            "and inland men get it wrong. Heave and the tide goes out, / heave and the tide comes "
            "in, / the salt is heavy and the coin is light / and the sea keeps what the sea takes "
            "in. The chorus is not words. It is a sound, low and long, and it is written here as "
            "hohhh and that is not right but it is as close as a page can come. On the second verse "
            "the men stamp on the third beat and the cart shafts jump, and if you are standing near "
            "the cart when it starts you will be standing somewhere else when it ends. I learned it "
            "from a corsair's cook who had been pressed into the salt trade and who sang it with "
            "his eyes shut."
            ),
            (
            "A WARNING ABOUT SINGING. There are songs you do not sing in certain places and this is "
            "not superstition, it is manners. Do not sing the dragon songs in Oakhaven. Do not sing "
            "the carters' songs in a taproom where the tapkeeper has lost a brother on the road. "
            "Never sing the third verse of the Widow's Lament at a wedding, whatever the drink has "
            "told you. And do not, under any circumstance, sing the Steppe marching song in "
            "Ashfall, because the Steppe men took the tune from the Ash King's herald and the words "
            "they put to it are not words the throne has forgiven. I sang it once in a hall in "
            "Emberfall and a very old woman put down her cup and left, and the room went quiet, and "
            "I have not sung it since. I hum it in the barn sometimes, where nobody can hear the "
            "words and the cows do not care either way."
            ),
        ],
    },
    "a6_nine_letters": {
        "title": "Nine Letters to a Soldier",
        "author": "Maren of Coldwater, never sent",
        "pages": [
            (
            "FIRST LETTER. To Corin, at the wall by Morrow Keep. They tell me the post goes out on "
            "the second day of the month and I have missed it twice, so this will reach you when it "
            "reaches you. The lambing went well. Nine live and one that I had to pull myself at the "
            "third hour with a rope and my sleeves rolled up past the elbow, and I will spare you "
            "the details because you always go green at the details. Your mother is well and says "
            "you are to eat. The roof over the byre leaks at the north corner and I have put a "
            "board under the worst of it, which will hold until you are home. Do not do anything "
            "brave. There is no prize in this village for bravery and I have no use for a hero who "
            "cannot lift a gate."
            ),
            (
            "THIRD LETTER. The second letter I burned, because I wrote it angry and you would have "
            "read the anger and not the rest. Here is the rest. I am not angry that you went. I am "
            "angry that you went without telling me to my face, and I am angry at the captain who "
            "stood in the square and said the wall needed every man between sixteen and forty, as "
            "if a wall could not wait a month. Two of the Thornby men have come back. One of them "
            "has a hand that does not close. He sits in the sun by the well and the children bring "
            "him apples and he tells them the wall is high and the food is bad, and I listen from "
            "the doorway because he does not tell me anything else. He is kind, and he is not you, "
            "and I am tired of being grateful for it."
            ),
            (
            "FIFTH LETTER. A thing happened that I must write down or I will think about it all "
            "night. The grey horse got out through the gap in the fence where the post rotted, and "
            "went up the lane to the crossroads, and stood there in the rain for an hour like it "
            "was waiting for a cart. I went up with a halter and it would not come, and then it did "
            "come, and it walked beside me all the way home with its head down. I do not know what "
            "that means. Your mother says it means nothing and horses are stupid, and she is "
            "usually right. But I stood at the crossroads with the rain on my face and thought: he "
            "is standing somewhere in the rain too, and there is no halter for him. Write to me. "
            "Even three lines. I did not know what to do with my hands all evening."
            ),
            (
            "SEVENTH LETTER. They read the list in the square today. Your name was not on it. I "
            "want you to know that I did not cry in the square, and that I cried in the byre after, "
            "and that the byre is a good place to cry because the sheep do not care. The list had "
            "eleven names and I knew four of them. Old Wend's grandson is on it. I have not gone to "
            "Wend's door yet. I will go tomorrow with bread and I will not say anything clever, "
            "because there is nothing clever to say. The harvest is in and it is a good one and "
            "there is no one to tell about it except you, and you are not here, and this is the "
            "worst of it, this ordinary thing, that a good harvest has nowhere to go. I told the "
            "sheep about it and they were not interested."
            ),
            (
            "NINTH LETTER. I am sending this one. It is the ninth and the others are in the bottom "
            "of the chest with the wool, and if you come home you may read them all and be angry "
            "with me for the third one. If you do not come home I will burn the chest. The road "
            "east is open again and there is a carter who says he will take letters as far as "
            "Highspire for two pennies, so this will go. The chest is under the window now, where "
            "it is dry. Corin, the byre roof is mended properly now, and the grey horse is fat, and "
            "your mother has taken to sitting on the step in the evening with her hands in her lap. "
            "Nothing is finished here. Nothing is decided. Come home and we will argue about the "
            "fence."
            ),
        ],
    },
    "a6_trial_wick_tanner": {
        "title": "The Trial of Wick Tanner",
        "author": "Clerk Ossric, assizes of Thornby",
        "pages": [
            (
            "THE CHARGE, read aloud in the hall of the assizes on the fourth day of the ninth "
            "month. That Wick of Thornby, tanner, did on the night of the feast of the first loaf "
            "take from the common herd one black ewe belonging to the widow Alse, and did slay the "
            "said ewe, and did sell the hide in the market at Greyhollow for nine pennies, against "
            "the peace and against the custom of the village. The accused stood and said only that "
            "he had bought the hide and could not prove it. The hall was full. Two men were "
            "standing at the back because there were no seats, and the widow sat on the front bench "
            "with her hands folded, and did not look at the accused once in the whole of the day. "
            "The clerk had written the charge out twice, because the first copy had a blot on the "
            "word ewe."
            ),
            (
            "THE EVIDENCE. First, the herd boy, aged eleven, who said he counted twenty-three at "
            "dusk and twenty-two at dawn and could name every one, and who named them, and the hall "
            "waited while he did it. Second, the carter from Greyhollow, who said a man brought a "
            "black hide into the yard before dawn and he did not see his face but the man wore a "
            "tanner's apron and his hands were stained. Third, the widow Alse, who said her ewe had "
            "a notch in the left ear from a dog, and that the hide in the yard had the same notch. "
            "The bailiff produced the hide. The notch was there. Wick looked at the floor. His "
            "wife, who had not been called, stood up at the back and said that any hide can be "
            "notched, and the clerk wrote that down, because a thing said in the hall is a thing in "
            "the record, whether it helps or not."
            ),
            (
            "THE DEFENCE. Wick spoke for himself, badly. He said he had been at the tannery all "
            "night with the vats and that the vats take watching. Asked whether any man had watched "
            "with him, he said no. Asked why he had told the bailiff on the first day that he had "
            "been at his mother's, he said he had been confused. This was the moment the hall "
            "turned. A man may be a thief or a fool and the village will forgive either, but a man "
            "who tells two stories has told you which one is true. His wife said again that any "
            "hide can be notched, and the clerk records that she was right, and that the point was "
            "not the notch. The point was the nine pennies in his purse, and the purse was counted, "
            "and there were nine pennies in it. The clerk wrote that down too."
            ),
            (
            "THE VERDICT, given by the elder of Stonecross sitting with two neighbours, as the "
            "custom is. Guilty of the taking and the slaying. The court did not find that he had "
            "sold the hide, though it could not find that he had not. Sentence: he shall return to "
            "the widow a ewe of the same year and the same fleece, and shall pay her nine pennies, "
            "and shall stand in the square on three market days with the hide over his shoulder, "
            "and shall not keep a flock of his own for two years. The elder said, and the clerk "
            "wrote it: We do not hang a man in this village for a sheep. We make him carry it. Any "
            "man who wants to know what we think of stealing will look at him on market day and "
            "read it in his face."
            ),
            (
            "AFTER. Wick carried the hide on the first market day and the second, and on the third "
            "he did not come, and the bailiff went to his house and found him gone to Ironhaven "
            "with the cart. His wife stayed. She paid the nine pennies out of the tannery, and she "
            "keeps the vats now, and the vats are better kept than they ever were. The widow Alse "
            "has her ewe and has named it Wick, which the village thinks is very funny and which "
            "the widow does not think is funny at all, and which she has said so, twice. The clerk "
            "adds a note for whoever reads this record in a hundred years: the law of a village is "
            "not the sentence. It is the three market days, and the neighbours standing in the rain "
            "to watch. The sentence is only what we write down."
            ),
        ],
    },
    "a6_will_alder_fenn": {
        "title": "The Will of Alder Fenn",
        "author": "Written by Alder Fenn, miller of Stonecross",
        "pages": [
            (
            "In the name of the light that comes up over the east field. I, Alder Fenn, miller of "
            "Stonecross, being of sound mind and bad lungs, set down what is to be done with what I "
            "have. I do this in my own hand so that no clerk may improve it. The mill and the mill "
            "house and the orchard behind it go to my son Hal, and if Hal is dead before me, to his "
            "daughter Nessa, and if Nessa is dead before me, to the village, on condition that the "
            "village grinds the poor grain free on the first day of the week forever. That "
            "condition is not a kindness. It is a debt. My father took the poor grain at half price "
            "and I have taken it at half price and neither of us ever said a word about it, and I "
            "am saying it now so that it is written."
            ),
            (
            "To my daughter Maren, who married into Coldwater, the chest in the north room and "
            "everything in it, which is her mother's linen and forty pennies and a knife with a "
            "bone handle. The knife is not worth forty pennies. Take it anyway. To my grandson "
            "Corin, who is at the wall, my boots, my wool coat, and the small book of the moon and "
            "the fields in the drawer of the mill, which he will not understand until he is thirty "
            "and then will not be able to put down. If he does not come back, the book goes to "
            "Nessa, and Nessa is to give it to her own children and not to the temple, whatever the "
            "temple offers. She has her mother's temper and her mother's hands, and she will keep "
            "the book better than Corin would."
            ),
            (
            "The millstone is mine and not the village's and I want this written plainly because it "
            "has been argued before. A millstone is bought with coin and carried on a cart and the "
            "mill is only the house it sits in. The upper stone goes to Hal with the mill. The "
            "lower stone goes to the village, and let it lie in the square with the old well cover "
            "on it, because a lower stone that is not worn in with its pair is worth the price of a "
            "cart and nothing more, and Hal will not need it if he is grinding poor grain free on "
            "the first day of the week, which he will complain about, and which is the point. I "
            "have said that twice now. A dying man repeats himself. Bear with me. Hal has heard "
            "this once already and said nothing, which is the most I can ask of him."
            ),
            (
            "The debts I owe, which are few: eleven pennies to the smith of Greyhollow for a tyre, "
            "four to Bess the tapkeeper for ale at my wife's burial, and a barrel of good flour to "
            "Elder Rowan of Oakhaven for a kindness done in a bad winter that I have never been "
            "able to repay in coin. The debts owed to me: two years of milling from the Fenns of "
            "the north field, which I forgive, because they have three children and one cart. If "
            "any man comes to my son with a paper that says I owe him money, and the paper is not "
            "in this will, then he is a liar and Hal is to shut the door on him and not argue. I "
            "have never been a rich man and I will not be made a poor one after death. Let the "
            "smith be paid first, and the tapkeeper, and then the rest of you may argue."
            ),
            (
            "And last, the thing I have put off. My wife's grave is in the east corner and there is "
            "room beside it. I want the plain stone, the one with nothing on it but the name and "
            "the year, and I want the bell rung twice, not three times, because three times is for "
            "the gentry and I have heard it said that I thought myself one. Do not sell the bees. "
            "The bees go with the orchard and the orchard goes with the mill and the whole of it "
            "goes to Hal, who is a better miller than I was at his age and who will be a worse one "
            "at mine, as every son is. Signed Alder Fenn, miller, in the presence of my neighbour "
            "Watt and the boy who fetches the water. The boy is nine and cannot read and has agreed "
            "to say that he saw it, which is all a will needs in this village."
            ),
        ],
    },
    "a6_thornby_wives": {
        "title": "What the Wives of Thornby Know",
        "author": "Set down by Sela, who hears everything",
        "pages": [
            (
            "The miller's wife is not the miller's wife. This is not a scandal, it is a fact that "
            "the whole village knows and nobody says, and I am writing it down because I am "
            "sixty-one and my knees have stopped being interested in the consequences. The woman in "
            "the mill house is the miller's sister, and the woman he married is in the north room "
            "with the shutters closed and has been for four years. Why? Because the sister can "
            "count and the wife cannot, and a mill that cannot count is a mill that is robbed by "
            "every carter on the road. The priest knows. The priest has been in the north room and "
            "come out and said nothing, and whatever he said in there is between him and her and "
            "the wall. I have carried a jug of water up to that door myself, and the shutters were "
            "closed, and the water was taken in, and nobody asked me in."
            ),
            (
            "The widow Alse's fence was moved three feet into the common in the spring and moved "
            "back in the autumn, and the man who moved it back was not the bailiff, it was her own "
            "son, at night, with a crowbar, and he did it badly and there is a bend in the post "
            "that everyone can see. Nobody has mentioned the bend. This is how a village does its "
            "law when the law would cost too much. You let a man make a thing right badly and you "
            "do not look at the post. If he had not moved it back there would have been a hearing "
            "and the hearing would have gone against her, because the common is the common, and her "
            "son knew it, and that is why he was out at night with the crowbar instead of asleep."
            ),
            (
            "The clerk Ossric has money and nobody can work out where it comes from. He is paid "
            "four pennies a page by the assizes and he writes maybe twenty pages a year, and yet he "
            "has a good coat and his daughter has a good coat and there is a horse in his stable "
            "that a clerk should not own. The story is that he writes letters for people who cannot "
            "write and charges them what the letter is worth to them, which for a letter to a son "
            "at the wall is more than for a letter to a cheese merchant. He also reads the letter "
            "aloud for a penny more, and that penny is worth every coin of it, because a letter "
            "read aloud is a letter the whole house can hear at once. I have paid him myself, "
            "twice. He is not a thief. He is a man who has noticed that a letter that arrives is "
            "worth more than a letter that does not."
            ),
            (
            "The stranger who came in the wet month and stayed at the taproom for nine days: he "
            "asked about the old road to the east and whether the bridge at the ford was standing, "
            "and he paid in city coin, and he had a mark on his hand like a burn in the shape of a "
            "crescent. He said he was a peddler. He had no pack. On the ninth day he was gone and "
            "he had left a knife on the windowsill of the taproom, good steel, and Bess has it "
            "behind the bar and will not sell it and will not say why. Two of the wives think he "
            "was a deserter from the east wall. One thinks he was looking for a person, not a road. "
            "I think a man who asks about a bridge and carries no pack is measuring something, and "
            "I have written the date down."
            ),
            (
            "The last thing, and then I will put the pen away. The children are right about the "
            "lights in the marsh. I went out to look, in the second week of the wet month, with a "
            "lamp and a stick, and I saw four of them, low over the water, moving together like a "
            "hand of cards being turned. They are not the dead and they are not the dragon and they "
            "are certainly not money, whatever the man from Greyhollow says. They are cold to the "
            "face at a hundred paces. I came home. I did not tell my husband, because he would have "
            "gone out with the dog, and the dog is old. When you read this, if the lights are still "
            "there, do not follow them and do not let the children go down to the water to count "
            "them. I have written the date down twice, in two different books."
            ),
        ],
    },
    "a6_childrens_tales": {
        "title": "Tales for Small Children",
        "author": "Nanny Orla of Oakhaven, told to her grandchildren",
        "pages": [
            (
            "THE GIRL WHO COUNTED CROWS. There was a girl in Millbrook who could not sleep unless "
            "she had counted the crows in the field, and one evening there were eleven and in the "
            "morning there were twelve. She told her mother and her mother said it was the light. "
            "She told her father and her father said it was a different crow. So she went out to "
            "the field herself and counted again, and the twelfth crow turned its head all the way "
            "round without moving its body and said her name. She did not run. That is the part of "
            "this story that matters, children, because a girl who runs from a crow is a girl who "
            "will run from everything. She said: I know your name too, and the crow did not like "
            "it, and it flew away, and there were eleven in the morning and eleven that night and "
            "she slept."
            ),
            (
            "THE MILLER'S DEBT. A miller in Stonecross had a bad year and borrowed a sack of grain "
            "from a man he met on the road, and the man said, only sign here, and the miller "
            "signed, and the man was not a man. For three years the miller paid and for the fourth "
            "year there was no grain, and the man on the road came to the mill and said: I will "
            "take the mill instead. The miller's daughter heard this and she went down to the mill "
            "and she said to the man: what does the paper say? And he showed her, and she read it, "
            "and she said: the paper says a sack of grain, and here is a sack of grain, and she put "
            "one on the table. It was not the same sack. It was a sack, and a paper that says a "
            "sack is a paper that says a sack. The man took it and went away and was never seen "
            "again. Read what you sign. That is the whole of it."
            ),
            (
            "THE STONE THAT WALKED. On the ridge above the Ashen Steppe there is a stone the size "
            "of a cart, and the shepherds say it moves one pace a year, and if you sit by it all "
            "night you will hear it thinking about moving. A boy from the steppe sat by it three "
            "nights and on the third night the stone said: why are you here? And the boy said: to "
            "hear you move. And the stone said: I have moved nine hundred paces in nine hundred "
            "years and no one has ever heard me. And the boy said: I have heard you. And the stone "
            "was quiet for a long time and then it said: then I will stop. And it has not moved "
            "since, and the shepherds say it is the boy's fault, and the boy is a very old man now "
            "and says it is the best thing he ever did."
            ),
            (
            "THE LAST CANDLE. There was a house at the edge of Hollowmere where a candle burned in "
            "the window every night for eleven years, and no one lived there. The story is that a "
            "woman lit it for her husband who went to the wall and never came back, and that she "
            "died in the third year, and the candle went on burning anyway, and the village was "
            "afraid of it and left it alone. Then a rogue came through, a woman with a blade, and "
            "she looked at the candle and she went in, and she came out and she said: there is no "
            "candle. There is a lamp, and it is burning oil, and there is a barrel of oil under the "
            "floor, and it will burn for another two years and then it will go out by itself. "
            "Nobody believed her. The candle is still in the window. This story has no ending and "
            "that is why I tell it last."
            ),
            (
            "A WORD TO THE ONE WHO READS. These tales are for the dark part of the evening, when "
            "the fire is low and the small ones are bargaining for one more. Tell them slowly. Let "
            "them interrupt. Do not tell the fourth one to a child who has lost someone in the same "
            "year, and if you forget, and the child cries, sit with them and do not say it was only "
            "a story, because they know it was only a story and they are crying for the person and "
            "not the candle. My grandmother told these to me in a kitchen with a bad roof, and I "
            "have told them in this village for forty years, and I will be in the story soon "
            "enough. Then it will be your turn to tell it, and you will get the crow wrong, and the "
            "children will correct you."
            ),
        ],
    },
    "a6_hedge_remedies": {
        "title": "Remedies of the Hedge",
        "author": "Mother Ives of Fenwick, hedge-witch",
        "pages": [
            (
            "I am not a physician and I will not pretend to be one, because a physician will take "
            "your money and then tell you that the fever must run its course, and I will tell you "
            "the same thing for nothing and also tell you how to make the running easier. My mother "
            "was a hedge-witch and her mother before her, and neither of them could read, and the "
            "whole of their knowledge was in their hands and now it is in mine and soon it will be "
            "in this book, which is why I am learning my letters at sixty. Begin with the fever. "
            "Willow bark, a thumb's length, boiled in a quart of water until it is half gone. Cool "
            "it. Give it in cupfuls, not all at once. A fever is not an enemy to be killed, it is a "
            "river in flood, and your work is to keep the banks from going."
            ),
            (
            "For a wound that has gone grey, and you will see this in anyone who has been near the "
            "crypt or fought a wraith: hot water, salt, and time, in that order and repeated. Wash "
            "it until the water runs clean and then wash it again. Pack it with a paste of yarrow "
            "and honey and change the paste twice a day. If the grey line moves past the second "
            "joint, send for the temple and do not be proud. I have saved four people this way and "
            "lost one, and the one I lost was a man who would not let me cut the paste away because "
            "it hurt, and he was fifty years old and afraid of a little pain. Pain is information. "
            "Let it speak. And if the wound smells sweet, you are too late for paste, and that is "
            "the temple's business and the temple will tell you the same."
            ),
            (
            "For the cough that stays: a spoon of honey, a spoon of vinegar, and a pinch of pepper "
            "in warm water, three times a day, and sleep sitting up with two pillows. For the "
            "stomach that will not settle: mint, and nothing else for a day, and then bread and no "
            "butter. For the ache in the joints in the wet months: nettle tea and a wool wrap and a "
            "fire that is not too hot, because a hot fire in a cold room makes the ache worse and "
            "everyone does it anyway. For the sleepless child: warm milk, a story, and the door "
            "left a little open. For the sleepless grown man: work. I mean it. A man who cannot "
            "sleep and has not carried a bucket in a week is not sick, he is idle, and idleness is "
            "a sickness that a bucket cures better than my whole cupboard."
            ),
            (
            "Things I will not do. I will not set a bone. I will not cut for the stone. I will not "
            "give a woman anything to bring on a child she does not want, not because I think it is "
            "wicked but because I have seen what happens when it goes wrong and I am not skilled "
            "enough to make it go right. I will not touch a man who has been bitten by something "
            "with a name, because that is the temple's work and the temple has the books. And I "
            "will not be paid in advance, because a healer who is paid before the work will always "
            "find a reason the work is done. Bring me bread, or eggs, or a coin if you have one, "
            "and bring it after, and if it went badly bring it anyway and tell me the truth about "
            "it."
            ),
            (
            "The last page is for whoever takes this book after me, which will be my granddaughter "
            "Rea if she has the stomach for it and the smith's girl if she does not. Write your own "
            "cures in the back. Do not cross mine out. If one of mine fails, write beside it what "
            "you did instead and the year, and do not soften it, because a kind lie in a healer's "
            "book kills the next patient. And keep the jar of honey separate from the jar of "
            "grease, whatever the label says, because in the dark they look the same, and I have "
            "made that mistake once and the man forgave me and I have not forgiven myself. Good "
            "luck. Wash your hands. Wash them again. The book goes to Rea, and if she will not have "
            "it, it goes to the temple, and the temple will make a copy and lose the copy, and then "
            "Rea can have the idea that she was clever."
            ),
        ],
    },
    "a6_rites_of_darkening": {
        "title": "The Rites of the Darkening",
        "author": "Brother Anselm, keeper of the rites",
        "pages": [
            (
            "When a person dies in a village, four things must happen before the second night and "
            "they must happen in order. The body is washed and laid with the feet toward the door. "
            "The mirror is covered, or turned to the wall if it cannot be covered. The clock, if "
            "there is a clock, is stopped. And a watcher is set, who must not be of the household, "
            "because the household is grieving and a grieving person will fall asleep in the chair "
            "and then wake in the dark and frighten themselves badly. These are not superstitions "
            "and I will not have them called so. They are the smallest acts of a custom that has "
            "kept the living sane for longer than any of our books. I have been asked why the feet "
            "go toward the door, and I have answered honestly every time: because that is the way "
            "out, and in a house full of people it is the only thing the dead still need."
            ),
            (
            "The washing is done by women of the household and one neighbour, in warm water with a "
            "little rosemary. Speak to the body while you do it. Not prayers, not yet. Speak of "
            "ordinary things. Say that the water is warm, and that the cloth is clean. My mother "
            "washed eleven people in her life and she said the speaking is for the living, not the "
            "dead, and that a room where nobody speaks while a body is washed is a room that will "
            "be remembered for the silence rather than the person. Dress the body in its own "
            "clothes. Do not buy new ones. A village that buries its dead in new cloth is a village "
            "that will soon be burying them in old cloth. Comb the hair. Cut nothing. If a lock is "
            "wanted by the family it is cut before the washing and not after, and the person who "
            "wants it asks the household first."
            ),
            (
            "The watcher sits from dusk until the first light, with one candle and no fire, and "
            "does not sleep. This is the hardest duty of the village and it is given to the young, "
            "because the young can sit up all night and be useless the next day and no one minds. "
            "The watcher does not have to pray. The watcher must simply be there, and must not let "
            "the candle go out, and must tell the priest in the morning if anything happened that "
            "he cannot explain, and must not be ashamed if nothing happened at all. Nine watchers "
            "in ten report nothing. The tenth reports a draught, a cat, or a sound in the roof, and "
            "the priest writes it down and does not make a story of it. Seven years ago a watcher "
            "in Millbrook reported a sound in the roof, and the household found a loose tile, and "
            "the whole village knew within a day, and the roof was mended before the burial."
            ),
            (
            "At the ground, the order is: the household first, then the neighbours, then the "
            "village, then the stranger, who stands at the back and may leave before the earth is "
            "filled. The first earth is thrown by the household and it is thrown by hand, not with "
            "a spade, and it is thrown badly, and that is correct. A spade is a tool and a hand is "
            "a person. The bell is rung twice for a common person and three times for the gentry, "
            "and I have argued with three villages about this and lost twice. After the filling, "
            "the household goes home by a different road than the one it came by, and eats, and the "
            "eating is not disrespect, it is the body insisting on its business, and anyone who "
            "says otherwise has never buried a parent. The different road is not for fear of the "
            "dead. It is so that the household does not walk past the empty chair at its own door "
            "on the way home."
            ),
            (
            "On the year's end, the household lights a candle at dusk and sets a place at the table "
            "and does not eat from it. In the morning the plate is taken up and the food given to a "
            "neighbour who has less. This is the whole of the rite and it takes ten minutes, and it "
            "holds a family together for a year. I have seen it done for a child by parents who "
            "could not speak to each other without shouting, and they spoke at that table. I do not "
            "know what happens after death and I will not pretend to. I know what happens after a "
            "death, and that is this: we wash, we watch, we throw the earth badly, we walk home "
            "another way, and we set one empty place. That is the rite. It is enough. I have kept "
            "it for forty years and the only part I would change is nothing. Say the name of the "
            "dead out loud at the table on that night, and that is the whole of the rest of it."
            ),
        ],
    },
    "a6_first_loaf": {
        "title": "The Feast of the First Loaf",
        "author": "Steward Halvard of Amberfield",
        "pages": [
            (
            "The feast of the first loaf is the oldest feast in the east and the least understood "
            "by the cities, who think it is a harvest festival and hold it in the wrong month. It "
            "is not the harvest. It is the first bread made from the new grain, which in Amberfield "
            "comes eleven days after the last cart, and it is eaten in the field, at dusk, at the "
            "edge of the stubble, before anything is carried to the barn. The point of it is that "
            "the grain is not yours until you have eaten some of it where it grew. Every year a few "
            "city men laugh at this and every year a few of them are invited and stop laughing. The "
            "old people call it eating the field, and a village that has stopped eating its field "
            "will sell its field within a lifetime, and I have seen it happen twice."
            ),
            (
            "The loaf itself is not good bread. It is made from the first grinding, which is "
            "coarse, and it is baked on a stone over a fire in the field, and it comes out flat, "
            "dark, and full of husk. Nobody eats more than a piece. The eldes cut it into as many "
            "pieces as there are households and the pieces are not equal and nobody complains, "
            "because the unequal piece is the point: the family that got the small piece this year "
            "will get the large one next year, and if it did not, the field warden would hear about "
            "it in a way he would not enjoy. With the bread there is new ale, which is cloudy and "
            "sweet, and there is a bowl of salt, and every person takes a pinch of salt and puts it "
            "in the ale and drinks. The salt comes from the coast and is the only thing on the "
            "table that this village did not grow, and someone always says so, and someone always "
            "answers that salt is the taste of work."
            ),
            (
            "Before the eating, the field warden reads the tally. This is the part the cities would "
            "ban if they could, because the tally is read aloud and it names every household and "
            "how much it brought and how much it owes. Amberfield read a tally last year that began "
            "with the widow Sarn, who brought eleven sheaves and owed four pennies on the mill, and "
            "ended with the steward's own household, which brought ninety and owed nothing, and the "
            "reading took most of an hour and no one left, and no one spoke, and when it was "
            "finished the widow was given the first piece of the loaf. That is the whole of the "
            "politics of this village, done in the open, once a year, in front of everyone. There "
            "is no vote. There is a reading, and a piece of bread, and a village that has heard its "
            "own numbers."
            ),
            (
            "The songs come after the eating and they are not the songs of the cities. There is the "
            "sheaf song, which has no words for the first verse and a stamp for the second. There "
            "is the lament for the field that failed, which is sung only if a field failed, and "
            "last year it was sung and the man whose field it was stood with his hat in his hands "
            "and then went and sat by the fire and was given the largest cup. There is the long "
            "song of the nine months, which is sung by the oldest woman present and takes until the "
            "moon is up, and every verse is about a month and one of the verses is about a month "
            "that has no work in it and everyone laughs at that verse, every year, at the same "
            "place. The young people think the song is endless. When they are old they will find "
            "that it is the same length as the year, and no longer."
            ),
            (
            "In the morning the stubble is burned, or turned in, and the feast is over and the year "
            "turns. A household that has eaten the first loaf and heard the tally and sung the nine "
            "months is a household that knows where it stands. I have kept this feast for "
            "thirty-one years and I have never once had to explain it to a person who was there. It "
            "is only the ones who were not there who need the explanation, and they are always the "
            "ones who say that the country has no customs worth keeping, and they say it at a table "
            "in a city, in a month when the grain is still standing and the loaf is still a field. "
            "I will keep the feast next year as I kept it last, and the boy who stamps in the wrong "
            "place will be the one who reads the tally when I am gone."
            ),
        ],
    },
    "a6_wedding_account": {
        "title": "The Millbrook Wedding Account",
        "author": "Meg of Millbrook, kept for her daughter",
        "pages": [
            (
            "The betrothal was in the second month and it was done at the door of my house, not in "
            "the temple, with the two fathers and a witness and a jug of ale, and the terms were "
            "spoken out loud so that nobody could later say they had not heard them. The terms: "
            "four acres on the west side, one cow, the bed and its frame, and the sum of nine "
            "pennies a year from the mill for three years, which was my father's idea and which has "
            "turned out to be the best thing in the whole arrangement, because a cow dies and acres "
            "can flood and nine pennies a year is nine pennies a year. The witness was the clerk, "
            "who wrote it down, and charged two pennies for the writing and one for the walk. The "
            "clerk's walk is six miles, and he has a horse now, and he still charges for the walk, "
            "and my father paid it without a word, because a written thing is worth a horse."
            ),
            (
            "The wedding itself was on the fourteenth day of the sixth month, which was chosen by "
            "the priest and was also, by pure chance, the day after the fair, so the whole village "
            "was still in a mood to celebrate and half of Greyhollow came as well and ate for free, "
            "which I have not forgiven. The bride wore her mother's blue and a garland of rosemary, "
            "and the groom wore a coat that belonged to his uncle and that was too long in the "
            "sleeve and everyone could see it, and it rained at the exact moment of the vows, which "
            "the old women said was luck and the young men said was a wet coat. The priest said "
            "afterwards that rain on a wedding is the sky washing the road for the couple, and the "
            "groom said the road was not the thing that was wet. He is a fool, but he is a funny "
            "fool, and a funny fool is worth more at a wedding than a dry coat."
            ),
            (
            "The feast: two pigs, one of them ours, a sheep from the Fenns in payment for the mill "
            "work, bread for four days baked in three ovens, a cheese that was meant for the "
            "assizes, and ale that ran out at the ninth hour so that the last hour was beer from "
            "the taproom at full price, which cost more than the pigs. There was a pie of apples "
            "and honey that the bride's aunt made and that was the only thing anybody talked about "
            "afterwards. There was dancing in the barn until the candles went, and there was a "
            "fight at the door, and the fight was between two of my cousins about a debt that had "
            "nothing to do with the wedding, and the bailiff broke it up and made them shake hands "
            "in front of everyone, which they did, and then did not speak for two years. They speak "
            "now, after a funeral, which is the usual way of it."
            ),
            (
            "The gifts, written down because I am told I will forget and I do not believe it but I "
            "am writing them anyway: a hen and six eggs in a basket, a length of good cloth, a "
            "knife, a cheese, a jug, a stool, four pennies, and from the miller a sack of flour "
            "with a riband tied round it, which was the best gift and cost him least. The priest's "
            "gift was the reading of the blessing, and he was given a goose for it. The lord's "
            "steward sent nothing, and it was noted, and it was noted by everyone, and my daughter "
            "will remember it when the steward's son is betrothed, and that is how a village keeps "
            "its accounts. The stool is in the kitchen still, and one leg is shorter than the "
            "others, and my daughter will not let anyone mend it."
            ),
            (
            "What I would tell a girl about to be married, and I have told mine and she listened "
            "for about half of it: get the terms written. Get the witness sober. Do not spend the "
            "nine pennies in the first year to buy a bed you already have. Find out what your "
            "husband does when he is angry before you find out in front of the village. And when "
            "the day comes, and something goes wrong, and something always goes wrong, let it go "
            "wrong and eat your pie, because the pie is the only part of the day that anyone will "
            "still be talking about in twenty years, and the fight at the door will be a story that "
            "your cousins tell badly and without paying for a thing. Write your own account. My "
            "mother did, and I have read hers nine times, and each time I found one more thing she "
            "spent no words on and did not need to."
            ),
        ],
    },
}
BOOKS["herbalist"]["pages"].append(
    "Winter is the hard season and not because of the cold. In winter the moonpetal is gone, the "
    "bitterroot is under the frost, and the only thing left in my cupboard is what I put there in "
    "the autumn while everyone was healthy and no one thought to help. So I will say it plainly to "
    "whoever reads this: gather in the good months for the bad months. Fill the jar before the "
    "fever, not after.\n\nIf you have nothing and someone in your house is burning up, use what "
    "the road offers. Willow bark in cool water brings a fever down slowly and will not cure it. "
    "That is honest work. A cure is rare and a slow easing is common, and a healer who promises the "
    "first is selling something they do not own.")

BOOKS["saltglass"]["pages"].append(
    "Ninth month, the storm. The north pier is gone. Not damaged, gone, as if the sea had put it "
    "away for the winter and meant to keep it. We pulled three men out of the water and lost one "
    "lamp, which sounds like a fine trade until you remember the lamp was the one that warned the "
    "boats.\n\nRepairs will cost more than the pier paid us in five years. The guild will send "
    "half and ask for the rest in salt. I have written the number twice and both times it looked "
    "like a mistake, so I will write it once more to be sure: eleven hundred weight, and the "
    "harbour will be in debt until the spring after next. Still. A harbour in debt is a harbour "
    "with a pier.")

BOOKS["shadows"]["pages"].append(
    "Being seen is a choice and most people make it badly. If you are seen, do not run for the "
    "dark. Run for the crowd, the doorway, the cart, the dog. Anything that has a story attached "
    "to it, because a story is better cover than a shadow and lasts longer. A shadow ends where "
    "the lamp ends. A story walks out of the room with you.\n\nChoose your ground before the "
    "fight, never during it. A step taken badly is a step spent. I have watched good blades die in "
    "a doorway because the doorway was the only way they knew. Learn three ways into a room and "
    "one of them will always be open.")

BOOKS["ashfall"]["pages"].append(
    "There is a thing the herald does not put in the record, and this book is the record, so here "
    "it is at the end where a reader can skip it. The crown is warm. I have carried it from one "
    "hall to another in a box lined with wool, and the box was warm, and I told the guards it was "
    "the lamp. It is not the lamp. When the ninth king put it on, the ash of eight kings went "
    "quiet, and the hall went quiet with it, and every person in that hall understood that "
    "something had been decided that none of us had been asked about.\n\nI am a herald. I write "
    "what the throne says and I leave the room. But if a rogue in black comes east with a blade, I "
    "will hold the door.")

BOOKS["oakhaven"]["pages"].append(
    "The well was cleaned this spring and the children found a boot in it, which is not as strange "
    "as it sounds, because the well is older than the wall and the wall is older than the road. We "
    "put the boot on the mantel of the common room, and now the children tell each other that the "
    "boot belongs to the last person who fell in and that he is still down there, polite, waiting "
    "for someone to ask him up.\n\nI mention this because a village is mostly made of stories "
    "like that one. The dragon is a story too, and the trouble with a story is that it does not "
    "end when the thing ends. So write it down and be careful with the details, because in forty "
    "years the boot will matter more than the truth and the boot at least is real.")

BOOKS["bestiary"]["pages"].append(
    "How to leave a fight. This is the part nobody teaches. A fight is not a contest, it is a "
    "situation, and a situation can be left. Find the edge of it, keep the edge behind you, and "
    "move along it rather than through the middle. If you must break, break toward the narrow "
    "ground, never the open, because open ground lets a fast thing be fast.\n\nAnd if the thing "
    "you are fighting has a name, it has already won something. Names are how a foe gets inside "
    "your head and stays there for the length of a swing. Forget the name. Count the distance "
    "instead, and leave.")

BOOKS["vhal_ruin"]["pages"].append(
    "The guild asked for the seal and I sent them the measurements and no seal, because we did not "
    "find one and I did not want to invent it. There is a hole in the hall floor where a seal "
    "ought to be, eleven pins around the rim, and the hole is cold to the hand in a way that the "
    "rest of the stone is not. We did not dig. I have been asked three times why not, and the "
    "answer is always the same and always unsatisfactory: there was no dirt.\n\nIf there is no "
    "dirt, nothing was buried. If nothing was buried, the hole is not a grave. That is the whole "
    "of my report and the guild has filed it under superstition, which is fair, and I have filed "
    "the guild under other things.")

BOOKS["ember_compact"]["pages"].append(
    "A note on this archive, for whoever reads the last page first, which is most people. The room "
    "is dry by design and cold by accident. The shelves are oak because oak does not burn quickly, "
    "and the door is iron because the last archivist was careful. There are four hundred and six "
    "books behind this one and I have read a hundred and ten of them, which is not a boast, it is a "
    "complaint about the number of hours in a day.\n\nIf you have come from the mountain and you "
    "are looking for your own name in a chronicle, it is not here yet. Chronicles are slow. Write "
    "in the ledger on the desk, in ink, in your own hand, and come back in ten years. I will have "
    "read two hundred by then and the ledger will be the best book in the room.")

BOOK_ORDER = ["ember_compact", "vhal_ruin", "herbalist", "saltglass", "shadows", "ashfall",
    "oakhaven", "bestiary", "a1_crown_of_three_oaths", "a1_siege_of_morrow",
    "a1_grey_lanterns", "a1_field_of_ash", "a1_ironhaven_accord", "a1_roll_of_arms",
    "a1_highspire_law", "a1_nine_letters", "a1_watch_memoir", "a1_war_roads", "a1_on_oaths",
    "a1_gate_would_not_close", "a1_sunhold_muster", "a1_emberfall", "a1_quartermaster",
    "a1_young_standard", "a2_hours_of_the_bell", "a2_saints_of_the_grey_road",
    "a2_trial_of_cinders", "a2_calendar_of_ash", "a2_pilgrim_road_to_vhal",
    "a2_skyfire_tables", "a2_scriptorium_rules", "a2_prophecies_of_the_thaw",
    "a2_rites_of_the_pyre", "a2_letters_of_the_heresiarch", "a2_school_of_stonecross",
    "a2_hymn_of_the_nine_lamps", "a2_relics_of_the_coast", "a2_on_dreams_and_omens",
    "a2_rule_of_the_anchorites", "a2_martyrs_of_the_moor", "a3_gild_book", "a3_weights_scales",
    "a3_toll_roads", "a3_smith_daybook", "a3_indenture", "a3_grey_court", "a3_salt_tax",
    "a3_shipwright", "a3_mill_miller", "a3_charters", "a3_bread_price", "a3_coin_lands",
    "a3_quarry_rolls", "a3_market_rules", "a3_wool_dye", "a3_drowned_debts",
    "a4_cold_that_walks", "a4_dragon_anatomy", "a4_note_on_golems", "a4_poisoners_book",
    "a4_goblin_wars", "a4_mire_chorus", "a4_gargoyle_roosts", "a4_sorcery_theory",
    "a4_wolfman_at_door", "a4_spores_and_matango", "a4_corsair_articles", "a4_black_iron_oath",
    "a4_cinder_knight", "a4_stag_of_thornwake", "a4_saltbound", "a4_wards_and_sigils",
    "a5_kings_road", "a5_three_cups", "a5_pilot_notes", "a5_skyfire_seven_days", "a5_fen_road",
    "a5_ironspine_survey", "a5_vhal_approach", "a5_emberdeep_descent", "a5_wayhouse_ordinance",
    "a5_steppe_trail", "a5_ashfall_pilgrim", "a5_mapmaking", "a5_river_barges",
    "a5_thornwake_paths", "a5_eight_gates", "a5_winter_roads", "a6_seed_almanac",
    "a6_greyhollow_taproom", "a6_long_road_songs", "a6_nine_letters", "a6_trial_wick_tanner",
    "a6_will_alder_fenn", "a6_thornby_wives", "a6_childrens_tales", "a6_hedge_remedies",
    "a6_rites_of_darkening", "a6_first_loaf", "a6_wedding_account"]


def place_books():
    """Every book waits in exactly one place: a house shelf or a dungeon chest."""
    ids = list(BOOK_ORDER)
    shelves = []
    for mid in sorted(HOME_MAPS):
        m = MAPS[mid]
        tile = next(((c, r) for r in range(MAP_ROWS) for c in range(MAP_COLS)
                     if m["grid"][r][c] == "s"), None)
        if tile:
            shelves.append((mid, tile))

    dungeons = ("castle", "mine", "catacombs", "graveyard", "shrine", "saltmarsh")
    chests = []
    for mid in sorted(MAPS):
        scene = MAPS[mid].get("scene", "")
        if mid in dungeons or scene in ("catacombs", "cave", "forge", "ruins", "throne"):
            chests.extend(ch for ch in MAPS[mid]["chests"] if not ch.get("book"))

    chest_count = min(len(chests), 40, len(ids))
    step = max(1, len(chests) // max(1, chest_count))
    picks = [chests[i] for i in range(0, len(chests), step)][:chest_count]
    shelf_count = min(len(shelves), len(ids) - len(picks))

    chosen = []
    si = ci = 0
    while len(chosen) < len(picks) + shelf_count:
        if len(chosen) % 5 < 3 and si < shelf_count:
            chosen.append(("shelf", shelves[si]))
            si += 1
        elif ci < len(picks):
            chosen.append(("chest", picks[ci]))
            ci += 1
        elif si < shelf_count:
            chosen.append(("shelf", shelves[si]))
            si += 1
        else:
            break

    for bid, (kind, slot) in zip(ids, chosen):
        if kind == "shelf":
            mid, tile = slot
            MAPS[mid]["book"] = bid
            MAPS[mid]["book_tile"] = tile
        else:
            slot["book"] = bid


HOME_MAPS, TOWN_HOMES = build_interiors()
MAPS.update(HOME_MAPS)
place_books()


def add_librarian():
    """The librarian waits in Aurelspire and wants ten books back."""
    m = MAPS["city_0"]
    taken = {(n["x"], n["y"]) for n in m["npcs"]}
    taken |= {(c["x"], c["y"]) for c in m["chests"]}
    taken |= set(m["exits"].keys())
    spot = next(((x, y) for y in range(2, MAP_ROWS - 2) for x in range(2, MAP_COLS - 2)
                 if m["grid"][y][x] in ("P", "S") and (x, y) not in taken), None)
    if not spot:
        return
    m["npcs"].append({
        "id": "librarian", "name": "Librarian Sable", "x": spot[0], "y": spot[1],
        "sprite": ("People2.png", 3, 0), "face": ("People2.png", 3),
        "color": "#fcd34d", "talk": "librarian",
        "line": "Ten books left the hall. Bring them home and I will pay well.",
    })


add_librarian()


class KeyPress:
    """A keyboard event made by a mouse click."""

    def __init__(self, keysym):
        self.keysym = keysym


class RogueNanniGame:
    def __init__(self, root):
        self.root = root
        self.root.title(APP_NAME)
        self.root.resizable(False, False)
        self.root.configure(bg="#111827")

        # Center window on screen and force focus
        self.root.update_idletasks()
        sx = max(0, (self.root.winfo_screenwidth() - WIN_W) // 2)
        sy = max(0, (self.root.winfo_screenheight() - WIN_H) // 2)
        self.root.geometry(f"{WIN_W}x{WIN_H}+{sx}+{sy}")
        self.root.lift()
        self.root.focus_force()
        try:
            self.root.iconphoto(True, self.portrait_photo(
                72, 84, "#6366f1", "#241a2e", ("#f3d3b5", "#e3b394", "#c9906c"), True, 0))
        except Exception:
            pass


        self.player = {
            "name": "Nanni",
            "title": "Shadow Rogue",
            "level": 1,
            "hp": 95,
            "max_hp": 95,
            "mp": 40,
            "max_mp": 40,
            "base_atk": 15,
            "base_def": 6,
            "crit": 0.22,
            "exp": 0,
            "next_exp": 50,
            "gold": 30,
            "weapon": "Iron Dirk (+4 ATK)",
            "weapon_atk": 4,
            "armor": "Leather Vest (+2 DEF)",
            "armor_def": 2,
            "potions": 3,
            "ethers": 1,
            "x": 7,
            "y": 6,
            "dir": 0,  # 0=Down, 1=Left, 2=Right, 3=Up
            "step": 1,
        }

        self.flags = {
            "talked_elder": False,
            "smith_gift": False,
            "gate_open": False,
            "boss_defeated": False,
        }

        # Side quest tracking
        self.quests = {qid: {"state": "locked"} for qid in QUESTS}
        self.items = {"moonpetal": 0, "hammer": 0, "cargo": 0}
        self.kills = {}
        self.trophies = set()

        # Expansion side quests, visit history and main quest progress
        self.exp_quests = {qid: {"state": "locked", "base": 0} for qid in EXPANSION_QUESTS}
        self.visited = {"village"}
        self.talked = set()
        self.main_chapter = 0
        self.main_step = 0
        self.main_base = 0
        self.main_done = False
        self.notice = ""
        self.quest_page = 0
        self.slotAction = "load"
        self.slotConfirm = 0
        self.slotsMessage = ""

        # Play time clock, saved with each slot
        self.play_seconds = 0.0
        self.play_clock = time.time()

        self.encounter_cooldown = 0
        self.danger = 0

        # autosave, difficulty, level boons and old gear
        self.difficulty = 1  # 0 easy, 1 normal, 2 hard
        self.autosave_clock = time.time()
        self.last_autosave_map = None
        self.pending_levels = 0
        self.stash = []
        self.seen_regions = set()
        self.travel_list = []
        self.travel_sel = 0
        self.travel_msg = ""
        self.books_read = set()
        self.book_id = None
        self.book_page = 0
        self.book_sel = 0
        self.book_return = "map"
        self._level_open = False
        self._in_dialogue = False

        # path, forged gear, renown, bounties, rematch hall, library, deeds
        self.path = ""
        self._path_open = False
        self.forged = {"atk": 0, "def": 0}
        self.rep = {}
        self.bounties = {}
        self.bounty_pick = None
        self.bounty_sel = 0
        self.bounty_msg = ""
        self.bounty_wins = {}
        self.pick_sel = 0
        self.books_returned = set()
        self.lib_sel = 0
        self.rematch_sel = 0
        self.rematch_wins = 0
        self.deed_sel = 0
        self.rep_sel = 0
        self.list_sel = 0
        self.day_phase = 0
        self.steps_day = 0
        self.cycle = 0
        self.event_choice = None
        self.event = None
        self.mats = {}
        self.room_owned = False
        self.bed_phase = -1
        self.deeds_paid = set()
        self.journal_sel = 0
        self.guild_sel = 0
        self.craft_msg = ""
        self.room_msg = ""
        self.row_window = None
        self.menu_buttons = []

        # GitHub update check
        self.update_queue = queue.Queue()
        self.update_busy = False
        self.update_pending_manual = False
        self.update_release = None
        self.update_ready = None
        self.update_return = "title"
        self.update_state = ""
        self.update_error = ""
        self.update_downloaded = ""
        self.update_bar = None
        self.update_percent = None
        self.update_bar_box = (0, 0, 0, 0)
        self.update_button = None
        self.update_auto_done = False

        self._event_open = False
        self.last_event_map = None

        # traveling merchants
        self.merchants = {}
        self.shop_npc = None
        self.shop_msg = ""
        self.steps_since_merchant = 0
        self.reset_merchants()

        self.current_map = "village"
        self.mode = "title"  # title, map, dialogue, battle, shop, levelup, help, menu, slots, travel, book
        self.dialogue_queue = []
        self.dialogue_callback = None
        self.battle = None
        self.battle_buttons = []

        self.canvas = tk.Canvas(
            root, width=WIN_W, height=WIN_H, bg="#0f172a", highlightthickness=0
        )
        self.canvas.pack()

        self.root.bind("<KeyPress>", self.on_key)
        self.canvas.bind("<Button-1>", self.on_click)

        self.draw_title()
        self.root.after(200, self.poll_update_queue)
        self.root.after(UPDATE_CHECK_DELAY_MS, self.auto_update_check)

    def gear_set(self):
        """The set word when the blade and the mail come from the same smith."""
        w = self.player["weapon"].lower()
        a = self.player["armor"].lower()
        for word in SET_WORDS:
            low = word.lower()
            if low in w and low in a:
                return word
        return ""

    def set_bonus(self):
        return 3 if self.gear_set() else 0

    @property
    def total_atk(self):
        return (self.player["base_atk"] + self.player["weapon_atk"]
                + self.forged["atk"] + self.set_bonus())

    @property
    def total_def(self):
        return (self.player["base_def"] + self.player["armor_def"]
                + self.forged["def"] + self.set_bonus())

    # ---------------- QUEST HELPERS ----------------
    def quest_state(self, qid):
        state = self.quests[qid]["state"]
        if state in ("locked", "done"):
            return state
        return "ready" if self.quest_goal_met(qid) else "active"

    def quest_goal_met(self, qid):
        qd = QUESTS[qid]
        if qd["kind"] == "item":
            return self.items.get(qd["item"], 0) >= qd["goal"]
        return self.kills.get(qd["target"], 0) >= qd["goal"]

    def quest_progress(self, qid):
        qd = QUESTS[qid]
        if qd["kind"] == "item":
            have = self.items.get(qd["item"], 0)
        else:
            have = self.kills.get(qd["target"], 0)
        return f"{min(have, qd['goal'])}/{qd['goal']}"

    def accept_quest(self, qid):
        if self.quests[qid]["state"] == "locked":
            self.quests[qid]["state"] = "active"

    def quests_done(self):
        return sum(1 for s in self.quests.values() if s["state"] == "done")

    def gain_exp(self, amount):
        p = self.player
        lines = []
        p["exp"] += amount
        while p["exp"] >= p["next_exp"]:
            p["exp"] -= p["next_exp"]
            p["level"] += 1
            p["next_exp"] = int(p["next_exp"] * 1.45)
            p["hp"] = p["max_hp"]
            p["mp"] = p["max_mp"]
            self.pending_levels += 1
            lines.append(("Level Up", None,
                          f"Nanni reached Level {p['level']}! Pick a boon when the battle ends."))
        return lines

    def apply_reward(self, reward):
        p = self.player
        if reward.get("gold"):
            p["gold"] += reward["gold"]
        if reward.get("potions"):
            p["potions"] += reward["potions"]
        if reward.get("ethers"):
            p["ethers"] += reward["ethers"]
        if reward.get("crit"):
            p["crit"] = min(0.60, p["crit"] + reward["crit"])
        if reward.get("weapon"):
            wname, watk = reward["weapon"]
            self.set_gear("weapon", f"{wname} (+{watk} ATK)", watk)
        if reward.get("armor"):
            aname, adef = reward["armor"]
            self.set_gear("armor", f"{aname} (+{adef} DEF)", adef)
        return self.gain_exp(reward.get("exp", 0))

    def claim_quest(self, qid):
        qd = QUESTS[qid]
        self.quests[qid]["state"] = "done"
        lines = self.apply_reward(qd["reward"])
        lines.append(("Quest Log", None, f"Quest complete: {qd['title']}! You receive {qd['reward_text']}."))
        return lines

    # ---------------- EXPANSION SIDE QUESTS ----------------
    def side_quest_total(self):
        return len(QUESTS) + len(EXPANSION_QUESTS)

    def side_quests_done(self):
        return self.quests_done() + sum(1 for q in self.exp_quests.values() if q["state"] == "done")

    def chest_opened(self, cid):
        for m in MAPS.values():
            for ch in m["chests"]:
                if ch["id"] == cid:
                    return ch["opened"]
        return False

    def exp_goal(self, qid):
        qd = EXPANSION_QUESTS[qid]
        if qd["kind"] == "kill":
            return max(0, self.kills.get(qd["target"], 0) - self.exp_quests[qid]["base"])
        if qd["kind"] == "visit":
            return 1 if qd["map"] in self.visited else 0
        if qd["kind"] == "chest":
            return 1 if self.chest_opened(qd["target"]) else 0
        return 0

    def exp_quest_state(self, qid):
        st = self.exp_quests[qid]["state"]
        if st in ("locked", "done"):
            return st
        return "ready" if self.exp_goal(qid) >= EXPANSION_QUESTS[qid]["goal"] else "active"

    def exp_quest_progress(self, qid):
        goal = EXPANSION_QUESTS[qid]["goal"]
        return f"{min(self.exp_goal(qid), goal)}/{goal}"

    def quest_giver_talk(self, npc):
        qid = npc["quest"]
        qd = EXPANSION_QUESTS[qid]
        st = self.exp_quest_state(qid)
        name, face = npc["name"], npc["face"]
        if st == "locked":
            self.exp_quests[qid]["state"] = "active"
            self.exp_quests[qid]["base"] = self.kills.get(qd.get("target"), 0) if qd["kind"] == "kill" else 0
            self.start_dialogue([
                (name, face, npc.get("offer", qd["desc"])),
                ("Quest Log", None, f"New quest: {qd['title']}."),
            ])
        elif st == "active":
            self.start_dialogue([(name, face, npc.get("progress", qd["desc"]))])
        elif st == "ready":
            self.exp_quests[qid]["state"] = "done"
            lines = self.apply_reward(qd["reward"])
            lines.insert(0, (name, face, npc.get("thanks", "You did it. Take this.")))
            lines.append(("Quest Log", None, f"Quest complete: {qd['title']}! You receive {qd['reward_text']}."))
            self.start_dialogue(lines)
        else:
            self.start_dialogue([(name, face, npc.get("done", "Safe travels."))])

    # ---------------- MAIN QUESTS ----------------
    def main_quest_active(self):
        return self.flags["boss_defeated"] and not self.main_done

    def current_main_step(self):
        if not self.main_quest_active():
            return None
        ch = MAIN_QUESTS[self.main_chapter]
        if self.main_step >= len(ch["steps"]):
            return None
        return ch["steps"][self.main_step]

    def main_step_goal(self, step):
        kind = step["kind"]
        if kind == "visit":
            return 1 if step["map"] in self.visited else 0
        if kind == "talk":
            return 1 if step["talk"] in self.talked else 0
        if kind == "chest":
            return 1 if self.chest_opened(step["chest"]) else 0
        if kind == "kill":
            return max(0, self.kills.get(step["target"], 0) - self.main_base)
        return 0

    def main_step_text(self):
        step = self.current_main_step()
        if not step:
            return ""
        text = step["desc"]
        if step["kind"] == "kill":
            text += f" ({min(self.main_step_goal(step), step['count'])}/{step['count']})"
        return text

    def start_main_step(self):
        step = self.current_main_step()
        if not step:
            return
        self.main_base = self.kills.get(step["target"], 0) if step["kind"] == "kill" else 0

    def check_main_progress(self):
        guard = 0
        while self.main_quest_active() and guard < 400:
            guard += 1
            ch = MAIN_QUESTS[self.main_chapter]
            if self.main_step >= len(ch["steps"]):
                self.apply_reward(ch["reward"])
                self.main_chapter += 1
                self.main_step = 0
                if self.main_chapter >= len(MAIN_QUESTS):
                    self.main_done = True
                    self.notice = "All main quests complete! Nanni's legend is sealed."
                    return
                self.start_main_step()
                self.notice = f"Main quest complete: {ch['title']}! New quest: {MAIN_QUESTS[self.main_chapter]['title']}."
                continue
            step = ch["steps"][self.main_step]
            if self.main_step_goal(step) >= step.get("count", 1):
                self.main_step += 1
                if self.main_step >= len(ch["steps"]):
                    self.notice = f"Final step of {ch['title']} complete."
                else:
                    self.start_main_step()
                    self.notice = f"New objective: {self.main_step_text()}"
                continue
            return

    # ---------------- DRAWING HELPERS ----------------
    def round_rect(self, x1, y1, x2, y2, radius=14, fill="", outline="", width=1):
        r = max(0, radius)
        pts = (
            x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r,
            x2, y2 - r, x2, y2, x2 - r, y2, x1 + r, y2,
            x1, y2, x1, y2 - r, x1, y1 + r, x1, y1,
        )
        return self.canvas.create_polygon(pts, smooth=True, splinesteps=20,
                                         fill=fill, outline=outline, width=width)

    def panel(self, x1, y1, x2, y2, fill="#0b1424", outline="#f0a93b", radius=16, width=2, shadow=True):
        if shadow:
            self.round_rect(x1 + 7, y1 + 9, x2 + 7, y2 + 9, radius, fill="#02060d", outline="")
            self.round_rect(x1 + 3, y1 + 4, x2 + 3, y2 + 4, radius, fill="#050b14", outline="")
        self.round_rect(x1, y1, x2, y2, radius, fill=fill, outline=outline, width=width)
        self.canvas.create_line(x1 + radius, y1 + 2, x2 - radius, y1 + 2, fill=lighten(fill, 0.16))

    def draw_bar(self, x, y, w, h, frac, color):
        frac = max(0.0, min(1.0, frac))
        self.round_rect(x, y, x + w, y + h, h // 2, fill="#070d18", outline="#2c3a4f", width=1)
        filled = int(w * frac)
        if filled > 4:
            self.round_rect(x + 2, y + 2, x + filled - 2, y + h - 2, max(2, (h - 4) // 2),
                            fill=color, outline=lighten(color, 0.18), width=1)
            if filled > 22:
                self.round_rect(x + 6, y + 4, x + filled - 6, y + h // 2, max(2, h // 6),
                                fill=lighten(color, 0.32), outline="")

    def face_dir(self, x1, y1, x2, y2):
        """Direction a figure at (x1,y1) must look to see (x2,y2). 0=down 1=left 2=right 3=up."""
        dx, dy = x2 - x1, y2 - y1
        if dx == 0 and dy == 0:
            return 0
        if abs(dx) > abs(dy):
            return 2 if dx > 0 else 1
        return 0 if dy > 0 else 3

    def draw_figure(self, cx, cy, color, accent="#fbbf24", scale=1.0, hero=False, facing=0,
                    hair=None, skin=None):
        """A person with shoulders, arms, legs, boots and a face. The light comes from the left."""
        s = scale
        turn = -1 if facing == 1 else (1 if facing == 2 else 0)
        back = facing == 3
        side = facing in (1, 2)
        skin, skin_mid, skin_dark = skin or ("#f0c9a5", "#d9a680", "#b57c56")
        line = "#4a3126"
        hair = hair or "#2a1f30"
        hair_lit = lighten(hair, 0.22)
        cloth_dark = lighten(color, -0.30)
        cloth_deep = lighten(color, -0.48)
        cloth_lit = lighten(color, 0.20)
        pants = "#332f3f"
        boot = "#4a3524"
        boot_lit = "#66492f"

        def o(x1, y1, x2, y2, fill, outline="", width=1, stipple=""):
            self.canvas.create_oval(cx + x1 * s, cy + y1 * s, cx + x2 * s, cy + y2 * s,
                                    fill=fill, outline=outline, width=width, stipple=stipple)

        def r(x1, y1, x2, y2, fill, outline="", width=1):
            self.canvas.create_rectangle(cx + x1 * s, cy + y1 * s, cx + x2 * s, cy + y2 * s,
                                         fill=fill, outline=outline, width=width)

        def p(pts, fill, outline="", width=1, smooth=False):
            flat = []
            for px, py in pts:
                flat += [cx + px * s, cy + py * s]
            self.canvas.create_polygon(flat, fill=fill, outline=outline, width=width, smooth=smooth)

        def ln(pts, fill, width=1):
            flat = []
            for px, py in pts:
                flat += [cx + px * s, cy + py * s]
            self.canvas.create_line(flat, fill=fill, width=width)

        # Shadow on the ground
        o(-11, 19, 11, 24, "#02060d", stipple="gray25")
        o(-6, 20, 6, 23, "#02060d", stipple="gray50")

        # Cloak behind the body
        if hero:
            p([(-9, -10), (9, -10), (12, 14), (9, 19), (-9, 19), (-12, 14)],
              cloth_deep, smooth=True)
            ln([(-9, 12), (9, 12)], accent, 1)

        # Legs and boots
        r(-6, 3, -1, 17, pants)
        r(1, 3, 6, 17, lighten(pants, -0.18))
        r(-6.5, 15, -1, 22, boot)
        r(1, 15, 6.5, 22, boot)
        r(-6, 15, -1.5, 16, boot_lit)
        r(1.5, 15, 6, 16, boot_lit)
        ln([(-6.5, 18), (-1, 18)], boot_lit, 1)
        ln([(1, 18), (6.5, 18)], boot_lit, 1)

        # Arms, behind the coat
        p([(-7.5, -10), (-10.5, -3), (-9.5, 7), (-7, 7), (-6.5, -2)], color)
        p([(7.5, -10), (10.5, -3), (9.5, 7), (7, 7), (6.5, -2)], cloth_dark)
        o(-10.7, 6, -7.6, 9.6, skin, skin_mid)
        o(7.6, 6, 10.7, 9.6, skin_mid, line)

        # Coat: shoulders, waist, shading and a fold
        p([(-8, -11), (8, -11), (6.5, 4), (-6.5, 4)], color, smooth=True)
        p([(2.5, -11), (8, -11), (6.5, 4), (3, 4)], cloth_dark, smooth=True)
        p([(-8, -11), (-5, -11), (-4.5, 0), (-7.5, 0)], cloth_lit)
        ln([(-3.5, -8), (-2.5, 2)], cloth_deep, 1)
        # Seam where the arms meet the coat
        ln([(-6.6, -9.5), (-6, 3)], cloth_deep, 1)
        ln([(6.6, -9.5), (6, 3)], cloth_deep, 1)
        r(-6.5, 0.5, 6.5, 3.5, "#241c2c")
        r(-1.2, 1.2, 1.2, 2.9, accent)

        # Neck and collar
        r(-2.2, -14.5, 2.2, -10, skin_mid)
        ln([(-5.6, -10.8), (0, -8.4), (5.6, -10.8)], cloth_deep, 1)

        hx = turn * 1.4
        if hero:
            # hood behind the head, with a thin light rim and no gold band
            p([(-7.5, -12), (hx, -26.5), (7.5, -12), (5.5, -9), (-5.5, -9)], cloth_dark)
            ln([(-7.5, -12), (hx, -26.5), (7.5, -12)], cloth_lit, 1)

        # Head, jaw and ears
        o(hx - 5.6, -24.2, hx + 5.6, -12.4, skin, line)
        o(hx - 4.4, -16.2, hx + 4.4, -12.2, skin)
        o(hx - 6.6, -20, hx - 4.9, -16.4, skin_mid, line)
        o(hx + 4.9, -20, hx + 6.6, -16.4, skin_mid, line)

        # Hair
        o(hx - 6, -25, hx + 6, -18.4, hair)
        p([(hx - 6, -20.2), (hx - 3.4, -18.2), (hx - 0.6, -20), (hx + 2, -18.4),
           (hx + 4.4, -20.2), (hx + 6, -18.6), (hx + 6, -23), (hx - 6, -23)], hair, smooth=True)
        o(hx - 6.2, -21, hx - 4.6, -16, hair)
        o(hx + 4.6, -21, hx + 6.2, -16, hair)

        if back:
            # Seen from behind: hair over the whole head
            o(hx - 6.2, -25, hx + 6.2, -12.6, hair)
            p([(hx - 5, -14), (hx - 2, -17), (hx + 2, -17), (hx + 5, -14),
               (hx + 4, -22), (hx - 4, -22)], hair_lit, smooth=True)
            r(-2.2, -12.6, 2.2, -10, hair)
        else:
            eye_y = -18.6
            if side:
                ex = hx + turn * 2.0
                o(ex - 1.1, eye_y - 1.1, ex + 1.1, eye_y + 1.1, "#2b2033")
                o(ex - 0.6, eye_y - 0.7, ex, eye_y - 0.1, "#ffffff")
                ln([(ex - 1.6, eye_y - 3), (ex + 1.6, eye_y - 3.2)], hair, 1)
                # nose and mouth on the side the head turns to
                ln([(hx + turn * 5.6, -17.6), (hx + turn * 4.2, -16.2)], skin_dark, 1)
                ln([(hx + turn * 1.2, -14.4), (hx + turn * 3, -14.4)], "#96543f", 1)
            else:
                for ex in (hx - 3.2, hx + 1.4):
                    o(ex, eye_y - 1.1, ex + 1.8, eye_y + 1.1, "#2b2033")
                    o(ex + 0.3, eye_y - 0.7, ex + 0.9, eye_y - 0.1, "#ffffff")
                ln([(hx - 3.6, -21.4), (hx - 1.4, -21.8)], hair, 1)
                ln([(hx + 1.6, -21.8), (hx + 3.8, -21.4)], hair, 1)
                ln([(hx - 0.6, -18), (hx - 1, -15.8)], skin_dark, 1)
                ln([(hx - 1.8, -14.2), (hx + 1.6, -14.2)], "#96543f", 1)

        if hero:
            # Dagger in the hand on the side the body turns to
            hand = -1 if facing == 1 else 1
            dx = 9.3 * hand
            o(dx - 1.8, 6.4, dx + 1.8, 9.8, skin, skin_mid)
            ln([(dx, 5.8), (dx + 6.6 * hand, -8)], "#dbe3ec", 1)
            ln([(dx + 0.8 * hand, 4.6), (dx + 5.6 * hand, -7)], "#ffffff")

    def tile_base(self, x1, y1, top, bottom=None):
        # One flat colour per tile: the details carry the texture and no grid shows.
        self.canvas.create_rectangle(x1, y1, x1 + TILE_SIZE, y1 + TILE_SIZE, fill=top, outline="")

    def draw_vignette(self, x1, y1, x2, y2):
        for i in range(3):
            depth = 10 + i * 10
            self.canvas.create_rectangle(x1, y1, x1 + depth, y2, fill="#02060d", outline="", stipple="gray12")
            self.canvas.create_rectangle(x2 - depth, y1, x2, y2, fill="#02060d", outline="", stipple="gray12")
            self.canvas.create_rectangle(x1, y1, x2, y1 + depth, fill="#02060d", outline="", stipple="gray12")
            self.canvas.create_rectangle(x1, y2 - depth, x2, y2, fill="#02060d", outline="", stipple="gray12")

    def draw_tile(self, ch, x1, y1, water=False, gate_open=False):
        x2, y2 = x1 + TILE_SIZE, y1 + TILE_SIZE
        n = (x1 * 7 + y1 * 13) // TILE_SIZE
        if ch == "G":
            self.tile_base(x1, y1, "#468556")
            for i in range(3):
                gx = x1 + 6 + (n * (i + 3) * 7) % 34
                gy = y1 + 14 + (n * (i + 5) * 5) % 26
                self.canvas.create_line(gx, gy + 7, gx - 2, gy, gx + 2, gy + 6, fill="#356b45", width=2)
            if n % 6 == 0:
                fx = x1 + 10 + (n * 11) % 24
                fy = y1 + 10 + (n * 17) % 24
                self.canvas.create_oval(fx, fy, fx + 7, fy + 7, fill="#ffd97a", outline="#e0a23a")
                self.canvas.create_oval(fx + 2, fy + 2, fx + 5, fy + 5, fill="#fff3c4", outline="")
        elif ch == "P":
            self.tile_base(x1, y1, "#d7c2a0")
            for i in range(2):
                px_ = x1 + 9 + (n * (i + 4) * 9) % 26
                py_ = y1 + 12 + (n * (i + 2) * 11) % 24
                self.canvas.create_oval(px_, py_, px_ + 7, py_ + 5, fill="#c1aa85", outline="")
            self.canvas.create_line(x1 + 4, y2 - 6, x2 - 4, y2 - 6, fill="#c4ad88")
        elif ch == "T":
            self.tile_base(x1, y1, "#3b7a4e")
            self.canvas.create_oval(x1 + 4, y1 + 34, x2 - 4, y2 - 2, fill="#26472f", outline="", stipple="gray50")
            self.canvas.create_rectangle(x1 + 20, y1 + 26, x1 + 28, y2 - 4, fill="#6f4a2c", outline="#4d321c")
            self.canvas.create_line(x1 + 22, y1 + 28, x1 + 22, y2 - 6, fill="#825636")
            self.canvas.create_oval(x1 + 2, y1 + 8, x2 - 2, y1 + 38, fill="#2f7a4c", outline="#1f5535")
            self.canvas.create_oval(x1 + 7, y1 + 3, x2 - 7, y1 + 28, fill="#3f9a5e", outline="")
            self.canvas.create_oval(x1 + 12, y1 + 5, x1 + 28, y1 + 19, fill="#57b673", outline="")
        elif ch == "H":
            st = getattr(self, "house_style", None) or HOUSE_STYLES[0]
            wall, roof, trim, door = st["wall"], st["roof"], st["trim"], st["door"]
            shape = st["shape"]
            self.tile_base(x1, y1, wall)
            self.canvas.create_rectangle(x1, y1 + 30, x2, y2,
                                         fill=lighten(wall, -0.10), outline=trim, width=1)
            if shape == "gable":
                self.canvas.create_polygon(x1 - 2, y1 + 27, x1 + 24, y1 - 2, x2 + 2, y1 + 27,
                                           fill=roof, outline=trim, width=2)
                self.canvas.create_line(x1 + 6, y1 + 20, x1 + 22, y1 + 4, fill=lighten(roof, 0.18))
                body = 27
            elif shape == "hip":
                self.canvas.create_polygon(x1 - 2, y1 + 28, x1 + 12, y1 + 5, x1 + 36, y1 + 5,
                                           x2 + 2, y1 + 28, fill=roof, outline=trim, width=2)
                self.canvas.create_line(x1 + 13, y1 + 9, x1 + 35, y1 + 9, fill=lighten(roof, 0.2))
                body = 28
            elif shape == "tall":
                self.canvas.create_polygon(x1 - 2, y1 + 22, x1 + 24, y1 - 6, x2 + 2, y1 + 22,
                                           fill=roof, outline=trim, width=2)
                self.canvas.create_line(x1 + 6, y1 + 16, x1 + 24, y1 + 0, fill=lighten(roof, 0.16))
                body = 22
            elif shape == "flat":
                self.canvas.create_rectangle(x1 - 1, y1 - 2, x2 + 1, y1 + 11, fill=roof, outline=trim, width=2)
                self.canvas.create_rectangle(x1 + 31, y1 - 6, x1 + 39, y1 + 1, fill=trim, outline="#02060d")
                self.canvas.create_rectangle(x1, y1 + 11, x2, y1 + 15,
                                             fill=lighten(roof, 0.22), outline=trim, width=1)
                body = 15
            elif shape == "thatch":
                self.canvas.create_oval(x1 - 4, y1 + 1, x2 + 4, y1 + 25, fill=roof, outline=trim, width=2)
                for i in range(4):
                    self.canvas.create_line(x1 + 5 + i * 10, y1 + 5, x1 + 8 + i * 10, y1 + 20,
                                            fill=lighten(roof, -0.18), width=1)
                self.canvas.create_oval(x1 + 13, y1 - 3, x2 - 13, y1 + 4,
                                        fill=lighten(roof, 0.12), outline=trim, width=1)
                body = 24
            else:
                for ox in (0, 24):
                    self.canvas.create_polygon(x1 + ox - 1, y1 + 24, x1 + ox + 12, y1 - 2,
                                               x1 + ox + 25, y1 + 24, fill=roof, outline=trim, width=2)
                body = 24
            rows = (1,) if shape != "tall" else (0, 1)
            for row in rows:
                wy = y1 + body + 4 + row * 12
                for wx in (x1 + 8, x1 + 29):
                    self.canvas.create_rectangle(wx, wy, wx + 11, wy + 9, fill="#ffe9a8", outline=trim)
                    self.canvas.create_line(wx + 5, wy, wx + 5, wy + 9, fill=trim)
            self.canvas.create_rectangle(x1 + 19, y2 - 12, x1 + 29, y2,
                                         fill=door, outline=trim, width=1)
        elif ch == "D":
            st = getattr(self, "house_style", None) or HOUSE_STYLES[0]
            self.tile_base(x1, y1, lighten(st["wall"], -0.45))
            self.canvas.create_rectangle(x1 + 8, y1 + 2, x2 - 8, y2, fill=st["door"],
                                         outline=st["trim"], width=2)
            for i in range(3):
                self.canvas.create_line(x1 + 12 + i * 8, y1 + 4, x1 + 12 + i * 8, y2 - 2,
                                        fill=lighten(st["door"], -0.25))
            self.canvas.create_oval(x2 - 18, y1 + 24, x2 - 12, y1 + 30, fill="#f6c453", outline="")
        elif ch == "f":
            self.tile_base(x1, y1, "#8a6238")
            for i in range(3):
                py_ = y1 + 8 + i * 14
                self.canvas.create_line(x1, py_, x2, py_, fill="#77522e", width=1)
            self.canvas.create_line(x1 + 24, y1, x1 + 24, y2, fill="#7d5733", width=1)
            if n % 5 == 0:
                self.canvas.create_oval(x1 + 6, y1 + 20, x1 + 13, y1 + 24, fill="#6d4a28", outline="")
        elif ch == "r":
            self.tile_base(x1, y1, "#8a6238")
            self.canvas.create_rectangle(x1 + 3, y1 + 3, x2 - 3, y2 - 3, fill="#9a3f3f", outline="#d9a05a")
            self.canvas.create_rectangle(x1 + 7, y1 + 7, x2 - 7, y2 - 7, fill="#b04a4a", outline="#e0b070")
            self.canvas.create_oval(x1 + 17, y1 + 16, x1 + 31, y1 + 30, fill="#c25a5a", outline="#e7a76a")
        elif ch == "b":
            self.tile_base(x1, y1, "#8a6238")
            self.canvas.create_rectangle(x1 + 3, y1 + 3, x2 - 3, y2 - 3, fill="#5f4126", outline="#3f2a15")
            self.canvas.create_rectangle(x1 + 5, y1 + 7, x2 - 5, y2 - 8, fill="#e6e2ee", outline="#b8b3c6")
            self.canvas.create_rectangle(x1 + 8, y1 + 9, x2 - 12, y1 + 18, fill="#f8f6ff", outline="#c9c4d8")
            self.canvas.create_rectangle(x1 + 3, y1 + 3, x2 - 3, y1 + 7, fill="#74502e", outline="")
        elif ch == "t":
            self.tile_base(x1, y1, "#8a6238")
            self.canvas.create_rectangle(x1 + 4, y1 + 10, x2 - 4, y2 - 12, fill="#a9743c", outline="#64401e")
            self.canvas.create_rectangle(x1 + 6, y1 + 12, x2 - 6, y1 + 17, fill="#c68d4c", outline="")
            self.canvas.create_line(x1 + 9, y2 - 12, x1 + 9, y2 - 3, fill="#64401e", width=3)
            self.canvas.create_line(x2 - 9, y2 - 12, x2 - 9, y2 - 3, fill="#64401e", width=3)
            self.canvas.create_oval(x1 + 18, y1 + 18, x1 + 28, y1 + 24, fill="#e7dfc8", outline="#a89b7a")
        elif ch == "s":
            self.tile_base(x1, y1, "#8a6238")
            self.canvas.create_rectangle(x1 + 4, y1 + 4, x2 - 4, y2 - 4, fill="#5b3d22", outline="#3a2714")
            books = ("#c0524c", "#3f7aa8", "#c8a03a", "#6aa07a")
            for i in range(3):
                sy_ = y1 + 12 + i * 11
                self.canvas.create_line(x1 + 6, sy_ + 4, x2 - 6, sy_ + 4, fill="#7a5532", width=2)
                for j in range(3):
                    self.canvas.create_rectangle(x1 + 7 + j * 10, sy_ - 4, x1 + 13 + j * 10, sy_ + 2,
                                                 fill=books[(i + j) % 4], outline="")
        elif ch == "h":
            self.tile_base(x1, y1, "#8a6238")
            self.canvas.create_rectangle(x1 + 3, y1 + 4, x2 - 3, y2 - 2, fill="#6b6b74", outline="#40404a")
            self.canvas.create_rectangle(x1 + 9, y1 + 14, x2 - 9, y2 - 4, fill="#241b18", outline="#151010")
            self.canvas.create_oval(x1 + 12, y1 + 22, x2 - 12, y2 - 6, fill="#e0602a", outline="")
            self.canvas.create_oval(x1 + 16, y1 + 27, x2 - 16, y2 - 11, fill="#ffc247", outline="")
        elif ch == "E":
            self.tile_base(x1, y1, "#282730")
            self.canvas.create_oval(x1 + 6, y1 + 6, x2 - 6, y2 - 6, fill="#4a3d1c", outline="#f6c453", width=3)
            self.canvas.create_oval(x1 + 12, y1 + 12, x2 - 12, y2 - 12, fill="#7a5f18", outline="")
            self.canvas.create_text(x1 + 24, y1 + 23, text="▼", fill="#ffe9a8", font=("Segoe UI", 13, "bold"))
        elif ch == "B":
            self.tile_base(x1, y1, "#37303c")
            if gate_open:
                self.canvas.create_rectangle(x1, y1, x2, y1 + 10, fill="#4d4553", outline="#2a2530")
                self.canvas.create_text(x1 + 24, y1 + 28, text="▼", fill="#f6c453", font=("Segoe UI", 14, "bold"))
            else:
                for i in range(4):
                    bx = x1 + 8 + i * 10
                    self.canvas.create_line(bx, y1 + 4, bx, y2 - 4, fill="#c9d4e4", width=5)
                self.canvas.create_line(x1 + 2, y1 + 16, x2 - 2, y1 + 16, fill="#9aa8bd", width=4)
                self.canvas.create_oval(x1 + 17, y1 + 19, x1 + 31, y1 + 33, fill="#e05a5a", outline="#7f2323")
        elif ch == "W":
            if water:
                self.tile_base(x1, y1, "#2d7391")
                self.canvas.create_line(x1 + 3, y1 + 16, x1 + 17, y1 + 11, x1 + 33, y1 + 16, x1 + 45, y1 + 12,
                                        fill="#5aa8c6", width=2)
                self.canvas.create_line(x1 + 6, y1 + 32, x1 + 22, y1 + 27, x1 + 38, y1 + 32,
                                        fill="#3f8caa", width=2)
                self.canvas.create_oval(x1 + 30, y1 + 6, x1 + 34, y1 + 9, fill="#a5d8e6", outline="")
            else:
                self.tile_base(x1, y1, "#3c4659")
                for row in range(3):
                    yy = y1 + row * 16
                    self.canvas.create_line(x1, yy, x2, yy, fill="#2a323d", width=2)
                    off = 0 if row % 2 == 0 else 12
                    for bx in range(off, TILE_SIZE + 1, 24):
                        self.canvas.create_line(x1 + bx, yy, x1 + bx, yy + 16, fill="#2a323d")
                self.canvas.create_line(x1 + 2, y1 + 2, x1 + 2, y1 + 14, fill="#4b5670")
        elif ch == "S":
            self.tile_base(x1, y1, "#6f7a89")
            self.canvas.create_line(x1, y1 + 24, x2, y1 + 24, fill="#55606e", width=2)
            self.canvas.create_line(x1 + 16, y1, x1 + 16, y1 + 24, fill="#55606e")
            self.canvas.create_line(x1 + 34, y1 + 24, x1 + 34, y2, fill="#55606e")
            self.canvas.create_oval(x1 + 6, y1 + 30, x1 + 11, y1 + 34, fill="#828d9c", outline="")
        elif ch == "C":
            self.tile_base(x1, y1, "#8a3a44")
            self.canvas.create_line(x1, y1 + 1, x2, y1 + 1, fill="#a04a54")
            self.canvas.create_line(x1 + 1, y1, x1 + 1, y2, fill="#a04a54")
            if n % 4 == 0:
                self.canvas.create_oval(x1 + 20, y1 + 20, x1 + 28, y1 + 28, fill="#f6c453", outline="#a9761f")
        else:
            self.tile_base(x1, y1, "#384354")

    def speaker_color(self, name):
        palette = ("#6366f1", "#0ea5e9", "#22c55e", "#f97316",
                   "#a855f7", "#ef4444", "#14b8a6", "#eab308")
        return palette[sum(ord(c) for c in str(name)) % len(palette)]

    def speaker_look(self, name):
        """Hair and skin of the person with this name, the same as the map sprite."""
        if not hasattr(self, "_look_cache"):
            self._look_cache = {}
        key = (self.current_map, name)
        if key in self._look_cache:
            return self._look_cache[key]
        found = None
        here = [self.current_map] if self.current_map in MAPS else []
        for mid in here + [m for m in MAPS if m not in here]:
            for npc in MAPS[mid]["npcs"]:
                if npc.get("name") == name:
                    found = (npc_hair(npc), npc_skin(npc))
                    break
            if found:
                break
        if not found:
            found = (npc_hair({"name": name}), npc_skin({"name": name}))
        self._look_cache[key] = found
        return found

    def speaker_variant(self, name):
        """A different number for every person in the world."""
        if not hasattr(self, "_variant_map"):
            ids = {}
            n = 0
            for mid in sorted(MAPS):
                for npc in MAPS[mid]["npcs"]:
                    who = (mid, npc.get("name") or npc.get("id"))
                    if who not in ids:
                        ids[who] = n
                        n += 1
            self._variant_map = ids
        key = (self.current_map, name)
        if key in self._variant_map:
            return self._variant_map[key]
        for (mid, who), idx in self._variant_map.items():
            if who == name:
                return idx
        return sum(ord(c) for c in str(name)) % 900

    def portrait_photo(self, w, h, color, hair, skin, hero, variant=0):
        """One ready picture for each person, so the face is painted only once."""
        key = (w, h, color, hair, skin, hero, variant)
        cache = getattr(self, "_portrait_cache", None)
        if cache is None:
            cache = self._portrait_cache = {}
        if key in cache:
            return cache[key]
        if len(cache) > 340:
            cache.clear()
        data = base64.b64encode(self.portrait_png(w, h, color, hair, skin, hero, variant))
        photo = tk.PhotoImage(data=data, format="png")
        cache[key] = photo
        return photo

    def portrait_png(self, w, h, color, hair, skin, hero, variant=0):
        """A painted face: shaded skin, hair, eyes, nose and lips, then smoothed."""
        def rgb(col):
            col = col.lstrip("#")
            return [int(col[i:i + 2], 16) for i in (0, 2, 4)]

        def mix(col, k):
            c = rgb(col)
            if k >= 0:
                c = [int(v + (255 - v) * k) for v in c]
            else:
                c = [int(v * (1 + k)) for v in c]
            return [max(0, min(255, v)) for v in c]

        W, H = w * 2, h * 2
        buf = [[16, 26, 44] for _ in range(W * H)]
        # every person gets their own face: 6 x 6 x 5 x 5 looks before a repeat
        v_hair = variant % 6
        v_eye = (variant // 6) % 6
        v_mouth = (variant // 36) % 5
        v_face = (variant // 180) % 5
        v_brow = (variant // 900) % 4
        face_k, face_h = ((0.90, 0.95), (0.96, 1.03), (1.00, 1.00),
                          (1.05, 0.96), (1.10, 1.04))[v_face]
        eye_cols = ((94, 66, 46), (70, 96, 72), (64, 88, 118), (116, 86, 40),
                    (86, 86, 96), (58, 46, 42))
        face = rgb(skin[0])
        neck = rgb(skin[1])
        shade = rgb(skin[2])
        cloth = rgb(color)
        cloth_d = mix(color, -0.34)
        cloth_l = mix(color, 0.20)
        hair_c = rgb(hair)
        hair_l = mix(hair, 0.26)
        hair_d = mix(hair, -0.48)

        def blend(i, col, a):
            if a <= 0.002:
                return
            if a > 1.0:
                a = 1.0
            p = buf[i]
            inv = 1.0 - a
            p[0] = int(p[0] * inv + col[0] * a)
            p[1] = int(p[1] * inv + col[1] * a)
            p[2] = int(p[2] * inv + col[2] * a)

        def ell(cx, cy, rx, ry, col, ang=0.0, alpha=1.0, soft=1.6, colxy=None):
            ca, sa = math.cos(ang), math.sin(ang)
            x0 = int(max(0, cx - rx - 2))
            x1 = int(min(W, cx + rx + 3))
            y0 = int(max(0, cy - ry - 2))
            y1 = int(min(H, cy + ry + 3))
            irx, iry = 1.0 / rx, 1.0 / ry
            scale = min(rx, ry) / soft
            for yy in range(y0, y1):
                dy = yy - cy
                row = yy * W
                for xx in range(x0, x1):
                    dx = xx - cx
                    ux = dx * ca + dy * sa
                    uy = -dx * sa + dy * ca
                    nx = ux * irx
                    ny = uy * iry
                    d = nx * nx + ny * ny
                    if d > 1.2:
                        continue
                    k = (1.0 - math.sqrt(d)) * scale
                    a = alpha * (k if k < 1.0 else 1.0)
                    if a <= 0.002:
                        continue
                    if colxy is not None:
                        c = colxy(xx, yy)
                    else:
                        c = col(nx, ny) if callable(col) else col
                    blend(row + xx, c, a)

        def ring(cx, cy, r_in, r_out, col, alpha=1.0, soft=1.6):
            x0, x1 = int(max(0, cx - r_out - 2)), int(min(W, cx + r_out + 3))
            y0, y1 = int(max(0, cy - r_out - 2)), int(min(H, cy + r_out + 3))
            for yy in range(y0, y1):
                dy = yy - cy
                row = yy * W
                for xx in range(x0, x1):
                    dx = xx - cx
                    r = math.sqrt(dx * dx + dy * dy)
                    k = min((r_out - r) / soft, (r - r_in) / soft, 1.0)
                    if k <= 0.0:
                        continue
                    blend(row + xx, col, alpha * k)

        def stroke(x0, y0, x1, y1, col, width=1.6, alpha=0.7, soft=1.4, curve=0.0):
            length = max(abs(x1 - x0), abs(y1 - y0))
            steps = int(length) + 1
            for s in range(steps + 1):
                t = s / steps
                x = x0 + (x1 - x0) * t
                y = y0 + (y1 - y0) * t - curve * math.sin(math.pi * t)
                ell(x, y, width, width, col, alpha=alpha, soft=soft)

        # ---------- shoulders ----------
        def cloth_shade(nx, ny):
            k = 1.0 - 0.15 * ny - 0.18 * nx
            k += 0.035 * math.sin(nx * 4.5 + ny * 3.0)
            return [min(255, int(v * max(0.58, min(1.14, k)))) for v in cloth]

        def hair_shade(nx, ny):
            k = 0.84 - 0.20 * ny - 0.06 * nx
            k += 0.045 * math.sin(nx * 5.0 + ny * 2.0)
            return [min(255, int(v * max(0.55, min(1.25, k)))) for v in hair_c]

        ell(W * 0.5, H * 1.10, W * 0.52, H * 0.40, cloth_shade)
        ell(W * 0.5, H * 0.96, W * 0.31, H * 0.20, cloth_shade)
        for fx in (-0.24, 0.30):
            stroke(W * (0.5 + fx), H * 0.90, W * (0.5 + fx * 1.4), H * 1.16,
                   cloth_d, width=W * 0.016, alpha=0.14, soft=7.0)
        ell(W * 0.5, H * 0.768, W * 0.155, H * 0.028, cloth_d, alpha=0.55)
        ell(W * 0.5, H * 0.776, W * 0.145, H * 0.013, cloth_l, alpha=0.25)
        if hero:
            # ---------- hood: cloth mass over the head, into the coat ----------
            ell(W * 0.5, H * 0.322, W * 0.248, H * 0.224, cloth_shade)
            for side in (-1, 1):
                ell(W * (0.5 + side * 0.182), H * 0.548, W * 0.100, H * 0.242, cloth_shade,
                    ang=side * 0.10)
            ell(W * 0.470, H * 0.180, W * 0.128, H * 0.050, cloth_l, alpha=0.18, soft=6.0)
            for fx, tilt in ((-0.190, -0.55), (0.180, 0.58)):
                stroke(W * (0.5 + fx * 0.5), H * 0.140, W * (0.5 + fx * 1.0), H * 0.380,
                       cloth_d, width=W * 0.014, alpha=0.18, soft=5.0, curve=W * tilt * 0.010)

        # ---------- neck ----------
        def neck_col(nx, ny):
            k = 1.0 - 0.06 * ny - 0.26 * abs(nx)
            return [min(255, int(v * max(0.58, k))) for v in neck]

        ell(W * 0.5, H * 0.672, W * 0.092, H * 0.080, neck_col)
        ell(W * 0.5, H * 0.625, W * 0.086, H * 0.030, shade, alpha=0.70)
        # a soft shadow where the neck meets the collar
        ell(W * 0.5, H * 0.735, W * 0.090, H * 0.020, shade, alpha=0.22, soft=3.0)

        if not hero:
            # ---------- hair behind the head ----------
            back_rx = W * (0.206 + (v_hair % 3) * 0.010)
            back_ry = H * (0.224 + (v_hair % 3) * 0.020)
            if v_hair == 2:
                back_ry = H * 0.300
            ell(W * 0.5, H * 0.368, back_rx, back_ry, hair_d)

        # ---------- head: skull, jaw and chin share one light ----------
        hcx, hcy, hrx, hry = W * 0.5, H * 0.430, W * 0.190, H * 0.290

        def head_col(px, py):
            nx = (px - hcx) / hrx
            ny = (py - hcy) / hry
            z = math.sqrt(max(0.0, 1.0 - nx * nx - ny * ny))
            lam = nx * -0.44 + ny * -0.56 + z * 0.70
            k = 0.60 + 0.56 * max(0.0, lam)
            warm = math.exp(-(((nx - 0.52) ** 2) / 0.20 + ((ny - 0.30) ** 2) / 0.34))
            warm += math.exp(-(((nx + 0.52) ** 2) / 0.20 + ((ny - 0.30) ** 2) / 0.34))
            warm += 0.6 * math.exp(-((nx ** 2) / 0.05 + ((ny - 0.45) ** 2) / 0.06))
            col = [min(255, int(v * k)) for v in face]
            col[0] = min(255, int(col[0] + warm * 10))
            col[1] = max(0, int(col[1] - warm * 4))
            col[2] = max(0, int(col[2] - warm * 4))
            return col

        face_parts = ((H * 0.392, W * 0.190 * face_k, H * 0.215 * face_h),
                      (H * 0.505, W * 0.150 * face_k, H * 0.115 * face_h),
                      (H * 0.575, W * 0.085 * face_k, H * 0.048 * face_h))
        if hero:
            # the dark cloth edge of the opening: the face paints over it
            cloth_rim = mix(color, -0.66)
            for fy, rx, ry in face_parts:
                ell(hcx, fy, rx + W * 0.008, ry + H * 0.007, cloth_rim)

        for fy, rx, ry in face_parts:
            ell(hcx, fy, rx, ry, None, colxy=head_col)
        for side in (-1, 1):
            ell(W * (0.5 + side * 0.168), H * 0.400, W * 0.036, H * 0.110, shade, alpha=0.06)
        ell(W * 0.5, H * 0.585, W * 0.115, H * 0.030, shade, alpha=0.12)

        if not hero:
            # ---------- hair on top ----------
            hair_col = hair_shade

            if v_hair == 4:
                ell(W * 0.5, H * 0.150, W * 0.058, H * 0.052, hair_col, soft=2.2)
                ell(W * 0.5, H * 0.144, W * 0.040, H * 0.034, hair_l, alpha=0.25, soft=2.2)
            band_rx = W * (0.196 + (v_hair // 3) * 0.010)
            band_ry = H * (0.130 + (v_hair % 3) * 0.008)
            hairline = min(H * (0.278 + (v_hair % 3) * 0.005), H * 0.330 - band_ry)
            ell(W * 0.5, hairline, band_rx, band_ry, hair_col)
            for fx, fy, ang in ((-0.150, 0.288, -0.45), (-0.078, 0.268, -0.25),
                                (-0.008, 0.258, -0.05), (0.062, 0.266, 0.18),
                                (0.126, 0.284, 0.42), (0.168, 0.318, 0.65)):
                ell(W * (0.5 + fx), H * fy, W * 0.050, H * 0.080, hair_col, ang=ang, soft=2.2)
            for i, fx in enumerate((-0.130, -0.065, 0.000, 0.065, 0.130)):
                ell(W * (0.5 + fx), H * (0.318 + (i % 2) * 0.007), W * 0.046, H * 0.036,
                    hair_col, ang=-fx * 1.3, soft=2.6)
            side_h = H * (0.100 + (v_hair % 3) * 0.026)
            for side in (-1, 1):
                ell(W * (0.5 + side * (0.164 + (v_hair // 3) * 0.006)), H * 0.360,
                    W * 0.042, side_h, hair_col, ang=side * 0.14, soft=2.4)
                ell(W * (0.5 + side * 0.150), H * 0.300, W * 0.060, H * 0.085, hair_col,
                    ang=side * 0.5, soft=2.4)
            ell(W * 0.412, H * 0.238, W * 0.090, H * 0.026, hair_l, ang=0.28, alpha=0.32, soft=3.2)
            ell(W * 0.582, H * 0.256, W * 0.055, H * 0.020, hair_l, ang=0.32, alpha=0.20, soft=3.2)
            ell(W * 0.5, H * 0.330, W * 0.150, H * 0.030, shade, alpha=0.16, soft=6.0)

        if not hero:
            # ---------- ears ----------
            for side in (-1, 1):
                ex = W * (0.5 + side * 0.184)
                ell(ex, H * 0.452, W * 0.028, H * 0.048, shade)
                ell(ex, H * 0.452, W * 0.017, H * 0.032, neck)
                stroke(ex - W * 0.006, H * 0.432, ex + W * 0.002, H * 0.470, shade,
                       width=W * 0.005, alpha=0.45)

        if hero:
            # a fringe of hair shows under the hood edge
            ell(W * 0.5, H * 0.242, W * 0.150, H * 0.060, hair_shade, soft=3.0)
            for fx, ang in ((-0.105, -0.45), (-0.035, -0.12), (0.038, 0.18), (0.105, 0.46)):
                ell(W * (0.5 + fx), H * 0.250, W * 0.046, H * 0.062, hair_shade, ang=ang, soft=2.8)
            ell(W * 0.5, H * 0.288, W * 0.116, H * 0.012, hair_d, alpha=0.22, soft=3.0)

        if hero:
            # the hood throws a soft shadow on the top of the forehead
            ell(W * 0.5, H * 0.318, W * 0.170, H * 0.048, shade, alpha=0.20, soft=6.0)

        # ---------- brows ----------
        brow_col = [30, 22, 20] if hero else mix(hair, -0.62)
        for side in (-1, 1):
            bx = W * (0.5 + side * 0.074)
            by = H * 0.363
            lift = -H * 0.002 if side == 1 else 0.0
            ell(bx - side * W * 0.018, by + H * 0.002 + lift, W * 0.026,
                H * (0.0062 + v_brow * 0.0010),
                brow_col, ang=side * (0.12 + v_brow * 0.055) + 0.04, alpha=0.82, soft=1.3)
            ell(bx + side * W * 0.020, by - H * 0.004, W * 0.021, H * 0.0065,
                brow_col, ang=side * 0.26, alpha=0.70, soft=1.3)

        # ---------- eyes ----------
        for side in (-1, 1):
            ex = W * (0.5 + side * (0.064 + (v_eye % 3) * 0.006))
            ey = H * 0.418
            ell(ex, ey - H * 0.003, W * 0.054, H * 0.028, shade, alpha=0.12, soft=5.0)

            def sclera(nx, ny):
                k = 0.88 + 0.12 * (-ny)
                return [min(255, int(v * k)) for v in (246, 241, 235)]
            ell(ex, ey, W * 0.046, H * (0.0195 + (v_eye // 3) * 0.0025), sclera)
            ir = W * (0.0180 + (v_eye // 3) * 0.0030)

            def iris(nx, ny):
                r = math.sqrt(nx * nx + ny * ny)
                k = 0.70 + 0.50 * (1.0 - min(1.0, r))
                base = eye_cols[0] if hero else eye_cols[v_eye]
                return [min(255, int(v * k)) for v in base]
            ell(ex, ey + H * 0.001, ir, ir * 1.04, iris)
            ring(ex, ey + H * 0.001, ir * 0.80, ir * 1.02, [36, 25, 20], alpha=0.7, soft=1.2)
            ell(ex, ey + H * 0.001, ir * 0.40, ir * 0.42, [18, 14, 12])
            ell(ex - W * 0.006, ey - H * 0.007, W * 0.0050, H * 0.0045, [255, 255, 255],
                alpha=0.95, soft=1.1)
            ell(ex + W * 0.006, ey + H * 0.005, W * 0.0028, H * 0.0026, [255, 255, 255],
                alpha=0.5, soft=1.1)
            stroke(ex - W * 0.045, ey - H * 0.012, ex + W * 0.045, ey - H * 0.013,
                   [30, 22, 18], width=H * 0.0042, alpha=0.85, curve=H * 0.006, soft=1.1)
            stroke(ex - W * 0.045, ey - H * 0.024, ex + W * 0.045, ey - H * 0.024,
                   shade, width=H * 0.0035, alpha=0.26, curve=H * 0.007, soft=2.6)
            stroke(ex - W * 0.040, ey + H * 0.017, ex + W * 0.040, ey + H * 0.017,
                   shade, width=H * 0.0028, alpha=0.32, curve=-H * 0.0035, soft=1.8)
            ell(ex, ey + H * 0.036, W * 0.052, H * 0.018, shade, alpha=0.08, soft=5.0)

        # ---------- nose ----------
        ell(W * 0.494, H * 0.455, W * 0.014, H * 0.055,
            [min(255, int(v * 1.12)) for v in face], alpha=0.5, soft=3.0)
        ell(W * 0.532, H * 0.478, W * 0.017, H * 0.048, shade, alpha=0.36, soft=3.0)
        ell(W * 0.466, H * 0.478, W * 0.011, H * 0.046, shade, alpha=0.18, soft=3.6)
        ell(W * 0.5, H * 0.503, W * 0.024, H * 0.018,
            [min(255, int(v * 1.08)) for v in face], alpha=0.65, soft=2.6)
        for side in (-1, 1):
            ell(W * (0.5 + side * 0.022), H * 0.510, W * 0.009, H * 0.007, shade, alpha=0.40)
            ell(W * (0.5 + side * 0.019), H * 0.508, W * 0.0045, H * 0.0035,
                [50, 33, 27], alpha=0.6)
        ell(W * 0.5, H * 0.521, W * 0.026, H * 0.008, shade, alpha=0.20, soft=3.0)

        # ---------- lips ----------
        lp = [156, 88, 82]
        lp_lit = [176, 104, 96]
        lp_dark = [112, 58, 54]
        mouth_w = W * (0.052 + v_mouth * 0.007)
        ell(W * 0.5, H * 0.552, mouth_w, H * 0.013, lp, soft=1.8)
        for side in (-1, 1):
            ell(W * (0.5 + side * 0.018), H * 0.547, W * 0.022, H * 0.008, lp, soft=1.6)
        ell(W * 0.5, H * 0.558, mouth_w * 0.94, H * 0.0045, lp_dark, alpha=0.85, soft=1.4)
        ell(W * 0.5, H * 0.570, mouth_w * 0.78, H * 0.014, lp_lit, soft=2.0)
        ell(W * 0.5, H * 0.567, W * 0.026, H * 0.005, [196, 126, 116], alpha=0.45, soft=1.8)
        ell(W * 0.442, H * 0.556, W * 0.007, H * 0.005, lp_dark, alpha=0.42)
        ell(W * 0.556, H * 0.552, W * 0.007, H * 0.005, lp_dark, alpha=0.34)
        ell(W * 0.5, H * 0.583, W * 0.040, H * 0.007, shade, alpha=0.22, soft=3.2)

        # cheekbones catch the light
        for side in (-1, 1):
            ell(W * (0.5 + side * 0.098), H * 0.478, W * 0.050, H * 0.030,
                [min(255, int(v * 1.07)) for v in face], alpha=0.35, soft=6.0)

        # ---------- soft light from the left ----------
        ell(W * 0.34, H * 0.40, W * 0.11, H * 0.15, (255, 250, 240), alpha=0.045, soft=22.0)

        # ---------- downsample ----------
        rows = []
        for y in range(h):
            row = bytearray()
            for x in range(w):
                r = g = b = 0
                for dy in (0, 1):
                    base = (y * 2 + dy) * W + x * 2
                    p = buf[base]
                    r += p[0]
                    g += p[1]
                    b += p[2]
                    p = buf[base + 1]
                    r += p[0]
                    g += p[1]
                    b += p[2]
                row += bytes((r // 4, g // 4, b // 4))
            rows.append(bytes(row))
        return png_bytes(w, h, rows)

    def draw_portrait(self, cx, cy, color, scale=1.0, hero=False, hair=None, skin=None,
                      variant=0):
        """A smooth painted face. Made in the code itself, no image files."""
        w = max(40, int(104 * scale))
        h = max(46, int(120 * scale))
        photo = self.portrait_photo(w, h, color, hair or "#241a2e",
                                    skin or ("#f3d3b5", "#e3b394", "#c9906c"), hero,
                                    variant)
        self.canvas.create_image(cx, cy, image=photo, anchor="center")

    # ---------------- TITLE & ENDING ----------------
    def draw_title(self):
        self.mode = "title"
        self.clear_battle_widgets()
        self.canvas.delete("all")

        rng = random.Random(7)
        for i in range(26):
            col = mix_color("#050912", "#3a1a0c", i / 25)
            self.canvas.create_rectangle(0, i * (WIN_H // 26), WIN_W, (i + 1) * (WIN_H // 26) + 1,
                                         fill=col, outline=col)
        for _ in range(70):
            x, y = rng.randint(0, WIN_W), rng.randint(0, WIN_H)
            r = rng.choice((1, 1, 2))
            self.canvas.create_oval(x, y, x + r, y + r,
                                    fill=rng.choice(("#f59e0b", "#fbbf24", "#b45309")), outline="")

        self.panel(56, 84, WIN_W - 56, WIN_H - 84, fill="#080f1c", outline="#b45309", radius=24, width=3)
        self.canvas.create_text(WIN_W // 2, 140, text="ROGUE NANNI",
                                fill="#fbbf24", font=("Georgia", 27, "bold"))
        self.canvas.create_line(WIN_W // 2 - 210, 166, WIN_W // 2 + 210, 166, fill="#b45309", width=2)
        self.canvas.create_text(WIN_W // 2, 192, text="The Dragon of Ember Peak",
                                fill="#cbd5e1", font=("Georgia", 13, "italic"))
        self.canvas.create_text(WIN_W - 72, 104, anchor="e", text=f"v{GAME_VERSION}",
                                fill="#475569", font=("Consolas", 8))

        self.panel(322, 224, 446, 364, fill="#101a2e", outline="#f59e0b", radius=18, width=2)
        self.draw_portrait(WIN_W // 2, 300, "#6366f1", scale=1.15, hero=True)
        self.canvas.create_text(WIN_W // 2, 348, text="NANNI  -  SHADOW ROGUE",
                                fill="#fde68a", font=("Segoe UI", 9, "bold"))

        status_msg = "All art is drawn by the game - no image files needed"
        self.canvas.create_text(WIN_W // 2, 398, text=status_msg,
                                fill="#38bdf8", font=("Segoe UI", 10, "bold"))

        self.panel(WIN_W // 2 - 150, 442, WIN_W // 2 + 150, 494, fill="#b45309", outline="#fef3c7", radius=20, width=2)
        self.canvas.create_text(WIN_W // 2, 468, text="PRESS ENTER OR CLICK TO START",
                                fill="#fff7ed", font=("Segoe UI", 11, "bold"))

        self.canvas.create_text(WIN_W // 2, 512, text="Move: WASD / Arrows     Interact: Space / Enter",
                                fill="#94a3b8", font=("Segoe UI", 10))
        self.canvas.create_text(WIN_W // 2, 534, text="Bag: I     Quests: Q     Menu: E     Help: ESC",
                                fill="#94a3b8", font=("Segoe UI", 10))
        self.draw_difficulty_slider(WIN_W // 2, 576)

    def draw_difficulty_slider(self, cx, cy):
        """Three stops: Easy, Normal, Hard."""
        name = DIFFICULTY_NAMES[self.difficulty]
        col = DIFFICULTY_COLORS[self.difficulty]
        self.canvas.create_text(cx, cy - 22, text="DIFFICULTY",
                                fill="#94a3b8", font=("Segoe UI", 8, "bold"))
        left, right = cx - 150, cx + 150
        self.canvas.create_line(left, cy, right, cy, fill="#334155", width=4)
        for i in range(3):
            x = left + i * (right - left) // 2
            on = i == self.difficulty
            self.canvas.create_oval(x - 7, cy - 7, x + 7, cy + 7,
                                    fill=DIFFICULTY_COLORS[i] if on else "#1e293b",
                                    outline=DIFFICULTY_COLORS[i], width=2)
            self.canvas.create_text(x, cy + 16, text=DIFFICULTY_NAMES[i],
                                    fill=DIFFICULTY_COLORS[i] if on else "#64748b",
                                    font=("Segoe UI", 8, "bold" if on else "normal"))
        self.canvas.create_text(cx, cy + 32, text=f"{name}   [A] or [left/right] to change",
                                fill=col, font=("Segoe UI", 9, "bold"))
        tips = {"Easy": "Foes are 20% weaker.",
                "Normal": "The world as it was built.",
                "Hard": "Foes hit harder, but they pay more gold and EXP."}
        self.canvas.create_text(cx, cy + 48, text=tips[name],
                                fill="#64748b", font=("Segoe UI", 8, "italic"))

    def change_difficulty(self, step):
        self.difficulty = max(0, min(2, self.difficulty + step))
        self.draw_title()

    # ---------------- UPDATE CHECK ----------------
    def auto_update_check(self):
        if not self.update_auto_done:
            self.update_auto_done = True
            self.start_update_check(manual=False)

    def start_update_check(self, manual=False):
        if self.update_busy:
            if manual and self.mode != "update":
                self.update_pending_manual = True
                self.draw_update_screen("checking")
            return
        self.update_busy = True
        self.update_error = ""
        if manual:
            self.draw_update_screen("checking")

        def work():
            try:
                release = fetch_latest_release()
                self.update_queue.put(("release", release, manual))
            except Exception as error:
                self.update_queue.put(("error", str(error), manual))

        threading.Thread(target=work, daemon=True).start()

    def poll_update_queue(self):
        try:
            while True:
                self.on_update_event(self.update_queue.get_nowait())
        except queue.Empty:
            pass
        self.root.after(150, self.poll_update_queue)

    def on_update_event(self, item):
        kind = item[0]
        if kind == "progress":
            if self.mode == "update":
                self.update_progress_ui(item[1], item[2])
            return
        if kind == "downloaded":
            self.update_busy = False
            self.update_downloaded = item[1]
            if self.mode == "update" and self.update_state == "downloading":
                self.draw_update_screen("done")
                self.root.after(1400, self.install_update)
            return
        if kind == "download_error":
            self.update_busy = False
            self.update_error = item[1]
            if self.mode == "update":
                self.draw_update_screen("failed")
            return

        manual = item[2] or self.update_pending_manual
        self.update_pending_manual = False
        self.update_busy = False
        if kind == "error":
            if manual:
                self.update_error = "GitHub did not answer. Check your internet connection."
                self.draw_update_screen("error")
            return

        release = item[1]
        self.update_release = release
        newer = release["version"] > version_tuple(GAME_VERSION)
        if not newer:
            self.update_ready = None
            if manual:
                self.draw_update_screen("none")
            return
        if not release.get("asset"):
            self.update_error = "The newest release has no Windows exe."
            if manual:
                self.draw_update_screen("error")
            return
        self.update_ready = release
        if manual or self.mode == "title":
            if getattr(sys, "frozen", False) and os.name == "nt":
                self.draw_update_screen("ready")
            else:
                self.draw_update_screen("source")
        elif self.mode == "menu":
            self.open_menu()

    def draw_update_screen(self, state):
        if self.mode != "update":
            self.update_return = self.mode if self.mode in ("title", "menu") else "map"
        if self.update_return == "title":
            self.draw_title()
        else:
            self.render_map()
        self.mode = "update"
        self.update_state = state
        self.update_bar = None
        self.update_percent = None
        self.update_button = None
        release = self.update_release or {}
        tag = release.get("tag") or ""

        self.panel(120, 170, WIN_W - 120, 550, fill="#080f1c", outline="#38bdf8",
                   radius=20, width=3)
        self.canvas.create_text(WIN_W // 2, 210, text="GAME UPDATE", fill="#38bdf8",
                                font=("Georgia", 20, "bold"))
        self.canvas.create_line(WIN_W // 2 - 150, 232, WIN_W // 2 + 150, 232,
                                fill="#1d4ed8", width=2)

        if state == "checking":
            self.canvas.create_text(WIN_W // 2, 300,
                                    text="Looking for a new version on GitHub...",
                                    fill="#cbd5e1", font=("Segoe UI", 11))
        elif state == "ready":
            size = int(((release.get("asset") or {}).get("size")) or 0)
            self.canvas.create_text(WIN_W // 2, 286, text=f"Version {tag} is ready.",
                                    fill="#f8fafc", font=("Segoe UI", 13, "bold"))
            self.canvas.create_text(WIN_W // 2, 318,
                                    text="The game downloads the new exe from GitHub.",
                                    fill="#94a3b8", font=("Segoe UI", 9))
            if size:
                self.canvas.create_text(WIN_W // 2, 344,
                                        text="Download size: %.1f MB" % (size / 1048576),
                                        fill="#64748b", font=("Segoe UI", 9))
            self.canvas.create_text(WIN_W // 2, 362,
                                    text="Save your game first. The game closes to install.",
                                    fill="#fbbf24", font=("Segoe UI", 8, "bold"))
            self.draw_update_button("ENTER  Download and install")
            self.canvas.create_text(WIN_W // 2, 462, text="[ESC] Not now",
                                    fill="#64748b", font=("Segoe UI", 9))
        elif state == "downloading":
            self.canvas.create_text(WIN_W // 2, 282,
                                    text=f"Downloading version {tag}...",
                                    fill="#f8fafc", font=("Segoe UI", 12, "bold"))
            self.round_rect(200, 330, WIN_W - 200, 358, 12,
                            fill="#16233a", outline="#1e3a5f", width=1)
            self.update_bar_box = (202, 332, WIN_W - 202, 356)
            self.update_bar = self.canvas.create_rectangle(202, 332, 202, 356,
                                                           fill="#38bdf8", outline="")
            self.update_percent = self.canvas.create_text(
                WIN_W // 2, 382, text="0%", fill="#bae6fd",
                font=("Consolas", 10, "bold"))
            self.canvas.create_text(WIN_W // 2, 420,
                                    text="Keep the game open until it restarts.",
                                    fill="#64748b", font=("Segoe UI", 9))
        elif state == "done":
            self.canvas.create_text(WIN_W // 2, 300, text="The update is ready.",
                                    fill="#4ade80", font=("Segoe UI", 13, "bold"))
            self.canvas.create_text(WIN_W // 2, 336,
                                    text="The game closes and starts again.",
                                    fill="#cbd5e1", font=("Segoe UI", 9))
        elif state == "none":
            self.canvas.create_text(WIN_W // 2, 296,
                                    text=f"You have the newest version ({GAME_VERSION}).",
                                    fill="#4ade80", font=("Segoe UI", 12, "bold"))
            self.canvas.create_text(WIN_W // 2, 340,
                                    text="GitHub has no newer release.",
                                    fill="#94a3b8", font=("Segoe UI", 9))
            self.canvas.create_text(WIN_W // 2, 462, text="[ESC] Back",
                                    fill="#64748b", font=("Segoe UI", 9))
        elif state == "error":
            self.canvas.create_text(WIN_W // 2, 296, text="The update check failed.",
                                    fill="#f87171", font=("Segoe UI", 12, "bold"))
            self.canvas.create_text(WIN_W // 2, 330, text=self.update_error,
                                    fill="#94a3b8", font=("Segoe UI", 9), width=WIN_W - 300,
                                    justify="center")
            self.canvas.create_text(WIN_W // 2, 462, text="[ESC] Back",
                                    fill="#64748b", font=("Segoe UI", 9))
        elif state == "failed":
            self.canvas.create_text(WIN_W // 2, 296, text="The update did not finish.",
                                    fill="#f87171", font=("Segoe UI", 12, "bold"))
            self.canvas.create_text(WIN_W // 2, 330, text=self.update_error,
                                    fill="#94a3b8", font=("Segoe UI", 9), width=WIN_W - 300,
                                    justify="center")
            self.canvas.create_text(WIN_W // 2, 462, text="[ESC] Back",
                                    fill="#64748b", font=("Segoe UI", 9))
        elif state == "source":
            self.canvas.create_text(WIN_W // 2, 284, text=f"Version {tag} is ready.",
                                    fill="#f8fafc", font=("Segoe UI", 13, "bold"))
            self.canvas.create_text(WIN_W // 2, 318,
                                    text="You run the game from the Python file.",
                                    fill="#94a3b8", font=("Segoe UI", 9))
            self.canvas.create_text(WIN_W // 2, 342,
                                    text="Use the GitHub page to get the new exe.",
                                    fill="#94a3b8", font=("Segoe UI", 9))
            self.draw_update_button("ENTER  Open the GitHub page")
            self.canvas.create_text(WIN_W // 2, 462, text="[ESC] Back",
                                    fill="#64748b", font=("Segoe UI", 9))
        else:
            self.canvas.create_text(WIN_W // 2, 300, text="Please wait...",
                                    fill="#cbd5e1", font=("Segoe UI", 11))

    def draw_update_button(self, label):
        x1, y1, x2, y2 = 200, 382, WIN_W - 200, 430
        self.update_button = (x1, y1, x2, y2)
        self.round_rect(x1, y1, x2, y2, 14, fill="#0e7490", outline="#67e8f9", width=2)
        self.canvas.create_text((x1 + x2) // 2, (y1 + y2) // 2, text=label,
                                fill="#ecfeff", font=("Segoe UI", 10, "bold"))

    def update_progress_ui(self, done, total):
        if not self.update_bar:
            return
        part = 0.0 if total <= 0 else min(1.0, max(0.0, done / total))
        x1, y1, x2, y2 = self.update_bar_box
        self.canvas.coords(self.update_bar, x1, y1, x1 + (x2 - x1) * part, y2)
        if self.update_percent:
            self.canvas.itemconfigure(self.update_percent, text="%d%%" % int(part * 100))

    def close_update_screen(self):
        if self.update_return == "title":
            self.draw_title()
        elif self.update_return == "menu":
            self.open_menu()
        else:
            self.render_map()

    def start_update_download(self):
        release = self.update_release or {}
        asset = release.get("asset")
        if not asset or self.update_busy:
            return
        if not getattr(sys, "frozen", False) or os.name != "nt":
            self.draw_update_screen("source")
            return
        folder = os.path.dirname(os.path.abspath(sys.executable))
        probe = os.path.join(folder, ".rn_update_test")
        try:
            with open(probe, "w", encoding="utf-8") as out:
                out.write("ok")
            os.remove(probe)
        except OSError:
            self.update_error = ("The game folder is read-only. Move the game to a "
                                 "folder you can write to.")
            self.draw_update_screen("failed")
            return

        self.update_busy = True
        self.update_downloaded = ""
        self.draw_update_screen("downloading")
        target = os.path.join(tempfile.gettempdir(), "Rogue_Nanni_update.exe")

        def work():
            try:
                download_release_asset(
                    asset, target,
                    lambda done, total: self.update_queue.put(("progress", done, total)))
                self.update_queue.put(("downloaded", target))
            except Exception as error:
                self.update_queue.put(("download_error", str(error)))

        threading.Thread(target=work, daemon=True).start()

    def install_update(self):
        if self.update_state != "done" or not self.update_downloaded:
            return
        if not getattr(sys, "frozen", False) or os.name != "nt":
            return
        live = os.path.abspath(sys.executable)
        try:
            helper = write_update_helper(self.update_downloaded, live)
            powershell = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"),
                                      "System32", "WindowsPowerShell", "v1.0",
                                      "powershell.exe")
            if not os.path.exists(powershell):
                powershell = "powershell.exe"
            subprocess.Popen(
                [powershell, "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden",
                 "-ExecutionPolicy", "Bypass", "-File", helper],
                creationflags=0x08000000, close_fds=True)
        except Exception:
            self.update_downloaded = ""
            self.update_error = "I cannot start the new version. Get it from GitHub."
            self.draw_update_screen("failed")
            return
        self.root.destroy()
        os._exit(0)

    # ---------------- MAP & EXPLORATION ----------------
    def render_map(self):
        self.mode = "map"
        self.clear_battle_widgets()
        self.canvas.delete("all")

        mdata = MAPS[self.current_map]
        self.visited.add(self.current_map)
        self.check_main_progress()
        grid = mdata["grid"]

        scene = mdata.get("scene", "")
        water = scene in ("marsh", "sea") or self.current_map in ("saltmarsh", "harbor", "lighthouse")
        gate_open = bool(self.flags["talked_elder"])
        self.house_style = mdata.get("house_style") or HOUSE_STYLES[0]

        for r in range(MAP_ROWS):
            for c in range(MAP_COLS):
                self.draw_tile(grid[r][c], c * TILE_SIZE, r * TILE_SIZE, water=water, gate_open=gate_open)

        # Soft frame around the play field
        self.canvas.create_rectangle(0, 0, WIN_W - 1, VIEW_H - 1, fill="", outline="#02060d", width=4)
        self.draw_vignette(0, 0, WIN_W, VIEW_H)

        # Draw Switches
        for sw in mdata["switches"]:
            sx, sy = sw["x"] * TILE_SIZE, sw["y"] * TILE_SIZE
            col = "#22c55e" if sw["active"] else "#ef4444"
            self.canvas.create_oval(sx + 6, sy + 34, sx + 42, sy + 46, fill="#020617", outline="", stipple="gray50")
            self.canvas.create_oval(sx + 8, sy + 8, sx + 40, sy + 40, fill="#0f172a", outline=col, width=3)
            self.canvas.create_oval(sx + 15, sy + 15, sx + 33, sy + 33, fill=col, outline="")
            self.canvas.create_text(sx + 24, sy + 24, text="*", fill="#052e16" if sw["active"] else "#450a0a",
                                    font=("Segoe UI", 11, "bold"))

        # Draw Chests
        for ch in mdata["chests"]:
            cx, cy = ch["x"] * TILE_SIZE, ch["y"] * TILE_SIZE
            body = "#3f4652" if ch["opened"] else "#9a6420"
            lid = "#525a66" if ch["opened"] else "#f0a52a"
            self.canvas.create_oval(cx + 6, cy + 34, cx + 42, cy + 46, fill="#020617", outline="", stipple="gray50")
            self.canvas.create_rectangle(cx + 8, cy + 18, cx + 40, cy + 40, fill=body, outline="#2b1a08", width=2)
            self.canvas.create_rectangle(cx + 8, cy + 12, cx + 40, cy + 23, fill=lid, outline="#2b1a08", width=2)
            self.canvas.create_line(cx + 10, cy + 15, cx + 38, cy + 15, fill=lighten(lid, 0.25))
            self.canvas.create_rectangle(cx + 21, cy + 21, cx + 27, cy + 30, fill="#fde68a", outline="#78350f")

        if mdata.get("book") and mdata.get("book_tile"):
            bx, by = mdata["book_tile"]
            px, py = bx * TILE_SIZE, by * TILE_SIZE
            self.canvas.create_rectangle(px + 16, py - 8, px + 32, py + 4,
                                         fill="#7c4a1e", outline="#fbbf24", width=1)
            self.canvas.create_line(px + 24, py - 8, px + 24, py + 4, fill="#fbbf24")
            self.canvas.create_text(px + 24, py - 16, text="book", fill="#fbbf24",
                                    font=("Segoe UI", 6, "bold"))

        self.draw_sky_overlay()

        # Draw Quest Pickups
        for pk in mdata.get("pickups", []):
            if pk.get("taken"):
                continue
            kx, ky = pk["x"] * TILE_SIZE, pk["y"] * TILE_SIZE
            self.canvas.create_oval(kx + 8, ky + 30, kx + 40, ky + 44, fill="#020617", outline="", stipple="gray50")
            self.canvas.create_oval(kx + 6, ky + 6, kx + 42, ky + 42, fill="#fef3c7", outline="#f59e0b",
                                    width=2, stipple="gray50")
            self.canvas.create_text(kx + 24, ky + 24, text=pk.get("icon", "*"), fill="#7c2d12",
                                    font=("Segoe UI", 13, "bold"))

        # Draw NPCs
        for npc in mdata["npcs"]:
            if npc["id"] == "dragon_boss" and self.flags["boss_defeated"]:
                continue
            nx, ny = npc["x"] * TILE_SIZE, npc["y"] * TILE_SIZE
            fname, cidx, d = npc["sprite"]
            near = abs(npc["x"] - self.player["x"]) + abs(npc["y"] - self.player["y"]) <= 2
            if near:
                look = self.face_dir(npc["x"], npc["y"], self.player["x"], self.player["y"])
            else:
                look = npc.get("dir", 0)
            size = (64, 64) if fname.startswith("$") else (48, 48)
            self.draw_figure(nx + 24, ny + 26, npc["color"], scale=0.95, facing=look,
                             hair=npc_hair(npc), skin=npc_skin(npc))

            # Quest marker
            if npc.get("talk") in ("mira_talk", "dock_talk") or npc["id"] in ("smith", "scout", "ranger"):
                qid = {"mira_talk": "herbs", "dock_talk": "cargo", "smith_talk": "hammer", "scout_talk": "wolfhunt", "ranger_talk": "silk"}.get(npc.get("talk"))
                if qid:
                    st = self.quest_state(qid)
                    if st == "ready":
                        self.canvas.create_text(nx + 40, ny + 4, text="!", fill="#facc15", font=("Segoe UI", 14, "bold"))
                    elif st == "locked":
                        self.canvas.create_text(nx + 40, ny + 4, text="?", fill="#c084fc", font=("Segoe UI", 12, "bold"))

            if npc.get("talk") == "innkeeper":
                self.round_rect(nx + 27, ny - 8, nx + 45, ny + 8, 5, fill="#0b1424",
                                outline="#7dd3fc", width=1)
                self.canvas.create_text(nx + 36, ny, text="Z", fill="#7dd3fc",
                                        font=("Segoe UI", 8, "bold"))
            elif npc.get("talk") == "town_smith":
                self.round_rect(nx + 27, ny - 8, nx + 45, ny + 8, 5, fill="#0b1424",
                                outline="#fbbf24", width=1)
                self.canvas.create_line(nx + 31, ny + 2, nx + 41, ny + 2, fill="#fbbf24", width=2)
                self.canvas.create_line(nx + 35, ny - 4, nx + 39, ny - 4, fill="#fbbf24", width=3)

        # Draw traveling merchants
        for npc in self.merchants.values():
            if npc["map"] != self.current_map:
                continue
            nx, ny = npc["x"] * TILE_SIZE, npc["y"] * TILE_SIZE
            look = self.face_dir(npc["x"], npc["y"], self.player["x"], self.player["y"])
            self.canvas.create_oval(nx + 10, ny + 36, nx + 38, ny + 44,
                                    fill="#020617", outline="", stipple="gray50")
            self.draw_figure(nx + 24, ny + 26, npc["color"], scale=0.95, facing=look,
                             hair=npc_hair(npc), skin=npc_skin(npc))
            self.canvas.create_rectangle(nx + 30, ny + 14, nx + 42, ny + 28,
                                         fill="#7c4a1e", outline="#3f2410")
            self.canvas.create_text(nx + 24, ny + 3, text="G", fill="#facc15",
                                    font=("Segoe UI", 11, "bold"))

        self.draw_goal_marker()

        # Draw Player (Nanni)
        px, py = self.player["x"] * TILE_SIZE, self.player["y"] * TILE_SIZE
        self.draw_figure(px + 24, py + 26, "#6366f1", accent="#fbbf24", scale=1.05, hero=True,
                         facing=self.player["dir"])

        # Top Location Banner
        for i in range(3):
            col = mix_color("#050b16", "#111d33", i / 2)
            self.canvas.create_rectangle(0, i * 11, WIN_W, (i + 1) * 11 + 1, fill=col, outline=col)
        self.canvas.create_rectangle(0, 31, WIN_W, 33, fill="#b45309", outline="")
        self.canvas.create_text(16, 16, anchor="w", text=mdata["name"], fill="#fbbf24",
                                font=("Georgia", 11, "bold"))
        self.canvas.create_text(WIN_W - 16, 16, anchor="e", text=self.get_quest_objective(),
                                fill="#cbd5e1", font=("Segoe UI", 9))

        if mdata["encounter_rate"] > 0:
            frac = self.danger / 100.0
            col = "#ef4444" if self.danger >= 80 else ("#f59e0b" if self.danger >= 40 else "#22c55e")
            self.round_rect(12, 38, 184, 62, 10, fill="#0b1424", outline=col, width=1)
            self.canvas.create_text(22, 50, anchor="w", text="Danger", fill=col,
                                    font=("Segoe UI", 7, "bold"))
            self.draw_bar(70, 45, 104, 10, frac, col)
            if self.danger >= 80:
                self.canvas.create_text(176, 50, anchor="e", text="!",
                                        fill="#ef4444", font=("Segoe UI", 9, "bold"))

        region = self.region_of(self.current_map)
        if region >= 0:
            reg = EXPANSION_REGIONS[region]
            if reg["key"] not in self.seen_regions:
                self.seen_regions.add(reg["key"])
                boss = REGION_BOSSES[region]
                self.panel(174, 168, WIN_W - 174, 330, fill="#0b1424", outline="#f59e0b",
                           radius=18, width=3)
                self.canvas.create_text(WIN_W // 2, 202, text="A NEW REGION",
                                        fill="#94a3b8", font=("Segoe UI", 9, "bold"))
                self.canvas.create_text(WIN_W // 2, 236, text=reg["name"].upper(),
                                        fill="#fbbf24", font=("Georgia", 19, "bold"))
                self.canvas.create_line(WIN_W // 2 - 150, 258, WIN_W // 2 + 150, 258,
                                        fill="#b45309", width=2)
                self.canvas.create_text(WIN_W // 2, 278,
                                        text=f"Region {region + 1} of {len(EXPANSION_REGIONS)}"
                                             f"   |   Relic: {reg['relic']}",
                                        fill="#cbd5e1", font=("Segoe UI", 10))
                self.canvas.create_text(WIN_W // 2, 302, text=f"Boss: {boss['name']}",
                                        fill="#f87171", font=("Segoe UI", 10, "bold"))
                self.canvas.create_text(WIN_W // 2, 318, text="Walk on to begin.",
                                        fill="#64748b", font=("Segoe UI", 8, "italic"))

        hint = self.goal_hint()
        if hint:
            self.round_rect(WIN_W - 352, 40, WIN_W - 12, 62, 11, fill="#0b1424",
                            outline="#b45309", width=1)
            self.canvas.create_text(WIN_W - 182, 51, text=hint,
                                    fill="#fbbf24", font=("Segoe UI", 8, "bold"))

        line = self.main_step_text() if self.main_quest_active() else self.notice
        if not line and self.main_done:
            line = "All main quests complete."
        if line:
            self.round_rect(WIN_W // 2 - 320, VIEW_H - 34, WIN_W // 2 + 320, VIEW_H - 6, 13,
                            fill="#0a1120", outline="#b45309", width=1)
            self.canvas.create_text(WIN_W // 2, VIEW_H - 20, text=line, fill="#facc15", font=("Segoe UI", 9, "bold"))

        self.draw_hud()
        self.claim_deeds()
        self.after_map_hooks()

    def trophy_line(self):
        if not self.trophies:
            return "(beat a region boss to win one)"
        names = [BOSS_BY_KEY[k]["trophy"][0] for k in sorted(self.trophies) if k in BOSS_BY_KEY]
        return ", ".join(names)

    # ---------------- HELP ----------------
    def draw_help(self):
        self.render_map()
        self.mode = "help"
        self.panel(60, 40, WIN_W - 60, VIEW_H - 24, fill="#080f1c", outline="#0ea5e9", radius=18, width=3)
        self.canvas.create_text(WIN_W // 2, 70, text="HOW TO PLAY", fill="#7dd3fc",
                                font=("Georgia", 16, "bold"))
        self.canvas.create_line(WIN_W // 2 - 150, 92, WIN_W // 2 + 150, 92, fill="#0e7490", width=2)

        left = [
            "WALKING",
            "WASD or arrows: move",
            "Space or Enter: talk, open, read",
            "I: satchel     Q: quest log",
            "E: menu (save, load, world map)",
            "T: fast travel (costs MP)",
            "ESC: this help screen",
            "F5: quick save     F9: quick load",
            "",
            "THE MAP",
            "Amber !: the way to your goal",
            "Top strip: next map to walk to",
            "Danger bar: wild foes are near",
            "Z badge: inn     hammer: smith",
            "G badge: traveling merchant",
        ]
        right = [
            "BATTLE",
            "1 Dagger Strike, 2 Guard",
            "3 Shadowstep, 4 Smoke Bomb",
            "5 Potion, 6 Escape",
            "Guard cuts the next blow and adds MP",
            "",
            "SHOPS",
            "1-3: buy a ware     S: sell old gear",
            "ESC: leave the shop",
            "",
            "GOOD TO KNOW",
            "A blue autosave runs as you walk",
            "Rest at an inn to heal for gold",
            "Trophies come from region bosses",
            "Books: house shelves and dungeon chests",
            "Menu: bounties, path, deeds, renown, rematch, library",
            "Night and weather change the road",
            "Guild hall: bounty, rematch, library, deeds, bench, bed",
            "Read lore books to weaken beasts and boost potions",
            "Level up: pick one boon",
        ]
        for x, lines in ((88, left), (404, right)):
            y = 108
            for line in lines:
                heading = line.isupper()
                self.canvas.create_text(x, y, anchor="w", text=line,
                                        fill="#38bdf8" if heading else "#cbd5e1",
                                        font=("Segoe UI", 9, "bold" if heading else "normal"))
                y += 20
        self.canvas.create_text(WIN_W // 2, VIEW_H - 48, text="[ESC] or [Enter] to go back",
                                fill="#94a3b8", font=("Segoe UI", 9, "italic"))

    # ---------------- GOAL POINTER ----------------
    def find_npc(self, npc_id=None, talk=None):
        for mid, m in MAPS.items():
            for npc in m["npcs"]:
                if npc_id is not None and npc["id"] == npc_id:
                    return mid, npc["x"], npc["y"], npc
                if npc_id is None and talk and npc.get("talk") == talk:
                    return mid, npc["x"], npc["y"], npc
        return None

    def find_chest(self, chest_id):
        for mid, m in MAPS.items():
            for ch in m["chests"]:
                if ch["id"] == chest_id:
                    return mid, ch["x"], ch["y"], ch
        return None

    def goal_target(self):
        """(map id, tile or None, short label) for what the player must do now."""
        if not self.flags["talked_elder"]:
            hit = self.find_npc(talk="elder_talk")
            if hit:
                return hit[0], (hit[1], hit[2]), "Elder Rowan"
        elif not self.flags["gate_open"]:
            for mid, m in MAPS.items():
                for sw in m["switches"]:
                    if not sw["active"]:
                        return mid, (sw["x"], sw["y"]), "castle switch"
        elif not self.flags["boss_defeated"]:
            hit = self.find_npc(talk="boss_talk")
            if hit:
                return hit[0], (hit[1], hit[2]), "Ignis"
        elif self.main_quest_active():
            step = self.current_main_step()
            if step:
                kind = step["kind"]
                if kind == "visit":
                    return step["map"], None, MAPS[step["map"]]["name"]
                if kind == "talk":
                    hit = self.find_npc(npc_id=step["talk"])
                    if hit:
                        return hit[0], (hit[1], hit[2]), hit[3]["name"]
                if kind == "chest":
                    hit = self.find_chest(step["chest"])
                    if hit:
                        return hit[0], (hit[1], hit[2]), "relic cache"
                if kind == "kill":
                    for reg in EXPANSION_REGIONS:
                        if step["target"] in reg["enemies"]:
                            return f"{reg['key']}_01", None, reg["name"]
        return None

    def route_to(self, target):
        """Shortest list of maps from here to the target map, or []."""
        if target == self.current_map:
            return [self.current_map]
        if target not in MAPS:
            return []
        came = {self.current_map: None}
        queue = [self.current_map]
        while queue:
            mid = queue.pop(0)
            for dest, _dx, _dy in MAPS.get(mid, {}).get("exits", {}).values():
                if dest in came or dest not in MAPS:
                    continue
                came[dest] = mid
                if dest == target:
                    path = [dest]
                    while came[path[-1]] is not None:
                        path.append(came[path[-1]])
                    return list(reversed(path))
                queue.append(dest)
        return []

    def goal_hint(self):
        goal = self.goal_target()
        if not goal:
            return ""
        mid, _tile, _label = goal
        if mid == self.current_map:
            return "Goal is on this map"
        path = self.route_to(mid)
        if len(path) < 2:
            return f"Goal: {MAPS[mid]['name']}"
        name = MAPS[path[1]]["name"]
        if len(name) > 30:
            name = name[:29] + "."
        return f"Next: {name}   ({len(path) - 1} maps away)"

    def draw_goal_marker(self):
        """A small amber arrow over the door or the person the player must reach."""
        goal = self.goal_target()
        if not goal:
            return
        mid, tile, _label = goal
        target = None
        if mid == self.current_map:
            target = tile
        else:
            path = self.route_to(mid)
            if len(path) >= 2:
                nxt = path[1]
                for (gx, gy), val in MAPS[self.current_map]["exits"].items():
                    if val[0] == nxt:
                        target = (gx, gy)
                        break
        if not target:
            return
        gx, gy = target
        cx = gx * TILE_SIZE + 24
        cy = max(28, gy * TILE_SIZE - 4)
        self.canvas.create_oval(cx - 11, cy - 24, cx + 11, cy - 2, fill="#1c1408",
                                outline="#fbbf24", width=2)
        self.canvas.create_text(cx, cy - 13, text="!", fill="#fbbf24",
                                font=("Segoe UI", 10, "bold"))
        self.canvas.create_polygon(cx - 7, cy - 2, cx + 7, cy - 2, cx, cy + 7,
                                   fill="#fbbf24", outline="")

    def get_quest_objective(self):
        if self.flags["boss_defeated"] and self.main_quest_active():
            ch = MAIN_QUESTS[self.main_chapter]
            base = f"{ch['title']} {self.main_step + 1}/{len(ch['steps'])}"
        elif self.flags["boss_defeated"]:
            base = "All main quests complete"
        elif not self.flags["talked_elder"]:
            base = "Objective: Speak with Elder Rowan in Oakhaven"
        elif not self.flags["gate_open"]:
            base = "Objective: Cross Whispering Woods & flip both Castle Switches"
        else:
            base = "Objective: Defeat Ignis in the Demon Castle throne room"
        return f"{base}   |   Side Quests {self.side_quests_done()}/{self.side_quest_total()}"

    def draw_hud(self):
        y0 = VIEW_H
        for i in range(9):
            col = mix_color("#0a1120", "#1b2740", i / 8)
            self.canvas.create_rectangle(0, y0 + i * 16, WIN_W, y0 + (i + 1) * 16 + 1,
                                         fill=col, outline=col)
        self.canvas.create_rectangle(0, y0, WIN_W, y0 + 3, fill="#f59e0b", outline="")

        p = self.player
        self.panel(14, y0 + 14, 130, y0 + 130, fill="#111c30", outline="#f59e0b", radius=14, width=2)
        self.draw_portrait(72, y0 + 72, "#6366f1", scale=0.92, hero=True)
        self.canvas.create_text(
            148, y0 + 22, anchor="w",
            text=f"{p['name']}   Lv.{p['level']}   {p['title']}",
            fill="#fbbf24", font=("Georgia", 12, "bold")
        )

        # HP bar
        self.canvas.create_text(150, y0 + 40, anchor="w", text="HP", fill="#fca5a5", font=("Segoe UI", 9, "bold"))
        self.draw_bar(184, y0 + 36, 232, 13, p["hp"] / p["max_hp"], "#ef4444")
        self.canvas.create_text(424, y0 + 43, anchor="w", text=f"{p['hp']}/{p['max_hp']}",
                                fill="#fecaca", font=("Consolas", 9, "bold"))

        # MP bar
        self.canvas.create_text(150, y0 + 62, anchor="w", text="MP", fill="#93c5fd", font=("Segoe UI", 9, "bold"))
        self.draw_bar(184, y0 + 58, 232, 13, p["mp"] / p["max_mp"], "#3b82f6")
        self.canvas.create_text(424, y0 + 65, anchor="w", text=f"{p['mp']}/{p['max_mp']}",
                                fill="#bfdbfe", font=("Consolas", 9, "bold"))

        # Stat chips
        stats = [("ATK", self.total_atk, "#f59e0b"), ("DEF", self.total_def, "#38bdf8"),
                 ("CRIT", f"{int(p['crit'] * 100)}%", "#c084fc"),
                 ("EXP", f"{p['exp']}/{p['next_exp']}", "#4ade80")]
        for i, (label, value, color) in enumerate(stats):
            x = 148 + i * 96
            self.panel(x, y0 + 84, x + 88, y0 + 124, fill="#111c30", outline=lighten(color, -0.45),
                       radius=9, width=1, shadow=False)
            self.canvas.create_text(x + 9, y0 + 92, anchor="w", text=label,
                                    fill="#94a3b8", font=("Segoe UI", 7, "bold"))
            self.canvas.create_text(x + 9, y0 + 108, anchor="w", text=str(value),
                                    fill=color, font=("Segoe UI", 10, "bold"))

        self.canvas.create_text(WIN_W - 16, y0 + 26, anchor="e",
                                text=f"Weapon: {p['weapon']}", fill="#e2e8f0", font=("Segoe UI", 9))
        self.canvas.create_text(WIN_W - 16, y0 + 52, anchor="e",
                                text=f"Armor: {p['armor']}", fill="#e2e8f0", font=("Segoe UI", 9))
        self.canvas.create_text(WIN_W - 16, y0 + 82, anchor="e",
                                text=f"Potions: {p['potions']}   |   Ethers: {p['ethers']}",
                                fill="#34d399", font=("Segoe UI", 9, "bold"))
        self.canvas.create_text(WIN_W - 16, y0 + 108, anchor="e",
                                text=f"Gold: {p['gold']} G", fill="#fde68a", font=("Segoe UI", 9, "bold"))
        self.canvas.create_text(WIN_W - 16, y0 + 132, anchor="e",
                                text="[Space] Talk   [I] Bag   [Q] Quests   [E] Menu   [T] Travel",
                                fill="#64748b", font=("Segoe UI", 8))


    # ---------------- MOVEMENT & INTERACTION ----------------
    def try_move(self, dx, dy, direction):
        self.player["dir"] = direction
        self.player["step"] = 2 if self.player["step"] == 0 else 0

        nx = self.player["x"] + dx
        ny = self.player["y"] + dy
        if not (0 <= nx < MAP_COLS and 0 <= ny < MAP_ROWS):
            self.render_map()
            return

        mdata = MAPS[self.current_map]
        if (nx, ny) in mdata["exits"]:
            dest_map, dest_x, dest_y = mdata["exits"][(nx, ny)]
            self.current_map = dest_map
            self.player["x"] = dest_x
            self.player["y"] = dest_y
            self.render_map()
            self.maybe_road_event()
            return

        tile = mdata["grid"][ny][nx]
        if tile in ("T", "H", "W", "b", "t", "s", "h"):
            self.render_map()
            return
        if tile == "B" and not self.flags["talked_elder"]:
            self.start_dialogue([
                ("Nanni", ("Actor1.png", 2), "The sealed gate to Demon Castle won't budge. Elder Rowan in Oakhaven might know how to break the seal.")
            ])
            return
        if tile == "G" and self.current_map == "castle" and not self.flags["gate_open"]:
            self.start_dialogue([
                ("Nanni", ("Actor1.png", 2), "Heavy iron bars block the throne room. Both Rune Switches in this hall must be activated.")
            ])
            return

        seller = self.merchant_here(nx, ny)
        if seller:
            # the merchant steps aside so the road stays open
            spot = self.merchant_spot(self.current_map)
            if spot and spot != (nx, ny):
                seller["x"], seller["y"] = spot
            else:
                seller["x"], seller["y"] = self.player["x"], self.player["y"]
                self.player["x"], self.player["y"] = nx, ny
            self.render_map()
            self.shop_msg = ""
            self.open_shop(seller)
            return

        for npc in mdata["npcs"]:
            if npc["id"] == "dragon_boss" and self.flags["boss_defeated"]:
                continue
            if npc["x"] == nx and npc["y"] == ny:
                # The person steps aside, the way the merchants do, so no one blocks the road.
                spot = self.npc_spot(mdata, npc, dx, dy)
                if spot:
                    npc["x"], npc["y"] = spot
                else:
                    # No room to step aside: trade places, so a narrow path is never blocked.
                    npc["x"], npc["y"] = self.player["x"], self.player["y"]
                    self.player["x"], self.player["y"] = nx, ny
                npc["home"] = (npc["x"], npc["y"])
                npc["dir"] = self.face_dir(npc["x"], npc["y"],
                                           self.player["x"], self.player["y"])
                self.render_map()
                self.interact_with_npc(npc)
                return

        for ch in mdata["chests"]:
            if ch["x"] == nx and ch["y"] == ny:
                self.render_map()
                self.open_chest(ch)
                return

        for sw in mdata["switches"]:
            if sw["x"] == nx and sw["y"] == ny:
                self.render_map()
                self.toggle_switch(sw)
                return

        for pk in mdata.get("pickups", []):
            if pk["x"] == nx and pk["y"] == ny and not pk.get("taken"):
                self.player["x"] = nx
                self.player["y"] = ny
                self.collect_pickup(pk)
                return

        self.player["x"] = nx
        self.player["y"] = ny
        self.encounter_cooldown += 1
        self.steps_day += 1
        if self.steps_day >= DAY_STEPS:
            self.steps_day = 0
            self.day_phase = (self.day_phase + 1) % 4
            self.notice = f"The light turns: {self.phase_name()}."
        if mdata["encounter_rate"] > 0:
            self.danger = min(100, self.danger + 12 + int(90 * mdata["encounter_rate"]))
        else:
            self.danger = max(0, self.danger - 25)
        self.steps_since_merchant += 1
        if self.steps_since_merchant >= 9:
            self.steps_since_merchant = 0
            self.move_merchants()
        self.step_npcs()
        self.render_map()

        chance = mdata["encounter_rate"]
        if self.day_phase == 3:
            chance *= 1.35
        elif self.weather_here() == "rain":
            chance *= 0.85
        if (
            mdata["encounter_rate"] > 0
            and self.encounter_cooldown >= ENCOUNTER_MIN_STEPS
            and random.random() < chance
        ):
            self.encounter_cooldown = 0
            pool = list(mdata["enemies"])
            if self.day_phase == 3 and self.region_of(self.current_map) >= 3 \
                    and "wraith" not in pool:
                pool.append("wraith")
            enemy_key = random.choice(pool)
            region = self.region_of(self.current_map)
            self.start_battle(enemy_key, scale=1.0 + 0.06 * max(0, region))

    def interact(self):
        offsets = {0: (0, 1), 1: (-1, 0), 2: (1, 0), 3: (0, -1)}
        dx, dy = offsets[self.player["dir"]]
        tx, ty = self.player["x"] + dx, self.player["y"] + dy
        mdata = MAPS[self.current_map]

        seller = self.merchant_here(tx, ty)
        if seller:
            self.shop_msg = ""
            self.open_shop(seller)
            return

        for npc in mdata["npcs"]:
            if npc["id"] == "dragon_boss" and self.flags["boss_defeated"]:
                continue
            if npc["x"] == tx and npc["y"] == ty:
                self.interact_with_npc(npc)
                return

        for ch in mdata["chests"]:
            if ch["x"] == tx and ch["y"] == ty:
                self.open_chest(ch)
                return

        for sw in mdata["switches"]:
            if sw["x"] == tx and sw["y"] == ty:
                self.toggle_switch(sw)
                return

        for pk in mdata.get("pickups", []):
            if pk["x"] == tx and pk["y"] == ty and not pk.get("taken"):
                self.collect_pickup(pk)
                return

        if 0 <= tx < MAP_COLS and 0 <= ty < MAP_ROWS and mdata["grid"][ty][tx] == "s":
            if (tx, ty) == mdata.get("book_tile"):
                self.open_book(mdata["book"])
            else:
                self.start_dialogue([
                    ("Shelf", None, "Jars, folded cloth and one cracked cup. No book here."),
                ])

    def collect_pickup(self, pk):
        pk["taken"] = True
        self.items[pk["item"]] = self.items.get(pk["item"], 0) + 1
        self.render_map()
        lines = [("Item Found", None, pk["text"])]
        for qid, qd in QUESTS.items():
            if qd["kind"] == "item" and qd["item"] == pk["item"] and self.quest_state(qid) == "active":
                lines.append(("Quest Log", None, f"{qd['title']}: {self.quest_progress(qid)}"))
                if self.quest_goal_met(qid):
                    lines.append(("Quest Log", None, f"You have what {qd['giver']} needs. Return to claim the reward."))
        self.start_dialogue(lines)

    def open_chest(self, ch):
        if ch["opened"]:
            self.start_dialogue([("System", None, "This chest is empty.")])
            return
        ch["opened"] = True
        if ch["reward_type"] == "potion":
            self.player["potions"] += ch["reward_amount"]
        elif ch["reward_type"] == "ether":
            self.player["ethers"] += ch["reward_amount"]
        elif ch["reward_type"] == "weapon":
            self.set_gear("weapon", f"{ch['reward_name']} (+{ch['reward_atk']} ATK)",
                          ch["reward_atk"])
            self.player["crit"] = min(0.50, self.player["crit"] + 0.15)
        elif ch["reward_type"] == "armor":
            self.set_gear("armor", f"{ch['reward_name']} (+{ch['reward_def']} DEF)",
                          ch["reward_def"])

        self.render_map()
        lines = [("Treasure", None, ch["text"])]
        if ch.get("book"):
            bid = ch["book"]
            self.books_read.add(bid)
            lines.append(("Book", None,
                          f"Under the lid lies a book: {BOOKS[bid]['title']}, by {BOOKS[bid]['author']}."))
            self.start_dialogue(lines, on_complete=lambda b=bid: self.open_book(b, "map"))
            return
        self.start_dialogue(lines)

    def toggle_switch(self, sw):
        if sw["active"]:
            self.start_dialogue([("Rune Switch", None, f"The {sw['label']} is already glowing brightly.")])
            return
        sw["active"] = True
        all_on = all(s["active"] for s in MAPS["castle"]["switches"])
        if all_on:
            self.flags["gate_open"] = True
            MAPS["castle"]["grid"][7] = "WSSSSSSCCSSSSSSW"
            self.render_map()
            self.start_dialogue([
                ("Rune Switch", None, f"{sw['label']} activated!"),
                ("Mechanism", None, "A deep rumble echoes through the hall — the Throne Room iron gate has opened!")
            ])
        else:
            self.render_map()
            self.start_dialogue([
                ("Rune Switch", None, f"{sw['label']} activated! One switch remains.")
            ])

    def interact_with_npc(self, npc):
        if npc.get("talk") == "librarian":
            self.librarian_talk(npc)
            return
        tid = npc["talk"]
        face = npc["face"]
        name = npc["name"]

        self.talked.add(npc["id"])
        if npc["talk"] == "citizen_talk":
            self.check_main_progress()
            self.start_dialogue([(name, face, npc.get("line", "Safe roads to you, rogue."))])
            return
        if npc.get("quest"):
            self.check_main_progress()
            self.quest_giver_talk(npc)
            return
        self.check_main_progress()

        if tid == "elder_talk":
            if not self.flags["talked_elder"]:
                self.flags["talked_elder"] = True
                self.start_dialogue([
                    (name, face, "Nanni! Thank goodness you arrived. Ignis, the Ancient Dragon, has awakened in the Demon Castle."),
                    (name, face, "I have lifted the barrier blocking the southern pass through Whispering Woods. Seek the Shadow Dagger there!"),
                    ("Nanni", ("Actor1.png", 2), "Leave it to me, Elder. No dragon can outrun my blades."),
                ])
            else:
                self.start_dialogue([
                    (name, face, "Head south through the Whispering Woods to reach the Demon Castle. Stay sharp, Nanni!"),
                    (name, face, "Villagers here have other troubles too. Speak with Mira, Bram and Lyra — a rogue with spare hands is a welcome sight."),
                ])
        elif tid == "smith_talk":
            if not self.flags["smith_gift"]:
                self.flags["smith_gift"] = True
                self.set_gear("weapon", "Tempered Stiletto (+7 ATK)", 7)
                self.accept_quest("hammer")
                self.start_dialogue([
                    (name, face, "Heading after that dragon, Nanni? Here — take this Tempered Stiletto (+7 ATK) on the house!"),
                    ("System", None, "Equipped Tempered Stiletto (+7 ATK)!"),
                    (name, face, "One problem: I dropped my forging hammer on the east trail of Whispering Woods."),
                    (name, face, "Bring it back and I will reforge that blade into something wicked."),
                    ("Quest Log", None, "New quest: The Lost Hammer."),
                ])
            else:
                qid = "hammer"
                st = self.quest_state(qid)
                if st == "locked":
                    self.accept_quest(qid)
                    self.start_dialogue([
                        (name, face, "Nanni! I dropped my forging hammer on the east trail of Whispering Woods."),
                        (name, face, "Bring it back and I will reforge that blade into something wicked."),
                        ("Quest Log", None, "New quest: The Lost Hammer."),
                    ])
                elif st == "active":
                    self.player["hp"] = self.player["max_hp"]
                    self.player["mp"] = self.player["max_mp"]
                    self.start_dialogue([
                        (name, face, f"No hammer yet? Look past the old stump on the east trail. Rest by the forge first, lad."),
                        ("System", None, "HP and MP fully restored!"),
                    ])
                elif st == "ready":
                    self.items["hammer"] -= QUESTS[qid]["goal"]
                    self.player["hp"] = self.player["max_hp"]
                    self.player["mp"] = self.player["max_mp"]
                    lines = self.claim_quest(qid)
                    lines.insert(0, (name, face, "My hammer! You are a lifesaver. Hold that dirk steady — this will not hurt."))
                    self.start_dialogue(lines)
                else:
                    self.player["hp"] = self.player["max_hp"]
                    self.player["mp"] = self.player["max_mp"]
                    self.start_dialogue([
                        (name, face, "Rest by the forge a moment. Your HP and MP have been fully restored!"),
                    ])
        elif tid == "scout_talk":
            qid = "wolfhunt"
            st = self.quest_state(qid)
            lines = [
                (name, face, "Tip: As a Shadow Rogue, your 'Shadowstep' skill strikes twice with high critical odds, and 'Smoke Bomb' boosts evasion!"),
            ]
            if st == "locked":
                self.accept_quest(qid)
                lines += [
                    (name, face, "Also — four Dire Wolfmen now stalk the Whispering Woods trails. Thin them out for us."),
                    ("Quest Log", None, "New quest: Wolves at the Trailhead (defeat 4 Dire Wolfmen)."),
                ]
            elif st == "active":
                lines.append((name, face, f"Dire Wolfmen defeated: {self.quest_progress(qid)}. Their tracks run east of the old stump."))
            elif st == "ready":
                lines = self.claim_quest(qid)
                lines.insert(0, (name, face, "Four wolfmen down? The trails are safe again. Take this — you earned it."))
            else:
                lines.append((name, face, "Check the eastern side of Whispering Woods for a hidden chest containing the legendary Shadow Dagger."))
            self.start_dialogue(lines)
        elif tid == "mira_talk":
            qid = "herbs"
            st = self.quest_state(qid)
            if st == "locked":
                self.accept_quest(qid)
                self.start_dialogue([
                    (name, face, "Nanni! My fever tonic is half-made, and three Moonpetal Herbs are missing from my shelf."),
                    (name, face, "They grow in Whispering Woods. Bring me 3, and I will pay you well."),
                    ("Quest Log", None, "New quest: Moonpetal Remedy (0/3 Moonpetal Herbs)."),
                ])
            elif st == "active":
                self.start_dialogue([
                    (name, face, f"Moonpetal Herbs so far: {self.quest_progress(qid)}. Look for the golden blossoms on the forest floor."),
                ])
            elif st == "ready":
                self.items["moonpetal"] -= QUESTS[qid]["goal"]
                lines = self.claim_quest(qid)
                lines.insert(0, (name, face, "All three! You have saved half the village. Here is your payment, dear."))
                self.start_dialogue(lines)
            else:
                self.start_dialogue([
                    (name, face, "The tonic is brewing well. Thank you again, Nanni."),
                ])
        elif tid == "ranger_talk":
            qid = "silk"
            st = self.quest_state(qid)
            self.player["hp"] = self.player["max_hp"]
            self.player["mp"] = self.player["max_mp"]
            lines = [
                (name, face, "Careful in these woods, Nanni — goblins and wolfmen prowl the trails. Let me patch up your wounds before you press on."),
                ("System", None, "HP and MP fully restored!"),
            ]
            if st == "locked":
                self.accept_quest(qid)
                lines += [
                    (name, face, "One more thing. My bandages are gone. Three Demon Guards in the castle spin strong silk."),
                    ("Quest Log", None, "New quest: Silk for Bandages (defeat 3 Demon Guards)."),
                ]
            elif st == "active":
                lines.append((name, face, f"Demon Guards defeated: {self.quest_progress(qid)}."))
            elif st == "ready":
                lines = self.claim_quest(qid)
                lines.insert(0, (name, face, "Silk! Now I can dress these wounds properly. This vest is yours, Nanni."))
            self.start_dialogue(lines)
        elif tid == "dock_talk":
            qid = "cargo"
            st = self.quest_state(qid)
            if st == "locked":
                self.accept_quest(qid)
                self.start_dialogue([
                    (name, face, "You there, rogue! Goblins stole a cargo crate from my dock and dragged it into Whispering Woods."),
                    (name, face, "Fetch it from the north trail and the harbor pays well."),
                    ("Quest Log", None, "New quest: The Sunken Cargo."),
                ])
            elif st == "active":
                self.start_dialogue([
                    (name, face, f"Crate progress: {self.quest_progress(qid)}. Try the north trail, near the tree line."),
                ])
            elif st == "ready":
                self.items["cargo"] -= QUESTS[qid]["goal"]
                lines = self.claim_quest(qid)
                lines.insert(0, (name, face, "The seal is unbroken! Good work. Here is the reward the harbor promised."))
                self.start_dialogue(lines)
            else:
                self.start_dialogue([
                    (name, face, "Saltwind Harbor owes you a drink, Nanni. Sail safe."),
                ])
        elif tid == "town_smith":
            self.shop_msg = ""
            self.open_shop(npc)
        elif tid == "innkeeper":
            price = int(npc.get("price", 15))
            p = self.player
            if self.is_town(self.current_map):
                price = max(1, int(round(price * (1.0 - self.rep_discount(self.current_map)))))
            if p["hp"] >= p["max_hp"] and p["mp"] >= p["max_mp"]:
                self.start_dialogue([
                    (name, face, "You look rested already. Come back after a long road."),
                ])
            elif p["gold"] < price:
                self.start_dialogue([
                    (name, face, f"A bed and a stew cost {price} G. You carry {p['gold']} G."),
                ])
            else:
                p["gold"] -= price
                p["hp"] = p["max_hp"]
                p["mp"] = p["max_mp"]
                self.danger = 0
                self.start_dialogue([
                    (name, face, f"Bed and a hot stew, {price} G. Sleep as long as you need."),
                    ("System", None, "HP and MP fully restored!"),
                    (name, face, "The road is long. Come back when you tire."),
                ])
        elif tid == "region_boss":
            bkey = npc["boss"]
            boss = BOSS_BY_KEY[bkey]
            if bkey in self.trophies:
                self.start_dialogue([
                    (name, face, f"You beat me already, rogue. {boss['trophy'][0]} is yours. "
                                 "The road here is quiet again."),
                ])
            else:
                self.start_dialogue([
                    (name, face, npc.get("intro", boss["intro"])),
                    ("Nanni", ("Actor1.png", 2), "Then step out of my shadow."),
                ], on_complete=lambda k=bkey: self.start_battle(k))
        elif tid == "boss_talk":
            self.start_dialogue([
                (name, face, "ROOOAAAR! A mortal rogue dares step into my ashes? Your shadows will burn to cinders!"),
                ("Nanni", ("Actor1.png", 2), "Let's see you hit what you can't catch, Ignis!"),
            ], on_complete=lambda: self.start_battle("ignis"))
        else:
            # Simple NPC: fixed lines from the map data, optional healing.
            lines = []
            if npc.get("heal"):
                self.player["hp"] = self.player["max_hp"]
                self.player["mp"] = self.player["max_mp"]
            for entry in npc.get("dialogue", []):
                lines.append((name, face, entry))
            if npc.get("heal"):
                lines.append(("System", None, "HP and MP fully restored!"))
            if not lines:
                lines = [(name, face, "...")]
            self.start_dialogue(lines)

    # ---------------- DIALOGUE BOX ----------------
    def start_dialogue(self, lines, on_complete=None):
        self.mode = "dialogue"
        self._in_dialogue = True
        self.dialogue_queue = list(lines)
        self.dialogue_callback = on_complete
        self.advance_dialogue()

    def advance_dialogue(self):
        if not self.dialogue_queue:
            cb = self.dialogue_callback
            self.dialogue_callback = None
            self._in_dialogue = False
            if cb:
                cb()
            else:
                self.render_map()
            return

        speaker, face_spec, text = self.dialogue_queue.pop(0)
        self.render_map()
        self.mode = "dialogue"

        y0 = VIEW_H
        self.panel(10, y0 + 8, WIN_W - 10, WIN_H - 8, fill="#080f1c", outline="#b45309", radius=16, width=3)

        tx_start = 30
        if face_spec:
            self.panel(20, y0 + 18, 130, y0 + 126, fill="#111c30", outline="#f59e0b",
                       radius=12, width=2, shadow=False)
            hair, skin = self.speaker_look(speaker)
            self.draw_portrait(75, y0 + 72, self.speaker_color(speaker), scale=0.82,
                               hero=(speaker == "Nanni"), hair=hair, skin=skin,
                               variant=(0 if speaker == "Nanni" else self.speaker_variant(speaker)))
            tx_start = 146

        name_w = min(300, 30 + int(len(speaker) * 7.6))
        self.round_rect(tx_start - 12, y0 + 16, tx_start - 12 + name_w, y0 + 44, 11,
                        fill="#1b2740", outline="#f59e0b", width=2)
        self.canvas.create_text(tx_start - 1, y0 + 30, anchor="w", text=speaker, fill="#fbbf24",
                                font=("Georgia", 11, "bold"))
        self.canvas.create_text(
            tx_start, y0 + 54, anchor="nw",
            text=text, fill="#f1f5f9", font=("Segoe UI", 11), width=WIN_W - tx_start - 30
        )
        self.canvas.create_text(
            WIN_W - 22, WIN_H - 18, anchor="e",
            text="[Space / Enter]", fill="#94a3b8", font=("Segoe UI", 8, "italic")
        )

    # ---------------- BAG / INVENTORY ----------------
    def open_inventory(self):
        self.mode = "inventory"
        self.render_map()
        self.mode = "inventory"

        self.panel(140, 100, WIN_W - 140, VIEW_H - 80, fill="#080f1c", outline="#0e7490", radius=18, width=3)
        self.canvas.create_text(WIN_W // 2, 136, text="NANNI'S SATCHEL", fill="#38bdf8",
                                font=("Georgia", 16, "bold"))
        self.canvas.create_line(WIN_W // 2 - 130, 160, WIN_W // 2 + 130, 160, fill="#0e7490", width=2)

        p = self.player
        lines = [
            f"Weapon: {p['weapon']}",
            f"Armor: {p['armor']}",
            f"Gold: {p['gold']} G",
            f"Quest Items: Moonpetal Herb x{self.items.get('moonpetal', 0)}  |  Lost Cargo x{self.items.get('cargo', 0)}",
            f"Trophies: {len(self.trophies)}/{len(REGION_BOSSES)}  {self.trophy_line()}",
            "",
            f"[1] Use Crimson Potion ({p['potions']} left) — Restores 55 HP",
            f"[2] Use Starlight Ether ({p['ethers']} left) — Restores 30 MP",
            "",
            "[Q] Quest Log",
            "[ESC / I] Close Bag"
        ]
        self.canvas.create_text(
            WIN_W // 2, 315,
            text="\n".join(lines), fill="#f8fafc", font=("Consolas", 11), justify="center"
        )

    # ---------------- QUEST LOG ----------------
    def side_quest_entries(self):
        entries = []
        for qid, qd in QUESTS.items():
            st = self.quest_state(qid)
            if st == "locked":
                continue
            entries.append((qd["title"], qd["desc"], qd["giver"], st, self.quest_progress(qid)))
        for qid, qd in EXPANSION_QUESTS.items():
            st = self.exp_quest_state(qid)
            if st == "locked":
                continue
            entries.append((qd["title"], qd["desc"], qd["giver"], st, self.exp_quest_progress(qid)))
        return entries

    def draw_quest_log(self):
        self.render_map()
        self.mode = "questlog"

        entries = self.side_quest_entries()
        per_page = 6
        side_pages = max(1, (len(entries) + per_page - 1) // per_page)
        pages = 2 + side_pages
        self.quest_page = max(0, min(self.quest_page, pages - 1))

        self.panel(70, 50, WIN_W - 70, VIEW_H - 20, fill="#080f1c", outline="#7e22ce", radius=18, width=3)
        self.canvas.create_text(WIN_W // 2, 82, text="QUEST LOG", fill="#c084fc",
                                font=("Georgia", 16, "bold"))
        self.canvas.create_line(WIN_W // 2 - 150, 108, WIN_W // 2 + 150, 108, fill="#7e22ce", width=2)
        self.canvas.create_text(WIN_W - 92, 82, anchor="e", text=f"page {self.quest_page + 1}/{pages}",
                                fill="#94a3b8", font=("Segoe UI", 9, "bold"))
        self.canvas.create_text(WIN_W // 2, 124, text="[left / right] page     [Q] / [ESC] close",
                                fill="#94a3b8", font=("Segoe UI", 9, "italic"))

        if self.quest_page == 0:
            self.draw_main_quest_page()
        elif self.quest_page == pages - 1:
            self.draw_region_page()
        else:
            start = (self.quest_page - 1) * per_page
            self.draw_side_quest_page(entries[start:start + per_page])

    def draw_main_quest_page(self):
        self.canvas.create_text(98, 144, anchor="w", text="MAIN QUESTS", fill="#c084fc",
                                font=("Segoe UI", 10, "bold"))
        y = 160
        rows = []
        if not self.flags["boss_defeated"]:
            rows.append(("The Dragon of Ember Peak", "IN PROGRESS",
                         self.get_quest_objective().split("   |   ")[0].replace("Objective: ", ""), "#e2e8f0"))
        else:
            rows.append(("The Dragon of Ember Peak", "COMPLETE", "Ignis has fallen.", "#4ade80"))
        for i, ch in enumerate(MAIN_QUESTS):
            if not self.flags["boss_defeated"]:
                rows.append((ch["title"], "LOCKED", "Starts after the dragon falls.", "#64748b"))
            elif self.main_done or i < self.main_chapter:
                rows.append((ch["title"], "COMPLETE", f"All {len(ch['steps'])} steps cleared.", "#4ade80"))
            elif i == self.main_chapter:
                step = ch["steps"][self.main_step] if self.main_step < len(ch["steps"]) else None
                rows.append((ch["title"], f"STEP {self.main_step + 1}/{len(ch['steps'])}",
                             step["desc"] if step else "", "#facc15"))
            else:
                rows.append((ch["title"], "LOCKED", "Finish the chapter before it.", "#64748b"))
        for title, state, desc, color in rows:
            self.round_rect(90, y, WIN_W - 90, y + 50, 12, fill="#111c30",
                            outline=lighten(color, -0.55), width=1)
            self.canvas.create_text(104, y + 16, anchor="w", text=title, fill=color,
                                    font=("Segoe UI", 10, "bold"))
            self.canvas.create_text(WIN_W - 104, y + 16, anchor="e", text=state, fill=color,
                                    font=("Segoe UI", 8, "bold"))
            self.canvas.create_text(104, y + 34, anchor="w", width=WIN_W - 240, justify="left",
                                    text=desc, fill="#94a3b8", font=("Segoe UI", 9))
            y += 60
        self.canvas.create_text(98, y + 6, anchor="w",
                                text=f"Side quests cleared: {self.side_quests_done()}/{self.side_quest_total()}",
                                fill="#c084fc", font=("Segoe UI", 9, "bold"))

    def region_stats(self, ri):
        reg = EXPANSION_REGIONS[ri]
        key = reg["key"]
        maps = [f"{key}_{r}{c}" for r in range(2) for c in range(5)]
        seen = sum(1 for mid in maps if mid in self.visited)
        boss = REGION_BOSSES[ri]["key"]
        boss_done = boss in self.trophies
        relic = next((ch for mid in maps for ch in MAPS[mid]["chests"]
                      if ch["id"] == f"{key}_relic"), None)
        relic_done = bool(relic and relic["opened"])
        qids = [qid for qid in self.exp_quests if qid.startswith(key + "_giver")]
        quests_done = sum(1 for qid in qids if self.exp_quests[qid]["state"] == "done")
        return seen, boss_done, relic_done, quests_done, len(qids), len(maps)

    def draw_region_page(self):
        self.canvas.create_text(98, 144, anchor="w", text="REGIONS", fill="#c084fc",
                                font=("Segoe UI", 10, "bold"))
        y = 162
        for ri, reg in enumerate(EXPANSION_REGIONS):
            seen, boss_done, relic_done, qdone, qtotal, mtotal = self.region_stats(ri)
            done_all = boss_done and relic_done and qdone >= qtotal
            col = "#4ade80" if done_all else "#facc15"
            self.round_rect(90, y, WIN_W - 90, y + 34, 10, fill="#111c30",
                            outline=lighten(col, -0.55), width=1)
            self.canvas.create_text(104, y + 17, anchor="w", text=reg["name"], fill=col,
                                    font=("Segoe UI", 9, "bold"))
            self.canvas.create_text(430, y + 17, anchor="w",
                                    text=f"Boss {'yes' if boss_done else 'no':>3}   "
                                         f"Relic {'yes' if relic_done else 'no':>3}",
                                    fill="#94a3b8", font=("Consolas", 8))
            self.canvas.create_text(WIN_W - 104, y + 17, anchor="e",
                                    text=f"Quests {qdone}/{qtotal}   Maps {seen}/{mtotal}",
                                    fill="#38bdf8", font=("Consolas", 8, "bold"))
            y += 38
        self.canvas.create_text(98, y + 6, anchor="w",
                                text="Clear a region: beat its boss, open its relic cache, finish its quests.",
                                fill="#64748b", font=("Segoe UI", 8, "italic"))

    def draw_side_quest_page(self, entries):
        self.canvas.create_text(98, 144, anchor="w",
                                text=f"SIDE QUESTS — {self.side_quests_done()}/{self.side_quest_total()} done",
                                fill="#c084fc", font=("Segoe UI", 10, "bold"))
        if not entries:
            self.canvas.create_text(98, 180, anchor="nw", width=WIN_W - 196, justify="left",
                                    text="No side quests yet. Talk to villagers, harbour folk and the people of the new lands.",
                                    fill="#94a3b8", font=("Segoe UI", 10, "italic"))
            return
        y = 162
        for title, desc, giver, st, prog in entries:
            tag, color = {
                "active": ("IN PROGRESS", "#e2e8f0"),
                "ready": ("READY TO TURN IN", "#facc15"),
                "done": ("COMPLETE", "#4ade80"),
            }[st]
            prog_txt = "" if st == "done" else f"   [{prog}]"
            self.round_rect(90, y, WIN_W - 90, y + 56, 12, fill="#111c30",
                            outline=lighten(color, -0.55), width=1)
            self.canvas.create_text(104, y + 16, anchor="w", text=f"{title}{prog_txt}", fill=color,
                                    font=("Segoe UI", 10, "bold"))
            self.canvas.create_text(WIN_W - 104, y + 16, anchor="e", text=tag, fill=color,
                                    font=("Segoe UI", 8, "bold"))
            self.canvas.create_text(104, y + 38, anchor="w", width=WIN_W - 240, justify="left",
                                    text=f"{desc}  Giver: {giver}.", fill="#94a3b8", font=("Segoe UI", 9))
            y += 64


    # ---------------- TURN-BASED COMBAT ----------------
    def start_battle(self, enemy_key, scale=1.0):
        self.mode = "battle"
        self.danger = 0
        scale *= DIFFICULTY_FOE[self.difficulty]
        reward = DIFFICULTY_REWARD[self.difficulty]
        if self.cycle:
            scale *= 1.0 + 0.12 * self.cycle
            reward *= 1.0 + 0.10 * self.cycle
        tmpl = ENEMIES[enemy_key]
        hp = max(1, int(round(tmpl["hp"] * scale)))
        self.battle = {
            "key": enemy_key,
            "name": tmpl["name"],
            "file": tmpl["file"],
            "hp": hp,
            "max_hp": hp,
            "atk": max(1, int(round(tmpl["atk"] * scale))),
            "def": max(0, int(round(tmpl["def"] * scale))),
            "exp": int(round(tmpl["exp"] * reward)),
            "gold": int(round(tmpl["gold"] * reward)),
            "color": tmpl["color"],
            "skill_name": tmpl["skill_name"],
            "skill_mult": tmpl["skill_mult"],
            "is_boss": tmpl.get("is_boss", False),
            "shape": tmpl.get("shape", "beast"),
            "evade_turns": 0,
            "guard": False,
            "intent": random.choice(("attack", "skill")),
            "log": f"A wild {tmpl['name']} appears!",
        }
        self.render_battle()

    def clear_battle_widgets(self):
        for w in self.battle_buttons:
            try:
                w.destroy()
            except Exception:
                pass
        self.battle_buttons = []

    def draw_battle_scene(self, scene):
        W, H, HZ = WIN_W, 440, 300
        sky_a, sky_b, ground, accent, accent2 = BATTLE_SCENES.get(scene, BATTLE_SCENES["marsh"])
        rng = random.Random(1000 + len(scene))

        # Sky gradient and ground
        for i in range(14):
            col = mix_color(sky_a, sky_b, i / 13.0)
            self.canvas.create_rectangle(0, i * HZ // 14, W, (i + 1) * HZ // 14 + 2, fill=col, outline=col)
        self.canvas.create_rectangle(0, HZ, W, H, fill=ground, outline=ground)
        self.canvas.create_line(0, HZ, W, HZ, fill=mix_color(ground, "#ffffff", 0.2), width=2)
        if scene == "village":
            self.draw_village_backdrop()
            return
        if scene == "forest":
            self.draw_forest_backdrop()
            return
        if scene == "castle":
            self.draw_castle_backdrop()
            return

        if scene == "marsh":
            self.canvas.create_oval(520, 40, 660, 180, fill="#dbeafe", outline="")
            for i in range(6):
                y = HZ + 16 + i * 20
                self.canvas.create_oval(-80 + i * 40, y, 260 + i * 90, y + 44, fill=accent2, outline="")
            for _ in range(26):
                x = rng.randint(10, W - 10)
                top = rng.randint(HZ - 60, HZ - 10)
                self.canvas.create_line(x, top, x + rng.randint(-6, 6), HZ + 26, fill=accent, width=2)
            for i in range(2):
                y = HZ - 48 + i * 18
                self.canvas.create_rectangle(0, y, W, y + 14,
                                             fill="#cbd5e1", outline="", stipple="gray12")
        elif scene == "sea":
            self.canvas.create_oval(540, 30, 640, 130, fill="#e2e8f0", outline="")
            self.canvas.create_rectangle(0, HZ, W, H, fill=accent2, outline=accent2)
            for i in range(9):
                y = HZ + 10 + i * 15
                self.canvas.create_line(0, y, W, y - 6, fill=mix_color(accent2, "#ffffff", 0.25), width=1)
            self.canvas.create_polygon(95, 126, 330, 60, 330, 196,
                                       fill="#fde68a", outline="", stipple="gray50")
            self.canvas.create_polygon(70, HZ + 40, 122, HZ + 40, 110, 150, 82, 150,
                                       fill=mix_color(ground, "#000000", 0.4), outline="#0b1220")
            self.canvas.create_rectangle(80, 126, 112, 152, fill=accent, outline="#0b1220")
            for _ in range(5):
                x = rng.randint(40, W - 40)
                self.canvas.create_polygon(x - 40, HZ + 20, x, HZ - 26, x + 40, HZ + 20,
                                           fill=mix_color(ground, "#000000", 0.35), outline="")
        elif scene == "ruins":
            for x in (30, 140, 300, 470, 650, 720):
                top = rng.randint(90, 190)
                col = mix_color(accent, ground, rng.uniform(0.1, 0.5))
                self.canvas.create_rectangle(x, top, x + 34, HZ + 30, fill=col,
                                             outline=mix_color(col, "#000000", 0.4), width=2)
                self.canvas.create_polygon(x - 6, top, x + 40, top - 18, x + 40, top,
                                           fill=col, outline=mix_color(col, "#000000", 0.4))
            self.canvas.create_rectangle(250, HZ + 6, 520, HZ + 42,
                                         fill=mix_color(accent, ground, 0.55), outline="")
            for i in range(9):
                x = i * 96
                self.canvas.create_line(x, HZ + 40, x - 40, H, fill=mix_color(ground, "#ffffff", 0.12))
            for _ in range(6):
                x = rng.randint(40, W - 40)
                self.canvas.create_oval(x - 26, HZ + 30, x + 26, HZ + 48,
                                        fill=mix_color(accent, ground, 0.4), outline="")
        elif scene == "tower":
            self.canvas.create_rectangle(0, 0, W, H, fill=sky_a, outline=sky_a)
            self.canvas.create_oval(268, 20, 500, 200, fill=sky_b, outline=accent, width=4)
            self.canvas.create_rectangle(268, 110, 500, 270, fill=sky_b, outline=accent, width=4)
            for _ in range(14):
                x, y = rng.randint(285, 485), rng.randint(50, 240)
                self.canvas.create_oval(x, y, x + 4, y + 4, fill="#e2e8f0", outline="")
            self.canvas.create_rectangle(0, HZ, W, H, fill=ground, outline=ground)
            for x in (150, 620):
                self.canvas.create_rectangle(x, HZ - 76, x + 12, HZ, fill=accent2, outline="")
                self.canvas.create_oval(x - 14, HZ - 112, x + 26, HZ - 64,
                                        fill="#fde68a", outline="", stipple="gray25")
        elif scene == "mine":
            self.canvas.create_rectangle(0, 0, W, H, fill=sky_a, outline=sky_a)
            self.canvas.create_oval(-220, 110, 430, 470, fill=sky_b, outline="")
            for _ in range(9):
                x, y = rng.randint(0, W), rng.randint(180, 420)
                self.canvas.create_oval(x - 50, y - 30, x + 50, y + 30,
                                        fill=mix_color(sky_b, ground, 0.6), outline="")
            beam = mix_color(accent, ground, 0.25)
            self.canvas.create_rectangle(90, 60, 132, HZ + 40, fill=beam, outline=mix_color(beam, "#000000", 0.4), width=2)
            self.canvas.create_rectangle(330, 60, 372, HZ + 40, fill=beam, outline=mix_color(beam, "#000000", 0.4), width=2)
            self.canvas.create_rectangle(66, 36, 396, 82, fill=beam, outline=mix_color(beam, "#000000", 0.4), width=2)
            self.canvas.create_oval(580, 100, 664, 184, fill=accent2, outline="", stipple="gray25")
            self.canvas.create_oval(598, 118, 646, 166, fill=accent2, outline="")
        elif scene == "cave":
            self.canvas.create_rectangle(0, 0, W, H, fill=sky_a, outline=sky_a)
            self.canvas.create_oval(-160, 130, 520, 500, fill=sky_b, outline="")
            for i in range(7):
                x = 60 + i * 110
                top = rng.randint(0, 50)
                self.canvas.create_polygon(x, top, x + 26, 110 + rng.randint(0, 60), x + 52, top,
                                           fill=mix_color(sky_b, "#ffffff", 0.16), outline="")
            for _ in range(6):
                cx, cy = rng.randint(40, W - 40), rng.randint(HZ + 20, H - 20)
                self.canvas.create_polygon(cx, cy - 44, cx + 18, cy, cx, cy + 44, cx - 18, cy,
                                           fill=accent, outline=mix_color(accent, "#ffffff", 0.35))
                self.canvas.create_oval(cx - 32, cy - 32, cx + 32, cy + 32,
                                        fill=accent, outline="", stipple="gray25")
        elif scene == "forge":
            self.canvas.create_rectangle(0, 0, W, H, fill=sky_a, outline=sky_a)
            self.canvas.create_oval(-200, 60, 460, 520, fill=sky_b, outline="")
            self.canvas.create_rectangle(0, HZ - 30, W, H, fill=mix_color(ground, accent, 0.45), outline="")
            for i in range(6):
                x = 104 + i * 108
                y = HZ + 6 + rng.randint(-4, 8)
                self.canvas.create_oval(x - 30, y, x + 30, y + 22, fill=accent2, outline="")
            self.canvas.create_polygon(320, HZ - 4, 440, HZ - 4, 420, HZ + 24, 340, HZ + 24,
                                       fill="#1f2937", outline="#0b1220", width=2)
            self.canvas.create_rectangle(360, HZ + 24, 400, HZ + 70, fill="#1f2937", outline="#0b1220")
            for _ in range(24):
                x, y = rng.randint(280, 480), rng.randint(120, HZ)
                self.canvas.create_oval(x, y, x + 4, y + 4, fill=accent, outline="")
        elif scene == "shrine":
            for x in (40, 150, 620, 712, 760):
                self.canvas.create_oval(x - 64, HZ - 152, x + 64, HZ + 12,
                                        fill=mix_color(ground, "#000000", 0.35), outline="")
            self.canvas.create_rectangle(300, 92, 332, HZ + 30, fill="#7f1d1d", outline="#450a0a", width=2)
            self.canvas.create_rectangle(432, 92, 464, HZ + 30, fill="#7f1d1d", outline="#450a0a", width=2)
            self.canvas.create_rectangle(268, 68, 496, 96, fill="#991b1b", outline="#450a0a", width=2)
            self.canvas.create_rectangle(288, 120, 476, 142, fill="#991b1b", outline="#450a0a", width=2)
            for _ in range(20):
                x, y = rng.randint(0, W), rng.randint(HZ - 190, H - 10)
                self.canvas.create_oval(x, y, x + 5, y + 5, fill=accent, outline="")
        elif scene == "graveyard":
            self.canvas.create_oval(556, 26, 676, 146, fill="#e2e8f0", outline="")
            for i in range(7):
                x = 40 + i * 106 + rng.randint(-16, 16)
                h = rng.randint(40, 80)
                stone = mix_color(accent, ground, 0.35)
                self.canvas.create_rectangle(x, HZ - h, x + 44, HZ + 24, fill=stone,
                                             outline=mix_color(stone, "#000000", 0.45), width=2)
                self.canvas.create_oval(x, HZ - h - 22, x + 44, HZ - h + 22, fill=stone,
                                        outline=mix_color(stone, "#000000", 0.45), width=2)
            self.canvas.create_line(690, HZ + 20, 710, HZ - 120, fill="#1f2937", width=6)
            self.canvas.create_line(710, HZ - 120, 660, HZ - 170, fill="#1f2937", width=4)
            self.canvas.create_line(710, HZ - 120, 758, HZ - 162, fill="#1f2937", width=4)
            for i in range(3):
                y = HZ - 16 + i * 22
                self.canvas.create_rectangle(0, y, W, y + 10,
                                             fill="#cbd5e1", outline="", stipple="gray12")
        elif scene == "catacombs":
            self.canvas.create_rectangle(0, 0, W, H, fill=sky_a, outline=sky_a)
            for x in (40, 180, 320, 460, 600, 720):
                self.canvas.create_rectangle(x, 30, x + 40, HZ + 60,
                                             fill=mix_color(sky_b, ground, 0.45), outline="")
            for i in range(4):
                inset = i * 38
                self.canvas.create_rectangle(120 + inset, 60 + inset // 2, W - 120 - inset, HZ + 60,
                                             fill="", outline=mix_color(sky_b, accent, 0.35), width=3)
            for x in (180, 590):
                self.canvas.create_rectangle(x, 150, x + 10, 200, fill="#78350f", outline="")
                self.canvas.create_oval(x - 12, 112, x + 22, 156, fill=accent, outline="")
            for _ in range(14):
                x, y = rng.randint(20, W - 20), rng.randint(HZ + 20, H - 10)
                self.canvas.create_line(x, y, x + rng.randint(10, 26), y + rng.randint(-8, 8),
                                        fill="#e2e8f0", width=2)

    def draw_village_backdrop(self):
        W, HZ = WIN_W, 300
        rng = random.Random(31)
        for i, x in enumerate((10, 138, 266, 394, 522, 650)):
            h = 72 + (i % 3) * 22
            self.canvas.create_rectangle(x, HZ - h, x + 104, HZ + 6, fill="#e3d0b0",
                                         outline="#7d6547", width=2)
            self.canvas.create_polygon(x - 8, HZ - h, x + 52, HZ - h - 38, x + 112, HZ - h,
                                       fill="#b7473f", outline="#5b1717", width=2)
            for w in range(2):
                wx = x + 16 + w * 50
                self.canvas.create_rectangle(wx, HZ - h + 24, wx + 24, HZ - h + 50,
                                             fill="#ffe9a8", outline="#7d6547", width=2)
                self.canvas.create_line(wx + 12, HZ - h + 24, wx + 12, HZ - h + 50, fill="#7d6547")
            self.canvas.create_rectangle(x + 42, HZ - 30, x + 64, HZ + 6, fill="#7a4a26",
                                         outline="#4d321c", width=2)
        self.canvas.create_rectangle(0, HZ + 26, W, HZ + 86, fill="#cbb58f", outline="")
        self.canvas.create_line(0, HZ + 27, W, HZ + 27, fill="#ddcaa7", width=2)
        self.canvas.create_line(0, HZ + 85, W, HZ + 85, fill="#b39d78", width=2)
        for _ in range(18):
            x = rng.randint(16, W - 16)
            y = rng.choice((HZ + 12, HZ + 100, HZ + 116))
            self.canvas.create_line(x, y + 8, x + 5, y, fill="#2f6b3f", width=2)

    def draw_forest_backdrop(self):
        W, HZ = WIN_W, 300
        rng = random.Random(47)
        for i in range(6):
            x = 20 + i * 126 + rng.randint(-10, 10)
            h = 150 + rng.randint(0, 60)
            self.canvas.create_rectangle(x + 28, HZ - h + 34, x + 48, HZ + 28, fill="#4a2f16",
                                         outline="#2b1a0c", width=2)
            for r, col in ((64, "#1d5a33"), (50, "#2f8f4f"), (34, "#54b96f")):
                self.canvas.create_oval(x - r + 38, HZ - h - r, x + r + 38, HZ - h + r,
                                        fill=col, outline="#123322", width=2)
        for _ in range(26):
            x = rng.randint(0, W)
            self.canvas.create_line(x, HZ + 60, x + 6, HZ + 30, fill="#4fb36a", width=2)

    def draw_castle_backdrop(self):
        HZ = 300
        for x in (24, 684):
            self.canvas.create_rectangle(x, HZ - 210, x + 44, HZ + 40, fill="#6b4450",
                                         outline="#2a0f18", width=3)
        self.canvas.create_rectangle(272, HZ - 214, 496, HZ + 24, fill="#4a1f27",
                                     outline="#8a5560", width=3)
        self.canvas.create_polygon(272, HZ - 214, 384, HZ - 268, 496, HZ - 214,
                                   fill="#6b4450", outline="#2a0f18", width=3)
        for bx in (244, 500):
            self.canvas.create_polygon(bx, 52, bx + 48, 52, bx + 48, 176, bx + 24, 200, bx, 176,
                                       fill="#b91c1c", outline="#450a0a", width=2)
            self.canvas.create_polygon(bx + 24, 100, bx + 34, 122, bx + 24, 144, bx + 14, 122,
                                       fill="#fbbf24", outline="")
        for tx in (250, 500):
            self.canvas.create_oval(tx - 30, 200, tx + 30, 258, fill="#f59e0b", outline="", stipple="gray50")
            self.canvas.create_oval(tx - 13, 214, tx + 13, 242, fill="#fde68a", outline="")
        for i in range(7):
            x = 40 + i * 116
            self.canvas.create_line(x, HZ + 4, x, HZ + 96, fill="#8a5560", width=3)

    def render_battle(self):
        self.clear_battle_widgets()
        self.canvas.delete("all")

        mdata = MAPS[self.current_map]
        scene = mdata.get("scene") or DEFAULT_MAP_SCENES.get(self.current_map, "field")
        self.draw_battle_scene(scene)
        self.draw_vignette(0, 0, WIN_W, 440)

        b = self.battle
        cx, cy = WIN_W // 2, 232
        body = b["color"]
        dark = lighten(body, -0.45)
        self.canvas.create_oval(cx - 112, 296, cx + 112, 342, fill="#020617", outline="", stipple="gray50")
        for radius, ring in ((132, 0.55), (112, 0.4)):
            self.canvas.create_oval(cx - radius, cy - radius, cx + radius, cy + radius,
                                    fill="", outline=mix_color(body, "#020617", ring), width=2)
        shape = b.get("shape", "beast")
        # horns and ears, for the beasts, knights, brutes and the dragon
        if shape in ("beast", "knight", "brute", "dragon"):
            self.canvas.create_polygon(cx - 58, cy - 58, cx - 104, cy - 128, cx - 24, cy - 76,
                                       fill=lighten(body, -0.25), outline=dark, width=2)
            self.canvas.create_polygon(cx + 24, cy - 76, cx + 104, cy - 128, cx + 58, cy - 58,
                                       fill=lighten(body, -0.25), outline=dark, width=2)
            self.canvas.create_polygon(cx - 20, cy - 82, cx, cy - 138, cx + 20, cy - 82,
                                       fill=lighten(body, -0.12), outline=dark, width=2)
        # body
        self.canvas.create_oval(cx - 78, cy - 84, cx + 78, cy + 72, fill=body, outline=dark, width=3)
        self.canvas.create_oval(cx - 52, cy - 68, cx - 14, cy - 30,
                                fill=lighten(body, 0.3), outline="")
        # eyes
        self.canvas.create_oval(cx - 42, cy - 42, cx - 12, cy - 12, fill="#fef08a", outline="#b45309", width=2)
        self.canvas.create_oval(cx + 12, cy - 42, cx + 42, cy - 12, fill="#fef08a", outline="#b45309", width=2)
        self.canvas.create_oval(cx - 32, cy - 32, cx - 22, cy - 22, fill="#0b1220", outline="")
        self.canvas.create_oval(cx + 22, cy - 32, cx + 32, cy - 22, fill="#0b1220", outline="")
        # mouth and teeth
        self.canvas.create_polygon(cx - 34, cy + 14, cx + 34, cy + 14, cx + 20, cy + 46,
                                   cx - 20, cy + 46, fill="#3b0a0a", outline="#0b1220", width=2)
        for i in (-24, -12, 0, 12, 24):
            self.canvas.create_polygon(cx + i - 6, cy + 16, cx + i + 6, cy + 16,
                                       cx + i, cy + 30, fill="#f8fafc", outline="")
        if shape == "wing":
            for side in (-1, 1):
                self.canvas.create_polygon(
                    cx + side * 64, cy - 46, cx + side * 168, cy - 96,
                    cx + side * 150, cy + 26, cx + side * 74, cy + 40,
                    fill=lighten(body, 0.12), outline=dark, width=2)
                for i in range(3):
                    self.canvas.create_line(cx + side * 74, cy - 10 + i * 16,
                                            cx + side * 150, cy - 60 + i * 30,
                                            fill=lighten(body, -0.2), width=1)
        elif shape == "knight":
            self.canvas.create_rectangle(cx - 66, cy - 78, cx + 66, cy - 30,
                                         fill=lighten(body, -0.35), outline=dark, width=2)
            self.canvas.create_rectangle(cx - 44, cy - 62, cx + 44, cy - 44,
                                         fill="#0b1220", outline=dark, width=1)
            self.canvas.create_polygon(cx - 8, cy - 96, cx, cy - 62, cx + 8, cy - 96,
                                       fill="#fbbf24", outline=dark, width=1)
        elif shape == "slime":
            self.canvas.create_oval(cx - 118, cy + 18, cx + 118, cy + 92,
                                    fill=lighten(body, 0.05), outline=dark, width=3)
            for dx in (-70, 0, 70):
                self.canvas.create_oval(cx + dx - 14, cy + 74, cx + dx + 14, cy + 106,
                                        fill=lighten(body, 0.05), outline=dark, width=2)
        elif shape == "wisp":
            for i, w in enumerate((70, 54, 38)):
                self.canvas.create_oval(cx - w, cy + 46 + i * 34, cx + w, cy + 84 + i * 34,
                                        fill=mix_color(body, "#020617", 0.25 + i * 0.2),
                                        outline="")
            for dx in (-96, 96):
                self.canvas.create_oval(cx + dx - 9, cy + 6, cx + dx + 9, cy + 24,
                                        fill=lighten(body, 0.3), outline="")
        elif shape == "brute":
            self.canvas.create_rectangle(cx - 132, cy - 44, cx - 70, cy + 34,
                                         fill=lighten(body, -0.1), outline=dark, width=2)
            self.canvas.create_rectangle(cx + 70, cy - 44, cx + 132, cy + 34,
                                         fill=lighten(body, -0.1), outline=dark, width=2)
            for side in (-1, 1):
                self.canvas.create_oval(cx + side * 100 - 22, cy - 60, cx + side * 100 + 22, cy - 24,
                                        fill=lighten(body, 0.2), outline=dark, width=1)
        elif shape == "dragon":
            self.canvas.create_polygon(cx - 150, cy - 20, cx - 60, cy - 92, cx - 40, cy + 30,
                                       fill=lighten(body, -0.15), outline=dark, width=2)
            self.canvas.create_polygon(cx + 40, cy - 92, cx + 150, cy - 20, cx + 40, cy + 30,
                                       fill=lighten(body, -0.15), outline=dark, width=2)

        self.round_rect(cx - 130, 346, cx + 130, 382, 15, fill="#080f1c", outline=dark, width=2)
        self.canvas.create_text(cx, 364, text=b["name"], fill="#f8fafc",
                                font=("Georgia", 13, "bold"))

        # Enemy Status Box
        self.panel(WIN_W // 2 - 176, 12, WIN_W // 2 + 176, 96, fill="#0b1220", outline="#b91c1c",
                   radius=14, width=2)
        self.canvas.create_text(WIN_W // 2, 28, text=b["name"], fill="#fca5a5",
                                font=("Georgia", 12, "bold"))
        self.draw_bar(WIN_W // 2 - 146, 42, 292, 12, b["hp"] / b["max_hp"], "#ef4444")
        self.canvas.create_text(WIN_W // 2, 63, text=f"{max(0, b['hp'])} / {b['max_hp']}",
                                fill="#fecaca", font=("Consolas", 8, "bold"))
        if b.get("intent") == "skill":
            self.canvas.create_text(WIN_W // 2, 83, text=f"Next: {b['skill_name']}  (heavy blow)",
                                    fill="#f87171", font=("Segoe UI", 9, "bold"))
        else:
            self.canvas.create_text(WIN_W // 2, 83, text="Next: plain attack",
                                    fill="#94a3b8", font=("Segoe UI", 9))
        if b.get("phase2"):
            self.round_rect(WIN_W // 2 + 120, 20, WIN_W // 2 + 168, 38, 8,
                            fill="#7f1d1d", outline="#fca5a5", width=1)
            self.canvas.create_text(WIN_W // 2 + 144, 29, text="PHASE II", fill="#fecaca",
                                    font=("Segoe UI", 7, "bold"))

        if b.get("hit_you"):
            self.canvas.create_text(30, 424, anchor="w", text=f"You dealt {b['hit_you']}",
                                    fill="#fbbf24", font=("Consolas", 11, "bold"))
        if b.get("hit_me"):
            self.canvas.create_text(WIN_W - 30, 424, anchor="e", text=f"You took {b['hit_me']}",
                                    fill="#f87171", font=("Consolas", 11, "bold"))

        # Battle Log Box
        self.canvas.create_rectangle(0, 440, WIN_W, 535, fill="#080f1c", outline="")
        self.canvas.create_rectangle(0, 440, 5, 535, fill="#f59e0b", outline="")
        self.canvas.create_text(
            26, 488, anchor="w",
            text=b["log"], fill="#f1f5f9", font=("Segoe UI", 11), width=WIN_W - 52
        )

        # Bottom Player Panel & Action Buttons
        for i in range(19):
            col = mix_color("#0a1120", "#1b2740", i / 18)
            self.canvas.create_rectangle(0, 535 + i * 10, WIN_W, 546 + i * 10, fill=col, outline=col)
        self.canvas.create_rectangle(0, 535, WIN_W, 537, fill="#b45309", outline="")
        p = self.player
        evade_tag = f"  [Smoke Evasion: {b['evade_turns']}t]" if b["evade_turns"] > 0 else ""
        if b.get("guard"):
            evade_tag += "  [Guarding]"
        self.canvas.create_text(
            24, 552, anchor="w",
            text=f"{p['name']} (Lv.{p['level']})   HP: {p['hp']}/{p['max_hp']}   MP: {p['mp']}/{p['max_mp']}{evade_tag}",
            fill="#fbbf24", font=("Consolas", 11, "bold")
        )
        self.draw_bar(24, 566, 150, 10, p["hp"] / p["max_hp"], "#ef4444")
        self.draw_bar(190, 566, 150, 10, p["mp"] / p["max_mp"], "#3b82f6")

        actions = [
            ("[1] Dagger Strike", "#dc2626", "attack"),
            ("[2] Guard (+8 MP)", "#0f766e", "guard"),
            ("[3] Shadowstep (8 MP)", "#7c3aed", "shadowstep"),
            ("[4] Smoke Bomb (6 MP)", "#0284c7", "smoke"),
            (f"[5] Potion ({p['potions']})", "#059669", "potion"),
            ("[6] Escape", "#475569", "flee"),
        ]
        for idx, (label, bg, act) in enumerate(actions):
            btn = tk.Button(
                self.root, text=label, bg=bg, fg="white",
                activebackground="#334155", activeforeground="white",
                font=("Segoe UI", 9, "bold"), relief="raised", bd=2,
                command=(lambda a=act: self.player_battle_action(a))
            )
            btn.place(x=24 + (idx % 3) * 240, y=584 + (idx // 3) * 50, width=228, height=42)
            self.battle_buttons.append(btn)

    def player_battle_action(self, action):
        if self.mode != "battle" or not self.battle:
            return
        b = self.battle
        p = self.player
        msgs = []
        b["hit_you"] = 0
        b["hit_me"] = 0

        lore_rain = 0.92 if self.weather_here() == "rain" else 1.0
        lore_mist = 0.10 if self.weather_here() == "mist" else 0.0
        if action == "attack":
            crit = random.random() < (p["crit"] + self.lore_knives() + lore_mist)
            raw = max(4, self.total_atk - b["def"] // 2 + random.randint(-2, 3))
            dmg = int(raw * 1.75) if crit else raw
            dmg = max(1, int(dmg * lore_rain))
            b["hp"] -= dmg
            b["hit_you"] = dmg
            msgs.append(f"Nanni slashes {b['name']} for {dmg} damage!" + (" CRITICAL HIT!" if crit else ""))

        elif action == "shadowstep":
            cost = 6 if self.path == "blade" else 8
            if self.weather_here() == "ash":
                cost += 1
            if p["mp"] < cost:
                b["log"] = f"Not enough MP for Shadowstep (requires {cost} MP)!"
                self.render_battle()
                return
            p["mp"] -= cost
            total_dmg = 0
            for _ in range(2):
                crit = random.random() < (p["crit"] + 0.15)
                raw = max(3, int(self.total_atk * 0.85) - b["def"] // 3 + random.randint(-1, 2))
                total_dmg += int(raw * 1.6) if crit else raw
            total_dmg = max(2, int(total_dmg * lore_rain))
            b["hp"] -= total_dmg
            b["hit_you"] = total_dmg
            msgs.append(f"Nanni vanishes in a blur — Shadowstep strikes twice for {total_dmg} total damage!")

        elif action == "smoke":
            cost = 4 if self.path == "shadow" else 6
            if self.weather_here() == "ash":
                cost += 1
            if p["mp"] < cost:
                b["log"] = f"Not enough MP for Smoke Bomb (requires {cost} MP)!"
                self.render_battle()
                return
            p["mp"] -= cost
            b["evade_turns"] = 3 if self.path == "shadow" else 2
            msgs.append("Nanni tosses a Smoke Bomb! Evasion sharply increased for 2 turns.")

        elif action == "guard":
            b["guard"] = True
            gain = min(8, p["max_mp"] - p["mp"])
            p["mp"] += gain
            extra = f" (+{gain} MP)" if gain else " (MP already full)"
            if self.path == "trickery":
                heal = min(6, p["max_hp"] - p["hp"])
                if heal:
                    p["hp"] += heal
                    extra += f" (+{heal} HP)"
            msgs.append(f"Nanni braces behind the dagger, and the next blow is blunted.{extra}")

        elif action == "potion":
            if p["potions"] <= 0:
                b["log"] = "You have no Crimson Potions left!"
                self.render_battle()
                return
            p["potions"] -= 1
            base_heal = (75 if self.path == "trickery" else 55) + self.lore_herbs()
            heal = min(p["max_hp"] - p["hp"], base_heal)
            p["hp"] += heal
            msgs.append(f"Nanni drinks a Crimson Potion and recovers {heal} HP!")

        elif action == "flee":
            if b["is_boss"]:
                b["log"] = "There is no escaping Ignis, the Ancient Dragon!"
                self.render_battle()
                return
            if random.random() < 0.65:
                self.render_map()
                self.start_dialogue([("Nanni", ("Actor1.png", 2), "Slipped back into the shadows and escaped!")])
                return
            else:
                msgs.append("Nanni tried to slip away, but the enemy blocked the path!")

        if 0 < b["hp"] <= b["max_hp"] * 0.5 and not b.get("phase2") and b.get("is_boss"):
            b["phase2"] = True
            b["atk"] = int(b["atk"] * 1.25)
            b["skill_mult"] += 0.15
            msgs.append(f"{b['name']} changes its stance - the blows come faster and heavier!")

        # Check enemy defeat
        if b["hp"] <= 0:
            self.win_battle(msgs)
            return

        # Enemy turn, using the move announced last round
        if b["evade_turns"] > 0 and random.random() < 0.70:
            msgs.append(f"{b['name']} swings wildly through the smoke — Nanni dodges cleanly!")
        else:
            use_skill = b.get("intent") == "skill"
            raw_edmg = max(3, b["atk"] - self.total_def // 2 + random.randint(-2, 3))
            raw_edmg = max(2, int(raw_edmg * lore_rain))
            if use_skill:
                edmg = int(raw_edmg * b["skill_mult"])
            else:
                edmg = raw_edmg
            if b.get("guard"):
                edmg = max(1, int(edmg * 0.35))
                msgs.append(f"Nanni guards — {b['name']}'s blow is cut to {edmg} damage!")
                b["guard"] = False
            elif use_skill:
                msgs.append(f"{b['name']} unleashes {b['skill_name']} for {edmg} damage!")
            else:
                msgs.append(f"{b['name']} attacks Nanni for {edmg} damage!")
            edmg = max(1, int(edmg * (1.0 - self.lore_beasts())))
            b["hit_me"] = edmg
            p["hp"] -= edmg

        b["guard"] = False
        if b["evade_turns"] > 0:
            b["evade_turns"] -= 1
        b["intent"] = "skill" if random.random() < 0.35 else "attack"

        if p["hp"] <= 0:
            p["hp"] = p["max_hp"]
            p["mp"] = p["max_mp"]
            self.current_map = "village"
            p["x"], p["y"] = 7, 6
            self.render_map()
            self.start_dialogue([
                ("Elder Rowan", ("People1.png", 0), "You took a heavy beating out there, Nanni! We carried you back to Oakhaven and tended your wounds.")
            ])
            return

        b["log"] = " ".join(msgs)
        self.render_battle()

    def win_battle(self, msgs):
        b = self.battle
        p = self.player
        self.kills[b["key"]] = self.kills.get(b["key"], 0) + 1
        if b.get("rematch"):
            self.rematch_wins += 1
        pick = self.bounty_pick
        if pick:
            rows = self.bounties_for(pick["town"])
            job = rows[pick["i"]]
            if job["foe"] == b["key"] and job["got"] < job["need"]:
                job["got"] += 1
                msgs.append(f"Bounty: {job['got']}/{job['need']} cleared.")
                if job["got"] >= job["need"]:
                    msgs.append(f"Return to {MAPS[pick['town']]['name']} and claim your pay.")
        self.check_main_progress()
        p["gold"] += b["gold"]
        mat = SHAPE_MAT.get(b.get("shape", ""), "hide")
        if random.random() < 0.45:
            self.mats[mat] = self.mats.get(mat, 0) + 1
        level_lines = self.gain_exp(b["exp"])
        summary = " ".join(msgs) + f" Defeated {b['name']}! (+{b['exp']} EXP, +{b['gold']} G)"
        for line in level_lines:
            summary += " " + line[2]

        # Quest objective updates from this kill
        for qid, qd in QUESTS.items():
            if qd["kind"] == "kill" and qd["target"] == b["key"] and self.quest_state(qid) == "active":
                if self.kills[b["key"]] == qd["goal"]:
                    summary += f" Quest ready: return to {qd['giver']} to claim your reward."


        if b["key"] in BOSS_BY_KEY and b["key"] not in self.trophies:
            boss = BOSS_BY_KEY[b["key"]]
            bonus = boss["trophy"][1]
            self.trophies.add(b["key"])
            p["base_atk"] += bonus.get("atk", 0)
            p["base_def"] += bonus.get("def", 0)
            p["max_hp"] += bonus.get("hp", 0)
            p["max_mp"] += bonus.get("mp", 0)
            p["crit"] = min(0.60, p["crit"] + bonus.get("crit", 0.0))
            p["hp"] = p["max_hp"]
            p["mp"] = p["max_mp"]
            summary += (f" Trophy taken: {boss['trophy'][0]} ({trophy_bonus_text(bonus)})."
                        f" Trophies {len(self.trophies)}/{len(REGION_BOSSES)}.")

        if b["key"] == "ignis":
            self.flags["boss_defeated"] = True
            self.main_chapter = 0
            self.main_step = 0
            self.main_base = 0
            self.main_done = False
            self.start_main_step()
            self.check_main_progress()
            self.start_dialogue([
                ("Ignis", ("Dragon.png", 0), "You cut the flame out of me, rogue. The peaks are yours. I am only ash now."),
                ("Narrator", None, "Ignis falls. The Ember Realm is free, and the eastern roads open."),
                ("Elder Rowan", ("People1.png", 0), "Nanni! The sky over Oakhaven turned gold. Everyone is safe, thanks to you."),
                ("Elder Rowan", ("People1.png", 0), "But the far lands are still wild. The old roads east are open now. Go and see them."),
                ("Quest Log", None, "New chapters open: The Ember Road and three more. The game goes on."),
                ("System", None, summary),
            ])
            return

        self.start_dialogue([("Victory", None, summary)])

    # ---------------- SAVE & LOAD ----------------
    SAVE_SLOTS = 3

    def play_time(self):
        return self.play_seconds + (time.time() - self.play_clock)

    def save_path(self, slot=1):
        return os.path.join(BASE_DIR, f"savegame_{slot}.json")

    def collect_save_data(self):
        map_state = {}
        for mid, m in MAPS.items():
            chests = [c["id"] for c in m["chests"] if c["opened"]]
            switches = [s["id"] for s in m["switches"] if s["active"]]
            pickups = [pk["id"] for pk in m.get("pickups", []) if pk.get("taken")]
            if chests or switches or pickups:
                map_state[mid] = {"chests": chests, "switches": switches, "pickups": pickups}
        return {
            "version": 1,
            "player": dict(self.player),
            "flags": dict(self.flags),
            "quests": {qid: {"state": q["state"]} for qid, q in self.quests.items()},
            "exp_quests": {qid: {"state": q["state"], "base": q["base"]}
                           for qid, q in self.exp_quests.items()},
            "items": dict(self.items),
            "kills": dict(self.kills),
            "trophies": sorted(self.trophies),
            "difficulty": self.difficulty,
            "pending_levels": self.pending_levels,
            "stash": list(self.stash),
            "seen_regions": sorted(self.seen_regions),
            "books_read": sorted(self.books_read),
            "books_returned": sorted(self.books_returned),
            "path": self.path,
            "forged": dict(self.forged),
            "rep": dict(self.rep),
            "bounties": {mid: [dict(b) for b in rows] for mid, rows in self.bounties.items()},
            "bounty_pick": self.bounty_pick,
            "bounty_wins": dict(self.bounty_wins),
            "rematch_wins": self.rematch_wins,
            "cycle": self.cycle,
            "day_phase": self.day_phase,
            "steps_day": self.steps_day,
            "last_event_map": self.last_event_map,
            "mats": dict(self.mats),
            "room_owned": self.room_owned,
            "bed_phase": self.bed_phase,
            "deeds_paid": sorted(self.deeds_paid),
            "visited": sorted(self.visited),
            "talked": sorted(self.talked),
            "main_chapter": self.main_chapter,
            "main_step": self.main_step,
            "main_base": self.main_base,
            "main_done": self.main_done,
            "encounter_cooldown": self.encounter_cooldown,
            "current_map": self.current_map,
            "map_name": MAPS[self.current_map]["name"],
            "side_done": self.side_quests_done(),
            "maps_seen": len(self.visited),
            "play_seconds": round(self.play_time(), 1),
            "saved_at": time.strftime("%Y-%m-%d %H:%M"),
            "maps": map_state,
        }

    def save_game(self, slot=1, quiet=False):
        try:
            data = self.collect_save_data()
            with open(self.save_path(slot), "w", encoding="utf-8") as f:
                json.dump(data, f, indent=1)
            # keep counting from now, without counting the same seconds twice
            self.play_seconds = float(data.get("play_seconds", 0.0))
            self.play_clock = time.time()
        except Exception as exc:
            self.notice = f"Save failed: {exc}"
            return False
        if quiet:
            return True
        self.notice = (f"Saved to slot {slot}. {self.player['name']} Lv.{self.player['level']}, "
                       f"{self.player['gold']} G, {self.side_quests_done()}/{self.side_quest_total()} side quests.")
        return True

    def load_game(self, slot=1):
        path = self.save_path(slot)
        if not os.path.exists(path):
            self.notice = f"Slot {slot} is empty."
            self.render_map()
            return False
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            self.apply_save_data(data)
        except Exception as exc:
            self.notice = f"Load failed: {exc}"
            self.render_map()
            return False
        self.notice = f"Loaded slot {slot}. Welcome back, {self.player['name']} Lv.{self.player['level']}."
        self.battle = None
        self.clear_battle_widgets()
        self.render_map()
        return True

    def apply_save_data(self, data):
        p = self.player
        for key, value in data.get("player", {}).items():
            if key in p:
                p[key] = value
        for key, value in data.get("flags", {}).items():
            if key in self.flags:
                self.flags[key] = bool(value)
        for qid, st in data.get("quests", {}).items():
            if qid in self.quests:
                self.quests[qid]["state"] = st.get("state", "locked")
        for qid, st in data.get("exp_quests", {}).items():
            if qid in self.exp_quests:
                self.exp_quests[qid]["state"] = st.get("state", "locked")
                self.exp_quests[qid]["base"] = int(st.get("base", 0))
        saved_items = data.get("items", {})
        for key in self.items:
            self.items[key] = int(saved_items.get(key, self.items[key]))
        self.kills = {str(k): int(v) for k, v in data.get("kills", {}).items()}
        self.trophies = set(data.get("trophies", []))
        self.difficulty = max(0, min(2, int(data.get("difficulty", 1))))
        self.pending_levels = int(data.get("pending_levels", 0))
        self.stash = [dict(item) for item in data.get("stash", [])]
        self.seen_regions = set(data.get("seen_regions", []))
        self.books_read = set(data.get("books_read", []))
        self.books_returned = set(data.get("books_returned", []))
        self.path = data.get("path", "")
        self.forged = {"atk": int(data.get("forged", {}).get("atk", 0)),
                       "def": int(data.get("forged", {}).get("def", 0))}
        self.rep = {str(k): int(v) for k, v in data.get("rep", {}).items()}
        self.bounties = {str(mid): [dict(b) for b in rows]
                         for mid, rows in data.get("bounties", {}).items()}
        self.bounty_pick = data.get("bounty_pick")
        self.bounty_wins = {str(k): int(v) for k, v in data.get("bounty_wins", {}).items()}
        self.rematch_wins = int(data.get("rematch_wins", 0))
        self.cycle = int(data.get("cycle", 0))
        self.day_phase = int(data.get("day_phase", 0))
        self.steps_day = int(data.get("steps_day", 0))
        self.last_event_map = data.get("last_event_map")
        self.mats = {str(k): int(v) for k, v in data.get("mats", {}).items()}
        self.room_owned = bool(data.get("room_owned", False))
        self.bed_phase = int(data.get("bed_phase", -1))
        self.deeds_paid = set(data.get("deeds_paid", []))
        self.visited = set(data.get("visited", ["village"]))
        self.talked = set(data.get("talked", []))
        self.main_chapter = int(data.get("main_chapter", 0))
        self.main_step = int(data.get("main_step", 0))
        self.main_base = int(data.get("main_base", 0))
        self.main_done = bool(data.get("main_done", False))
        self.encounter_cooldown = int(data.get("encounter_cooldown", 0))
        self.danger = 0
        self.play_seconds = float(data.get("play_seconds", 0.0))
        self.play_clock = time.time()
        self.reset_merchants()
        self.steps_since_merchant = 0

        for m in MAPS.values():
            for ch in m["chests"]:
                ch["opened"] = False
            for sw in m["switches"]:
                sw["active"] = False
            for pk in m.get("pickups", []):
                pk["taken"] = False
        for mid, st in data.get("maps", {}).items():
            m = MAPS.get(mid)
            if not m:
                continue
            for ch in m["chests"]:
                if ch["id"] in st.get("chests", []):
                    ch["opened"] = True
            for sw in m["switches"]:
                if sw["id"] in st.get("switches", []):
                    sw["active"] = True
            for pk in m.get("pickups", []):
                if pk["id"] in st.get("pickups", []):
                    pk["taken"] = True
        if self.flags["gate_open"]:
            MAPS["castle"]["grid"][7] = "WSSSSSSCCSSSSSSW"

        mid = data.get("current_map", "village")
        if mid not in MAPS:
            mid = "village"
        self.current_map = mid
        mdata = MAPS[mid]
        if not (0 <= p["x"] < MAP_COLS and 0 <= p["y"] < MAP_ROWS) or \
                mdata["grid"][p["y"]][p["x"]] in ("T", "H", "W", "b", "t", "s", "h"):
            p["x"], p["y"] = 1, 1
            for y in range(MAP_ROWS):
                for x in range(MAP_COLS):
                    if mdata["grid"][y][x] not in ("T", "H", "W", "b", "t", "s", "h"):
                        p["x"], p["y"] = x, y
                        break
                else:
                    continue
                break

    # ---------------- AUTOSAVE, ASSIST, LEVELS, OLD GEAR ----------------
    def maybe_autosave(self):
        """Keep one rolling save so a crash costs at most a few minutes."""
        if self.mode not in ("map", "dialogue", "shop", "inventory", "questlog", "help"):
            return
        now = time.time()
        moved = self.current_map != self.last_autosave_map
        if not (moved or now - self.autosave_clock > 300):
            return
        self.last_autosave_map = self.current_map
        self.autosave_clock = now
        keep = self.notice
        self.save_game(4, quiet=True)
        self.notice = keep

    def after_map_hooks(self):
        self.maybe_autosave()
        if (self.pending_levels > 0 and not self._level_open
                and not getattr(self, "_in_dialogue", False)):
            self.open_levelup()
            return
        if (self.player["level"] >= 5 and not self.path and not self._path_open
                and self.mode == "map"):
            self._path_open = True
            self.pick_sel = 0
            self.open_path()

    def maybe_road_event(self):
        """A small scene when you walk onto a wild map. Only after a real step."""
        if self.mode != "map" or self._event_open:
            return
        if MAPS[self.current_map]["encounter_rate"] <= 0:
            return
        if self.current_map == self.last_event_map:
            return
        self.last_event_map = self.current_map
        if random.random() < 0.16:
            self._event_open = True
            self.open_road_event()

    def set_gear(self, kind, name, value):
        """Put on new gear and keep the old piece for the smith to buy back."""
        p = self.player
        if kind == "weapon":
            if p["weapon"] and p["weapon"] != name:
                self.stash.append({"kind": "weapon", "name": p["weapon"],
                                   "value": max(20, int(p["weapon_atk"] * 8))})
            p["weapon"] = name
            p["weapon_atk"] = value
        else:
            if p["armor"] and p["armor"] != name:
                self.stash.append({"kind": "armor", "name": p["armor"],
                                   "value": max(20, int(p["armor_def"] * 8))})
            p["armor"] = name
            p["armor_def"] = value

    def stash_value(self):
        return sum(item["value"] for item in self.stash)

    def sell_stash(self):
        npc = self.shop_npc
        if not self.stash:
            self.shop_msg = "You carry no spare gear."
        else:
            total = self.stash_value()
            count = len(self.stash)
            self.stash = []
            self.player["gold"] += total
            self.shop_msg = f"Sold {count} old piece{'s' if count > 1 else ''} for {total} G."
        self.open_shop(npc)

    def open_levelup(self):
        self._level_open = True
        self.render_map()
        self.mode = "levelup"
        p = self.player
        self.panel(120, 120, WIN_W - 120, VIEW_H - 90, fill="#0b1424", outline="#f59e0b",
                   radius=18, width=3)
        self.canvas.create_text(WIN_W // 2, 158, text=f"LEVEL {p['level']}",
                                fill="#fbbf24", font=("Georgia", 18, "bold"))
        left = f"   ({self.pending_levels} boons to pick)" if self.pending_levels > 1 else ""
        self.canvas.create_text(WIN_W // 2, 184, text=f"Choose one boon.{left}",
                                fill="#cbd5e1", font=("Segoe UI", 10))
        rows = [("1", "Steel", "+5 ATK", "#f87171"), ("2", "Guard", "+3 DEF", "#38bdf8"),
                ("3", "Vitality", "+18 max HP", "#34d399"), ("4", "Focus", "+8 max MP", "#818cf8")]
        y = 208
        for key, label, gain, col in rows:
            self.round_rect(180, y, WIN_W - 180, y + 52, 12, fill="#16233a", outline=col, width=2)
            self.canvas.create_text(206, y + 26, anchor="w", text=f"[{key}]  {label}",
                                    fill="#f8fafc", font=("Segoe UI", 11, "bold"))
            self.canvas.create_text(WIN_W - 206, y + 26, anchor="e", text=gain,
                                    fill=col, font=("Segoe UI", 11, "bold"))
            y += 60
        self.canvas.create_text(WIN_W // 2, VIEW_H - 118, text="[1]-[4] pick a boon",
                                fill="#94a3b8", font=("Segoe UI", 9, "italic"))
        self._level_open = False

    def apply_level_choice(self, stat):
        p = self.player
        if stat == "atk":
            p["base_atk"] += 5
            text = "+5 ATK"
        elif stat == "def":
            p["base_def"] += 3
            text = "+3 DEF"
        elif stat == "hp":
            p["max_hp"] += 18
            p["hp"] = p["max_hp"]
            text = "+18 max HP"
        else:
            p["max_mp"] += 8
            p["mp"] = p["max_mp"]
            text = "+8 max MP"
        self.pending_levels = max(0, self.pending_levels - 1)
        if self.pending_levels > 0:
            self.open_levelup()
        else:
            self.notice = f"Level {p['level']}: {text}."
            self.render_map()

    def load_autosave(self):
        if self.slot_info(4) is None:
            self.notice = "No autosave yet. Play for a moment and it will appear."
            self.open_menu()
            return
        self.load_game(4)

    # ---------------- MENU & SAVE SLOTS ----------------
    def open_menu(self):
        self.render_map()
        self.mode = "menu"

        self.panel(96, 74, WIN_W - 96, VIEW_H - 74, fill="#080f1c", outline="#b45309",
                   radius=20, width=3)
        self.canvas.create_text(WIN_W // 2, 108, text="MENU", fill="#fbbf24", font=("Georgia", 17, "bold"))
        self.canvas.create_line(WIN_W // 2 - 110, 128, WIN_W // 2 + 110, 128, fill="#b45309", width=2)
        self.canvas.create_text(WIN_W // 2, 148,
                                text=f"{self.player['name']}  Lv.{self.player['level']}   |   "
                                     f"{self.player['gold']} G   |   {self.path_name()}",
                                fill="#94a3b8", font=("Consolas", 10))

        items = [
            ("1", "Save Game", "#16233a", "#64748b", "#f8fafc"),
            ("2", "Load Game", "#16233a", "#64748b", "#f8fafc"),
            ("3", "World Map", "#0d2a3a", "#0ea5e9", "#bae6fd"),
            ("4", "Autosave", "#14261c", "#22c55e", "#bbf7d0"),
            ("5", f"Travel {self.player['mp']} MP", "#161a33", "#818cf8", "#c7d2fe"),
            ("6", f"Books {len(self.books_read)}/{len(BOOKS)}", "#2a2116", "#b45309", "#fcd9a0"),
            ("7", "Bounties" + (" *" if self.bounty_pick else ""), "#2d1515", "#ef4444", "#fecaca"),
            ("8", "Path", "#16232a", "#22d3ee", "#a5f3fc"),
            ("9", f"Deeds {self.deeds_done()}/{len(self.deed_rows())}", "#1d1a2e",
             "#a78bfa", "#ddd6fe"),
            ("0", "Renown", "#231d16", "#f59e0b", "#fde68a"),
        ]
        self.menu_buttons = []
        for i, (k, label, fill, outline, ink) in enumerate(items):
            col, row = i // 5, i % 5
            x1 = 122 + col * 280
            y1 = 176 + row * 40
            self.menu_buttons.append((x1, y1, x1 + 252, y1 + 34, k))
            self.round_rect(x1, y1, x1 + 252, y1 + 34, 10, fill=fill, outline=outline, width=2)
            self.canvas.create_text(x1 + 16, y1 + 17, anchor="w", text=f"[{k}]", fill=outline,
                                    font=("Consolas", 11, "bold"))
            self.canvas.create_text(x1 + 50, y1 + 17, anchor="w", text=label, fill=ink,
                                    font=("Segoe UI", 9, "bold"))

        used = sum(1 for i in range(1, self.SAVE_SLOTS + 1) if self.slot_info(i) is not None)
        line = f"Saves: {used}/{self.SAVE_SLOTS} slots used"
        if self.gear_set():
            line += f"    |    {self.gear_set()} set: +3 ATK, +3 DEF"
        if self.forged["atk"] or self.forged["def"]:
            line += f"    |    Forged +{self.forged['atk']}/+{self.forged['def']}"
        self.canvas.create_text(WIN_W // 2, 392, text=line,
                                fill="#38bdf8", font=("Segoe UI", 9))
        if self.notice:
            self.canvas.create_text(WIN_W // 2, 414, text=self.notice, fill="#facc15",
                                    font=("Segoe UI", 10, "bold"), width=WIN_W - 260, justify="center")
        upd = ("Update " + self.update_ready["tag"]) if self.update_ready else "Check for updates"
        self.canvas.create_text(WIN_W // 2, 432,
                                text=f"[R] Rematch   [L] Library   [G] Guild hall   [J] Journal   [H] Room   [U] {upd}",
                                fill="#94a3b8", font=("Segoe UI", 9, "italic"))
        self.canvas.create_text(WIN_W // 2, 450, text="[ESC] or [E] close",
                                fill="#64748b", font=("Segoe UI", 8, "italic"))
        self.canvas.create_text(WIN_W - 104, 450, anchor="e", text=f"v{GAME_VERSION}",
                                fill="#475569", font=("Consolas", 8))

    # ---------------- BOOKS ----------------
    def open_book(self, bid, back_to="map"):
        self.books_read.add(bid)
        self.book_id = bid
        self.book_page = 0
        self.book_return = back_to
        self.draw_book()

    def draw_book(self):
        self.render_map()
        self.mode = "book"
        book = BOOKS[self.book_id]
        pages = book["pages"]
        self.book_page = max(0, min(self.book_page, len(pages) - 1))

        self.panel(70, 40, WIN_W - 70, VIEW_H - 40, fill="#140f0a", outline="#b45309",
                   radius=16, width=3)
        self.canvas.create_text(WIN_W // 2, 78, text=book["title"], fill="#fbbf24",
                                font=("Georgia", 16, "bold"))
        self.canvas.create_text(WIN_W // 2, 102, text=f"by {book['author']}", fill="#a08a6a",
                                font=("Georgia", 9, "italic"))
        self.canvas.create_line(96, 120, WIN_W - 96, 120, fill="#5b452a", width=1)
        self.canvas.create_text(96, 140, anchor="nw", text=pages[self.book_page],
                                fill="#e8dfd0", font=("Georgia", 11), width=WIN_W - 192,
                                justify="left")
        self.canvas.create_text(WIN_W - 96, VIEW_H - 66, anchor="e",
                                text=f"page {self.book_page + 1} / {len(pages)}",
                                fill="#a08a6a", font=("Segoe UI", 9, "bold"))
        self.canvas.create_text(WIN_W // 2, VIEW_H - 66,
                                text="[left / right] turn the page      [ESC] close",
                                fill="#8a7355", font=("Segoe UI", 9, "italic"))
        self.canvas.create_text(WIN_W - 96, 102, anchor="e", text=book["title"].upper(),
                                fill="#3f3222", font=("Georgia", 8, "bold"))

    def open_books(self):
        self.draw_books()

    def draw_books(self):
        self.render_map()
        self.mode = "books"
        owned = [bid for bid in BOOK_ORDER if bid in self.books_read]
        self.book_sel = max(0, min(self.book_sel, max(0, len(owned) - 1)))
        self.panel(80, 50, WIN_W - 80, VIEW_H - 50, fill="#0b1220", outline="#b45309",
                   radius=18, width=3)
        self.canvas.create_text(WIN_W // 2, 84, text="NANNI'S BOOKS", fill="#fbbf24",
                                font=("Georgia", 16, "bold"))
        self.canvas.create_text(WIN_W // 2, 108,
                                text=f"{len(owned)} of {len(BOOK_ORDER)} books read",
                                fill="#94a3b8", font=("Segoe UI", 9))
        if not owned:
            self.canvas.create_text(WIN_W // 2, 230,
                                    text="No books yet. Look on the shelves of houses and in dungeon chests.",
                                    fill="#cbd5e1", font=("Segoe UI", 10, "italic"),
                                    width=WIN_W - 260, justify="center")
        rows = 8
        self.book_sel = max(0, min(self.book_sel, max(0, len(owned) - 1)))
        start = max(0, min(self.book_sel - rows // 2, len(owned) - rows))
        self.row_window = {"start": start, "rows": owned, "y0": 132, "step": 42}
        shown = owned[start:start + rows]
        y = 132
        for i, bid in enumerate(shown, start):
            book = BOOKS[bid]
            sel = i == self.book_sel
            self.round_rect(100, y, WIN_W - 100, y + 38, 10,
                            fill="#1c2436" if sel else "#111c30",
                            outline="#38bdf8" if sel else "#2b3a4d", width=2 if sel else 1)
            self.canvas.create_text(116, y + 14, anchor="w", text=book["title"],
                                    fill="#f8fafc" if sel else "#cbd5e1",
                                    font=("Georgia", 10, "bold"))
            self.canvas.create_text(116, y + 29, anchor="w", text=book["author"],
                                    fill="#94a3b8", font=("Georgia", 8, "italic"))
            self.canvas.create_text(WIN_W - 116, y + 19, anchor="e",
                                    text=f"{len(book['pages'])} pages",
                                    fill="#64748b", font=("Consolas", 8))
            y += 42
        if owned:
            self.canvas.create_text(WIN_W - 116, VIEW_H - 96, anchor="e",
                                    text=f"{self.book_sel + 1} of {len(owned)}",
                                    fill="#64748b", font=("Consolas", 8))
        self.canvas.create_text(WIN_W // 2, VIEW_H - 92, text=self.lore_line(),
                                fill="#c4b5fd", font=("Segoe UI", 8, "italic"))
        self.canvas.create_text(WIN_W // 2, VIEW_H - 74,
                                text="[up / down] choose     [Enter] read     [ESC] back",
                                fill="#94a3b8", font=("Segoe UI", 9, "italic"))

    # ---------------- SMALL SCREENS ----------------
    def is_town(self, mid):
        return mid == "village" or mid.startswith(("city_", "village_"))

    def town_list(self):
        return sorted([mid for mid in MAPS if self.is_town(mid)],
                      key=lambda mid: (self.region_of(mid), MAPS[mid]["name"]))

    def region_label(self, mid):
        ri = self.region_of(mid)
        return "Old World" if ri < 0 else EXPANSION_REGIONS[ri]["name"]

    def list_screen(self, title, subtitle, rows, sel, footer, accent="#38bdf8",
                    per_page=9, mode="map"):
        """Shared look for the small menus. rows are (label, right, sub, lit)."""
        self.render_map()
        self.panel(64, 40, WIN_W - 64, VIEW_H - 40, fill="#080f1c", outline=accent,
                   radius=18, width=3)
        self.canvas.create_text(WIN_W // 2, 70, text=title, fill=accent,
                                font=("Georgia", 16, "bold"))
        self.canvas.create_text(WIN_W // 2, 92, text=subtitle, fill="#94a3b8",
                                font=("Segoe UI", 9))
        if not rows:
            self.canvas.create_text(WIN_W // 2, 240, text="Nothing here yet.",
                                    fill="#cbd5e1", font=("Segoe UI", 11, "italic"))
            self.canvas.create_text(WIN_W // 2, VIEW_H - 70, text=footer, fill="#94a3b8",
                                    font=("Segoe UI", 9, "italic"))
            self.mode = mode
            return 0
        sel = max(0, min(sel, len(rows) - 1))
        start = max(0, min(sel - per_page // 2, len(rows) - per_page))
        self.row_window = {"start": start, "rows": [r for r in rows], "y0": 116, "step": 38}
        y = 116
        for i in range(start, min(start + per_page, len(rows))):
            label, right, note, lit = rows[i]
            on = i == sel
            self.round_rect(90, y, WIN_W - 90, y + 34, 9,
                            fill="#1c2436" if on else "#0d1524",
                            outline=accent if on else "#243244", width=2 if on else 1)
            self.canvas.create_text(106, y + 12, anchor="w", text=label,
                                    fill="#f8fafc" if on else ("#cbd5e1" if lit else "#7c8794"),
                                    font=("Segoe UI", 9, "bold"))
            if note:
                self.canvas.create_text(106, y + 25, anchor="w", text=note,
                                        fill="#94a3b8", font=("Segoe UI", 8))
            if right:
                self.canvas.create_text(WIN_W - 106, y + 17, anchor="e", text=right,
                                        fill="#fbbf24" if lit else "#64748b",
                                        font=("Consolas", 9, "bold"))
            y += 38
        self.canvas.create_text(WIN_W - 106, VIEW_H - 92, anchor="e",
                                text=f"{sel + 1} of {len(rows)}", fill="#64748b",
                                font=("Consolas", 8))
        self.canvas.create_text(WIN_W // 2, VIEW_H - 70, text=footer, fill="#94a3b8",
                                font=("Segoe UI", 9, "italic"))
        self.mode = mode
        return start

    # ---------------- BOUNTY BOARD ----------------
    def bounties_for(self, mid):
        if mid not in self.bounties:
            rng = random.Random("bounty:" + mid)
            ri = self.region_of(mid)
            pool = EXPANSION_REGIONS[ri]["enemies"] if ri >= 0 else ["goblin", "wolfman", "matango"]
            rows = []
            for i in range(3):
                foe = pool[i % len(pool)]
                rows.append({"foe": foe, "need": 2 + i, "got": 0,
                             "gold": 70 + 30 * i + 20 * max(0, ri), "exp": 30 + 15 * i})
            self.bounties[mid] = rows
            rng.random()
        return self.bounties[mid]

    def open_bounty(self):
        mid = self.current_map
        if not self.is_town(mid):
            self.list_screen("BOUNTY BOARD", "No board out here in the wild.",
                             [], 0, "[ESC] back", mode="bounty")
            return
        rows = self.bounties_for(mid)
        pick = self.bounty_pick
        pick_here = pick and pick.get("town") == mid
        lines = []
        for i, b in enumerate(rows):
            foe = ENEMIES[b["foe"]]["name"]
            active = pick_here and pick.get("i") == i
            if b["got"] >= b["need"]:
                right = f"{b['gold']} G  claim"
            elif active:
                right = f"{b['got']}/{b['need']} hunting"
            else:
                right = f"{b['gold']} G"
            lines.append((f"{foe}  x{b['need']}", right,
                          "Slay them anywhere. Return here to be paid." if active else
                          "Press Enter to take this job.", b["got"] >= b["need"]))
        note = self.bounty_msg or "You can hold one bounty at a time."
        self.bounty_sel = max(0, min(self.bounty_sel, len(lines) - 1))
        self.list_screen(f"BOUNTY BOARD - {MAPS[mid]['name']}", note, lines,
                         self.bounty_sel, "[up/down] choose   [Enter] take or claim   [ESC] back",
                         accent="#ef4444", mode="bounty")
        if self.bounty_sel < len(rows):
            foe = rows[self.bounty_sel]
            self.canvas.create_text(WIN_W // 2, VIEW_H - 110,
                                    text=f"Reward: {foe['gold']} gold, {foe['exp']} EXP, "
                                         f"+6 renown in {MAPS[mid]['name']}",
                                    fill="#fca5a5", font=("Segoe UI", 9, "bold"))

    def bounty_key(self, key):
        mid = self.current_map
        if not self.is_town(mid):
            if key in ("escape", "e", "b"):
                self.render_map()
            return
        rows = self.bounties_for(mid)
        if key in ("escape", "e", "b"):
            self.open_menu()
        elif key in ("up", "w"):
            self.bounty_sel = max(0, self.bounty_sel - 1)
            self.open_bounty()
        elif key in ("down", "s"):
            self.bounty_sel = min(len(rows) - 1, self.bounty_sel + 1)
            self.open_bounty()
        elif key in ("return", "space"):
            b = rows[self.bounty_sel]
            if b["got"] >= b["need"]:
                gold, exp = b["gold"], b["exp"]
                self.player["gold"] += gold
                self.add_rep(mid, 6)
                self.bounty_wins[mid] = self.bounty_wins.get(mid, 0) + 1
                gen = self.bounty_wins[mid]
                ri = self.region_of(mid)
                pool = EXPANSION_REGIONS[ri]["enemies"] if ri >= 0 else ["goblin", "wolfman", "matango"]
                rows[self.bounty_sel] = {"foe": pool[gen % len(pool)], "need": 2 + gen % 3,
                                         "got": 0, "gold": 80 + 20 * gen, "exp": 30 + 10 * gen}
                self.bounty_pick = None
                self.bounty_msg = f"Paid {gold} G and {exp} EXP. A new job is on the board."
                self.open_bounty()
            else:
                self.bounty_pick = {"town": mid, "i": self.bounty_sel}
                self.bounty_msg = f"Job taken: {ENEMIES[b['foe']]['name']}. Good hunting."
                self.open_bounty()

    # ---------------- PATH ----------------
    PATHS = {
        "blade": ("Rend", "The blade answers first.", "+4 ATK. Shadowstep costs 6 MP."),
        "shadow": ("Vanish", "Be where the eye is not.", "+5% CRIT. Smoke Bombs cost 4 MP and last 3 turns."),
        "trickery": ("Hoard", "Win by not losing.", "+8 max HP. Guard heals 6 HP. Potions heal 75."),
    }

    def path_name(self):
        if not self.path:
            return "Path: unchosen"
        return "Path: " + self.PATHS[self.path][0]

    def open_path(self):
        if self.path:
            info = self.PATHS[self.path]
            self.list_screen("YOUR PATH", f"{info[0]} - {info[1]}", [], 0,
                             "[ESC] back", mode="path")
            self.canvas.create_text(WIN_W // 2, 260, text=info[2], fill="#a5f3fc",
                                    font=("Segoe UI", 11, "bold"), width=WIN_W - 260,
                                    justify="center")
            return
        rows = []
        keys = ("blade", "shadow", "trickery")
        for i, k in enumerate(keys):
            name, motto, bonus = self.PATHS[k]
            rows.append((f"[{i + 1}]  {name}", "", f"{motto}  {bonus}", True))
        self.list_screen("CHOOSE YOUR PATH", "One path, chosen once. It shapes every fight after this.",
                         rows, self.pick_sel,
                         "[1]-[3] choose   [up/down] browse   [ESC] later",
                         accent="#22d3ee", per_page=3, mode="path")
        self.canvas.create_text(WIN_W // 2, VIEW_H - 118,
                                text="Path: " + ("unchosen" if not self.path else self.PATHS[self.path][0]),
                                fill="#67e8f9", font=("Segoe UI", 9, "bold"))

    def choose_path(self, key):
        if self.path or key not in self.PATHS:
            return
        self.path = key
        p = self.player
        if key == "blade":
            p["base_atk"] += 4
        elif key == "shadow":
            p["crit"] = min(0.60, p["crit"] + 0.05)
        else:
            p["max_hp"] += 8
            p["hp"] += 8
        name, motto, bonus = self.PATHS[key]
        self.render_map()
        self.start_dialogue([
            ("Nanni", ("Actor1.png", 2), f"I choose the way of the {name}."),
            ("System", None, f"{motto} {bonus}"),
        ])

    # ---------------- DEEDS ----------------
    def deed_rows(self):
        p = self.player
        books = len(self.books_read)
        returned = len(self.books_returned)
        towns = len([m for m in self.town_list() if m in self.visited])
        trophies = len(self.trophies)
        claimed = sum(self.bounty_wins.values())
        quests = self.side_quests_done()
        regions = len(self.seen_regions)
        gold = p["gold"]
        level = p["level"]
        hours = self.play_time() / 3600.0
        sets = self.gear_set()
        forged = self.forged["atk"] + self.forged["def"]
        boss = self.flags["boss_defeated"]
        rows = [
            ("First Steps", towns >= 2, f"{towns} towns entered"),
            ("Wanderer", towns >= 10, f"{towns}/10 towns entered"),
            ("All Roads", towns >= 29, f"{towns}/29 towns entered"),
            ("Scout", regions >= 3, f"{regions}/10 regions seen"),
            ("Far Traveller", regions >= 10, f"{regions}/10 regions seen"),
            ("Reader", books >= 1, f"{books}/1 books read"),
            ("Bookworm", books >= 25, f"{books}/25 books read"),
            ("Scholar", books >= 50, f"{books}/50 books read"),
            ("The Whole Library", books >= 100, f"{books}/100 books read"),
            ("Librarian's Friend", returned >= 5, f"{returned}/10 books returned"),
            ("Keeper of the Hall", returned >= 10, f"{returned}/10 books returned"),
            ("Bounty Hunter", claimed >= 1, f"{claimed}/1 jobs paid"),
            ("Guild of One", claimed >= 10, f"{claimed}/10 jobs paid"),
            ("Trophy Hunter", trophies >= 1, f"{trophies}/10 trophies"),
            ("Wall of Heads", trophies >= 10, f"{trophies}/10 trophies"),
            ("Rematch", self.rematch_wins >= 1, f"{self.rematch_wins}/1 rematches won"),
            ("Old Feud", self.rematch_wins >= 10, f"{self.rematch_wins}/10 rematches won"),
            ("Path Chosen", bool(self.path), self.path_name()),
            ("Forgehand", forged >= 1, f"forged +{forged}"),
            ("Master Smith", forged >= 10, f"forged +{forged}/+10"),
            ("Set Piece", bool(sets), f"{sets or 'no'} set worn"),
            ("Rich", gold >= 1000, f"{gold}/1000 gold"),
            ("Very Rich", gold >= 5000, f"{gold}/5000 gold"),
            ("Seasoned", level >= 5, f"Lv.{level}/5"),
            ("Veteran", level >= 10, f"Lv.{level}/10"),
            ("Legend", level >= 20, f"Lv.{level}/20"),
            ("Helper", quests >= 1, f"{quests} side quests"),
            ("Village Hero", quests >= 10, f"{quests}/10 side quests"),
            ("Dragon Slayer", bool(boss), "Ignis is ash"),
            ("Second Life", self.cycle >= 1, f"run {self.cycle + 1}"),
            ("Third Life", self.cycle >= 2, f"run {self.cycle + 1}"),
            ("An Hour", hours >= 1, f"{hours:.1f}/1 hours"),
            ("Five Hours", hours >= 5, f"{hours:.1f}/5 hours"),
            ("Night Owl", self.day_phase == 3, "walk at night"),
            ("Well Fed", p["potions"] >= 5, f"{p['potions']}/5 potions held"),
            ("Deep Pockets", p["ethers"] >= 5, f"{p['ethers']}/5 ethers held"),
            ("Hard Road", self.difficulty == 2, DIFFICULTY_NAMES[self.difficulty]),
            ("Gentle Road", self.difficulty == 0, DIFFICULTY_NAMES[self.difficulty]),
            ("Full Pack", len(self.stash) >= 3, f"{len(self.stash)}/3 old pieces"),
            ("Every Book Twice", books >= 100 and returned >= 10, "library complete"),
        ]
        return rows

    def deeds_done(self):
        return sum(1 for _, ok, _ in self.deed_rows() if ok)

    def open_deeds(self):
        rows = [(title, "", note, ok) for title, ok, note in self.deed_rows()]
        self.list_screen("DEEDS", f"{self.deeds_done()} of {len(rows)} done",
                         rows, self.deed_sel, "[up/down] scroll   [ESC] back",
                         accent="#a78bfa", mode="deeds")

    # ---------------- RENOWN ----------------
    def rep_of(self, mid):
        return self.rep.get(mid, 0)

    def add_rep(self, mid, amount):
        self.rep[mid] = max(-100, min(100, self.rep.get(mid, 0) + amount))

    def rep_discount(self, mid):
        return min(0.30, max(0.0, self.rep_of(mid) / 400.0))

    def open_renown(self):
        towns = self.town_list()
        rows = []
        for mid in towns:
            rep = self.rep_of(mid)
            mark = "trusted" if rep >= 40 else ("known" if rep > 0 else
                                               ("shunned" if rep < 0 else "unknown"))
            rows.append((MAPS[mid]["name"], f"{rep:+d}", f"{self.region_label(mid)} - {mark}",
                         rep != 0))
        self.list_screen("RENOWN", "Jobs done for a town raise your name there. "
                                   "Good name means lower prices.",
                         rows, self.rep_sel,
                         "[up/down] scroll   [ESC] back", accent="#f59e0b", mode="renown")
        mid = towns[self.rep_sel]
        rep = self.rep_of(mid)
        self.canvas.create_text(WIN_W // 2, VIEW_H - 118,
                                text=f"{MAPS[mid]['name']}: {rep} renown, "
                                     f"shop prices {int(self.rep_discount(mid) * 100)}% lower",
                                fill="#fde68a", font=("Segoe UI", 9, "bold"))

    # ---------------- REMATCH HALL ----------------
    def rematch_list(self):
        return [b["key"] for b in REGION_BOSSES if b["key"] in self.trophies]

    def rematch_key(self, key):
        names = self.rematch_list()
        if key in ("escape", "e", "b"):
            self.open_menu()
        elif key in ("up", "w"):
            self.rematch_sel = max(0, self.rematch_sel - 1)
            self.open_rematch()
        elif key in ("down", "s"):
            self.rematch_sel = min(len(names) - 1, self.rematch_sel + 1)
            self.open_rematch()
        elif key in ("return", "space") and names:
            self.start_rematch(names[self.rematch_sel])

    def open_rematch(self):
        names = self.rematch_list()
        rows = [(BOSS_BY_KEY[k]["name"], f"Lv.{self.cycle + 2}", BOSS_BY_KEY[k]["skl"]
                 if "skl" in BOSS_BY_KEY[k] else "Fight again for gold and glory.", True)
                for k in names]
        self.list_screen("REMATCH HALL", f"{self.rematch_wins} rematches won. "
                                        "Old trophies, harder foes.",
                         rows, self.rematch_sel,
                         "[up/down] choose   [Enter] fight   [ESC] back",
                         accent="#f97316", mode="rematch")

    def start_rematch(self, key):
        self.start_battle(key, scale=1.8 + 0.1 * self.cycle)
        self.battle["rematch"] = True

    # ---------------- LIBRARY HALL ----------------
    def open_library(self, note=""):
        self.render_map()
        self.mode = "library"
        returned = len(self.books_returned)
        self.panel(50, 34, WIN_W - 50, VIEW_H - 34, fill="#120e0a", outline="#b45309",
                   radius=18, width=3)
        self.canvas.create_text(WIN_W // 2, 62, text="THE HALL OF AURELSPIRE",
                                fill="#fbbf24", font=("Georgia", 15, "bold"))
        self.canvas.create_text(WIN_W // 2, 84,
                                text=f"{returned} of 10 books returned by the librarian's list. "
                                     f"{len(self.books_read)} of {len(BOOKS)} read.",
                                fill="#a08a6a", font=("Segoe UI", 9))
        # ten shelves, ten books each
        for i, bid in enumerate(BOOK_ORDER):
            shelf, slot = divmod(i, 10)
            x1 = 84 + slot * 60
            y1 = 106 + shelf * 38
            self.canvas.create_line(x1 - 4, y1 + 26, x1 + 54, y1 + 26, fill="#4a3a24", width=2)
            lit = bid in self.books_read
            sel = i == self.lib_sel
            col = "#fbbf24" if lit else "#3a3128"
            self.canvas.create_rectangle(x1 + 6, y1 + 4, x1 + 18, y1 + 25,
                                         fill=col if lit else "", outline="#8a7355")
            self.canvas.create_rectangle(x1 + 22, y1 + 8, x1 + 34, y1 + 25,
                                         fill=col if lit else "", outline="#8a7355")
            self.canvas.create_rectangle(x1 + 38, y1 + 2, x1 + 50, y1 + 25,
                                         fill=col if lit else "", outline="#8a7355")
            if sel:
                self.canvas.create_rectangle(x1 + 2, y1, x1 + 52, y1 + 30,
                                             outline="#38bdf8", width=2)
        bid = BOOK_ORDER[self.lib_sel]
        book = BOOKS[bid]
        lit = bid in self.books_read
        self.canvas.create_text(WIN_W // 2, VIEW_H - 100,
                                text=book["title"] if lit else "An empty slot",
                                fill="#fbbf24" if lit else "#6b5c46",
                                font=("Georgia", 12, "bold"))
        self.canvas.create_text(WIN_W // 2, VIEW_H - 80,
                                text=book["author"] if lit else "Find this book in the world.",
                                fill="#a08a6a", font=("Georgia", 9, "italic"))
        if note:
            self.canvas.create_text(WIN_W // 2, VIEW_H - 60, text=note, fill="#f87171",
                                    font=("Segoe UI", 9, "bold"))
        self.canvas.create_text(WIN_W // 2, VIEW_H - 44,
                                text="[arrows] move along the shelves   [Enter] read   [ESC] close",
                                fill="#8a7355", font=("Segoe UI", 9, "italic"))

    def librarian_talk(self, npc):
        name, face = npc["name"], npc.get("face")
        chain = BOOK_ORDER[8:18]
        pending = next((bid for bid in chain if bid not in self.books_returned), None)
        if pending is None:
            self.start_dialogue([
                (name, face, "Every book on my list is home again. The hall is whole, "
                             "thanks to you. Read anything you like, as long as you like."),
            ])
            return
        book = BOOKS[pending]
        if pending not in self.books_read:
            self.start_dialogue([
                (name, face, f"I am still waiting for {book['title']}. "
                             "Find it, read it, then bring it back."),
                ("System", None, f"{len(self.books_returned)} of 10 books returned."),
            ])
            return
        self.books_returned.add(pending)
        self.add_rep("city_0", 3)
        count = len(self.books_returned)
        gold = 70 + 15 * count
        self.player["gold"] += gold
        lines = [(name, face, f"{book['title']}, by {book['author']}! I have waited years "
                              f"for this one. Take {gold} gold for the trouble.")]
        if count == 5:
            self.player["max_mp"] += 2
            self.player["mp"] = self.player["max_mp"]
            lines.append(("System", None, "The librarian teaches you a reading charm: +2 max MP."))
        if count == 10:
            self.player["max_hp"] += 10
            self.player["hp"] = self.player["max_hp"]
            lines.append(("System", None, "The hall names you a Keeper: +10 max HP."))
        lines.append(("System", None, f"{count} of 10 books returned. "
                                     "The hall is open to you: press [L] in the menu."))
        self.start_dialogue(lines)

    # ---------------- FORGE ----------------
    def open_forge(self):
        self.render_map()
        self.mode = "forge"
        p = self.player
        self.panel(120, 90, WIN_W - 120, VIEW_H - 90, fill="#0d0b08", outline="#f97316",
                   radius=18, width=3)
        self.canvas.create_text(WIN_W // 2, 122, text="THE FORGE", fill="#fb923c",
                                font=("Georgia", 16, "bold"))
        self.canvas.create_text(WIN_W // 2, 146,
                                text="Melt three old pieces into one lasting upgrade.",
                                fill="#d6b98c", font=("Segoe UI", 9))
        self.canvas.create_text(WIN_W // 2, 172,
                                text=f"Old pieces: {len(self.stash)}/3     Gold: {p['gold']}/60",
                                fill="#38bdf8", font=("Segoe UI", 9, "bold"))
        for i, (label, now) in enumerate((("[1]  Blade: +2 ATK", self.forged["atk"]),
                                          ("[2]  Mail: +2 DEF", self.forged["def"]))):
            y = 206 + i * 46
            self.round_rect(200, y, WIN_W - 200, y + 40, 12, fill="#1b1410",
                            outline="#7c2d12", width=2)
            self.canvas.create_text(216, y + 20, anchor="w", text=label, fill="#fed7aa",
                                    font=("Segoe UI", 10, "bold"))
            self.canvas.create_text(WIN_W - 216, y + 20, anchor="e",
                                    text=f"now +{now}", fill="#fbbf24",
                                    font=("Consolas", 9, "bold"))
        if self.shop_msg:
            self.canvas.create_text(WIN_W // 2, 320, text=self.shop_msg, fill="#facc15",
                                    font=("Segoe UI", 9, "bold"), width=WIN_W - 300,
                                    justify="center")
        self.canvas.create_text(WIN_W // 2, VIEW_H - 116,
                                text="[1] blade   [2] mail   [ESC] back to the smith",
                                fill="#a8a29e", font=("Segoe UI", 9, "italic"))

    def do_forge(self, kind):
        p = self.player
        if len(self.stash) < 3:
            self.shop_msg = "You need three old pieces. The smith buys none of your good ones."
            self.open_forge()
            return
        if p["gold"] < 60:
            self.shop_msg = "Sixty gold for the coals. Come back with more."
            self.open_forge()
            return
        p["gold"] -= 60
        del self.stash[-3:]
        self.forged[kind] += 2
        word = "blade" if kind == "atk" else "mail"
        self.shop_msg = f"The smith folds the old iron into your {word}: +2 {'ATK' if kind == 'atk' else 'DEF'}."
        self.open_forge()

    # ---------------- FAST TRAVEL ----------------
    def town_landing(self, mid):
        """A free tile near the town gate: no person, merchant, chest or door on it."""
        grid = MAPS[mid]["grid"]
        taken = {(n["x"], n["y"]) for n in MAPS[mid]["npcs"]}
        taken |= {(c["x"], c["y"]) for c in MAPS[mid]["chests"]}
        taken |= {(s["x"], s["y"]) for s in MAPS[mid]["switches"]}
        taken |= {(pk["x"], pk["y"]) for pk in MAPS[mid].get("pickups", [])}
        taken |= {(m["x"], m["y"]) for m in self.merchants.values() if m["map"] == mid}
        taken |= set(MAPS[mid]["exits"].keys())
        for x, y in ((8, 1), (8, 2), (7, 1), (9, 1), (7, 2), (9, 2)):
            if grid[y][x] in ("P", "S", "C") and (x, y) not in taken:
                return x, y
        for y in range(1, MAP_ROWS - 1):
            for x in range(1, MAP_COLS - 1):
                if grid[y][x] in ("P", "S", "C") and (x, y) not in taken:
                    return x, y
        return 8, 6

    def travel_cost(self, mid):
        """Mana to jump to a town, or None when no road reaches it."""
        path = self.route_to(mid)
        if not path:
            return None
        cost = max(8, min(28, 6 + len(path) - 1))
        if self.day_phase == 3:
            cost += 6
        cost = max(6, cost - self.lore_roads())
        return cost

    def open_travel(self):
        towns = [mid for mid in self.visited
                 if mid == "village" or mid.startswith(("city_", "village_"))]
        towns.sort(key=lambda mid: (self.region_of(mid), MAPS[mid]["name"]))
        self.travel_list = towns
        if self.travel_sel >= len(towns):
            self.travel_sel = 0
        self.travel_msg = ""
        self.draw_travel()

    def draw_travel(self):
        self.render_map()
        self.mode = "travel"
        p = self.player
        self.panel(60, 40, WIN_W - 60, VIEW_H - 40, fill="#080f1c", outline="#38bdf8",
                   radius=18, width=3)
        self.canvas.create_text(WIN_W // 2, 70, text="FAST TRAVEL", fill="#7dd3fc",
                                font=("Georgia", 17, "bold"))
        self.canvas.create_text(WIN_W // 2, 94,
                                text=f"Each jump burns mana. Your MP: {p['mp']}/{p['max_mp']}",
                                fill="#94a3b8", font=("Segoe UI", 9))

        if not self.travel_list:
            self.canvas.create_text(WIN_W // 2, 220, text="You have not found a town yet.",
                                    fill="#cbd5e1", font=("Segoe UI", 11, "italic"))
            self.canvas.create_text(WIN_W // 2, VIEW_H - 76, text="[ESC] back",
                                    fill="#94a3b8", font=("Segoe UI", 9, "italic"))
            return

        rows = 12
        start = max(0, min(self.travel_sel - rows // 2, len(self.travel_list) - rows))
        self.row_window = {"start": start, "rows": self.travel_list, "y0": 116, "step": 26}
        y = 116
        for i in range(start, min(start + rows, len(self.travel_list))):
            mid = self.travel_list[i]
            sel = i == self.travel_sel
            region = self.region_of(mid)
            here = mid == self.current_map
            cost = self.travel_cost(mid)
            if here:
                right, col = "you are here", "#64748b"
            elif cost is None:
                right, col = "no road", "#f87171"
            else:
                right = f"{cost} MP"
                col = "#fbbf24" if p["mp"] >= cost else "#f87171"
            self.round_rect(88, y, WIN_W - 88, y + 26, 8,
                            fill="#16233a" if sel else "#0d1524",
                            outline="#38bdf8" if sel else "#243244", width=2 if sel else 1)
            label = "Old World" if region < 0 else EXPANSION_REGIONS[region]["name"]
            self.canvas.create_text(102, y + 13, anchor="w", text=MAPS[mid]["name"],
                                    fill="#f8fafc" if sel else "#cbd5e1", font=("Segoe UI", 9, "bold"))
            self.canvas.create_text(360, y + 13, anchor="w", text=label,
                                    fill="#94a3b8", font=("Segoe UI", 8))
            self.canvas.create_text(WIN_W - 102, y + 13, anchor="e", text=right,
                                    fill=col, font=("Consolas", 9, "bold"))
            y += 30

        if self.travel_msg:
            self.canvas.create_text(WIN_W // 2, VIEW_H - 92, text=self.travel_msg,
                                    fill="#facc15", font=("Segoe UI", 9, "bold"))
        self.canvas.create_text(WIN_W // 2, VIEW_H - 70,
                                text="[up/down] choose     [Enter] travel     [ESC] back",
                                fill="#94a3b8", font=("Segoe UI", 9, "italic"))

    def do_travel(self):
        if not self.travel_list:
            return
        mid = self.travel_list[self.travel_sel]
        if mid == self.current_map:
            self.travel_msg = "You are already here."
            self.draw_travel()
            return
        cost = self.travel_cost(mid)
        if cost is None:
            self.travel_msg = "No road leads there yet. Walk closer first."
            self.draw_travel()
            return
        if self.player["mp"] < cost:
            self.travel_msg = f"Not enough MP. That jump costs {cost} MP."
            self.draw_travel()
            return
        self.player["mp"] -= cost
        self.current_map = mid
        self.player["x"], self.player["y"] = self.town_landing(mid)
        self.player["dir"] = 0
        self.danger = 0
        self.travel_msg = ""
        self.render_map()
        self.start_dialogue([
            ("Nanni", ("Actor1.png", 2), f"The blue mist sets me down in {MAPS[mid]['name']}. It cost {cost} MP."),
        ])

    # ---------------- LORE BONUSES ----------------
    def lore_books(self, group):
        """How many books of one kind Nanni has read."""
        for key, _label, prefixes in LORE_GROUPS:
            if key == group:
                return sum(1 for bid in self.books_read if bid.startswith(prefixes))
        return 0

    def lore_beasts(self):
        return min(0.12, 0.015 * self.lore_books("beasts"))

    def lore_herbs(self):
        return min(27, 3 * self.lore_books("herbs"))

    def lore_trade(self):
        return min(0.10, 0.01 * self.lore_books("trade"))

    def lore_roads(self):
        return min(8, self.lore_books("roads"))

    def lore_knives(self):
        return min(0.05, 0.005 * self.lore_books("knives"))

    def lore_line(self):
        parts = []
        if self.lore_books("beasts"):
            parts.append(f"beasts {int(self.lore_beasts() * 100)}% weaker")
        if self.lore_books("herbs"):
            parts.append(f"potions +{self.lore_herbs()}")
        if self.lore_books("trade"):
            parts.append(f"shops {int(self.lore_trade() * 100)}% cheaper")
        if self.lore_books("roads"):
            parts.append(f"travel -{self.lore_roads()} MP")
        if self.lore_books("knives"):
            parts.append(f"crit +{int(self.lore_knives() * 100)}%")
        return "  |  ".join(parts) if parts else "Read books of beasts, herbs, trade, roads or knives to gain powers."

    # ---------------- DEEDS THAT PAY ----------------
    def claim_deeds(self):
        """Pay for every deed finished since the last check."""
        if self.mode != "map":
            return
        rows = self.deed_rows()
        fresh = False
        for i, (title, done, _note) in enumerate(rows):
            if not done or title in self.deeds_paid:
                continue
            self.deeds_paid.add(title)
            gold = 25 + 5 * i
            self.player["gold"] += gold
            if len(self.deeds_paid) % 5 == 0:
                self.player["potions"] += 1
            self.notice = f"Deed done: {title} (+{gold} G)."
            fresh = True
        if fresh:
            self.notice = (self.notice + f" Deeds: {len(self.deeds_paid)} of {len(rows)} paid.")

    # ---------------- MONSTER JOURNAL ----------------
    def journal_rows(self):
        rows = []
        keys = sorted(ENEMIES, key=lambda k: (-self.kills.get(k, 0), ENEMIES[k]["name"]))
        for key in keys:
            foe = ENEMIES[key]
            killed = self.kills.get(key, 0)
            if killed:
                row = (foe["name"], f"x{killed}",
                       f"Blow: {foe['skill_name']}  x{foe['skill_mult']:.2f}    "
                       f"HP {foe['hp']}  ATK {foe['atk']}", True)
            else:
                row = ("Unknown foe", "", "Not yet fought.", False)
            rows.append(row)
        return rows

    def open_journal(self):
        rows = self.journal_rows()
        self.list_screen("MONSTER JOURNAL", f"{sum(1 for k in ENEMIES if self.kills.get(k, 0))} "
                                           f"of {len(ENEMIES)} foes recorded",
                         rows, self.journal_sel,
                         "[up/down] scroll   [ESC] back", accent="#f87171", mode="journal")

    def journal_key(self, key):
        rows = self.journal_rows()
        if key in ("escape", "e", "b"):
            self.open_menu()
        elif key in ("up", "w"):
            self.journal_sel = max(0, self.journal_sel - 1)
            self.open_journal()
        elif key in ("down", "s"):
            self.journal_sel = min(len(rows) - 1, self.journal_sel + 1)
            self.open_journal()

    # ---------------- GUILD HALL ----------------
    def guild_points(self):
        return (sum(self.bounty_wins.values()) * 4 + self.rematch_wins * 3
                + len(self.books_returned) + self.deeds_done() // 2)

    def guild_rank(self):
        pts = self.guild_points()
        rank = GUILD_RANKS[0][1]
        nxt = None
        for need, name in GUILD_RANKS:
            if pts >= need:
                rank = name
            elif nxt is None:
                nxt = (need, name)
        return rank, nxt, pts

    def open_guild(self):
        self.render_map()
        self.mode = "guild"
        rank, nxt, pts = self.guild_rank()
        self.panel(50, 34, WIN_W - 50, VIEW_H - 34, fill="#0b0f18", outline="#f59e0b",
                   radius=18, width=3)
        self.canvas.create_text(WIN_W // 2, 62, text="THE ROGUES' GUILD HALL",
                                fill="#fbbf24", font=("Georgia", 16, "bold"))
        self.canvas.create_text(WIN_W // 2, 86,
                                text=f"Rank: {rank}    {pts} points"
                                     + (f"    next: {nxt[1]} at {nxt[0]}" if nxt else "    top rank"),
                                fill="#94a3b8", font=("Segoe UI", 9, "bold"))
        self.canvas.create_line(120, 102, WIN_W - 120, 102, fill="#3f3222")

        stations = [("[1]  Bounty board", "Three paying jobs a town", "#ef4444"),
                    ("[2]  Rematch hall", "Old bosses, harder", "#f97316"),
                    ("[3]  Library", "The books you brought home", "#b45309"),
                    ("[4]  Deeds wall", "Everything you have done", "#a78bfa"),
                    ("[5]  Workbench", "Turn drops into goods", "#22d3ee"),
                    ("[6]  Bed", "Rest a while", "#22c55e")]
        for i, (label, note, col) in enumerate(stations):
            x1 = 120 + (i % 3) * 200
            y1 = 126 + (i // 3) * 74
            self.round_rect(x1, y1, x1 + 188, y1 + 60, 12, fill="#131a26",
                            outline=col, width=2)
            self.canvas.create_text(x1 + 12, y1 + 18, anchor="w", text=label, fill=col,
                                    font=("Segoe UI", 10, "bold"))
            self.canvas.create_text(x1 + 12, y1 + 38, anchor="w", text=note, fill="#94a3b8",
                                    font=("Segoe UI", 8))

        mats = "   ".join(f"{MATERIALS[k]}: {v}" for k, v in sorted(self.mats.items()))             or "No materials yet. Foes drop them."
        self.canvas.create_text(WIN_W // 2, 300, text=mats, fill="#cbd5e1",
                                font=("Segoe UI", 9))
        self.canvas.create_text(WIN_W // 2, 326,
                                text=f"Bounties paid: {sum(self.bounty_wins.values())}    "
                                     f"Rematches: {self.rematch_wins}    "
                                     f"Books returned: {len(self.books_returned)}    "
                                     f"Deeds: {self.deeds_done()}",
                                fill="#64748b", font=("Consolas", 9))
        if self.room_owned:
            bed = "Bed: your own room is warm and made."
        elif self.player["gold"] >= 250:
            bed = "[6] also buys your own room for 250 gold."
        else:
            bed = "Your own room costs 250 gold."
        self.canvas.create_text(WIN_W // 2, 352, text=bed, fill="#86efac",
                                font=("Segoe UI", 9))
        self.canvas.create_text(WIN_W // 2, VIEW_H - 62,
                                text="[1]-[6] walk to a station   [ESC] back",
                                fill="#94a3b8", font=("Segoe UI", 9, "italic"))

    def guild_key(self, key):
        if key in ("escape", "e", "b"):
            self.open_menu()
        elif key == "1":
            self.bounty_msg = ""
            self.open_bounty()
        elif key == "2":
            self.open_rematch()
        elif key == "3":
            self.open_library()
        elif key == "4":
            self.open_deeds()
        elif key == "5":
            self.craft_msg = ""
            self.open_craft()
        elif key == "6":
            if self.room_owned:
                self.open_room()
            elif self.player["gold"] >= 250:
                self.player["gold"] -= 250
                self.room_owned = True
                self.room_msg = "The guild hands you a key. Your own room is upstairs."
                self.open_room()
            else:
                self.notice = "A room costs 250 gold. You carry " + str(self.player["gold"]) + "."
                self.open_guild()

    # ---------------- WORKBENCH ----------------
    def can_craft(self, recipe):
        return all(self.mats.get(k, 0) >= n for k, n in recipe["need"].items())

    def open_craft(self):
        self.render_map()
        self.mode = "craft"
        self.panel(90, 70, WIN_W - 90, VIEW_H - 90, fill="#08131a", outline="#22d3ee",
                   radius=18, width=3)
        self.canvas.create_text(WIN_W // 2, 100, text="THE WORKBENCH", fill="#67e8f9",
                                font=("Georgia", 16, "bold"))
        mats = "   ".join(f"{MATERIALS[k]}: {v}" for k, v in sorted(self.mats.items()))             or "No materials yet. Foes drop them."
        self.canvas.create_text(WIN_W // 2, 124, text=mats, fill="#cbd5e1",
                                font=("Segoe UI", 9))
        for i, rec in enumerate(RECIPES):
            y = 160 + i * 76
            ok = self.can_craft(rec)
            self.round_rect(120, y, WIN_W - 120, y + 62, 12,
                            fill="#10241f" if ok else "#161a20",
                            outline="#22c55e" if ok else "#334155", width=2)
            cost = ", ".join(f"{MATERIALS[k]} x{n}" for k, n in rec["need"].items())
            self.canvas.create_text(140, y + 18, anchor="w",
                                    text=f"[{i + 1}]  {rec['name']}", fill="#f8fafc",
                                    font=("Segoe UI", 10, "bold"))
            self.canvas.create_text(140, y + 38, anchor="w", text=cost, fill="#94a3b8",
                                    font=("Segoe UI", 8))
            self.canvas.create_text(WIN_W - 140, y + 30, anchor="e",
                                    text=("ready" if ok else "need more"),
                                    fill="#4ade80" if ok else "#f87171",
                                    font=("Consolas", 9, "bold"))
        if self.craft_msg:
            self.canvas.create_text(WIN_W // 2, 400, text=self.craft_msg, fill="#facc15",
                                    font=("Segoe UI", 9, "bold"))
        self.canvas.create_text(WIN_W // 2, VIEW_H - 116,
                                text="[1]-[3] make an item   [ESC] back to the hall",
                                fill="#94a3b8", font=("Segoe UI", 9, "italic"))

    def do_craft(self, idx):
        if not 0 <= idx < len(RECIPES):
            return
        rec = RECIPES[idx]
        if not self.can_craft(rec):
            self.craft_msg = "You lack the materials for that."
            self.open_craft()
            return
        for k, n in rec["need"].items():
            self.mats[k] -= n
        what, amount = rec["gives"]
        if what == "potion":
            self.player["potions"] += amount
        elif what == "ether":
            self.player["ethers"] += amount
        elif what == "max_hp":
            self.player["max_hp"] += amount
            self.player["hp"] += amount
        self.craft_msg = f"Made {rec['name']}. " + rec["text"].split(".")[-2].strip() + "."
        self.open_craft()

    # ---------------- YOUR ROOM ----------------
    def open_room(self):
        self.render_map()
        self.mode = "room"
        self.panel(110, 60, WIN_W - 110, VIEW_H - 70, fill="#120e14", outline="#22c55e",
                   radius=18, width=3)
        self.canvas.create_text(WIN_W // 2, 92, text="YOUR ROOM", fill="#86efac",
                                font=("Georgia", 16, "bold"))
        self.canvas.create_text(WIN_W // 2, 116,
                                text="A narrow bed, a shelf, a chest and four hooks on the wall.",
                                fill="#a1a1aa", font=("Segoe UI", 9, "italic"))
        # shelf with the books you brought home
        for i in range(10):
            x1 = 200 + i * 34
            lit = i < len(self.books_returned)
            self.canvas.create_rectangle(x1, 150, x1 + 20, 186,
                                         fill="#b45309" if lit else "", outline="#7c5a33")
        # trophy hooks
        lit_trophies = [k for k in sorted(self.trophies) if k in BOSS_BY_KEY]
        for i, key in enumerate(lit_trophies[:4]):
            x1 = 210 + i * 84
            self.canvas.create_oval(x1, 210, x1 + 44, 254, fill="#1f2937",
                                    outline="#f59e0b", width=2)
            self.canvas.create_text(x1 + 22, 232,
                                    text=BOSS_BY_KEY[key]["trophy"][0][:3], fill="#fbbf24",
                                    font=("Segoe UI", 8, "bold"))
        rows = [
            f"Books returned: {len(self.books_returned)} of 10",
            f"Trophies on the wall: {len(lit_trophies)}",
            f"Trophies owned: {len(self.trophies)}",
            f"Gold in the chest: {self.player['gold']}",
        ]
        for i, line in enumerate(rows):
            self.canvas.create_text(WIN_W // 2, 290 + i * 22, text=line, fill="#e4e4e7",
                                    font=("Segoe UI", 9))
        tired = self.bed_phase != self.day_phase
        self.canvas.create_text(WIN_W // 2, 392,
                                text="[1]  Sleep until the light turns" if tired else
                                     "[1]  You have already slept this part of the day",
                                fill="#4ade80" if tired else "#71717a",
                                font=("Segoe UI", 10, "bold"))
        if self.room_msg:
            self.canvas.create_text(WIN_W // 2, 418, text=self.room_msg, fill="#facc15",
                                    font=("Segoe UI", 9, "bold"))
        self.canvas.create_text(WIN_W // 2, VIEW_H - 96,
                                text="[ESC] back to the hall",
                                fill="#94a3b8", font=("Segoe UI", 9, "italic"))

    def room_sleep(self):
        if self.bed_phase == self.day_phase:
            self.room_msg = "You are rested already. Come back later."
            self.open_room()
            return
        p = self.player
        p["hp"] = p["max_hp"]
        p["mp"] = p["max_mp"]
        self.bed_phase = self.day_phase
        self.room_msg = "You sleep well. HP and MP are full."
        self.open_room()

    def phase_name(self):
        return PHASE_NAMES[self.day_phase % 4]

    def weather_here(self):
        """Weather is settled per map and hour, so it does not flicker."""
        mid = self.current_map
        if MAPS[mid].get("scene") == "throne":
            return "ash"
        roll = random.Random(f"weather:{mid}:{self.day_phase}").random()
        if roll < 0.16:
            return "rain"
        if roll < 0.26:
            return "ash"
        if roll < 0.38:
            return "mist"
        return ""

    def draw_sky_overlay(self):
        """The light of the hour and the weather, drawn over the field only."""
        phase = self.day_phase
        weather = self.weather_here()
        field_h = MAP_ROWS * TILE_SIZE
        if phase == 3:
            self.canvas.create_rectangle(0, 0, VIEW_W, field_h, fill="#050a1e",
                                         outline="", stipple="gray50")
        elif phase == 2:
            self.canvas.create_rectangle(0, 0, VIEW_W, field_h, fill="#3a1e05",
                                         outline="", stipple="gray25")
        if weather == "rain":
            for i in range(46):
                x = (i * 37) % VIEW_W
                y = (i * 53) % field_h
                self.canvas.create_line(x, y, x - 5, y + 14, fill="#7dd3fc")
        elif weather == "ash":
            for i in range(40):
                x = (i * 61) % VIEW_W
                y = (i * 43) % field_h
                self.canvas.create_oval(x, y, x + 3, y + 3, fill="#cbd5e1", outline="")
        elif weather == "mist":
            # Soft haze, not hard lines.
            self.canvas.create_rectangle(0, 0, VIEW_W, field_h, fill="#94a3b8",
                                         outline="", stipple="gray12")
            for i in range(20):
                x = (i * 97) % VIEW_W
                y = 36 + (i * 67) % (field_h - 60)
                self.canvas.create_oval(x - 44, y - 11, x + 44, y + 11,
                                        fill="#cbd5e1", outline="", stipple="gray25")
        # The hour and the weather, top left, under the danger meter.
        label = self.phase_name()
        if weather:
            label += "  |  " + {"rain": "Rain", "ash": "Ashfall", "mist": "Mist"}[weather]
        top = 38 if MAPS[self.current_map]["encounter_rate"] <= 0 else 68
        width = 34 + 6 * len(label)
        self.round_rect(12, top, 12 + width, top + 24, 9, fill="#0b1424",
                        outline="#334155", width=1)
        icon = "#facc15" if phase in (0, 1) else ("#fb923c" if phase == 2 else "#cbd5e1")
        if phase == 3:
            self.canvas.create_oval(22, top + 6, 36, top + 20, fill=icon, outline="")
            self.canvas.create_oval(27, top + 3, 41, top + 17, fill="#0b1424", outline="")
        else:
            self.canvas.create_oval(22, top + 6, 36, top + 20, fill=icon, outline="")
        self.canvas.create_text(44, top + 12, anchor="w", text=label.upper(),
                                fill="#e2e8f0", font=("Segoe UI", 8, "bold"))

    def npc_reach(self, npc):
        """How far a person walks from home: 0 means they stay put."""
        key = (str(npc.get("id", "")) + " " + str(npc.get("name", ""))).lower()
        if any(w in key for w in ("elder", "smith", "shop", "merchant", "keeper", "boss",
                                  "dragon", "sage", "clerk", "host", "inn", "giver")):
            return 0
        if any(w in key for w in ("guard", "watch", "scout", "ranger", "crier", "sentry")):
            return 2
        if any(w in key for w in ("child", "kid", "lad", "lass", "boy", "girl")):
            return 3
        return 1

    def npc_spot(self, mdata, npc, dx=0, dy=0):
        """A free tile right beside this person, off the player's line, so the player can pass."""
        if dx:
            sides = ((0, -1), (0, 1))
        elif dy:
            sides = ((-1, 0), (1, 0))
        else:
            sides = ((0, 1), (0, -1), (-1, 0), (1, 0))
        for side_x, side_y in sides:
            x, y = npc["x"] + side_x, npc["y"] + side_y
            if self.npc_can_stand(mdata, x, y):
                return (x, y)
        return None

    def npc_can_stand(self, mdata, x, y):
        """A free floor tile with nothing on it."""
        if not (0 <= x < MAP_COLS and 0 <= y < MAP_ROWS):
            return False
        if (x, y) in mdata["exits"]:
            return False
        if mdata["grid"][y][x] in BLOCKED_TILES:
            return False
        if (x, y) == (self.player["x"], self.player["y"]):
            return False
        if any(n["x"] == x and n["y"] == y for n in mdata["npcs"]):
            return False
        if any(c["x"] == x and c["y"] == y for c in mdata["chests"]):
            return False
        if any(s["x"] == x and s["y"] == y for s in mdata["switches"]):
            return False
        if any(p["x"] == x and p["y"] == y and not p.get("taken")
               for p in mdata.get("pickups", [])):
            return False
        return True

    def step_npcs(self):
        """Some people walk a small patch near home. Everyone turns now and then."""
        mdata = MAPS[self.current_map]
        for npc in mdata["npcs"]:
            if npc.get("id") == "dragon_boss" and self.flags["boss_defeated"]:
                continue
            if "dir" not in npc:
                npc["dir"] = npc_seed(npc) % 4
            home = npc.setdefault("home", (npc["x"], npc["y"]))
            reach = self.npc_reach(npc)
            if reach <= 0 or random.random() < 0.55:
                # stay, but look around from time to time
                if random.random() < 0.25:
                    npc["dir"] = random.randrange(4)
                continue
            steps = []
            for dx, dy, d in ((0, -1, 3), (0, 1, 0), (-1, 0, 1), (1, 0, 2)):
                nx, ny = npc["x"] + dx, npc["y"] + dy
                if abs(nx - home[0]) > reach or abs(ny - home[1]) > reach:
                    continue
                if self.npc_can_stand(mdata, nx, ny):
                    steps.append((nx, ny, d))
            if not steps:
                npc["dir"] = random.randrange(4)
                continue
            npc["x"], npc["y"], npc["dir"] = random.choice(steps)

    # ---------------- ROAD EVENTS ----------------
    def open_road_event(self):
        ev = random.choice(ROAD_EVENTS)
        self.event = {"kind": "road", "id": ev["id"], "title": ev["title"],
                      "text": ev["text"], "a": ev["a"], "b": ev["b"]}
        self.draw_event()

    def draw_event(self):
        self.render_map()
        self.mode = "event"
        ev = self.event
        accent = "#f472b6"
        self.panel(90, 120, WIN_W - 90, VIEW_H - 110, fill="#0b0d14", outline=accent,
                   radius=16, width=3)
        self.canvas.create_text(WIN_W // 2, 152, text=ev["title"], fill=accent,
                                font=("Georgia", 16, "bold"))
        self.canvas.create_text(WIN_W // 2, 196, text=ev["text"], fill="#e2e8f0",
                                font=("Segoe UI", 10), width=WIN_W - 240, justify="center")
        for i, side in enumerate(("a", "b")):
            label = ev[side][0]
            y = 300 + i * 52
            self.round_rect(170, y, WIN_W - 170, y + 42, 12, fill="#171b28",
                            outline="#475569", width=1)
            self.canvas.create_text(190, y + 21, anchor="w", text=f"[{i + 1}]  {label}",
                                    fill="#f8fafc", font=("Segoe UI", 10, "bold"))
        self.canvas.create_text(WIN_W // 2, VIEW_H - 128,
                                text="Choose with [1] or [2]. Esc takes the cautious road.",
                                fill="#94a3b8", font=("Segoe UI", 9, "italic"))

    def pick_event(self, side):
        ev = self.event or {}
        label, result, effects = ev[side]
        text = result or "You walk on."
        self.apply_event_effects(effects)
        if self.mode == "battle":
            return
        self.start_dialogue([
            ("Nanni", ("Actor1.png", 2), text),
        ])

    def apply_event_effects(self, effects):
        p = self.player
        if not effects:
            return
        if "gold" in effects:
            p["gold"] = max(0, p["gold"] + effects["gold"])
        if "hp" in effects:
            p["hp"] = max(1, min(p["max_hp"], p["hp"] + effects["hp"]))
        if "mp" in effects:
            p["mp"] = max(0, min(p["max_mp"], p["mp"] + effects["mp"]))
        if "potion" in effects:
            p["potions"] += effects["potion"]
        if "ether" in effects:
            p["ethers"] += effects["ether"]
        if "exp" in effects:
            self.gain_exp(effects["exp"])
        if "fight" in effects and effects["fight"] in ENEMIES:
            self.start_battle(effects["fight"],
                              scale=1.0 + 0.06 * max(0, self.region_of(self.current_map)))

    def region_of(self, mid):
        """Which numbered region a map belongs to. -1 for the old story areas."""
        if mid.startswith(("city_", "road_")):
            return int(mid.split("_")[1])
        if mid.startswith("village_"):
            return int(mid.split("_")[1]) // 2
        for i, reg in enumerate(EXPANSION_REGIONS):
            if mid.startswith(reg["key"] + "_"):
                return i
        return -1

    def draw_world_icon(self, kind, x, y, lit):
        """Small drawn marker: a castle for a city, a house for a village."""
        if kind == "city":
            color = "#fbbf24" if lit else "#7a6631"
            self.canvas.create_rectangle(x - 8, y - 2, x + 8, y + 8, fill=color, outline="")
            self.canvas.create_rectangle(x - 8, y - 9, x - 3, y - 1, fill=color, outline="")
            self.canvas.create_rectangle(x + 3, y - 9, x + 8, y - 1, fill=color, outline="")
            self.canvas.create_rectangle(x - 3, y + 1, x + 3, y + 8, fill="#0b1420", outline="")
        else:
            color = "#4ade80" if lit else "#2f5c42"
            self.canvas.create_polygon(x - 8, y - 1, x, y - 9, x + 8, y - 1, fill=color, outline="")
            self.canvas.create_rectangle(x - 6, y - 1, x + 6, y + 8, fill=color, outline="")
            self.canvas.create_rectangle(x - 2, y + 3, x + 2, y + 8, fill="#0b1420", outline="")

    # ---------------- TRAVELING MERCHANTS ----------------
    def merchant_maps(self):
        """Open maps where a merchant may be met: wild land, roads and towns."""
        out = []
        for mid, m in MAPS.items():
            if mid.startswith("home_"):
                continue
            if m["encounter_rate"] > 0 or mid.startswith(("city_", "village_")) or mid == "village":
                out.append(mid)
        return out

    def merchant_spot(self, mid):
        m = MAPS[mid]
        taken = {(n["x"], n["y"]) for n in m["npcs"]}
        taken |= {(c["x"], c["y"]) for c in m["chests"]}
        taken |= {(s["x"], s["y"]) for s in m["switches"]}
        taken |= {(p["x"], p["y"]) for p in m.get("pickups", [])}
        taken |= set(m["exits"].keys())
        if mid == getattr(self, "current_map", None):
            taken.add((self.player["x"], self.player["y"]))
        spots = [(x, y) for y in range(MAP_ROWS) for x in range(MAP_COLS)
                 if m["grid"][y][x] in ("G", "P", "S", "C") and (x, y) not in taken]
        return random.choice(spots) if spots else None

    def make_merchant(self, i, name, mid, spot):
        wares = [MERCHANT_WARES[(i * 2 + j) % len(MERCHANT_WARES)] for j in range(3)]
        return {
            "id": f"merchant_{i}",
            "name": name,
            "map": mid,
            "x": spot[0], "y": spot[1],
            "sprite": ("People2.png", i % 8, 0),
            "face": ("People2.png", i % 8),
            "color": MERCHANT_COLORS[i % len(MERCHANT_COLORS)],
            "talk": "merchant_talk",
            "line": MERCHANT_LINES[i % len(MERCHANT_LINES)],
            "wares": wares,
        }

    def reset_merchants(self):
        """Put four merchants on four different maps."""
        self.merchants = {}
        pool = self.merchant_maps()
        random.shuffle(pool)
        used = set()
        for i, name in enumerate(MERCHANT_NAMES[:4]):
            for mid in pool:
                if mid in used:
                    continue
                spot = self.merchant_spot(mid)
                if not spot:
                    continue
                self.merchants[name] = self.make_merchant(i, name, mid, spot)
                used.add(mid)
                break

    def move_merchants(self):
        """About half of them set off to another map."""
        for npc in self.merchants.values():
            if random.random() >= 0.5:
                continue
            pool = self.merchant_maps()
            random.shuffle(pool)
            elsewhere = {other["map"] for other in self.merchants.values() if other is not npc}
            for mid in pool:
                if mid in elsewhere:
                    continue
                spot = self.merchant_spot(mid)
                if spot:
                    npc["map"] = mid
                    npc["x"], npc["y"] = spot
                    break

    def merchant_here(self, x, y):
        for npc in self.merchants.values():
            if npc["map"] == self.current_map and npc["x"] == x and npc["y"] == y:
                return npc
        return None

    def open_shop(self, npc):
        self.shop_npc = npc
        self.render_map()
        self.mode = "shop"
        p = self.player

        self.panel(150, 84, WIN_W - 150, VIEW_H - 80, fill="#0b1220", outline="#f59e0b",
                   radius=18, width=3)
        self.canvas.create_text(WIN_W // 2, 116, text=npc["name"], fill="#fbbf24",
                                font=("Georgia", 15, "bold"))
        self.canvas.create_text(WIN_W // 2, 140, text=npc.get("shop_kind", "Traveling Merchant"),
                                fill="#94a3b8", font=("Segoe UI", 9, "italic"))
        self.canvas.create_text(WIN_W // 2, 164, text=npc["line"], fill="#e2e8f0",
                                font=("Segoe UI", 9), width=WIN_W - 380, justify="center")
        self.canvas.create_text(WIN_W // 2, 194,
                                text=f"Your gold: {p['gold']} G    Potions {p['potions']}    "
                                     f"Ethers {p['ethers']}",
                                fill="#38bdf8", font=("Segoe UI", 9, "bold"))

        y = 218
        for i, (label, kind, qty, price) in enumerate(npc["wares"]):
            self.round_rect(190, y, WIN_W - 190, y + 40, 12, fill="#16233a",
                            outline="#64748b", width=1)
            if kind == "weapon":
                shown = f"[{i + 1}]  {label}   (+{qty} ATK)"
            elif kind == "armor":
                shown = f"[{i + 1}]  {label}   (+{qty} DEF)"
            else:
                shown = f"[{i + 1}]  {label}"
            self.canvas.create_text(210, y + 20, anchor="w", text=shown,
                                    fill="#f8fafc", font=("Segoe UI", 10, "bold"))
            self.canvas.create_text(WIN_W - 210, y + 20, anchor="e", text=f"{price} G",
                                    fill="#fbbf24", font=("Segoe UI", 10, "bold"))
            y += 46

        if npc.get("talk") == "town_smith":
            self.round_rect(190, y, WIN_W - 190, y + 40, 12, fill="#1a2436", outline="#64748b",
                            width=1)
            self.canvas.create_text(210, y + 20, anchor="w",
                                    text=f"[S]  Sell old gear ({len(self.stash)} pieces)",
                                    fill="#cbd5e1", font=("Segoe UI", 9, "bold"))
            self.canvas.create_text(WIN_W - 210, y + 20, anchor="e", text=f"+{self.stash_value()} G",
                                    fill="#fbbf24", font=("Segoe UI", 9, "bold"))
            y += 46

        if self.shop_msg:
            self.canvas.create_text(WIN_W // 2, y + 18, text=self.shop_msg, fill="#facc15",
                                    font=("Segoe UI", 9, "bold"), width=WIN_W - 380,
                                    justify="center")
        self.canvas.create_text(WIN_W // 2, VIEW_H - 104, text="[1]-[3] buy      [ESC] leave",
                                fill="#94a3b8", font=("Segoe UI", 9, "italic"))

    def buy_ware(self, idx):
        npc = self.shop_npc
        if not npc or not 0 <= idx < len(npc["wares"]):
            return
        label, kind, qty, price = npc["wares"][idx]
        p = self.player
        if self.is_town(self.current_map):
            price = max(1, int(round(price * (1.0 - self.rep_discount(self.current_map)))))
        price = max(1, int(round(price * (1.0 - self.lore_trade()))))
        if kind == "weapon" and p["weapon_atk"] >= qty:
            self.shop_msg = f"Your {p['weapon']} is already this good. Keep your gold."
            self.open_shop(npc)
            return
        if kind == "armor" and p["armor_def"] >= qty:
            self.shop_msg = f"Your {p['armor']} is already this good. Keep your gold."
            self.open_shop(npc)
            return
        if p["gold"] < price:
            self.shop_msg = f"Not enough gold. {label} costs {price} G."
            self.open_shop(npc)
            return
        p["gold"] -= price
        if kind == "potion":
            p["potions"] += qty
            self.shop_msg = f"Bought {label} for {price} G."
        elif kind == "ether":
            p["ethers"] += qty
            self.shop_msg = f"Bought {label} for {price} G."
        elif kind == "weapon":
            self.set_gear("weapon", f"{label} (+{qty} ATK)", qty)
            self.shop_msg = f"Bought and equipped {label} (+{qty} ATK)."
        else:
            self.set_gear("armor", f"{label} (+{qty} DEF)", qty)
            self.shop_msg = f"Bought and equipped {label} (+{qty} DEF)."
        self.open_shop(npc)

    def draw_home_cells(self, x, y, homes, cols=4):
        """One tiny square for each house of a town."""
        for i, hid in enumerate(homes):
            x1 = x + (i % cols) * 7
            y1 = y + (i // cols) * 7
            lit = hid in self.visited
            self.canvas.create_rectangle(x1, y1, x1 + 5, y1 + 5,
                                         fill="#fcd34d" if lit else "#4a4130", outline="")
            if self.current_map == hid:
                self.canvas.create_rectangle(x1 - 1, y1 - 1, x1 + 6, y1 + 6,
                                             outline="#38bdf8", width=1)

    def draw_player_marker(self, x, y, r=16):
        """The hero in a gold ring: this is where the player stands."""
        self.canvas.create_oval(x - r - 4, y - r - 4, x + r + 4, y + r + 4,
                                fill="", outline="#f59e0b", width=1)
        self.canvas.create_oval(x - r, y - r, x + r, y + r, fill="#0b1a26",
                                outline="#facc15", width=2)
        scale = max(0.3, r / 29.0)
        self.draw_figure(x, y + r * 0.44, "#f8fafc", accent="#38bdf8",
                         scale=scale, hero=True, facing=0)

    TERRAIN = {
        "field": "#22452c", "marsh": "#1e3b35", "stone": "#2c313c", "coast": "#3b3426",
        "forest": "#183629", "crypt": "#27273c", "mountain": "#283040",
        "ruin": "#352e21", "cave": "#2b241d", "throne": "#301e23",
    }

    def draw_terrain_marks(self, theme, x, y, rng):
        """Loose scenery so each region reads as its own land."""
        for _ in range(7):
            px = x + rng.choice([-1, 1]) * rng.randint(30, 66)
            py = y + rng.choice([-1, 1]) * rng.randint(34, 66)
            if theme in ("field", "forest"):
                col = "#2f7048" if theme == "field" else "#245239"
                self.canvas.create_polygon(px - 5, py + 4, px, py - 6, px + 5, py + 4,
                                           fill=col, outline="")
                self.canvas.create_line(px, py + 4, px, py + 8, fill="#1d3a2a", width=2)
            elif theme in ("marsh",):
                self.canvas.create_line(px - 4, py + 6, px - 3, py - 4, fill="#2f6b5f", width=1)
                self.canvas.create_line(px + 2, py + 6, px + 3, py - 2, fill="#2f6b5f", width=1)
            elif theme in ("coast",):
                self.canvas.create_line(px - 6, py, px + 6, py, fill="#4c4531", width=1)
                self.canvas.create_line(px - 4, py + 3, px + 4, py + 3, fill="#4c4531", width=1)
            elif theme in ("stone", "mountain", "cave"):
                self.canvas.create_polygon(px - 5, py + 5, px - 1, py - 5, px + 4, py + 5,
                                           fill="#454e5c", outline="")
            else:
                self.canvas.create_rectangle(px - 4, py - 3, px + 4, py + 6,
                                             fill="#4a4356", outline="")

    def open_world_map(self):
        self.render_map()
        self.mode = "worldmap"

        self.panel(20, 20, WIN_W - 20, VIEW_H - 14, fill="#061019", outline="#0ea5e9", radius=18, width=3)
        self.canvas.create_text(WIN_W // 2, 46, text="WORLD MAP", fill="#38bdf8",
                                font=("Georgia", 16, "bold"))
        self.canvas.create_text(WIN_W // 2, 66,
                                text=f"You are in {MAPS[self.current_map]['name']}"
                                     f"   |   Maps seen {len(self.visited)}/{len(MAPS)}",
                                fill="#94a3b8", font=("Segoe UI", 9))
        here = self.region_of(self.current_map)

        # one land mass with the sea around it
        self.round_rect(34, 80, WIN_W - 34, 474, 26, fill="#12281c", outline="#2f5d3c", width=2)

        xs = [104, 228, 352, 476, 600]
        spots = {}
        for ri in range(10):
            row = 0 if ri < 5 else 1
            spot = (xs[ri] if row == 0 else xs[9 - ri], 190 if row == 0 else 390)
            spots[ri] = spot

        # land patches, one per region
        rng = random.Random(4242)
        ring = ((1.0, 0.0), (0.87, 0.5), (0.5, 0.87), (0.0, 1.0), (-0.5, 0.87), (-0.87, 0.5),
                (-1.0, 0.0), (-0.87, -0.5), (-0.5, -0.87), (0.0, -1.0), (0.5, -0.87), (0.87, -0.5))
        shape_rng = random.Random(9182)
        for ri, reg in enumerate(EXPANSION_REGIONS):
            x, y = spots[ri]
            pts = []
            for ux, uy in ring:
                r = shape_rng.randint(54, 68)
                pts += [x + ux * r, y + uy * r * 0.8]
            self.canvas.create_polygon(pts, smooth=True, fill=self.TERRAIN[reg["theme"]], outline="")
        for ri, reg in enumerate(EXPANSION_REGIONS):
            x, y = spots[ri]
            self.draw_terrain_marks(reg["theme"], x, y, rng)

        # one road across the whole world
        road = [66, 190]
        for ri in range(5):
            road += list(spots[ri])
        road += [676, 200, 704, 290, 676, 340]
        for ri in range(5, 10):
            road += list(spots[ri])
        self.canvas.create_line(*road, smooth=True, fill="#5c4d2c", width=10)
        self.canvas.create_line(*road, smooth=True, fill="#c8b183", width=5)

        for ri, reg in enumerate(EXPANSION_REGIONS):
            ax, ay = spots[ri]
            active = ri == self.region_of(self.current_map)
            city_y = ay - 52
            village_y = ay + 52

            if ri < len(CITY_NAMES):
                lit = f"city_{ri}" in self.visited
                self.canvas.create_line(ax, ay - 14, ax, city_y + 12, fill="#8a7548", width=3)
                for k in range(3):
                    dot_y = city_y + 18 + k * 9
                    road_lit = f"road_{ri}_{k}" in self.visited
                    self.canvas.create_oval(ax - 4, dot_y - 4, ax + 4, dot_y + 4,
                                            fill="#f59e0b" if road_lit else "#5a4a26",
                                            outline="#2a210f", width=1)
                    if self.current_map == f"road_{ri}_{k}":
                        self.draw_player_marker(ax, dot_y)
                self.draw_world_icon("city", ax, city_y, lit)
                self.canvas.create_text(ax, city_y - 20, text=CITY_NAMES[ri],
                                        fill="#fbbf24" if lit else "#9a8850",
                                        font=("Segoe UI", 7, "bold"), width=120, justify="center")
                self.draw_home_cells(ax - 40, city_y - 7, TOWN_HOMES.get(f"city_{ri}", []))
                if self.current_map == f"city_{ri}":
                    self.draw_player_marker(ax, city_y)

            for vi, vx in ((ri * 2, ax - 28), (ri * 2 + 1, ax + 28)):
                if vi >= len(VILLAGE_NAMES):
                    continue
                lit = f"village_{vi}" in self.visited
                self.canvas.create_line(ax, ay + 14, vx, village_y - 11, fill="#3f7d4f", width=2)
                self.draw_world_icon("village", vx, village_y, lit)
                self.canvas.create_text(vx, village_y + 16, text=VILLAGE_NAMES[vi],
                                        fill="#86efac" if lit else "#5f8a6c",
                                        font=("Segoe UI", 7), width=48, justify="center")
                self.draw_home_cells(vx - 14, village_y - 21,
                                     TOWN_HOMES.get(f"village_{vi}", []))
                if self.current_map == f"village_{vi}":
                    self.draw_player_marker(vx, village_y)

            # the region itself: one small square for each of its ten maps
            self.round_rect(ax - 38, ay - 16, ax + 38, ay + 16, 10, fill="#0b1a26",
                            outline="#38bdf8" if active else "#33506b", width=1)
            for rr in range(2):
                for cc in range(5):
                    mid = f"{reg['key']}_{rr}{cc}"
                    x1 = ax - 31 + cc * 13
                    y1 = ay - 12 + rr * 13
                    lit = mid in self.visited
                    self.canvas.create_rectangle(x1, y1, x1 + 11, y1 + 11,
                                                 fill="#38bdf8" if lit else "#1e3350", outline="")
                    if self.current_map == mid:
                        self.canvas.create_rectangle(x1 - 2, y1 - 2, x1 + 13, y1 + 13,
                                                     outline="#facc15", width=2)
            self.round_rect(ax - 60, ay - 9, ax - 42, ay + 9, 7, fill="#0c1c28",
                            outline="#7d95ad", width=1)
            self.canvas.create_text(ax - 51, ay, text=str(ri + 1), fill="#e2e8f0",
                                    font=("Segoe UI", 8, "bold"))

        # the old story maps: every one of them, joined to the road from below
        story = []
        for mid, mdata in MAPS.items():
            if self.region_of(mid) >= 0:
                continue
            if mid.startswith("home_"):
                back = next(iter(mdata["exits"].values()))[0] if mdata["exits"] else ""
                if back != "village":
                    continue
            story.append(mid)
        story.sort()
        sx, sy = 414, 290
        self.canvas.create_line(sx, 264, sx, 196, fill="#64748b", width=1)
        self.round_rect(sx - 54, 262, sx + 54, 312, 9, fill="#0b1626",
                        outline="#475569", width=1)
        self.canvas.create_text(sx, 269, text="OLD WORLD", fill="#94a3b8",
                                font=("Segoe UI", 7, "bold"))
        for idx, mid in enumerate(story):
            x1 = sx - 41 + (idx % 7) * 12
            y1 = 278 + (idx // 7) * 11
            lit = mid in self.visited
            self.canvas.create_rectangle(x1, y1, x1 + 9, y1 + 9,
                                         fill="#94a3b8" if lit else "#26323f", outline="")
            if self.current_map == mid:
                self.canvas.create_rectangle(x1 - 2, y1 - 2, x1 + 11, y1 + 11,
                                             outline="#facc15", width=2)
                self.draw_player_marker(x1 + 4, y1 + 4, r=9)

        self.draw_world_icon("city", 62, 490, True)
        self.canvas.create_text(78, 492, anchor="w", text="city", fill="#94a3b8",
                                font=("Segoe UI", 8))
        self.canvas.create_text(126, 492, anchor="w", text="amber dots = three wild road maps",
                                fill="#94a3b8", font=("Segoe UI", 8))
        self.draw_world_icon("village", 372, 490, True)
        self.canvas.create_text(388, 492, anchor="w", text="village", fill="#94a3b8",
                                font=("Segoe UI", 8))
        self.canvas.create_text(456, 492, anchor="w", text="number = region on the road",
                                fill="#94a3b8", font=("Segoe UI", 8))
        self.canvas.create_text(WIN_W // 2, 514,
                                text="One road runs from the west to the east through all ten regions.\n"
                                     "Small squares are single maps.  Amber squares beside a town are its houses.",


                                fill="#64748b", font=("Segoe UI", 8), justify="center",
                                width=WIN_W - 70)
        self.canvas.create_text(WIN_W // 2, VIEW_H - 30, text="[E] / [ESC] or click here to close",
                                fill="#7c8aa0", font=("Segoe UI", 9, "italic"))

    def slot_info(self, slot):
        path = self.save_path(slot)
        if not os.path.exists(path):
            return None
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
        except Exception:
            return {"broken": True}
        p = data.get("player", {})
        return {
            "broken": False,
            "name": p.get("name", "Nanni"),
            "level": int(p.get("level", 1)),
            "gold": int(p.get("gold", 0)),
            "map": data.get("map_name", data.get("current_map", "?")),
            "quests": int(data.get("side_done", 0)),
            "maps_seen": int(data.get("maps_seen", len(data.get("visited", [])))),
            "play_seconds": float(data.get("play_seconds", 0.0)),
            "saved_at": data.get("saved_at", "unknown time"),
        }

    def slot_rows(self):
        return [148, 228, 308]

    def slot_at(self, x, y):
        if not (230 <= x <= WIN_W - 230):
            return 0
        for i, top in enumerate(self.slot_rows()):
            if top <= y <= top + 74:
                return i + 1
        return 0

    def open_slots(self, action):
        self.render_map()
        self.mode = "slots"
        self.slotAction = action
        title = "SAVE GAME" if action == "save" else "LOAD GAME"

        self.panel(180, 66, WIN_W - 180, VIEW_H - 66, fill="#080f1c", outline="#b45309", radius=20, width=3)
        self.canvas.create_text(WIN_W // 2, 100, text=title, fill="#fbbf24", font=("Georgia", 17, "bold"))
        self.canvas.create_line(WIN_W // 2 - 120, 120, WIN_W // 2 + 120, 120, fill="#b45309", width=2)
        self.canvas.create_text(WIN_W // 2, 134, text="Choose a slot.", fill="#94a3b8", font=("Segoe UI", 9))

        for i, top in enumerate(self.slot_rows()):
            info = self.slot_info(i + 1)
            self.round_rect(230, top, WIN_W - 230, top + 74, 14,
                            fill="#132036",
                            outline="#facc15" if info else "#3b4a61", width=2)
            self.canvas.create_text(WIN_W - 246, top + 12, anchor="e", text=f"[{i + 1}]",
                                    fill="#c084fc", font=("Segoe UI", 10, "bold"))
            if info is None:
                self.canvas.create_text(248, top + 22, anchor="w", text=f"Slot {i + 1}  —  empty",
                                        fill="#7c8aa0", font=("Segoe UI", 11, "bold"))
            elif info.get("broken"):
                self.canvas.create_text(248, top + 22, anchor="w", text=f"Slot {i + 1}  —  damaged save",
                                        fill="#f87171", font=("Segoe UI", 11, "bold"))
            else:
                self.canvas.create_text(248, top + 16, anchor="w",
                                        text=f"Slot {i + 1}  —  Lv.{info['level']} {info['name']}   {info['gold']} G",
                                        fill="#f8fafc", font=("Segoe UI", 11, "bold"))
                self.canvas.create_text(248, top + 38, anchor="w", text=info["map"],
                                        fill="#9fb3cd", font=("Segoe UI", 9))
                self.canvas.create_text(WIN_W - 246, top + 38, anchor="e", text=info["saved_at"],
                                        fill="#9fb3cd", font=("Segoe UI", 9))
                progress = (f"Play {format_duration(info['play_seconds'])}"
                            f"   |   Maps {info['maps_seen']}/{len(MAPS)}"
                            f"   |   Quests {info['quests']}/{self.side_quest_total()}")
                self.canvas.create_text(248, top + 58, anchor="w", text=progress,
                                        fill="#38bdf8", font=("Segoe UI", 9, "bold"))

        used = sum(1 for i in range(1, self.SAVE_SLOTS + 1) if self.slot_info(i) is not None)
        self.canvas.create_text(WIN_W // 2, 398,
                                text=f"{used}/{self.SAVE_SLOTS} slots used   •   saves are stored next to the game",
                                fill="#64748b", font=("Segoe UI", 8, "italic"))
        if self.slotConfirm:
            self.canvas.create_text(WIN_W // 2, 424,
                                    text=f"Slot {self.slotConfirm} already holds a save. Press [Y] to overwrite, [N] to cancel.",
                                    fill="#f87171", font=("Segoe UI", 10, "bold"), width=WIN_W - 460, justify="center")
        if self.slotsMessage:
            self.canvas.create_text(WIN_W // 2, 452, text=self.slotsMessage, fill="#facc15",
                                    font=("Segoe UI", 9, "bold"), width=WIN_W - 460, justify="center")
        self.canvas.create_text(WIN_W // 2, VIEW_H - 96,
                                text="[1]-[3] or click a slot      [ESC] back",
                                fill="#94a3b8", font=("Segoe UI", 9, "italic"))

    def choose_slot(self, slot):
        if self.slotAction == "save":
            if self.slot_info(slot) is not None and self.slotConfirm != slot:
                self.slotConfirm = slot
                self.slotsMessage = ""
                self.open_slots("save")
                return
            self.slotConfirm = 0
            self.save_game(slot)
            self.slotsMessage = self.notice
            self.open_slots("save")
            return
        if self.slot_info(slot) is None:
            self.slotsMessage = f"Slot {slot} is empty."
            self.open_slots("load")
            return
        self.slotConfirm = 0
        if self.load_game(slot):
            self.slotsMessage = ""
            return
        self.slotsMessage = self.notice
        self.open_slots("load")

    # ---------------- INPUT HANDLERS ----------------
    def clicked_row(self, y):
        """Which visible row of the last list was clicked, if any."""
        win = self.row_window
        if not win:
            return None
        if y < win["y0"]:
            return None
        idx = win["start"] + (y - win["y0"]) // win["step"]
        if 0 <= idx < len(win["rows"]):
            return idx
        return None

    def click_row(self, idx):
        """Select a row, and act on it when it is already selected."""
        mode = self.mode
        if mode == "bounty":
            act = idx == self.bounty_sel
            self.bounty_sel = idx
            self.open_bounty()
            if act:
                self.bounty_key("return")
        elif mode == "rematch":
            act = idx == self.rematch_sel
            self.rematch_sel = idx
            self.open_rematch()
            if act:
                self.rematch_key("return")
        elif mode == "deeds":
            self.deed_sel = idx
            self.open_deeds()
        elif mode == "renown":
            self.rep_sel = idx
            self.open_renown()
        elif mode == "journal":
            self.journal_sel = idx
            self.open_journal()
        elif mode == "books":
            act = idx == self.book_sel
            self.book_sel = idx
            self.draw_books()
            if act:
                self.on_key(KeyPress("return"))
        elif mode == "travel":
            act = idx == self.travel_sel
            self.travel_sel = idx
            self.draw_travel()
            if act:
                self.on_key(KeyPress("return"))

    def on_click(self, event):
        x = getattr(event, "x", -1)
        y = getattr(event, "y", -1)

        if self.mode == "worldmap":
            if y >= VIEW_H - 70:
                self.render_map()
            return

        if self.mode == "update":
            box = self.update_button
            if box and box[0] <= x <= box[2] and box[1] <= y <= box[3]:
                self.on_key(KeyPress("return"))
            return

        if self.mode == "menu":
            for x1, y1, x2, y2, k in self.menu_buttons:
                if x1 <= x <= x2 and y1 <= y <= y2:
                    self.on_key(KeyPress(k))
                    return
            for x1, y1, x2, y2, k in getattr(self, "menu_extra", []):
                if x1 <= x <= x2 and y1 <= y <= y2:
                    self.on_key(KeyPress(k))
                    return
            return

        if self.mode in ("bounty", "deeds", "renown", "rematch", "journal", "books", "travel"):
            idx = self.clicked_row(y)
            if idx is not None:
                self.click_row(idx)
            elif self.mode in ("deeds", "renown", "journal", "books"):
                # a click outside the list closes nothing; a click on the footer goes back
                if y >= VIEW_H - 90:
                    self.on_key(KeyPress("escape"))
            return

        if self.mode == "library":
            col = (x - 84) // 60
            row = (y - 106) // 38
            if 0 <= col < 10 and 0 <= row < 10:
                self.lib_sel = row * 10 + col
                self.open_library()
                self.on_key(KeyPress("return"))
            elif y >= VIEW_H - 70:
                self.on_key(KeyPress("escape"))
            return

        if self.mode == "guild":
            for i in range(6):
                x1 = 120 + (i % 3) * 200
                y1 = 126 + (i // 3) * 74
                if x1 <= x <= x1 + 188 and y1 <= y <= y1 + 60:
                    self.on_key(KeyPress(str(i + 1)))
                    return
            if y >= VIEW_H - 90:
                self.on_key(KeyPress("escape"))
            return

        if self.mode == "craft":
            for i in range(len(RECIPES)):
                y1 = 160 + i * 76
                if 120 <= x <= WIN_W - 120 and y1 <= y <= y1 + 62:
                    self.on_key(KeyPress(str(i + 1)))
                    return
            if y >= VIEW_H - 130:
                self.on_key(KeyPress("escape"))
            return

        if self.mode == "room":
            if 340 <= y <= 406:
                self.on_key(KeyPress("1"))
            elif y >= VIEW_H - 110:
                self.on_key(KeyPress("escape"))
            return

        if self.mode == "event":
            if 300 <= y <= 342:
                self.on_key(KeyPress("1"))
            elif 352 <= y <= 394:
                self.on_key(KeyPress("2"))
            return

        if self.mode == "shop":
            if y >= VIEW_H - 140:
                self.shop_npc = None
                self.shop_msg = ""
                self.render_map()
            return

        if self.mode == "slots":
            slot = self.slot_at(x, y)
            if slot:
                self.choose_slot(slot)
            return

        if self.mode == "title":
            self.render_map()
            self.start_dialogue([
                ("Nanni", ("Actor1.png", 2), "Oakhaven Village is unusually quiet today... I should speak with Elder Rowan up north.")
            ])

    def on_key(self, event):
        key = event.keysym.lower()

        if key == "f5":
            if self.mode in ("map", "inventory", "questlog") and self.save_game(1):
                self.render_map()
            return
        if key == "f9" and self.load_game():
            return

        if self.mode == "update":
            if key == "escape" and self.update_state in ("ready", "source", "none", "error", "failed"):
                self.close_update_screen()
            elif key in ("return", "space"):
                if self.update_state == "ready":
                    self.start_update_download()
                elif self.update_state == "source":
                    webbrowser.open((self.update_release or {}).get("page") or UPDATE_PAGE)
                elif self.update_state in ("none", "error", "failed"):
                    self.close_update_screen()
            return

        if self.mode == "menu":
            if key in ("escape", "e", "return"):
                self.render_map()
            elif key == "1":
                self.slotsMessage = ""
                self.slotConfirm = 0
                self.open_slots("save")
            elif key == "2":
                self.slotsMessage = ""
                self.slotConfirm = 0
                self.open_slots("load")
            elif key == "3":
                self.open_world_map()
            elif key == "4":
                self.load_autosave()
            elif key == "5":
                self.open_travel()
            elif key == "6":
                self.book_sel = 0
                self.open_books()
            elif key == "7":
                self.bounty_msg = ""
                self.open_bounty()
            elif key == "8":
                self.open_path()
            elif key == "9":
                self.deed_sel = 0
                self.open_deeds()
            elif key == "0":
                self.rep_sel = 0
                self.open_renown()
            elif key == "r":
                self.rematch_sel = 0
                self.open_rematch()
            elif key == "l":
                self.open_library()
            elif key == "g":
                self.open_guild()
            elif key == "j":
                self.open_journal()
            elif key == "h":
                if self.room_owned:
                    self.open_room()
                else:
                    self.open_guild()
            elif key == "u":
                self.start_update_check(manual=True)
            return

        if self.mode == "worldmap":
            if key in ("escape", "e", "return"):
                self.render_map()
            return

        if self.mode == "slots":
            if key == "escape":
                self.slotConfirm = 0
                self.slotsMessage = ""
                self.open_menu()
            elif key in ("1", "2", "3"):
                self.choose_slot(int(key))
            elif key == "y" and self.slotConfirm:
                slot = self.slotConfirm
                self.slotConfirm = 0
                self.save_game(slot)
                self.slotsMessage = self.notice
                self.open_slots("save")
            elif key == "n" and self.slotConfirm:
                self.slotConfirm = 0
                self.slotsMessage = ""
                self.open_slots("save")
            return

        if self.mode == "title":
            if key in ("return", "space"):
                self.on_click(event)
            elif key == "a":
                self.change_difficulty(1)
            elif key == "right":
                self.change_difficulty(1)
            elif key == "left":
                self.change_difficulty(-1)
            return

        if self.mode == "dialogue":
            if key in ("space", "return", "z"):
                self.advance_dialogue()
            return

        if self.mode == "journal":
            self.journal_key(key)
            return

        if self.mode == "guild":
            self.guild_key(key)
            return

        if self.mode == "craft":
            if key in ("escape", "e"):
                self.open_guild()
            elif key in ("1", "2", "3"):
                self.do_craft(int(key) - 1)
            return

        if self.mode == "room":
            if key in ("escape", "e"):
                self.open_guild()
            elif key == "1":
                self.room_sleep()
            return

        if self.mode == "event":
            if key == "1":
                self._event_open = False
                self.pick_event("a")
            elif key in ("2", "escape"):
                self._event_open = False
                self.pick_event("b")
            return

        if self.mode == "bounty":
            self.bounty_key(key)
            return

        if self.mode == "path":
            if key in ("escape", "e"):
                self.render_map()
            elif key in ("1", "2", "3"):
                self.choose_path(("blade", "shadow", "trickery")[int(key) - 1])
            elif key in ("left", "a", "right", "d"):
                self.pick_sel = (self.pick_sel + 1) % 3
                self.open_path()
            elif key in ("return", "space"):
                self.choose_path(("blade", "shadow", "trickery")[self.pick_sel])
            return

        if self.mode == "deeds":
            if key in ("escape", "e", "b"):
                self.open_menu()
            elif key in ("up", "w"):
                self.deed_sel = max(0, self.deed_sel - 1)
                self.open_deeds()
            elif key in ("down", "s"):
                self.deed_sel = min(len(self.deed_rows()) - 1, self.deed_sel + 1)
                self.open_deeds()
            return

        if self.mode == "renown":
            if key in ("escape", "e", "b"):
                self.open_menu()
            elif key in ("up", "w"):
                self.rep_sel = max(0, self.rep_sel - 1)
                self.open_renown()
            elif key in ("down", "s"):
                self.rep_sel = min(len(self.town_list()) - 1, self.rep_sel + 1)
                self.open_renown()
            return

        if self.mode == "rematch":
            self.rematch_key(key)
            return

        if self.mode == "library":
            if key in ("escape", "e", "b"):
                self.open_menu()
            elif key in ("left", "a"):
                self.lib_sel = (self.lib_sel - 1) % len(BOOK_ORDER)
                self.open_library()
            elif key in ("right", "d"):
                self.lib_sel = (self.lib_sel + 1) % len(BOOK_ORDER)
                self.open_library()
            elif key in ("up", "w"):
                self.lib_sel = (self.lib_sel - 10) % len(BOOK_ORDER)
                self.open_library()
            elif key in ("down", "s"):
                self.lib_sel = (self.lib_sel + 10) % len(BOOK_ORDER)
                self.open_library()
            elif key in ("return", "space"):
                bid = BOOK_ORDER[self.lib_sel]
                if bid in self.books_read:
                    self.open_book(bid, "library")
                else:
                    self.open_library("That shelf is still empty. Find that book in the world.")
            return

        if self.mode == "forge":
            if key in ("escape", "e"):
                self.open_shop(self.shop_npc)
            elif key == "1":
                self.do_forge("atk")
            elif key == "2":
                self.do_forge("def")
            return

        if self.mode == "book":
            pages = BOOKS[self.book_id]["pages"]
            if key in ("escape", "b"):
                if self.book_return == "books":
                    self.open_books()
                elif self.book_return == "library":
                    self.open_library()
                else:
                    self.render_map()
            elif key in ("right", "d", "space"):
                if self.book_page < len(pages) - 1:
                    self.book_page += 1
                    self.draw_book()
            elif key in ("left", "a"):
                if self.book_page > 0:
                    self.book_page -= 1
                    self.draw_book()
            return

        if self.mode == "books":
            owned = [bid for bid in BOOK_ORDER if bid in self.books_read]
            if key in ("escape", "b"):
                self.open_menu()
            elif key in ("up", "w"):
                self.book_sel = max(0, self.book_sel - 1)
                self.draw_books()
            elif key in ("down", "s"):
                self.book_sel = min(max(0, len(owned) - 1), self.book_sel + 1)
                self.draw_books()
            elif key in ("return", "space") and owned:
                self.open_book(owned[self.book_sel], "books")
            return

        if self.mode == "travel":
            if key in ("escape", "e"):
                self.open_menu()
            elif key in ("up", "w"):
                self.travel_sel = max(0, self.travel_sel - 1)
                self.draw_travel()
            elif key in ("down", "s"):
                self.travel_sel = min(len(self.travel_list) - 1, self.travel_sel + 1)
                self.draw_travel()
            elif key in ("return", "space"):
                self.do_travel()
            return

        if self.mode == "help":
            if key in ("escape", "return", "space"):
                self.render_map()
            return

        if self.mode == "levelup":
            if key in ("1", "2", "3", "4"):
                self.apply_level_choice({1: "atk", 2: "def", 3: "hp", 4: "mp"}[int(key)])
            return

        if self.mode == "shop":
            if key in ("escape", "e"):
                self.shop_npc = None
                self.shop_msg = ""
                self.render_map()
            elif key in ("1", "2", "3"):
                self.buy_ware(int(key) - 1)
            elif key == "s":
                self.sell_stash()
            elif key == "m":
                self.pick_sel = 0
                self.open_forge()
            return

        if self.mode == "questlog":
            if key in ("escape", "q"):
                self.render_map()
            elif key in ("left", "a"):
                self.quest_page = max(0, self.quest_page - 1)
                self.draw_quest_log()
            elif key in ("right", "d"):
                self.quest_page += 1
                self.draw_quest_log()
            return

        if self.mode == "inventory":
            if key in ("escape", "i"):
                self.render_map()
            elif key == "q":
                self.draw_quest_log()
            elif key == "1":
                if self.player["potions"] > 0 and self.player["hp"] < self.player["max_hp"]:
                    self.player["potions"] -= 1
                    self.player["hp"] = min(self.player["max_hp"], self.player["hp"] + 55)
                    self.open_inventory()
            elif key == "2":
                if self.player["ethers"] > 0 and self.player["mp"] < self.player["max_mp"]:
                    self.player["ethers"] -= 1
                    self.player["mp"] = min(self.player["max_mp"], self.player["mp"] + 30)
                    self.open_inventory()
            return

        if self.mode == "battle":
            if key == "1":
                self.player_battle_action("attack")
            elif key == "2":
                self.player_battle_action("guard")
            elif key == "3":
                self.player_battle_action("shadowstep")
            elif key == "4":
                self.player_battle_action("smoke")
            elif key == "5":
                self.player_battle_action("potion")
            elif key == "6":
                self.player_battle_action("flee")
            return

        if self.mode == "map":
            if key in ("up", "w"):
                self.try_move(0, -1, 3)
            elif key in ("down", "s"):
                self.try_move(0, 1, 0)
            elif key in ("left", "a"):
                self.try_move(-1, 0, 1)
            elif key in ("right", "d"):
                self.try_move(1, 0, 2)
            elif key in ("space", "return", "z"):
                self.interact()
            elif key == "i":
                self.open_inventory()
            elif key == "q":
                self.draw_quest_log()
            elif key == "e":
                self.open_menu()
            elif key == "t":
                self.travel_sel = 0
                self.open_travel()
            elif key == "escape":
                self.draw_help()


def main():
    try:
        root = tk.Tk()
        RogueNanniGame(root)
        root.mainloop()
    except Exception:
        show_fatal_error(traceback.format_exc())


if __name__ == "__main__":
    main()
