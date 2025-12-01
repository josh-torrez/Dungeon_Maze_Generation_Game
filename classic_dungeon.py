from __future__ import annotations

from typing import List, Optional

from dungeon_layout import DungeonGenerationConfig, DungeonLayout, TileType


FLOOR_ID = 1
WALL_ID = 2
DOOR_VERTICAL_ID = 3
STAIRS_UP_ID = 4
STAIRS_DOWN_ID = 62
STAIRS_DOWN_PIECE_A_ID = 70
STAIRS_DOWN_PIECE_B_ID = 71
STAIRS_DOWN_PIECE_C_ID = 72
STAIRS_DOWN_PIECE_D_ID = 73
PILLAR_ID = 5
DOOR_HORIZONTAL_ID = 6

EDGE_N = 1
EDGE_W = 2
EDGE_S = 4
EDGE_E = 8


# Backwards compatibility for existing imports
ClassicDungeon = DungeonLayout


def classify_tile(tile_id: int) -> TileType:
    if tile_id == FLOOR_ID:
        return TileType.FLOOR
    if tile_id in (DOOR_HORIZONTAL_ID, DOOR_VERTICAL_ID):
        return TileType.DOOR
    if tile_id == STAIRS_UP_ID:
        return TileType.STAIRS_UP
    if tile_id == STAIRS_DOWN_ID:
        return TileType.STAIRS_DOWN
    if tile_id == PILLAR_ID:
        return TileType.PILLAR
    return TileType.FLOOR


def _partition_axis(total: int, rooms: int, min_inner: int) -> tuple[List[int], List[int]]:
    """
    Split an axis of length `total` into `rooms` interior spans separated by single-tile walls.
    Returns (widths, interior_starts). Walls always occupy one column/row between interiors.
    """
    rooms = max(1, rooms)
    # Reserve one wall before each room plus an outer wall.
    available = total - (rooms + 1)
    if available <= 0:
        # Degenerate grid: fall back to single room occupying the full span minus borders.
        widths = [max(1, total - 2)]
        return widths, [1]

    base = max(min_inner, available // rooms)
    # If min_inner overflows the axis, clamp back down to what fits.
    if base * rooms + (rooms + 1) > total:
        base = max(1, available // rooms)

    widths = [base] * rooms
    used = base * rooms
    remainder = available - used

    idx = 0
    while remainder > 0:
        widths[idx % rooms] += 1
        remainder -= 1
        idx += 1

    starts: List[int] = []
    cursor = 1  # leave one wall column at the beginning
    for span in widths:
        starts.append(cursor)
        cursor += span + 1  # advance interior plus the wall that follows
    return widths, starts


def _door_span(length: int) -> int:
    """Choose how many tiles a door opening should use for a given wall length."""
    if length >= 6:
        return 3
    if length >= 4:
        return 2
    return 1


def _carve_vertical_doors(
    tiles: List[List[int]],
    ownership: List[List[int | str | None]],
    col_starts: List[int],
    col_widths: List[int],
    row_starts: List[int],
    row_heights: List[int],
) -> None:
    """Open east/west passages (use DOOR_HORIZONTAL_ID) between column neighbors."""
    cols = len(col_widths)
    rows = len(row_heights)
    for cx in range(cols - 1):
        wall_x = col_starts[cx] + col_widths[cx]
        for rz in range(rows):
            y0 = row_starts[rz]
            y1 = y0 + row_heights[rz]
            span = y1 - y0
            door_len = min(_door_span(span), span - 1)
            if door_len <= 0:
                continue

            mid = y0 + span // 2 - door_len // 2
            low = y0 + 1
            high = y1 - door_len - 1
            if high < low:
                high = low
            door_y = min(max(mid, low), high)

            for offset in range(door_len):
                ty = door_y + offset
                tiles[wall_x][ty] = DOOR_HORIZONTAL_ID
                ownership[wall_x][ty] = "door"


def _carve_horizontal_doors(
    tiles: List[List[int]],
    ownership: List[List[int | str | None]],
    col_starts: List[int],
    col_widths: List[int],
    row_starts: List[int],
    row_heights: List[int],
) -> None:
    """Open north/south passages (use DOOR_VERTICAL_ID) between row neighbors."""
    cols = len(col_widths)
    rows = len(row_heights)
    for rz in range(rows - 1):
        wall_y = row_starts[rz] + row_heights[rz]
        for cx in range(cols):
            x0 = col_starts[cx]
            x1 = x0 + col_widths[cx]
            span = x1 - x0
            door_len = min(_door_span(span), span - 1)
            if door_len <= 0:
                continue

            mid = x0 + span // 2 - door_len // 2
            low = x0 + 1
            high = x1 - door_len - 1
            if high < low:
                high = low
            door_x = min(max(mid, low), high)

            for offset in range(door_len):
                tx = door_x + offset
                tiles[tx][wall_y] = DOOR_VERTICAL_ID
                ownership[tx][wall_y] = "door"


def _fill_rooms(
    ownership: List[List[int | str | None]],
    col_starts: List[int],
    col_widths: List[int],
    row_starts: List[int],
    row_heights: List[int],
) -> List[tuple[int, int, int, int]]:
    """Track interior rectangles for every room slot."""
    rooms: List[tuple[int, int, int, int]] = []
    cols = len(col_widths)
    rows = len(row_heights)
    room_id = 1
    for cx in range(cols):
        for rz in range(rows):
            x0 = col_starts[cx]
            x1 = x0 + col_widths[cx]
            y0 = row_starts[rz]
            y1 = y0 + row_heights[rz]
            for x in range(x0, x1):
                for y in range(y0, y1):
                    ownership[x][y] = room_id
            rooms.append((x0, y0, x1, y1))
            room_id += 1
    return rooms


def _build_edges(
    ownership: List[List[int | str | None]],
    width: int,
    height: int,
) -> tuple[List[List[int]], set[tuple[int, int]]]:
    edge_map = [[0 for _ in range(height)] for _ in range(width)]
    wall_slots: set[tuple[int, int]] = set()

    def walkable(x: int, y: int) -> bool:
        if not (0 <= x < width and 0 <= y < height):
            return False
        return ownership[x][y] is not None

    def seam_owner(x: int, y: int, dx: int, dy: int) -> bool | None:
        """
        Return True if (x, y) should own this seam edge, False if the opposite side should,
        or None if this edge is not an interior seam.
        """
        nx, ny = x + dx, y + dy
        if not (0 <= nx < width and 0 <= ny < height):
            return None
        neighbor = ownership[nx][ny]
        if neighbor is not None:
            return None

        bx, by = nx + dx, ny + dy
        if not (0 <= bx < width and 0 <= by < height):
            return None
        if ownership[bx][by] is None:
            return None

        # There is walkable space on the far side -> interior seam.
        if dx > 0 or dy > 0:
            return True
        if dx < 0 or dy < 0:
            return False
        return None

    def should_mark(x: int, y: int, dx: int, dy: int) -> bool:
        if not walkable(x, y):
            return False
        nx, ny = x + dx, y + dy
        if walkable(nx, ny):
            return False
        owner = seam_owner(x, y, dx, dy)
        if owner is None:
            return True
        return owner

    for x in range(width):
        for y in range(height):
            bits = 0
            if should_mark(x, y, 0, -1):
                bits |= EDGE_N
            if should_mark(x, y, -1, 0):
                bits |= EDGE_W
            if should_mark(x, y, 0, 1):
                bits |= EDGE_S
            if should_mark(x, y, 1, 0):
                bits |= EDGE_E
            edge_map[x][y] = bits

    return edge_map, wall_slots

def generate_classic_level(
    width: int = 80,
    height: int = 80,
    enable_boss_room: bool = False,
    config: Optional[DungeonGenerationConfig] = None,
) -> DungeonLayout:
    """
    Build a simple rectangular dungeon layout (pre-hybrid).

    Parameters still mirror the original helper, but an optional
    DungeonGenerationConfig can override width/height/boss toggles so future
    generators can share a single entry point.
    """
    if config is not None:
        width = config.width
        height = config.height
        enable_boss_room = config.enable_boss_room

    width = max(width, 12)
    height = max(height, 12)

    # Determine how many rooms we can tile along each axis (keep it bounded for performance).
    room_cols = max(1, min(6, max(1, width // 12)))
    room_rows = max(1, min(6, max(1, height // 10)))

    col_widths, col_starts = _partition_axis(width, room_cols, min_inner=6)
    row_heights, row_starts = _partition_axis(height, room_rows, min_inner=6)

    tiles: List[List[int]] = [[FLOOR_ID for _ in range(height)] for _ in range(width)]
    ownership: List[List[int | str | None]] = [
        [None for _ in range(height)] for _ in range(width)
    ]

    rooms = _fill_rooms(ownership, col_starts, col_widths, row_starts, row_heights)
    _carve_vertical_doors(tiles, ownership, col_starts, col_widths, row_starts, row_heights)
    _carve_horizontal_doors(tiles, ownership, col_starts, col_widths, row_starts, row_heights)

    # Place stairs roughly in the last room's center.
    last_x0, last_y0, last_x1, last_y1 = rooms[-1]
    stair_x = (last_x0 + last_x1) // 2
    stair_y = (last_y0 + last_y1) // 2
    tiles[stair_x][stair_y] = STAIRS_UP_ID
    ownership[stair_x][stair_y] = "stairs_up"

    edge_map, wall_slots = _build_edges(ownership, width, height)

    classes = [
        [classify_tile(tiles[x][y]) for y in range(height)]
        for x in range(width)
    ]

    layout = DungeonLayout(
        width=width,
        height=height,
        tiles=tiles,
        classes=classes,
        edge_map=edge_map,
        wall_slots=wall_slots,
        metadata={"enable_boss_room": enable_boss_room},
    )
    return layout
