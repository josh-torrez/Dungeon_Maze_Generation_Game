# classic_dungeon.py

from __future__ import annotations
from dataclasses import dataclass
from enum import Enum, auto
from typing import List
import random


class TileType(Enum):
    VOID = auto()
    FLOOR = auto()
    WALL = auto()
    DOOR = auto()
    STAIRS_UP = auto()
    STAIRS_DOWN = auto()


@dataclass
class ClassicDungeon:
    width: int
    height: int
    tiles: List[List[int]]        # raw IDs: 0,1,2,3,4
    classes: List[List[TileType]]


# -------- ID → TileType mapping --------

def classify_tile(tile_id: int) -> TileType:
    """
    Internal ID convention:
      0 = solid / void
      1 = floor
      2 = wall
      3 = door
      4 = stairs
    """
    if tile_id == 0:
        return TileType.VOID
    if tile_id == 1:
        return TileType.FLOOR
    if tile_id == 2:
        return TileType.WALL
    if tile_id == 3:
        return TileType.DOOR
    if tile_id == 4:
        return TileType.STAIRS_UP
    return TileType.WALL


@dataclass
class Room:
    x: int
    y: int
    w: int
    h: int


def generate_classic_level(width: int = 80, height: int = 80) -> ClassicDungeon:
    """
    Simple L1-flavored generator:
      - solid map
      - seed room in center
      - random non-overlapping rooms
      - L-shaped corridors connecting rooms
      - auto walls around floors
      - one stairs tile in farthest room
    """
    # IDs
    FLOOR_ID = 1
    WALL_ID = 2
    DOOR_ID = 3
    STAIRS_ID = 4

    # Start solid
    tiles: List[List[int]] = [[0 for _ in range(height)] for _ in range(width)]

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
        if new_room.x < 1 or new_room.y < 1:
            return False
        if new_room.x + new_room.w >= width - 1:
            return False
        if new_room.y + new_room.h >= height - 1:
            return False
        for r in existing:
            if rooms_overlap(new_room, r, padding=1):
                return False
        return True

    def room_center(room: Room) -> tuple[int, int]:
        return room.x + room.w // 2, room.y + room.h // 2

    def carve_corridor(ax: int, ay: int, bx: int, by: int) -> None:
        # Random L-shape: horiz→vert or vert→horiz
        if random.random() < 0.5:
            for x in range(min(ax, bx), max(ax, bx) + 1):
                if in_bounds(x, ay):
                    tiles[x][ay] = FLOOR_ID
            for y in range(min(ay, by), max(ay, by) + 1):
                if in_bounds(bx, y):
                    tiles[bx][y] = FLOOR_ID
        else:
            for y in range(min(ay, by), max(ay, by) + 1):
                if in_bounds(ax, y):
                    tiles[ax][y] = FLOOR_ID
            for x in range(min(ax, bx), max(ax, bx) + 1):
                if in_bounds(x, by):
                    tiles[x][by] = FLOOR_ID

    rng = random.Random()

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

    # ----- Grow more rooms around the seed -----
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

    # ----- Auto walls around floors -----

    def in_bounds(x: int, y: int) -> bool:
        return 0 <= x < width and 0 <= y < height

    def is_floor(x: int, y: int) -> bool:
        return in_bounds(x, y) and tiles[x][y] == FLOOR_ID

    # Auto-generate walls around any floor tile
    for x in range(width):
        for y in range(height):
            if tiles[x][y] != 0:   # already floor / wall / stairs / door
                continue

            if (
                is_floor(x + 1, y) or
                is_floor(x - 1, y) or
                is_floor(x, y + 1) or
                is_floor(x, y - 1)
            ):
                tiles[x][y] = WALL_ID

    # ----- Place stairs in farthest room from seed -----

    seed_cx, seed_cy = room_center(seed)

    def manhattan(a: tuple[int, int], b: tuple[int, int]) -> int:
        return abs(a[0] - b[0]) + abs(a[1] - b[1])

    far_room = seed
    far_dist = 0
    for r in rooms:
        rcx, rcy = room_center(r)
        d = manhattan((seed_cx, seed_cy), (rcx, rcy))
        if d > far_dist:
            far_dist = d
            far_room = r

    sx, sy = room_center(far_room)
    if in_bounds(sx, sy):
        tiles[sx][sy] = STAIRS_ID

    # (Optional) you can later place doors by scanning corridors meeting room edges
    # and setting tiles along the boundary to DOOR_ID.

    # ----- Build TileType classes -----
    classes: List[List[TileType]] = [
        [classify_tile(tiles[x][y]) for y in range(height)]
        for x in range(width)
    ]

    return ClassicDungeon(width, height, tiles, classes)