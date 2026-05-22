from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Sequence

from game.generation.classic_dungeon import (
    DOOR_HORIZONTAL_ID,
    DOOR_VERTICAL_ID,
    STAIRS_DOWN_PIECE_A_ID,
    STAIRS_DOWN_PIECE_B_ID,
    STAIRS_DOWN_PIECE_C_ID,
    STAIRS_DOWN_PIECE_D_ID,
)


@dataclass(frozen=True)
class Doorway:
    x: int
    y: int
    direction: str  # "N", "S", "E", "W"


@dataclass
class RoomTemplate:
    """
    Reusable Diablo L1 room template expressed as raw tile IDs.

    - tiles[y][x] stores the Diablo tile ID for the local cell.
    - doorways encode which edges can connect to halls/corridors.
    """

    name: str
    width: int
    height: int
    tiles: List[List[int]]
    doorways: List[Doorway]
    metadata: Dict[str, Any] = field(default_factory=dict)

    def clone(self) -> "RoomTemplate":
        """Deep copy helper so templates can be reused safely."""
        return RoomTemplate(
            name=self.name,
            width=self.width,
            height=self.height,
            tiles=[row[:] for row in self.tiles],
            doorways=list(self.doorways),
            metadata=dict(self.metadata),
        )


def _blank_grid(width: int, height: int, fill: int = 2) -> List[List[int]]:
    return [[fill for _ in range(width)] for _ in range(height)]


def _set_tile(grid: List[List[int]], x: int, y: int, tile_id: int, skip_if: int | None = None) -> None:
    if skip_if is not None and grid[y][x] == skip_if:
        return
    grid[y][x] = tile_id


def build_chamber(top: bool, bottom: bool, left: bool, right: bool) -> RoomTemplate:
    """
    Recreate DRLG_L5GChamber behavior in local space.

    The chamber occupies a 12x12 footprint with a 10x10 walkable core.
    """

    size = 12
    grid = _blank_grid(size, size, fill=2)  # solid walls around the perimeter
    doorways: List[Doorway] = []

    # Interior floors
    for y in range(1, 11):
        for x in range(1, 11):
            grid[y][x] = 13

    # Inner pylons / accents
    for x in (4, 7):
        for y in (4, 7):
            grid[y][x] = 15

    if top:
        _set_tile(grid, 2, 0, 12)
        _set_tile(grid, 3, 0, 12)
        _set_tile(grid, 4, 0, 3)
        _set_tile(grid, 7, 0, 9)
        _set_tile(grid, 8, 0, 12)
        _set_tile(grid, 9, 0, 2)
        doorways.extend([Doorway(4, 0, "N"), Doorway(7, 0, "N")])

    if bottom:
        y = size - 1
        _set_tile(grid, 2, y, 10)
        _set_tile(grid, 3, y, 12)
        _set_tile(grid, 4, y, 8)
        _set_tile(grid, 7, y, 5)
        _set_tile(grid, 8, y, 12)
        _set_tile(grid, 9, y, 21, skip_if=4)
        doorways.extend([Doorway(4, y, "S"), Doorway(7, y, "S")])

    if left:
        _set_tile(grid, 0, 2, 11)
        _set_tile(grid, 0, 3, 11)
        _set_tile(grid, 0, 4, 3)
        _set_tile(grid, 0, 7, 8)
        _set_tile(grid, 0, 8, 11)
        _set_tile(grid, 0, 9, 1)
        doorways.extend([Doorway(0, 4, "W"), Doorway(0, 7, "W")])

    if right:
        x = size - 1
        _set_tile(grid, x, 2, 14)
        _set_tile(grid, x, 3, 11)
        _set_tile(grid, x, 4, 9)
        _set_tile(grid, x, 7, 5)
        _set_tile(grid, x, 8, 11)
        _set_tile(grid, x, 9, 21, skip_if=4)
        doorways.extend([Doorway(x, 4, "E"), Doorway(x, 7, "E")])

    flags = "".join(ch for ch, enabled in zip("TBLR", (top, bottom, left, right)) if enabled) or "NONE"
    return RoomTemplate(
        name=f"L1_CHAMBER_{flags}",
        width=size,
        height=size,
        tiles=grid,
        doorways=doorways,
    )


def build_hall(orientation: str, length: int = 12) -> RoomTemplate:
    """
    Simplified DRLG_L5GHall approximation.

    orientation: "H" (east-west) or "V" (north-south).
    """

    if orientation not in ("H", "V"):
        raise ValueError("orientation must be 'H' or 'V'")

    if orientation == "H":
        height = 4
        width = length
        grid = _blank_grid(width, height, fill=12)
        for y in (1, 2):
            for x in range(width):
                grid[y][x] = 13
        grid[1][0] = DOOR_HORIZONTAL_ID
        grid[2][0] = DOOR_HORIZONTAL_ID
        grid[1][width - 1] = DOOR_VERTICAL_ID
        grid[2][width - 1] = DOOR_VERTICAL_ID
        doorways = [
            Doorway(0, 1, "W"),
            Doorway(0, 2, "W"),
            Doorway(width - 1, 1, "E"),
            Doorway(width - 1, 2, "E"),
        ]
        name = f"L1_HALL_H_{length}"
    else:
        width = 4
        height = length
        grid = _blank_grid(width, height, fill=11)
        for y in range(height):
            for x in (1, 2):
                grid[y][x] = 13
        grid[0][1] = DOOR_VERTICAL_ID
        grid[0][2] = DOOR_VERTICAL_ID
        grid[height - 1][1] = DOOR_HORIZONTAL_ID
        grid[height - 1][2] = DOOR_HORIZONTAL_ID
        doorways = [
            Doorway(1, 0, "N"),
            Doorway(2, 0, "N"),
            Doorway(1, height - 1, "S"),
            Doorway(2, height - 1, "S"),
        ]
        name = f"L1_HALL_V_{length}"

    return RoomTemplate(name=name, width=width, height=height, tiles=grid, doorways=doorways)


def stairs_up_template() -> RoomTemplate:
    tiles = [
        [0, 66, 6, 0],
        [63, 64, 65, 0],
        [0, 67, 68, 0],
        [0, 0, 0, 0],
    ]
    return RoomTemplate(name="L1_STAIRS_UP", width=4, height=4, tiles=tiles, doorways=[])


def stairs_down_template() -> RoomTemplate:
    tiles = [
        [62, 57, 58, 0],
        [61, 59, 60, 0],
        [0, 0, 0, 0],
    ]
    return RoomTemplate(name="L1_STAIRS_DOWN", width=4, height=3, tiles=tiles, doorways=[])


def list_core_templates() -> Sequence[RoomTemplate]:
    """
    Convenience helper for quickly inspecting all base templates that will feed
    the hybrid generator.
    """

    samples = [
        build_chamber(top=True, bottom=True, left=False, right=False),
        build_chamber(top=False, bottom=False, left=True, right=True),
        build_hall("H"),
        build_hall("V"),
        stairs_up_template(),
        stairs_down_template(),
    ]
    return samples


def chamber_variants() -> Sequence[RoomTemplate]:
    """Enumerate all 16 chamber configurations."""

    variants: List[RoomTemplate] = []
    for top in (False, True):
        for bottom in (False, True):
            for left in (False, True):
                for right in (False, True):
                    variants.append(build_chamber(top, bottom, left, right))
    return variants


def template_catalog() -> Dict[str, RoomTemplate]:
    """
    Return a dictionary keyed by template name for quick lookup inside the
    upcoming hybrid generator.
    """

    catalog: Dict[str, RoomTemplate] = {}
    for chamber in chamber_variants():
        catalog[chamber.name] = chamber
    for length in (12, 16):
        catalog[f"L1_HALL_H_{length}"] = build_hall("H", length=length)
        catalog[f"L1_HALL_V_{length}"] = build_hall("V", length=length)
    catalog["L1_STAIRS_UP"] = stairs_up_template()
    catalog["L1_STAIRS_DOWN"] = stairs_down_template()
    return catalog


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
    """Return placeholder rooms so the hybrid generator can exercise mixing."""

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
        if room.tiles[wall_row][x : x + 5] == [2, 2, 2, 2, 2]:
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
