from __future__ import annotations

from typing import List, Sequence, Tuple

from classic_dungeon import (
    DOOR_HORIZONTAL_ID,
    DOOR_VERTICAL_ID,
    STAIRS_DOWN_PIECE_A_ID,
    STAIRS_DOWN_PIECE_B_ID,
    STAIRS_DOWN_PIECE_C_ID,
    STAIRS_DOWN_PIECE_D_ID,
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
    width = max(8, width)
    height = max(8, height)
    room = _build_room("SD_START_ROOM", width, height)

    wall_row = 0
    span_start = None
    preferred_start = max(1, min(width - 5, (width // 2) - 2))
    candidates = [preferred_start] + [x for x in range(1, width - 4) if x != preferred_start]
    for x in candidates:
        if room.tiles[wall_row][x:x + 5] == [2, 2, 2, 2, 2]:
            span_start = x
            break

    if span_start is None:
        span_start = preferred_start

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
    room.metadata["start_stair_cols"] = strip_cols
    room.metadata["start_stair_wall_row"] = wall_row
    return room


def end_room_prefab(width: int = 12, height: int = 12) -> RoomTemplate:
    width = max(4, width)
    height = max(4, height)
    room = _build_room("SD_END_ROOM", width, height)

    center_x = width // 2
    center_y = height // 2
    inner_min_x = 1
    inner_min_y = 1
    inner_max_x = max(inner_min_x + 1, width - 2)
    inner_max_y = max(inner_min_y + 1, height - 2)
    top_left_x = max(inner_min_x, min(inner_max_x - 1, center_x - 1))
    top_left_y = max(inner_min_y, min(inner_max_y - 1, center_y - 1))

    placements = [
        (top_left_x, top_left_y, STAIRS_DOWN_PIECE_A_ID),
        (top_left_x + 1, top_left_y, STAIRS_DOWN_PIECE_B_ID),
        (top_left_x, top_left_y + 1, STAIRS_DOWN_PIECE_C_ID),
        (top_left_x + 1, top_left_y + 1, STAIRS_DOWN_PIECE_D_ID),
    ]
    for px, py, tile_id in placements:
        room.tiles[py][px] = tile_id
    room.metadata["end_stair_origin"] = (top_left_x, top_left_y)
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
