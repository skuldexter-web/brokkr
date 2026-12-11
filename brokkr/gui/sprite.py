"""Brokkr's pixel-art body, built from text grids (no image assets).

The body is drawn as a left half and mirrored. Fills only: the dark outline is
generated. Frames are composed from layers (eyes, mouth, legs, hammer, anvil, fx),
so animation states stay cheap to add. Pure Python - GTK/cairo only in pet.py.
"""

from __future__ import annotations

import random
from functools import lru_cache

W, H = 44, 36
CX = 22  # body centre column (between 21 and 22)

PALETTE: dict[str, tuple[int, int, int]] = {
    "K": (8, 10, 20),        # outline
    "N": (239, 228, 200),    # horn
    "n": (176, 160, 124),    # horn shade
    "H": (98, 112, 138),     # helmet steel
    "h": (178, 194, 220),    # helmet highlight
    "j": (64, 74, 96),       # helmet shade
    "C": (0, 240, 255),      # neon cyan
    "M": (255, 43, 214),     # neon magenta
    "G": (255, 200, 61),     # gold
    "S": (242, 179, 138),    # skin
    "s": (205, 136, 98),     # skin shade
    "b": (120, 44, 18),      # brows / closed eyes
    "E": (0, 240, 255),      # glowing eyes
    "e": (210, 255, 255),    # eye shine
    "B": (222, 98, 40),      # beard
    "y": (255, 152, 77),     # beard highlight
    "r": (166, 62, 24),      # beard shade
    "k": (58, 12, 16),       # open mouth
    "T": (34, 54, 92),       # tunic
    "t": (62, 92, 140),      # tunic light
    "L": (110, 64, 34),      # belt
    "P": (40, 45, 60),       # trousers
    "F": (62, 38, 22),       # boots
    "W": (160, 172, 192),    # hammer steel
    "w": (92, 102, 124),     # hammer steel shade
    "D": (128, 78, 40),      # wood
    "A": (52, 60, 78),       # anvil
    "a": (96, 108, 130),     # anvil highlight
    "X": (233, 253, 255),    # spark core
    "Z": (0, 240, 255),      # sleep Z (fx, no outline)
    "!": (255, 43, 214),     # alert mark (fx)
    "o": (255, 200, 61),     # thinking dots (fx)
}

# fx characters are painted after outlining (no dark border)
FX = set("XZ!o")

# ------------------------------------------------------------------ body (left half)
# 14 columns: index 0 is the outer edge, index 13 touches the centre line.
HALF = [
    "..............",  # 0
    "..............",  # 1
    "N.............",  # 2
    "NN............",  # 3
    "nN............",  # 4
    "nNN.......jHHH",  # 5
    ".nNN....jjHhhH",  # 6
    ".nnNN.jHHHhhHH",  # 7
    "..nnNjHHHHHHHH",  # 8
    "...nnHHHHHHHHH",  # 9
    "....jHHHHHHHHH",  # 10
    "...GCCCMCCCCMC",  # 11
    "...jHHHHHHHHHH",  # 12
    "....sSSSSSSSSS",  # 13
    "....SSSbbbSSSS",  # 14
    "....SSSSSSSSSs",  # 15  eyes go here (layer)
    "....sSSSSSSSSs",  # 16
    "...ySSSSSSSSsS",  # 17
    "...ByBSSSSSSSs",  # 18
    "..yByBBBBBBBBB",  # 19  moustache
    "..BByBBBBBByBB",  # 20
    "..BByBBBBBByBB",  # 21  mouth goes here (layer)
    "..rBByBBrBByBB",  # 22
    ".trBByBBrBByBB",  # 23
    "ttTrByBBrBBBBB",  # 24
    "StTTrBBBrBBBBG",  # 25  braid ring
    "SSTTTrBByBBBBG",  # 26
    "SStTTTrBBByBrT",  # 27  beard forks into two braids
    ".ttTTTTrByBrTT",  # 28
    ".LLLLLLLLLLLGG",  # 29  belt + buckle
    "..TTTTTTTTTTTT",  # 30
    "..tTTTTTTTTTTt",  # 31
]


def _mirror(half: list[str]) -> list[list[str]]:
    rows = []
    for r in half:
        row = r + r[::-1]
        pad = (W - len(row)) // 2
        rows.append(list("." * pad + row + "." * (W - len(row) - pad)))
    while len(rows) < H:
        rows.append(list("." * W))
    return rows


BODY = _mirror(HALF)

# ------------------------------------------------------------------ layers
# (row, col, text) - col is absolute; '.' in text means "leave as is"
Layer = list[tuple[int, int, str]]


def _sym(row: int, half_col: int, text: str) -> Layer:
    """Place text on the left half and its mirror on the right half."""
    left = CX - 14 + half_col
    right = CX + 14 - half_col - len(text)
    return [(row, left, text), (row, right, text[::-1])]


EYES_OPEN = _sym(15, 9, "eE") + _sym(16, 9, "EE")
EYES_WIDE = _sym(14, 9, "EE") + _sym(15, 9, "eE") + _sym(16, 9, "EE")
EYES_CLOSED = _sym(16, 9, "bb")
EYES_HAPPY = _sym(15, 9, "bb") + _sym(16, 8, "b..b")
MOUTH_OPEN = [(21, CX - 2, "kkkk"), (22, CX - 1, "kk")]
MOUTH_SMALL = [(21, CX - 1, "kk")]

LEGS_STAND = _sym(32, 6, "PPPP") + _sym(33, 5, "FFFFFF") + _sym(34, 5, "FFFFFF")
_STAND_L = [_sym(32, 6, "PPPP")[0], _sym(33, 5, "FFFFFF")[0], _sym(34, 5, "FFFFFF")[0]]
_STAND_R = [_sym(32, 6, "PPPP")[1], _sym(33, 5, "FFFFFF")[1], _sym(34, 5, "FFFFFF")[1]]
LEGS_WALK_A = [(32, CX - 9, "FFFFFF"), (33, CX - 9, "FFFFFF")] + _STAND_R   # left boot lifted
LEGS_WALK_B = _STAND_L + [(32, CX + 3, "FFFFFF"), (33, CX + 3, "FFFFFF")]   # right boot lifted

# hammer resting head-down beside the right boot, hand on the handle
HAMMER_REST = [
    (24, 37, "D"), (25, 37, "D"), (26, 36, "SD"), (27, 36, "SD"), (28, 37, "D"),
    (29, 37, "D"), (30, 37, "D"), (31, 34, "wWWWWw"), (32, 34, "WWCWWW"),
    (33, 34, "wWWWWw"), (34, 34, "wwwwww"),
]
# raised over the shoulder (wind-up)
HAMMER_UP = [
    (8, 36, "wWWWw"), (9, 36, "WCWWW"), (10, 36, "WWWWW"), (11, 36, "wwwww"),
    (12, 38, "D"), (13, 38, "D"), (14, 38, "D"), (15, 37, "D"), (16, 37, "D"), (17, 37, "D"),
    (18, 36, "D"), (19, 36, "D"), (20, 36, "D"), (21, 36, "D"), (22, 35, "D"), (23, 35, "D"),
    (24, 35, "D"), (25, 34, "SS"), (26, 34, "SS"),
]
# striking the anvil
HAMMER_DOWN = [
    (25, 34, "SSDD"), (26, 34, "SS.DD"), (27, 38, "DD"), (28, 39, "wWWw"), (29, 39, "WWCW"),
    (30, 39, "wWWw"),
]
ANVIL = [
    (31, 36, "aaaaaaaa"), (32, 37, "AAAAAA"), (33, 38, "AAAA"), (34, 37, "AAAAAA"),
]
FX_SPARKS = [[(27, 42, "X"), (26, 40, "X"), (29, 43, "X")],
             [(26, 43, "X"), (25, 41, "X"), (28, 37, "X")],
             [(27, 38, "X"), (25, 43, "X"), (24, 40, "X")]]
FX_ALERT = [(0, CX - 1, "!!"), (1, CX - 1, "!!"), (2, CX - 1, "!!"), (4, CX - 1, "!!")]
FX_ZZZ = [[(4, 37, "ZZZ"), (5, 38, "Z"), (6, 37, "ZZZ")],
          [(0, 39, "ZZZ"), (1, 40, "Z"), (2, 39, "ZZZ"), (6, 37, "Z")]]
FX_THINK = [[(2, 30, "o")], [(2, 30, "o"), (1, 33, "o")], [(2, 30, "o"), (1, 33, "o"), (0, 36, "o")]]

# frame descriptions per animation state
ANIMS: dict[str, list[dict]] = {
    "idle":  [dict(eyes="open", legs="stand", hammer="rest")] * 6
             + [dict(eyes="closed", legs="stand", hammer="rest")]
             + [dict(eyes="open", legs="stand", hammer="rest", bob=1)] * 5,
    "walk":  [dict(eyes="open", legs="a", hammer="rest", bob=1), dict(eyes="open", legs="stand", hammer="rest"),
              dict(eyes="open", legs="b", hammer="rest", bob=1), dict(eyes="open", legs="stand", hammer="rest")],
    "talk":  [dict(eyes="open", mouth="open", legs="stand", hammer="rest"),
              dict(eyes="open", mouth="small", legs="stand", hammer="rest"),
              dict(eyes="happy", mouth="open", legs="stand", hammer="rest"),
              dict(eyes="open", legs="stand", hammer="rest")],
    "think": [dict(eyes="open", legs="stand", hammer="rest", fx="think0", runes="swap"),
              dict(eyes="open", legs="stand", hammer="rest", fx="think1"),
              dict(eyes="open", legs="stand", hammer="rest", fx="think2", runes="swap"),
              dict(eyes="closed", legs="stand", hammer="rest", fx="think2")],
    "forge": [dict(eyes="open", legs="stand", hammer="up", anvil=True),
              dict(eyes="wide", legs="stand", hammer="down", anvil=True, fx="spark0", bob=1),
              dict(eyes="open", legs="stand", hammer="down", anvil=True, fx="spark1"),
              dict(eyes="open", legs="stand", hammer="up", anvil=True, fx="spark2")],
    "alert": [dict(eyes="wide", legs="stand", hammer="rest", fx="alert"),
              dict(eyes="wide", legs="stand", hammer="rest", fx="alert", bob=1),
              dict(eyes="wide", mouth="small", legs="stand", hammer="rest", fx="alert"),
              dict(eyes="open", legs="stand", hammer="rest")],
    "happy": [dict(eyes="happy", mouth="open", legs="stand", hammer="rest", bob=1),
              dict(eyes="happy", mouth="small", legs="stand", hammer="rest")],
    "sleep": [dict(eyes="closed", legs="stand", hammer="rest", fx="zzz0"),
              dict(eyes="closed", legs="stand", hammer="rest", fx="zzz1", bob=1)],
    "fall":  [dict(eyes="wide", mouth="open", legs="a", hammer="up")],
}
FRAME_MS = {"idle": 260, "walk": 140, "talk": 130, "think": 220, "forge": 150, "alert": 160,
            "happy": 220, "sleep": 700, "fall": 100}

_EYES = {"open": EYES_OPEN, "wide": EYES_WIDE, "closed": EYES_CLOSED, "happy": EYES_HAPPY}
_MOUTH = {"open": MOUTH_OPEN, "small": MOUTH_SMALL}
_LEGS = {"stand": LEGS_STAND, "a": LEGS_WALK_A, "b": LEGS_WALK_B}
_HAMMER = {"rest": HAMMER_REST, "up": HAMMER_UP, "down": HAMMER_DOWN}
_FX = {"alert": FX_ALERT, "zzz0": FX_ZZZ[0], "zzz1": FX_ZZZ[1], "think0": FX_THINK[0],
       "think1": FX_THINK[1], "think2": FX_THINK[2], "spark0": FX_SPARKS[0], "spark1": FX_SPARKS[1],
       "spark2": FX_SPARKS[2]}


def _paint(grid: list[list[str]], layer: Layer) -> None:
    for row, col, text in layer:
        if not 0 <= row < H:
            continue
        for i, ch in enumerate(text):
            c = col + i
            if ch != "." and 0 <= c < W:
                grid[row][c] = ch


def _outline(grid: list[list[str]]) -> None:
    filled = [[ch != "." and ch not in FX for ch in row] for row in grid]
    for y in range(H):
        for x in range(W):
            if filled[y][x]:
                continue
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                nx, ny = x + dx, y + dy
                if 0 <= nx < W and 0 <= ny < H and filled[ny][nx]:
                    grid[y][x] = "K"
                    break


def _key(spec: dict) -> tuple:
    return tuple(sorted(spec.items()))


@lru_cache(maxsize=128)
def _compose_cached(key: tuple) -> tuple[str, ...]:
    spec = dict(key)
    grid = [row[:] for row in BODY]
    if spec.get("runes") == "swap":
        for x in range(W):
            if grid[11][x] == "C":
                grid[11][x] = "M"
            elif grid[11][x] == "M":
                grid[11][x] = "C"
    _paint(grid, _EYES.get(spec.get("eyes", "open"), EYES_OPEN))
    if spec.get("mouth"):
        _paint(grid, _MOUTH[spec["mouth"]])
    _paint(grid, _LEGS.get(spec.get("legs", "stand"), LEGS_STAND))
    if spec.get("anvil"):
        _paint(grid, ANVIL)
    _paint(grid, _HAMMER.get(spec.get("hammer", "rest"), HAMMER_REST))
    _outline(grid)
    fx = spec.get("fx")
    if fx in _FX:
        _paint(grid, _FX[fx])
    bob = int(spec.get("bob", 0))
    if bob:
        # head and body sink one pixel; boots stay planted
        top = [["."] * W for _ in range(bob)]
        moved = top + [r[:] for r in grid[: 31 - bob]]
        grid = moved + grid[31 - bob + bob:]  # rows 31.. (legs) unchanged
        grid = grid[:H]
    return tuple("".join(r) for r in grid)


def compose(spec: dict) -> tuple[str, ...]:
    return _compose_cached(_key(spec))


def frames(state: str) -> list[tuple[str, ...]]:
    return [compose(spec) for spec in ANIMS.get(state, ANIMS["idle"])]


def frame_ms(state: str) -> int:
    return FRAME_MS.get(state, 250)


def to_rgba(grid: tuple[str, ...], flip: bool = False) -> bytes:
    """Straight RGBA bytes (W*H*4)."""
    out = bytearray()
    for row in grid:
        seq = row[::-1] if flip else row
        for ch in seq:
            if ch == ".":
                out += b"\x00\x00\x00\x00"
            else:
                r, g, b = PALETTE.get(ch, (255, 0, 255))
                out += bytes((r, g, b, 255))
    return bytes(out)


def to_cairo_argb(grid: tuple[str, ...], flip: bool = False) -> tuple[bytearray, int]:
    """Premultiplied native-endian ARGB32 (cairo FORMAT_ARGB32, little-endian = BGRA). Returns (data, stride)."""
    stride = W * 4
    out = bytearray(stride * H)
    i = 0
    for row in grid:
        seq = row[::-1] if flip else row
        for ch in seq:
            if ch != ".":
                r, g, b = PALETTE.get(ch, (255, 0, 255))
                out[i:i + 4] = bytes((b, g, r, 255))
            i += 4
    return out, stride


def random_idle_extra() -> str:
    return random.choice(["idle", "idle", "idle", "happy"])
