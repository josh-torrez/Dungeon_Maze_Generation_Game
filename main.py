# main.py
from __future__ import annotations
from dataclasses import dataclass, field
from enum import Enum, auto
from typing import List, Tuple, Optional, Dict
import random
import math
import heapq

import pygame
from pygame.locals import *

from OpenGL.GL import *
from OpenGL.GLU import *

# ====================================================
#   GLOBALS / SETTINGS
# ====================================================

DEBUG_DRAW_GRID = True   # toggle wire grid on/off


# ====================================================
#   DUNGEON DATA STRUCTURES
# ====================================================

class Direction(Enum):
    POS_X = auto()
    NEG_X = auto()
    POS_Z = auto()
    NEG_Z = auto()


DIR_VECTORS = {
    Direction.POS_X: (1, 0, 0),
    Direction.NEG_X: (-1, 0, 0),
    Direction.POS_Z: (0, 0, 1),
    Direction.NEG_Z: (0, 0, -1),
}


@dataclass
class DoorInstance:
    gx: int
    gy: int
    gz: int
    lx: float
    ly: float
    lz: float
    direction: Direction
    target_type: str          # "CORRIDOR" or "ROOM"
    target_room: Optional["PlacedRoomGL"] = None


@dataclass
class RoomPrefabGL:
    name: str
    size_voxels: Tuple[int, int, int]
    doors: List["DoorInstance"] = field(default_factory=list)
    min_count: int = 0
    max_count: int = 3
    is_stair_room: bool = False


@dataclass
class PlacedRoomGL:
    prefab: RoomPrefabGL
    grid_x: int
    grid_y: int
    grid_z: int
    doors: List[DoorInstance] = field(default_factory=list)

    def iter_voxels(self):
        sx, sy, sz = self.prefab.size_voxels
        for y in range(sy):
            for z in range(sz):
                for x in range(sx):
                    yield self.grid_x + x, self.grid_y + y, self.grid_z + z

    def world_position(self, voxel_scale):
        vx, vy, vz = voxel_scale
        return self.grid_x * vx, self.grid_y * vy, self.grid_z * vz


class BuildStage(Enum):
    NOT_STARTED = -1
    PLACE_ROOMS = 0
    CONNECT_ROOMS = 1
    DONE = 2


class DungeonGeneratorGL:
    def __init__(
        self,
        dungeon_size: Tuple[int, int, int],
        voxel_scale: Tuple[float, float, float],
        room_prefabs: List[RoomPrefabGL],
        corridor_prefab: RoomPrefabGL,
        custom_get_rooms_function=None,
        max_retries: int = 1,
    ):
        self.dungeon_size = dungeon_size
        self.voxel_scale = voxel_scale
        self.room_prefabs = room_prefabs
        self.corridor_prefab = corridor_prefab
        self.custom_get_rooms_function = custom_get_rooms_function
        self.max_retries = max_retries

        sx, sy, sz = dungeon_size
        self.grid: List[List[List[Optional[object]]]] = [
            [[None for _ in range(sx)] for _ in range(sz)] for _ in range(sy)
        ]

        self.placed_rooms: List[PlacedRoomGL] = []
        self.corridors: List[Tuple[int, int, int]] = []
        self.stage = BuildStage.NOT_STARTED
        self.rng = random.Random()
        self.failed = False

    # ------------------------------------------------
    #  Corridor carving rules
    # ------------------------------------------------

    def _is_good_hall_cell(self, x: int, y: int, z: int) -> bool:
        """
        Decide whether A* is allowed to carve / walk a hallway through (x,y,z).
        """
        cell = self.grid[y][z][x]

        # allow going through corridors and rooms
        if cell == "CORRIDOR":
            return True
        if isinstance(cell, PlacedRoomGL):
            return True
        if cell is None:
            return True

        return False

    # ------------------------------------------------
    #  Door computation
    # ------------------------------------------------

    def _compute_doors_from_grid(self) -> None:
        for room in self.placed_rooms:
            room.doors.clear()

        dx, dy, dz = self.dungeon_size

        face_dirs: Dict[Direction, Tuple[int, int, int]] = {
            Direction.POS_X: (1, 0, 0),
            Direction.NEG_X: (-1, 0, 0),
            Direction.POS_Z: (0, 0, 1),
            Direction.NEG_Z: (0, 0, -1),
        }

        for room in self.placed_rooms:
            sx, sy, sz = room.prefab.size_voxels
            floor_y = room.grid_y

            accum: Dict[tuple, List[float]] = {}

            for gx, gy, gz in room.iter_voxels():
                if gy != floor_y:
                    continue

                for direction, (dx_, dy_, dz_) in face_dirs.items():
                    nx, ny, nz = gx + dx_, gy + dy_, gz + dz_
                    if not (0 <= nx < dx and 0 <= ny < dy and 0 <= nz < dz):
                        continue

                    neighbor = self.grid[ny][nz][nx]
                    if neighbor is None or neighbor is room:
                        continue

                    if neighbor == "CORRIDOR":
                        target_type = "CORRIDOR"
                        target_key = None
                    elif isinstance(neighbor, PlacedRoomGL):
                        target_type = "ROOM"
                        target_key = id(neighbor)
                    else:
                        continue

                    key = (target_type, target_key, direction)
                    if key not in accum:
                        accum[key] = [0.0, 0.0, 0.0, 0]

                    s = accum[key]
                    s[0] += gx
                    s[1] += gy
                    s[2] += gz
                    s[3] += 1

            for (target_type, target_key, direction), (sx_, sy_, sz_, count) in accum.items():
                if count == 0:
                    continue

                avg_gx = sx_ / count
                avg_gy = sy_ / count
                avg_gz = sz_ / count

                lx = avg_gx - room.grid_x
                ly = avg_gy - room.grid_y
                lz = avg_gz - room.grid_z

                target_room = None
                if target_type == "ROOM":
                    for r2 in self.placed_rooms:
                        if id(r2) == target_key:
                            target_room = r2
                            break

                room.doors.append(
                    DoorInstance(
                        gx=int(round(avg_gx)),
                        gy=int(round(avg_gy)),
                        gz=int(round(avg_gz)),
                        lx=lx,
                        ly=ly,
                        lz=lz,
                        direction=direction,
                        target_type=target_type,
                        target_room=target_room,
                    )
                )

    # ------------------------------------------------
    #  Reset / generate
    # ------------------------------------------------

    def reset_grid(self):
        sx, sy, sz = self.dungeon_size
        self.grid = [
            [[None for _ in range(sx)] for _ in range(sz)] for _ in range(sy)
        ]
        self.placed_rooms.clear()
        self.corridors.clear()
        self.stage = BuildStage.NOT_STARTED
        self.failed = False

    def generate(self, seed: Optional[int] = None) -> bool:
        if seed is None:
            seed = random.randint(0, 2**31 - 1)
        self.rng.seed(seed)

        for _ in range(self.max_retries + 1):
            self.reset_grid()
            if self._run_all_stages():
                return True

        self.failed = True
        return False

    def _run_all_stages(self) -> bool:
        if not self._place_rooms_stage():
            return False
        if not self._connect_rooms_stage():
            return False
        self.stage = BuildStage.DONE
        return True

    # ------------------------------------------------
    #  Place rooms
    # ------------------------------------------------

    def _place_rooms_stage(self) -> bool:
        self.stage = BuildStage.PLACE_ROOMS

        if self.custom_get_rooms_function:
            prefabs = self.custom_get_rooms_function(self.room_prefabs, self.rng)
        else:
            prefabs = list(self.room_prefabs)

        # Min count
        for pf in prefabs:
            for _ in range(pf.min_count):
                if not self._try_place_random_room(pf):
                    return False

        # Up to max_count
        for pf in prefabs:
            extra = max(0, pf.max_count - pf.min_count)
            for _ in range(extra):
                if not self._try_place_random_room(pf):
                    break

        return len(self.placed_rooms) > 0

    def _try_place_random_room(self, prefab: RoomPrefabGL, max_attempts: int = 50) -> bool:
        dx, dy, dz = self.dungeon_size
        sx, sy, sz = prefab.size_voxels

        if sx > dx or sy > dy or sz > dz:
            return False

        for _ in range(max_attempts):
            gx = self.rng.randint(0, dx - sx)
            gy = 0
            gz = self.rng.randint(0, dz - sz)
            candidate = PlacedRoomGL(prefab, gx, gy, gz)
            if not self._room_overlaps(candidate):
                self._commit_room(candidate)
                return True

        return False

    def _room_overlaps(self, room: PlacedRoomGL) -> bool:
        """
        Return True if the candidate room either:
          - goes out of bounds, or
          - overlaps another room, or
          - directly touches another room (no 1-tile gap).

        We do this by checking the room's volume *plus* a 1-tile
        padding on X/Z around it.
        """
        dx, dy, dz = self.dungeon_size
        sx, sy, sz = room.prefab.size_voxels

        for y in range(sy):
            gy = room.grid_y + y
            if not (0 <= gy < dy):
                return True

            for local_z in range(-1, sz + 1):
                gz = room.grid_z + local_z
                if not (0 <= gz < dz):
                    return True

                for local_x in range(-1, sx + 1):
                    gx = room.grid_x + local_x
                    if not (0 <= gx < dx):
                        return True

                    cell = self.grid[gy][gz][gx]
                    if cell is not None:
                        return True

        return False

    def _commit_room(self, room: PlacedRoomGL):
        self.placed_rooms.append(room)
        for gx, gy, gz in room.iter_voxels():
            self.grid[gy][gz][gx] = room

    # ------------------------------------------------
    #  Corridor generation
    # ------------------------------------------------

    def _connect_rooms_stage(self) -> bool:
        self.stage = BuildStage.CONNECT_ROOMS
        if len(self.placed_rooms) < 2:
            return True

        for i in range(len(self.placed_rooms) - 1):
            a = self.placed_rooms[i]
            b = self.placed_rooms[i + 1]
            ax, ay, az = self._room_center_voxel(a)
            bx, by, bz = self._room_center_voxel(b)

            path = self._astar_voxel_path((ax, ay, az), (bx, by, bz))
            if not path:
                return False

            for x, y, z in path:
                if self.grid[y][z][x] is None:
                    self.grid[y][z][x] = "CORRIDOR"
                    self.corridors.append((x, y, z))

        self._compute_doors_from_grid()
        return True

    def _room_center_voxel(self, room: PlacedRoomGL) -> Tuple[int, int, int]:
        sx, sy, sz = room.prefab.size_voxels
        cx = room.grid_x + sx // 2
        cy = room.grid_y
        cz = room.grid_z + sz // 2
        return cx, cy, cz

    def _astar_voxel_path(self, start, goal) -> List[Tuple[int, int, int]]:
        dx, dy, dz = self.dungeon_size
        sx, sy, sz = start
        gx, gy, gz = goal

        start_t = (sx, sy, sz)
        goal_t = (gx, gy, gz)

        def neighbors(x, y, z):
            for dx_, dy_, dz_ in [(1, 0, 0), (-1, 0, 0), (0, 0, 1), (0, 0, -1)]:
                nx, ny, nz = x + dx_, y + dy_, z + dz_
                if 0 <= nx < dx and 0 <= ny < dy and 0 <= nz < dz:
                    if (nx, ny, nz) != goal_t and not self._is_good_hall_cell(nx, ny, nz):
                        continue
                    yield nx, ny, nz

        def heuristic(a, b):
            ax, ay, az = a
            bx, by, bz = b
            return abs(ax - bx) + abs(ay - by) + abs(az - bz)

        def step_cost(x, y, z):
            cell = self.grid[y][z][x]
            if cell == "CORRIDOR":
                return 0.25
            if isinstance(cell, PlacedRoomGL):
                return 1.5
            return 1.0

        open_heap = []
        heapq.heappush(open_heap, (heuristic(start_t, goal_t), 0.0, start_t))

        came_from: Dict[Tuple[int, int, int], Optional[Tuple[int, int, int]]] = {start_t: None}
        g_cost: Dict[Tuple[int, int, int], float] = {start_t: 0.0}

        while open_heap:
            f, g, cur = heapq.heappop(open_heap)
            if cur == goal_t:
                break

            x, y, z = cur
            for nx, ny, nz in neighbors(x, y, z):
                nxt = (nx, ny, nz)
                new_g = g + step_cost(nx, ny, nz)
                if new_g < g_cost.get(nxt, float("inf")):
                    g_cost[nxt] = new_g
                    came_from[nxt] = cur
                    f_score = new_g + heuristic(nxt, goal_t)
                    heapq.heappush(open_heap, (f_score, new_g, nxt))

        if goal_t not in came_from:
            return []

        path: List[Tuple[int, int, int]] = []
        cur = goal_t
        while cur is not None:
            path.append(cur)
            cur = came_from[cur]
        path.reverse()
        return path


# ====================================================
#   RENDER HELPERS
# ====================================================

def draw_cube_at(x, y, z, sx, sy, sz):
    x2, y2, z2 = x + sx, y + sy, z + sz

    glBegin(GL_QUADS)
    # +Z
    glNormal3f(0, 0, 1)
    glVertex3f(x, y, z2)
    glVertex3f(x2, y, z2)
    glVertex3f(x2, y2, z2)
    glVertex3f(x, y2, z2)
    # -Z
    glNormal3f(0, 0, -1)
    glVertex3f(x, y, z)
    glVertex3f(x, y2, z)
    glVertex3f(x2, y2, z)
    glVertex3f(x2, y, z)
    # +X
    glNormal3f(1, 0, 0)
    glVertex3f(x2, y, z)
    glVertex3f(x2, y, z2)
    glVertex3f(x2, y2, z2)
    glVertex3f(x2, y2, z)
    # -X
    glNormal3f(-1, 0, 0)
    glVertex3f(x, y, z)
    glVertex3f(x, y2, z)
    glVertex3f(x, y2, z2)
    glVertex3f(x, y, z2)
    # +Y
    glNormal3f(0, 1, 0)
    glVertex3f(x, y2, z)
    glVertex3f(x, y2, z2)
    glVertex3f(x2, y2, z2)
    glVertex3f(x2, y2, z)
    # -Y
    glNormal3f(0, -1, 0)
    glVertex3f(x, y, z)
    glVertex3f(x2, y, z)
    glVertex3f(x2, y, z2)
    glVertex3f(x, y, z2)
    glEnd()


def draw_floor_quad(x, z, vx, vz, y=0.0):
    """
    Simple flat quad at height y, filling one grid cell (x,z).
    """
    x0 = x * vx
    x1 = x0 + vx
    z0 = z * vz
    z1 = z0 + vz

    glBegin(GL_QUADS)
    glNormal3f(0, 1, 0)
    glVertex3f(x0, y, z0)
    glVertex3f(x1, y, z0)
    glVertex3f(x1, y, z1)
    glVertex3f(x0, y, z1)
    glEnd()


def draw_room_with_doors(room: PlacedRoomGL):
    sx, sy, sz = room.prefab.size_voxels
    sx = float(sx)
    sy = float(sy)
    sz = float(sz)

    doors_by_dir: Dict[Direction, DoorInstance] = {}
    for d in room.doors:
        if d.direction not in doors_by_dir:
            doors_by_dir[d.direction] = d

    # ceiling
    glBegin(GL_QUADS)
    glNormal3f(0, -1, 0)
    glVertex3f(0, sy, 0)
    glVertex3f(0, sy, sz)
    glVertex3f(sx, sy, sz)
    glVertex3f(sx, sy, 0)
    glEnd()

    door_height = min(sy, 1.8)
    door_width = 1.0

    def wall_full_pos_x():
        glBegin(GL_QUADS)
        glNormal3f(-1, 0, 0)
        glVertex3f(sx, 0, 0)
        glVertex3f(sx, 0, sz)
        glVertex3f(sx, sy, sz)
        glVertex3f(sx, sy, 0)
        glEnd()

    def wall_full_neg_x():
        glBegin(GL_QUADS)
        glNormal3f(1, 0, 0)
        glVertex3f(0, 0, 0)
        glVertex3f(0, sy, 0)
        glVertex3f(0, sy, sz)
        glVertex3f(0, 0, sz)
        glEnd()

    def wall_full_pos_z():
        glBegin(GL_QUADS)
        glNormal3f(0, 0, -1)
        glVertex3f(0, 0, sz)
        glVertex3f(sx, 0, sz)
        glVertex3f(sx, sy, sz)
        glVertex3f(0, sy, sz)
        glEnd()

    def wall_full_neg_z():
        glBegin(GL_QUADS)
        glNormal3f(0, 0, 1)
        glVertex3f(0, 0, 0)
        glVertex3f(0, sy, 0)
        glVertex3f(sx, sy, 0)
        glVertex3f(sx, 0, 0)
        glEnd()

    def wall_pos_x_with_door(door: DoorInstance):
        z_center = door.lz + 0.5
        z0 = max(0.0, z_center - door_width / 2)
        z1 = min(sz, z_center + door_width / 2)
        y1 = door_height

        glBegin(GL_QUADS)
        glNormal3f(-1, 0, 0)

        if z0 > 0.0:
            glVertex3f(sx, 0, 0)
            glVertex3f(sx, 0, z0)
            glVertex3f(sx, sy, z0)
            glVertex3f(sx, sy, 0)

        if z1 < sz:
            glVertex3f(sx, 0, z1)
            glVertex3f(sx, 0, sz)
            glVertex3f(sx, sy, sz)
            glVertex3f(sx, sy, z1)

        if y1 < sy:
            glVertex3f(sx, y1, z0)
            glVertex3f(sx, y1, z1)
            glVertex3f(sx, sy, z1)
            glVertex3f(sx, sy, z0)

        glEnd()

    def wall_neg_x_with_door(door: DoorInstance):
        z_center = door.lz + 0.5
        z0 = max(0.0, z_center - door_width / 2)
        z1 = min(sz, z_center + door_width / 2)
        y1 = door_height

        glBegin(GL_QUADS)
        glNormal3f(1, 0, 0)

        if z0 > 0.0:
            glVertex3f(0, 0, 0)
            glVertex3f(0, sy, 0)
            glVertex3f(0, sy, z0)
            glVertex3f(0, 0, z0)

        if z1 < sz:
            glVertex3f(0, 0, z1)
            glVertex3f(0, 0, sz)
            glVertex3f(0, sy, sz)
            glVertex3f(0, sy, z1)

        if y1 < sy:
            glVertex3f(0, y1, z0)
            glVertex3f(0, y1, z1)
            glVertex3f(0, sy, z1)
            glVertex3f(0, sy, z0)

        glEnd()

    def wall_pos_z_with_door(door: DoorInstance):
        x_center = door.lx + 0.5
        x0 = max(0.0, x_center - door_width / 2)
        x1 = min(sx, x_center + door_width / 2)
        y1 = door_height

        glBegin(GL_QUADS)
        glNormal3f(0, 0, -1)

        if x0 > 0.0:
            glVertex3f(0, 0, sz)
            glVertex3f(x0, 0, sz)
            glVertex3f(x0, sy, sz)
            glVertex3f(0, sy, sz)

        if x1 < sx:
            glVertex3f(x1, 0, sz)
            glVertex3f(sx, 0, sz)
            glVertex3f(sx, sy, sz)
            glVertex3f(x1, sy, sz)

        if y1 < sy:
            glVertex3f(x0, y1, sz)
            glVertex3f(x1, y1, sz)
            glVertex3f(x1, sy, sz)
            glVertex3f(x0, sy, sz)

        glEnd()

    def wall_neg_z_with_door(door: DoorInstance):
        x_center = door.lx + 0.5
        x0 = max(0.0, x_center - door_width / 2)
        x1 = min(sx, x_center + door_width / 2)
        y1 = door_height

        glBegin(GL_QUADS)
        glNormal3f(0, 0, 1)

        if x0 > 0.0:
            glVertex3f(0, 0, 0)
            glVertex3f(0, sy, 0)
            glVertex3f(x0, sy, 0)
            glVertex3f(x0, 0, 0)

        if x1 < sx:
            glVertex3f(x1, 0, 0)
            glVertex3f(sx, 0, 0)
            glVertex3f(sx, sy, 0)
            glVertex3f(x1, sy, 0)

        if y1 < sy:
            glVertex3f(x0, y1, 0)
            glVertex3f(x1, y1, 0)
            glVertex3f(x1, sy, 0)
            glVertex3f(x0, sy, 0)

        glEnd()

    d_px = doors_by_dir.get(Direction.POS_X)
    d_nx = doors_by_dir.get(Direction.NEG_X)
    d_pz = doors_by_dir.get(Direction.POS_Z)
    d_nz = doors_by_dir.get(Direction.NEG_Z)

    if d_px:
        wall_pos_x_with_door(d_px)
    else:
        wall_full_pos_x()

    if d_nx:
        wall_neg_x_with_door(d_nx)
    else:
        wall_full_neg_x()

    if d_pz:
        wall_pos_z_with_door(d_pz)
    else:
        wall_full_pos_z()

    if d_nz:
        wall_neg_z_with_door(d_nz)
    else:
        wall_full_neg_z()


def draw_debug_grid(dungeon: DungeonGeneratorGL, y_level: int = 0):
    vx, vy, vz = dungeon.voxel_scale
    sx, sy, sz = dungeon.dungeon_size

    # Clamp y_level just in case
    y_level = max(0, min(y_level, sy - 1))
    y = (y_level * vy) + 0.01  # tiny offset to avoid z-fighting

    glPushAttrib(GL_ENABLE_BIT | GL_CURRENT_BIT)
    glDisable(GL_TEXTURE_2D)
    glDisable(GL_LIGHTING)

    glColor3f(0.1, 0.9, 0.1)
    glBegin(GL_LINES)

    # Lines parallel to Z (vertical in screen space)
    for gx in range(sx + 1):
        wx = gx * vx
        glVertex3f(wx, y, 0.0)
        glVertex3f(wx, y, sz * vz)

    # Lines parallel to X (horizontal in screen space)
    for gz in range(sz + 1):
        wz = gz * vz
        glVertex3f(0.0, y, wz)
        glVertex3f(sx * vx, y, wz)

    glEnd()
    glPopAttrib()


def draw_corridor_walls(dungeon: DungeonGeneratorGL):
    vx, vy, vz = dungeon.voxel_scale
    sx, sy, sz = dungeon.dungeon_size

    wall_height = vy * 2.0

    glBegin(GL_QUADS)
    for (gx, gy, gz) in dungeon.corridors:
        base_x = gx * vx
        base_y = gy * vy
        base_z = gz * vz
        x2 = base_x + vx
        z2 = base_z + vz

        def is_open(nx: int, nz: int) -> bool:
            if nx < 0 or nx >= sx or nz < 0 or nz >= sz:
                return False
            cell = dungeon.grid[gy][nz][nx]
            return (cell == "CORRIDOR") or isinstance(cell, PlacedRoomGL)

        # +X wall
        if not is_open(gx + 1, gz):
            glNormal3f(1, 0, 0)
            glVertex3f(x2, base_y, base_z)
            glVertex3f(x2, base_y, z2)
            glVertex3f(x2, wall_height, z2)
            glVertex3f(x2, wall_height, base_z)

        # -X wall
        if not is_open(gx - 1, gz):
            glNormal3f(-1, 0, 0)
            glVertex3f(base_x, base_y, z2)
            glVertex3f(base_x, base_y, base_z)
            glVertex3f(base_x, wall_height, base_z)
            glVertex3f(base_x, wall_height, z2)

        # +Z wall
        if not is_open(gx, gz + 1):
            glNormal3f(0, 0, 1)
            glVertex3f(base_x, base_y, z2)
            glVertex3f(x2, base_y, z2)
            glVertex3f(x2, wall_height, z2)
            glVertex3f(base_x, wall_height, z2)

        # -Z wall
        if not is_open(gx, gz - 1):
            glNormal3f(0, 0, -1)
            glVertex3f(x2, base_y, base_z)
            glVertex3f(base_x, base_y, base_z)
            glVertex3f(base_x, wall_height, base_z)
            glVertex3f(x2, wall_height, base_z)

    glEnd()


def draw_dungeon_gl(dungeon: DungeonGeneratorGL):
    vx, vy, vz = dungeon.voxel_scale

    # ---------- 1) FLOORS ----------
    glDisable(GL_LIGHTING)
    glColor3f(0.2, 0.2, 0.25)

    # Corridors
    for gx, gy, gz in dungeon.corridors:
        draw_floor_quad(gx, gz, vx, vz, y=0.0)

    # Room floors
    for room in dungeon.placed_rooms:
        sxr, syr, szr = room.prefab.size_voxels
        for local_z in range(szr):
            for local_x in range(sxr):
                gx = room.grid_x + local_x
                gz = room.grid_z + local_z
                draw_floor_quad(gx, gz, vx, vz, y=0.0)

    # ---------- 2) ROOMS (walls + ceilings) ----------
    glEnable(GL_LIGHTING)
    glColor3f(0.6, 0.6, 0.7)

    for room in dungeon.placed_rooms:
        wx, wy, wz = room.world_position(dungeon.voxel_scale)
        glPushMatrix()
        glTranslatef(wx, wy, wz)
        glScalef(vx, vy, vz)
        draw_room_with_doors(room)
        glPopMatrix()

    # ---------- 3) CORRIDOR WALLS ----------
    glColor3f(0.5, 0.5, 0.55)
    draw_corridor_walls(dungeon)

    # ---------- 4) DOOR MARKERS ----------
    glDisable(GL_LIGHTING)
    glColor3f(0.0, 0.8, 0.2)
    for room in dungeon.placed_rooms:
        for door in room.doors:
            base_x = door.gx * vx
            base_y = door.gy * vy
            base_z = door.gz * vz

            door_thickness = vx * 0.2
            door_width = vx * 0.8
            door_height = vy * 1.8

            cx = (room.grid_x + door.lx) * vx + vx * 0.5
            cz = (room.grid_z + door.lz) * vz + vz * 0.5

            if door.direction == Direction.POS_X:
                x0 = base_x + vx - door_thickness
                z0 = cz - door_width / 2
                draw_cube_at(x0, base_y, z0, door_thickness, door_height, door_width)
            elif door.direction == Direction.NEG_X:
                x0 = base_x
                z0 = cz - door_width / 2
                draw_cube_at(x0, base_y, z0, door_thickness, door_height, door_width)
            elif door.direction == Direction.POS_Z:
                z0 = base_z + vz - door_thickness
                x0 = cx - door_width / 2
                draw_cube_at(x0, base_y, z0, door_width, door_height, door_thickness)
            elif door.direction == Direction.NEG_Z:
                z0 = base_z
                x0 = cx - door_width / 2
                draw_cube_at(x0, base_y, z0, door_width, door_height, door_thickness)

    # ---------- 5) DEBUG GRID ----------
    if DEBUG_DRAW_GRID:
        draw_debug_grid(dungeon)


# ====================================================
#   CAMERA + OPENGL INIT
# ====================================================

class Camera:
    def __init__(self, x=0.0, y=5.0, z=15.0):
        self.x = x
        self.y = y
        self.z = z
        self.yaw = 0.0
        self.pitch = -20.0

    def apply_view(self):
        glRotatef(self.pitch, 1, 0, 0)
        glRotatef(self.yaw, 0, 1, 0)
        glTranslatef(-self.x, -self.y, -self.z)

    def move_local(self, fwd, right, up):
        yaw_rad = math.radians(self.yaw)
        fx = math.sin(yaw_rad)
        fz = -math.cos(yaw_rad)
        rx = math.cos(yaw_rad)
        rz = math.sin(yaw_rad)

        self.x += fx * fwd + rx * right
        self.z += fz * fwd + rz * right
        self.y += up


def init_opengl(width, height):
    glViewport(0, 0, width, height)
    glMatrixMode(GL_PROJECTION)
    glLoadIdentity()
    gluPerspective(70.0, width / float(height), 0.1, 1000.0)
    glMatrixMode(GL_MODELVIEW)
    glLoadIdentity()

    glEnable(GL_DEPTH_TEST)
    glDisable(GL_CULL_FACE)

    glEnable(GL_LIGHTING)
    glEnable(GL_LIGHT0)
    glLightfv(GL_LIGHT0, GL_POSITION, (0.0, 20.0, 0.0, 1.0))
    glLightfv(GL_LIGHT0, GL_DIFFUSE, (1.0, 1.0, 1.0, 1.0))
    glLightfv(GL_LIGHT0, GL_AMBIENT, (0.2, 0.2, 0.2, 1.0))

    glEnable(GL_COLOR_MATERIAL)
    glColorMaterial(GL_FRONT_AND_BACK, GL_AMBIENT_AND_DIFFUSE)

    glClearColor(0.05, 0.05, 0.07, 1.0)


# ====================================================
#   MAIN
# ====================================================

def main():
    pygame.init()
    screen_size = (1280, 720)
    pygame.display.set_mode(screen_size, DOUBLEBUF | OPENGL)
    pygame.mouse.set_visible(False)
    pygame.event.set_grab(True)

    init_opengl(*screen_size)

    # --- define room prefabs ---
    big_room = RoomPrefabGL(
        name="BigRoom",
        size_voxels=(6, 3, 6),
        min_count=1,
        max_count=3,
    )

    small_room = RoomPrefabGL(
        name="SmallRoom",
        size_voxels=(4, 3, 4),
        min_count=7,
        max_count=10,
    )

    corridor_prefab = RoomPrefabGL(
        name="Corridor",
        size_voxels=(1, 1, 1),
    )

    dungeon = DungeonGeneratorGL(
        dungeon_size=(40, 3, 40),
        voxel_scale=(2.0, 2.0, 2.0),
        room_prefabs=[big_room, small_room],
        corridor_prefab=corridor_prefab,
        max_retries=5,
    )

    if not dungeon.generate():
        print("Failed to generate dungeon")
    else:
        print("Dungeon generated with", len(dungeon.placed_rooms), "rooms")

    camera = Camera(x=20.0, y=8.0, z=40.0)
    clock = pygame.time.Clock()
    running = True

    mouse_sens = 0.1
    move_speed = 10.0

    while running:
        dt = clock.tick(60) / 1000.0
        for event in pygame.event.get():
            if event.type == QUIT:
                running = False
            if event.type == KEYDOWN and event.key == K_ESCAPE:
                running = False
            if event.type == KEYDOWN and event.key == K_g:
                # toggle debug grid at runtime if you want
                global DEBUG_DRAW_GRID
                DEBUG_DRAW_GRID = not DEBUG_DRAW_GRID

        mx, my = pygame.mouse.get_rel()
        camera.yaw += mx * mouse_sens
        camera.pitch += my * mouse_sens
        camera.pitch = max(-89.0, min(89.0, camera.pitch))

        keys = pygame.key.get_pressed()
        fwd = right = up = 0.0

        if keys[K_w]:
            fwd += 1.0
        if keys[K_s]:
            fwd -= 1.0
        if keys[K_a]:
            right -= 1.0
        if keys[K_d]:
            right += 1.0
        if keys[K_SPACE]:
            up += 1.0
        if keys[K_LCTRL]:
            up -= 1.0

        if fwd or right or up:
            length = math.sqrt(fwd * fwd + right * right + up * up)
            if length > 0:
                fwd /= length
                right /= length
                up /= length
            camera.move_local(fwd * move_speed * dt,
                              right * move_speed * dt,
                              up * move_speed * dt)

        glClear(GL_COLOR_BUFFER_BIT | GL_DEPTH_BUFFER_BIT)
        glLoadIdentity()
        camera.apply_view()

        glMaterialfv(GL_FRONT_AND_BACK, GL_AMBIENT_AND_DIFFUSE, (0.9, 0.9, 0.9, 1.0))

        draw_dungeon_gl(dungeon)

        pygame.display.flip()

    pygame.quit()


if __name__ == "__main__":
    main()