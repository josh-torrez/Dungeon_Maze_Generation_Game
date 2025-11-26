# boss_rooms.py

from __future__ import annotations
from dataclasses import dataclass
from typing import List, Tuple
import random


@dataclass
class BossRoomPattern:
    """
    Defines a boss room layout in local room coordinates.

    width, height: size of the room in tiles
    pillars: list of (x, y) offsets inside the room
             with 0 <= x < width, 0 <= y < height
    """
    width: int
    height: int
    pillars: List[Tuple[int, int]]


def _make_long_hallway_with_pillars() -> BossRoomPattern:
    """
    Long hallway boss room:
      - rectangular, tall in the Y direction
      - 5 pillars on each side (10 total)
      - clear walkway in the center
    """
    width = 10   # X dimension (left-right inside room)
    height = 20  # Y dimension (top-bottom inside room)

    # Choose pillar x positions near left/right walls
    left_x = 2
    right_x = width - 3  # 7 when width=10

    # Spread 5 pillars along the length of the hallway
    # Keep some margin at top/bottom so they aren't on the edges
    pillar_rows = [3, 6, 9, 12, 15]  # 5 positions along Y

    pillars: List[Tuple[int, int]] = []
    for py in pillar_rows:
        pillars.append((left_x, py))
        pillars.append((right_x, py))

    return BossRoomPattern(width=width, height=height, pillars=pillars)


# List of all boss room patterns you can pick from
BOSS_ROOM_PATTERNS: List[BossRoomPattern] = [
    _make_long_hallway_with_pillars(),
    # add more patterns here later
]


def choose_boss_pattern(rng: random.Random | None = None) -> BossRoomPattern:
    """
    Helper to pick a boss room pattern (for future expansion).
    Right now it just returns one of BOSS_ROOM_PATTERNS at random.
    """
    if rng is None:
        rng = random
    return rng.choice(BOSS_ROOM_PATTERNS)