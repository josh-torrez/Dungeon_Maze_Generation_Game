from __future__ import annotations

from typing import List, Sequence, Tuple

from classic_dungeon import (
    DOOR_HORIZONTAL_ID,
    DOOR_VERTICAL_ID,
    STAIRS_DOWN_ID,
)
from diablo_rooms import Doorway, RoomTemplate


def _build_room(
    name: str,
    width: int,
    height: int,
) -> RoomTemplate:
    grid = [[2 for _ in range(width)] for _ in range(height)]
    for y in range(1, height - 1):
        for x in range(1, width - 1):
            grid[y][x] = 13

    return RoomTemplate(
        name=name,
        width=width,
        height=height,
        tiles=grid,
        doorways=[],
    )


def simple_prefabs() -> List[RoomTemplate]:
    """
    Return a lightweight set of SimpleDungeons-inspired rooms.

    These are placeholders so the hybrid generator can exercise its mixing logic
    before the true Godot prefabs are imported.
    """

    rooms = [
        _build_room("SD_ENTRANCE", 10, 10),
        _build_room("SD_CROSS", 12, 12),
        _build_room("SD_L_HALL", 8, 12),
        _build_room("SD_LONG_HALL", 6, 16),
    ]
    return rooms



def start_room_prefab(width: int = 12, height: int = 12) -> RoomTemplate:
    width = max(2, width)
    height = max(2, height)
    room = _build_room("SD_START_ROOM", width, height)

    wall_row = 0
    span_start = None
    for x in range(1, width - 4):
        if room.tiles[wall_row][x:x + 5] == [2, 2, 2, 2, 2]:
            span_start = x
            break

    if span_start is None:
        span_start = max(1, (width // 2) - 2)

    strip_cols = [span_start + i for i in range(5)]
    center_col = strip_cols[2]
    left_col = strip_cols[1]
    right_col = strip_cols[3]

    room.tiles[min(height - 2, wall_row + 0)][center_col] = 57  # A just below wall
    for col in strip_cols:
        room.tiles[min(height - 1, wall_row + 1)][col] = 13
    room.tiles[min(height - 1, wall_row + 1)][left_col] = 58
    room.tiles[min(height - 1, wall_row + 1)][center_col] = 59
    room.tiles[min(height - 1, wall_row + 1)][right_col] = 60
    return room


def end_room_prefab(width: int = 12, height: int = 12) -> RoomTemplate:
    width = max(2, width)
    height = max(2, height)
    room = _build_room("SD_END_ROOM", width, height)
    wall_row = 0
    span_start = None
    for x in range(1, width - 4):
        if room.tiles[wall_row][x:x + 5] == [2, 2, 2, 2, 2]:
            span_start = x
            break

    if span_start is None:
        span_start = max(1, (width // 2) - 2)

    strip_cols = [span_start + i for i in range(5)]
    center_col = strip_cols[2]

    for col in strip_cols:
        room.tiles[wall_row][col] = 13
    room.tiles[min(height - 2, wall_row + 1)][center_col] = STAIRS_DOWN_ID
    return room
def plug_prefab(direction: str) -> RoomTemplate:
    if direction in ("N", "S"):
        grid = [
            [2, DOOR_VERTICAL_ID, DOOR_VERTICAL_ID, 2],
            [2, 12, 12, 2],
            [2, 12, 12, 2],
            [2, 2, 2, 2],
        ]
        doorway = Doorway(1, 0, direction) if direction == "N" else Doorway(1, 3, direction)
        name = f"SD_PLUG_{direction}"
        room = RoomTemplate(name=name, width=4, height=4, tiles=grid, doorways=[doorway])
    else:
        grid = [
            [2, DOOR_HORIZONTAL_ID, 2, 2],
            [2, 12, 12, 2],
            [2, 12, 12, 2],
            [2, 2, 2, 2],
        ]
        doorway = Doorway(0, 1, direction) if direction == "W" else Doorway(3, 1, direction)
        name = f"SD_PLUG_{direction}"
        room = RoomTemplate(name=name, width=4, height=4, tiles=grid, doorways=[doorway])
    return room
