# classic_dungeon.py

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum, auto
from typing import List
import random

from boss_rooms import BossRoomPattern, BOSS_ROOM_PATTERNS, choose_boss_pattern


class TileType(Enum):
    VOID = auto()
    FLOOR = auto()
    WALL = auto()
    DOOR = auto()
    STAIRS_UP = auto()
    STAIRS_DOWN = auto()
    PILLAR = auto()  # pillar tile for boss rooms

# Shared tile IDs (exported for adapter/draw logic)
DOOR_RIGHT_ID = 3   # north-band door (corridor vertical)
DOOR_LEFT_ID = 6    # west-band door (corridor horizontal)
WALL_RIGHT_ID = 7   # oriented wall (north-band, rendered like door_right)
WALL_LEFT_ID = 8    # oriented wall (west-band, rendered like door_left)


@dataclass
class ClassicDungeon:
    width: int
    height: int
    tiles: List[List[int]]          # raw IDs: 0, 1, 2, 3, 4, 5
    classes: List[List[TileType]]


# -------- ID → TileType mapping --------


def classify_tile(tile_id: int) -> TileType:
    """
    Internal ID convention:
      0 = solid / void
      1 = floor
      2 = wall
      3 = door (right-facing / north-band)
      6 = door (left-facing / west-band)
      7 = oriented wall (north-band)
      8 = oriented wall (west-band)
      4 = stairs
      5 = pillar
    """
    if tile_id == 0:
        return TileType.VOID
    if tile_id == 1:
        return TileType.FLOOR
    if tile_id == 2:
        return TileType.WALL
    if tile_id == 3:
        return TileType.DOOR
    if tile_id == 6:
        return TileType.DOOR
    if tile_id == 7:
        return TileType.WALL
    if tile_id == 8:
        return TileType.WALL
    if tile_id == 4:
        return TileType.STAIRS_UP
    if tile_id == 5:
        return TileType.PILLAR
    return TileType.WALL


@dataclass
class Room:
    x: int
    y: int
    w: int
    h: int


def generate_classic_level(
    width: int = 80,
    height: int = 80,
    enable_boss_room: bool = True,
) -> ClassicDungeon:
    """
    Simple L1-flavored generator:
      - solid map
      - seed room in center
      - random non-overlapping rooms
      - if boss enabled: boss “pillar room” ALWAYS exists, attached to farthest room
      - L-shaped corridors connecting rooms
      - auto walls around floors
      - doors in 1-tile choke points (sparse, not carpets)
      - if boss enabled: stairs in boss room
        else: stairs in farthest normal room from seed
    """
    # Tile IDs
    FLOOR_ID = 1
    WALL_ID = 2
    STAIRS_ID = 4
    PILLAR_ID = 5

    # Start solid
    tiles: List[List[int]] = [[0 for _ in range(height)] for _ in range(width)]
    rng = random.Random()

    # -------- helpers --------

    def in_bounds(x: int, y: int) -> bool:
        return 0 <= x < width and 0 <= y < height

    def carve_room(room: Room) -> None:
        for j in range(room.h):
            for i in range(room.w):
                tx = room.x + i
                ty = room.y + j
                if in_bounds(tx, ty):
                    tiles[tx][ty] = FLOOR_ID

    def rooms_overlap(a: Room, b: Room, padding: int = 1) -> bool:
        ax1 = a.x - padding
        ay1 = a.y - padding
        ax2 = a.x + a.w + padding
        ay2 = a.y + a.h + padding

        bx1 = b.x
        by1 = b.y
        bx2 = b.x + b.w
        by2 = b.y + b.h

        if ax1 >= bx2 or bx1 >= ax2:
            return False
        if ay1 >= by2 or by1 >= ay2:
            return False
        return True

    def valid_room(new_room: Room, existing: List[Room]) -> bool:
        # keep 1-tile border from map edges
        if new_room.x < 1 or new_room.y < 1:
            return False
        if new_room.x + new_room.w >= width - 1:
            return False
        if new_room.y + new_room.h >= height - 1:
            return False

        # avoid overlapping existing rooms (with padding)
        for r in existing:
            if rooms_overlap(new_room, r, padding=1):
                return False
        return True

    def room_center(room: Room) -> tuple[int, int]:
        return room.x + room.w // 2, room.y + room.h // 2

    def carve_corridor(ax: int, ay: int, bx: int, by: int) -> None:
        """
        Carve an L-shaped corridor between (ax, ay) and (bx, by).
        Order (H then V or V then H) is randomized for variety.
        """
        if rng.random() < 0.5:
            # Horizontal then vertical
            for x in range(min(ax, bx), max(ax, bx) + 1):
                if in_bounds(x, ay):
                    tiles[x][ay] = FLOOR_ID
            for y in range(min(ay, by), max(ay, by) + 1):
                if in_bounds(bx, y):
                    tiles[bx][y] = FLOOR_ID
        else:
            # Vertical then horizontal
            for y in range(min(ay, by), max(ay, by) + 1):
                if in_bounds(ax, y):
                    tiles[ax][y] = FLOOR_ID
            for x in range(min(ax, bx), max(ax, bx) + 1):
                if in_bounds(x, by):
                    tiles[x][by] = FLOOR_ID

    def carve_boss_room(room: Room, pattern: BossRoomPattern) -> None:
        """
        Fill the room area with floor, then place pillars according to pattern.
        """
        carve_room(room)
        for px, py in pattern.pillars:
            tx = room.x + px
            ty = room.y + py
            if in_bounds(tx, ty):
                tiles[tx][ty] = PILLAR_ID

    def manhattan(a: tuple[int, int], b: tuple[int, int]) -> int:
        return abs(a[0] - b[0]) + abs(a[1] - b[1])

    # ----- Seed room in center -----

    rooms: List[Room] = []
    base_w = max(6, width // 5)
    base_h = max(6, height // 5)
    if base_w % 2 == 1:
        base_w += 1
    if base_h % 2 == 1:
        base_h += 1

    cx = width // 2 - base_w // 2
    cy = height // 2 - base_h // 2

    seed = Room(cx, cy, base_w, base_h)
    carve_room(seed)
    rooms.append(seed)

    # ----- Grow more rooms around the seed (normal rooms first) -----

    max_rooms = 40
    min_room_size = 4
    max_room_size = 12

    for _ in range(200):
        if len(rooms) >= max_rooms:
            break

        parent = rng.choice(rooms)
        px, py = room_center(parent)

        w = rng.randint(min_room_size, max_room_size)
        h = rng.randint(min_room_size, max_room_size)
        if w % 2 == 1:
            w += 1
        if h % 2 == 1:
            h += 1

        direction = rng.randint(0, 3)  # 0=L,1=R,2=U,3=D

        if direction == 0:  # left
            x = parent.x - w - 1
            y = py - h // 2
        elif direction == 1:  # right
            x = parent.x + parent.w + 1
            y = py - h // 2
        elif direction == 2:  # up
            x = px - w // 2
            y = parent.y - h - 1
        else:  # down
            x = px - w // 2
            y = parent.y + parent.h + 1

        new_room = Room(x, y, w, h)
        if not valid_room(new_room, rooms):
            continue

        carve_room(new_room)
        rooms.append(new_room)

        nx, ny = room_center(new_room)
        carve_corridor(px, py, nx, ny)

    # ----- Boss room: ALWAYS spawn when enabled, with padding & solid area -----

    boss_room: Room | None = None

    if enable_boss_room and BOSS_ROOM_PATTERNS:
        pattern = choose_boss_pattern(rng)
        bw, bh = pattern.width, pattern.height

        seed_cx, seed_cy = room_center(seed)

        # Collect all valid ways to attach boss room to ANY existing room,
        # using the same 1-tile padding as normal rooms AND requiring
        # that the boss rectangle sits entirely in solid (0) tiles.
        candidates: list[tuple[int, Room, Room]] = []  # (dist_from_seed, parent_room, boss_candidate)

        for parent in rooms:
            px, py = room_center(parent)

            for direction in (0, 1, 2, 3):  # 0=L,1=R,2=U,3=D
                if direction == 0:  # left
                    x = parent.x - bw - 1
                    y = py - bh // 2
                elif direction == 1:  # right
                    x = parent.x + parent.w + 1
                    y = py - bh // 2
                elif direction == 2:  # up
                    x = px - bw // 2
                    y = parent.y - bh - 1
                else:  # down
                    x = px - bw // 2
                    y = parent.y + parent.h + 1

                candidate = Room(x, y, bw, bh)
                if not valid_room(candidate, rooms):
                    continue

                # NEW: require that the whole boss area is currently solid (tiles == 0)
                solid_ok = True
                for yy in range(candidate.y, candidate.y + candidate.h):
                    for xx in range(candidate.x, candidate.x + candidate.w):
                        if not in_bounds(xx, yy) or tiles[xx][yy] != 0:
                            solid_ok = False
                            break
                    if not solid_ok:
                        break
                if not solid_ok:
                    continue

                cx2, cy2 = room_center(candidate)
                dist = manhattan((seed_cx, seed_cy), (cx2, cy2))
                candidates.append((dist, parent, candidate))

        if candidates:
            # Choose the valid candidate whose center is farthest from the seed
            candidates.sort(key=lambda tup: tup[0])
            _, parent_room, boss_room = candidates[-1]

            carve_boss_room(boss_room, pattern)
            rooms.append(boss_room)

            # Connect parent room center to boss room center (moderate corridor)
            px, py = room_center(parent_room)
            bx, by = room_center(boss_room)
            carve_corridor(px, py, bx, by)

        else:
            # EXTREMELY crowded map: fall back by carving boss area *inside* the farthest room.
            far_room = seed
            far_dist = -1
            for r in rooms:
                rcx, rcy = room_center(r)
                d = manhattan((seed_cx, seed_cy), (rcx, rcy))
                if d > far_dist:
                    far_dist = d
                    far_room = r

            # Fit boss pattern (or a clamped version) inside far_room
            inner_w = min(bw, max(2, far_room.w - 4))
            inner_h = min(bh, max(2, far_room.h - 4))
            rcx, rcy = room_center(far_room)
            bx = rcx - inner_w // 2
            by = rcy - inner_h // 2

            boss_room = Room(bx, by, inner_w, inner_h)
            carve_boss_room(boss_room, pattern)
            rooms.append(boss_room)
            # No extra corridor needed, it's embedded as a boss area inside that room.

    # ----- Remove room padding before walls/doors -----

    def fill_single_tile_voids() -> None:
        """Fill 1-tile-wide gaps sandwiched between rooms/corridors."""
        passable = {FLOOR_ID, DOOR_RIGHT_ID, DOOR_LEFT_ID, STAIRS_ID, PILLAR_ID}
        changed = True
        while changed:
            changed = False
            for x in range(1, width - 1):
                for y in range(1, height - 1):
                    if tiles[x][y] != 0:
                        continue
                    horizontal = tiles[x - 1][y] in passable and tiles[x + 1][y] in passable
                    vertical = tiles[x][y - 1] in passable and tiles[x][y + 1] in passable
                    if horizontal or vertical:
                        tiles[x][y] = FLOOR_ID
                        changed = True

    fill_single_tile_voids()

    def fill_small_gaps(max_len: int = 2) -> None:
        """Fill narrow void runs (<= max_len) that sit between passable tiles."""
        passable = {FLOOR_ID, DOOR_RIGHT_ID, DOOR_LEFT_ID, STAIRS_ID, PILLAR_ID}

        # Horizontal runs
        for y in range(1, height - 1):
            x = 1
            while x < width - 1:
                if tiles[x][y] != 0:
                    x += 1
                    continue
                start = x
                while x < width - 1 and tiles[x][y] == 0:
                    x += 1
                end = x - 1
                length = end - start + 1
                left_pass = tiles[start - 1][y] in passable
                right_pass = tiles[end + 1][y] in passable
                if length <= max_len and left_pass and right_pass:
                    for xx in range(start, end + 1):
                        tiles[xx][y] = FLOOR_ID

        # Vertical runs
        for x in range(1, width - 1):
            y = 1
            while y < height - 1:
                if tiles[x][y] != 0:
                    y += 1
                    continue
                start = y
                while y < height - 1 and tiles[x][y] == 0:
                    y += 1
                end = y - 1
                length = end - start + 1
                top_pass = tiles[x][start - 1] in passable
                bot_pass = tiles[x][end + 1] in passable
                if length <= max_len and top_pass and bot_pass:
                    for yy in range(start, end + 1):
                        tiles[x][yy] = FLOOR_ID

    fill_small_gaps(max_len=2)

    def add_shared_walls_with_doors() -> None:
        """
        If two rooms end up touching after padding removal, convert the shared
        1-tile strip into walls and add a doorway (1-5 tiles wide) centered
        along the overlap so the rooms stay sectioned off but still connect.
        """

        def carve_vertical_strip(seam_x: int, y0: int, y1: int) -> None:
            start_y = max(0, y0)
            end_y = min(height, y1)
            length = end_y - start_y
            if length <= 0:
                return
            for y in range(start_y, end_y):
                tiles[seam_x][y] = WALL_ID
            # keep walls on both ends when span allows
            door_len = min(5, max(1, length - 2))
            door_start = start_y + (length - door_len) // 2
            for y in range(door_start, door_start + door_len):
                tiles[seam_x][y] = DOOR_LEFT_ID

        def carve_horizontal_strip(seam_y: int, x0: int, x1: int) -> None:
            start_x = max(0, x0)
            end_x = min(width, x1)
            length = end_x - start_x
            if length <= 0:
                return
            for x in range(start_x, end_x):
                tiles[x][seam_y] = WALL_ID
            door_len = min(5, max(1, length - 2))
            door_start = start_x + (length - door_len) // 2
            for x in range(door_start, door_start + door_len):
                tiles[x][seam_y] = DOOR_RIGHT_ID

        for i, room_a in enumerate(rooms):
            for room_b in rooms[i + 1:]:
                # Vertical seam (rooms touching horizontally with 1-tile gap that was filled)
                if room_a.x + room_a.w == room_b.x - 1 or room_b.x + room_b.w == room_a.x - 1:
                    seam_x = room_a.x + room_a.w if room_a.x < room_b.x else room_b.x + room_b.w
                    overlap_y0 = max(room_a.y, room_b.y)
                    overlap_y1 = min(room_a.y + room_a.h, room_b.y + room_b.h)
                    carve_vertical_strip(seam_x, overlap_y0, overlap_y1)

                # Horizontal seam (rooms touching vertically)
                if room_a.y + room_a.h == room_b.y - 1 or room_b.y + room_b.h == room_a.y - 1:
                    seam_y = room_a.y + room_a.h if room_a.y < room_b.y else room_b.y + room_b.h
                    overlap_x0 = max(room_a.x, room_b.x)
                    overlap_x1 = min(room_a.x + room_a.w, room_b.x + room_b.w)
                    carve_horizontal_strip(seam_y, overlap_x0, overlap_x1)

    add_shared_walls_with_doors()

    # ----- Auto walls around floors -----

    def is_floor(x: int, y: int) -> bool:
        return in_bounds(x, y) and tiles[x][y] == FLOOR_ID

    # Wrap every floor region in a one-tile-thick WALL border
    for x in range(width):
        for y in range(height):
            if tiles[x][y] != 0:  # already floor / wall / stairs / door / pillar
                continue

            if (
                is_floor(x + 1, y)
                or is_floor(x - 1, y)
                or is_floor(x, y + 1)
                or is_floor(x, y - 1)
            ):
                tiles[x][y] = WALL_ID

        # ----- Place doors in narrow passages -----
        # A "doorway" is a 1-tile-wide passage:
        #   vertical: floor N/S, walls W/E
        #   horizontal: floor W/E, walls N/S
        # For each continuous doorway run we place exactly ONE door (at the midpoint).

    def is_floor_xy(x: int, y: int) -> bool:
        return in_bounds(x, y) and tiles[x][y] == FLOOR_ID

    def is_wall_xy(x: int, y: int) -> bool:
        return in_bounds(x, y) and tiles[x][y] in (WALL_ID, WALL_LEFT_ID, WALL_RIGHT_ID)

        # Mark candidate doorway tiles

    vertical_choke = [[False for _ in range(height)] for _ in range(width)]
    horizontal_choke = [[False for _ in range(height)] for _ in range(width)]

    for x in range(1, width - 1):
        for y in range(1, height - 1):
            if tiles[x][y] != FLOOR_ID:
                continue

            floor_n = is_floor_xy(x, y - 1)
            floor_s = is_floor_xy(x, y + 1)
            floor_w = is_floor_xy(x - 1, y)
            floor_e = is_floor_xy(x + 1, y)

            wall_n = is_wall_xy(x, y - 1)
            wall_s = is_wall_xy(x, y + 1)
            wall_w = is_wall_xy(x - 1, y)
            wall_e = is_wall_xy(x + 1, y)

            # Vertical 1-tile passage (walls E/W, floor N/S)
            if floor_n and floor_s and wall_w and wall_e:
                vertical_choke[x][y] = True

            # Horizontal 1-tile passage (walls N/S, floor E/W)
            if floor_w and floor_e and wall_n and wall_s:
                horizontal_choke[x][y] = True

    # Collapse vertical runs into a single door each
    for x in range(1, width - 1):
        y = 1
        while y < height - 1:
            if not vertical_choke[x][y]:
                y += 1
                continue
            start = y
            while y < height - 1 and vertical_choke[x][y]:
                y += 1
            end = y - 1
            mid = (start + end) // 2
            if tiles[x][mid] == FLOOR_ID:
                tiles[x][mid] = DOOR_RIGHT_ID

    # Collapse horizontal runs into a single door each
    for y in range(1, height - 1):
        x = 1
        while x < width - 1:
            if not horizontal_choke[x][y]:
                x += 1
                continue
            start = x
            while x < width - 1 and horizontal_choke[x][y]:
                x += 1
            end = x - 1
            mid = (start + end) // 2
            # Don't overwrite a vertical door if one is already there
            if tiles[mid][y] == FLOOR_ID:
                tiles[mid][y] = DOOR_LEFT_ID

    # ----- Add oriented wall caps on south/east edges -----
    # These help close visual gaps on viewer-facing edges by baking orientation.
    def add_bottom_edge_walls() -> None:
        for x in range(width):
            for y in range(height):
                if tiles[x][y] != FLOOR_ID:
                    continue

                # South neighbor void or plain wall -> orient as north-band wall
                ny = y + 1
                if ny < height and tiles[x][ny] in (0, WALL_ID):
                    tiles[x][ny] = WALL_RIGHT_ID

                # East neighbor void or plain wall -> orient as west-band wall
                nx = x + 1
                if nx < width and tiles[nx][y] in (0, WALL_ID):
                    tiles[nx][y] = WALL_LEFT_ID

    add_bottom_edge_walls()

    # ----- Final wall connection pass -----
    # Fill remaining voids that sit between wall/door segments so walls connect.
    def connect_wall_gaps() -> None:
        wallish = {WALL_ID, WALL_LEFT_ID, WALL_RIGHT_ID}
        doorish = {DOOR_LEFT_ID, DOOR_RIGHT_ID}

        for x in range(1, width - 1):
            for y in range(1, height - 1):
                if tiles[x][y] != 0:
                    continue

                north = tiles[x][y - 1] in wallish or tiles[x][y - 1] in doorish
                south = tiles[x][y + 1] in wallish or tiles[x][y + 1] in doorish
                west  = tiles[x - 1][y] in wallish or tiles[x - 1][y] in doorish
                east  = tiles[x + 1][y] in wallish or tiles[x + 1][y] in doorish

                connect_count = north + south + west + east
                if connect_count < 2:
                    continue

                if west and east and not north and not south:
                    tiles[x][y] = WALL_LEFT_ID
                elif north and south and not west and not east:
                    tiles[x][y] = WALL_RIGHT_ID
                else:
                    tiles[x][y] = WALL_ID

    connect_wall_gaps()

    # ----- Place stairs -----
    # If boss room exists (and boss is enabled), stairs go in the boss room.
    # Otherwise, stairs go in the farthest room from seed.

    seed_cx, seed_cy = room_center(seed)

    if enable_boss_room and boss_room is not None:
        target_room = boss_room
    else:
        target_room = seed
        far_dist = -1
        for r in rooms:
            rcx, rcy = room_center(r)
            d = manhattan((seed_cx, seed_cy), (rcx, rcy))
            if d > far_dist:
                far_dist = d
                target_room = r

    sx, sy = room_center(target_room)
    if in_bounds(sx, sy):
        tiles[sx][sy] = STAIRS_ID

    # ----- Build TileType classes -----

    classes: List[List[TileType]] = [
        [classify_tile(tiles[x][y]) for y in range(height)]
        for x in range(width)
    ]

    return ClassicDungeon(width, height, tiles, classes)
