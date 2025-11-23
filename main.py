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
from PIL import Image

# Import the assimp-based model loader
from obj_loader import load_model, AssimpModel

# ====================================================
#   GLOBALS / SETTINGS
# ====================================================

DEBUG_DRAW_GRID = False  # Disabled for gameplay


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
    is_starting_room: bool = False  # Flag to mark the starting room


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

        # Place starting room first (if one exists)
        starting_prefab = None
        for pf in prefabs:
            if pf.is_starting_room:
                starting_prefab = pf
                break

        if starting_prefab:
            # Place starting room in the center of the dungeon
            if not self._try_place_starting_room(starting_prefab):
                return False

        # Min count (skip starting room if already placed)
        for pf in prefabs:
            if pf.is_starting_room and starting_prefab is not None:
                continue  # Already placed
            for _ in range(pf.min_count):
                if not self._try_place_random_room(pf):
                    return False

        # Up to max_count
        for pf in prefabs:
            if pf.is_starting_room:
                continue  # Already placed
            extra = max(0, pf.max_count - pf.min_count)
            for _ in range(extra):
                if not self._try_place_random_room(pf):
                    break

        return len(self.placed_rooms) > 0

    def _try_place_starting_room(self, prefab: RoomPrefabGL) -> bool:
        """Place the starting room near the center of the dungeon."""
        dx, dy, dz = self.dungeon_size
        sx, sy, sz = prefab.size_voxels

        if sx > dx or sy > dy or sz > dz:
            return False

        # Try to place near center first
        center_x = (dx - sx) // 2
        center_z = (dz - sz) // 2

        # Try center position first
        candidate = PlacedRoomGL(prefab, center_x, 0, center_z)
        if not self._room_overlaps(candidate):
            self._commit_room(candidate)
            return True

        # If center fails, try nearby positions
        for offset_x in range(-3, 4):
            for offset_z in range(-3, 4):
                gx = center_x + offset_x
                gz = center_z + offset_z
                if 0 <= gx <= dx - sx and 0 <= gz <= dz - sz:
                    candidate = PlacedRoomGL(prefab, gx, 0, gz)
                    if not self._room_overlaps(candidate):
                        self._commit_room(candidate)
                        return True

        # Fallback to random placement
        return self._try_place_random_room(prefab)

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

    # No ceiling - removed for top-down isometric view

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
    glColor4f(0.0, 0.8, 0.2, 1)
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
#   TEXTURE / SPRITE LOADING
# ====================================================

def load_texture(image_path):
    """Load a texture from an image file and return the OpenGL texture ID."""
    try:
        img = Image.open(image_path)
        # Don't flip - we'll handle texture coordinates properly
        img_data = img.convert("RGBA").tobytes()
        width, height = img.size

        texture_id = glGenTextures(1)
        glBindTexture(GL_TEXTURE_2D, texture_id)

        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_NEAREST)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE)

        glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA, width, height, 0, GL_RGBA, GL_UNSIGNED_BYTE, img_data)

        print(f"Loaded texture from {image_path}: {width}x{height}, ID={texture_id}")
        return texture_id
    except Exception as e:
        print(f"Error loading texture {image_path}: {e}")
        return None


# ====================================================
#   PLAYER CHARACTER (SPRITE-BASED)
# ====================================================

class Player:
    """
    Player character using sprite sheet for 8-directional rendering.
    Sprite sheet layout (4x4 grid, 16 frames):
    - Frames 0-7: UV map versions (top 2 rows)
    - Frames 8-15: Rendered sprites (bottom 2 rows)

    Directional mapping (frames 8-15, bottom 2 rows):
    Row 3 (frames 8-11): facing player, SW, W, NW
    Row 4 (frames 12-15): N, NE, E, SE
    """

    # Sprite frame indices for 8 directions
    # Grid positions 1-8 (indices 0-7) are UV maps
    # Grid positions 9-16 (indices 8-15) are RENDERED sprites - these are what we want!
    SPRITE_FRAMES = {
        'S': 8,   # Grid position 9 - South (facing camera/player)
        'SW': 9,  # Grid position 10 - South-West
        'W': 10,  # Grid position 11 - West
        'NW': 11, # Grid position 12 - North-West
        'N': 12,  # Grid position 13 - North
        'NE': 13, # Grid position 14 - North-East
        'E': 14,  # Grid position 15 - East
        'SE': 15, # Grid position 16 - South-East
    }

    def __init__(self, x, y, z, sprite_texture_id, sprite_size=2.0):
        self.x = x
        self.y = y
        self.z = z
        self.sprite_texture_id = sprite_texture_id
        self.sprite_size = sprite_size
        self.facing_direction = 'S'  # Default facing south

    def get_sprite_frame_coords(self):
        """
        Get texture coordinates for the current sprite frame.
        Sprite sheet is 1024x1024, divided into 4x4 grid (256x256 per sprite).
        Frame indices 0-7 are UV maps (top 2 rows).
        Frame indices 8-15 are rendered sprites (bottom 2 rows) - these are what we use!
        """
        frame_index = self.SPRITE_FRAMES.get(self.facing_direction, 8)

        # Calculate row and column in the 4x4 grid (0-indexed)
        row = frame_index // 4  # 0-3
        col = frame_index % 4   # 0-3

        # Each sprite is 1/4 of the texture (0.25 in texture coordinates)
        u0 = col * 0.25
        u1 = u0 + 0.25

        # PIL has (0,0) at top-left, OpenGL has (0,0) at bottom-left
        # So we need to flip v-coordinates
        # For row 2 (frames 8-11): v goes from 0.25 to 0.5 in OpenGL space
        # For row 3 (frames 12-15): v goes from 0.0 to 0.25 in OpenGL space
        v0 = 1.0 - ((row + 1) * 0.25)  # Bottom edge of sprite
        v1 = 1.0 - (row * 0.25)         # Top edge of sprite

        return u0, v0, u1, v1

    def update_facing_direction(self, move_x, move_z):
        """
        Update the player's facing direction based on movement direction.
        """
        if abs(move_x) < 0.001 and abs(move_z) < 0.001:
            return  # No movement, keep current direction

        # Calculate angle from movement vector
        angle = math.degrees(math.atan2(move_x, -move_z))
        if angle < 0:
            angle += 360

        # Determine facing direction based on 8 cardinal/ordinal directions
        if 337.5 <= angle or angle < 22.5:
            self.facing_direction = 'N'
        elif 22.5 <= angle < 67.5:
            self.facing_direction = 'NE'
        elif 67.5 <= angle < 112.5:
            self.facing_direction = 'E'
        elif 112.5 <= angle < 157.5:
            self.facing_direction = 'SE'
        elif 157.5 <= angle < 202.5:
            self.facing_direction = 'S'
        elif 202.5 <= angle < 247.5:
            self.facing_direction = 'SW'
        elif 247.5 <= angle < 292.5:
            self.facing_direction = 'W'
        elif 292.5 <= angle < 337.5:
            self.facing_direction = 'NW'

    def move(self, dx, dz, dungeon):
        """
        Move the player with collision detection against dungeon walls.
        """
        # Try to move in X direction
        new_x = self.x + dx
        if not self.check_collision(new_x, self.z, dungeon):
            self.x = new_x

        # Try to move in Z direction
        new_z = self.z + dz
        if not self.check_collision(self.x, new_z, dungeon):
            self.z = new_z

        # Update facing direction based on movement
        self.update_facing_direction(dx, dz)

    def check_collision(self, wx, wz, dungeon):
        """
        Check if world position (wx, wz) collides with dungeon walls.
        Returns True if there's a collision, False if position is valid.
        """
        vx, vy, vz = dungeon.voxel_scale
        dx, dy, dz = dungeon.dungeon_size

        # Convert world coordinates to grid coordinates
        grid_x = int(wx / vx)
        grid_z = int(wz / vz)
        grid_y = 0  # Player is always on ground floor

        # Check bounds
        if grid_x < 0 or grid_x >= dx or grid_z < 0 or grid_z >= dz:
            return True

        # Check if position is in a room or corridor (valid areas)
        cell = dungeon.grid[grid_y][grid_z][grid_x]
        if cell is None:
            return True  # Collision with empty space (wall)

        return False  # No collision (in room or corridor)

    def render(self, camera):
        """
        Render the player as a billboard sprite for isometric view.
        The sprite stands upright and faces the camera.
        """
        if self.sprite_texture_id is None:
            # Draw a colored cube as fallback if no texture
            self._draw_fallback_cube()
            return

        glPushAttrib(GL_ENABLE_BIT | GL_CURRENT_BIT | GL_DEPTH_BUFFER_BIT)
        glDisable(GL_LIGHTING)
        glEnable(GL_TEXTURE_2D)
        glEnable(GL_BLEND)
        glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)

        # Disable depth write for sprite (helps with transparency sorting)
        glDepthMask(GL_FALSE)

        glBindTexture(GL_TEXTURE_2D, self.sprite_texture_id)
        glColor4f(1.0, 1.0, 1.0, 1.0)

        # Get texture coordinates for current sprite frame
        u0, v0, u1, v1 = self.get_sprite_frame_coords()

        glPushMatrix()

        # Position sprite at player location, bottom of sprite on the ground
        glTranslatef(self.x, self.y, self.z)

        # Billboard: counter-rotate the camera's yaw so sprite faces camera
        # Use negative yaw to undo camera rotation
        glRotatef(-camera.yaw, 0, 1, 0)

        # Draw quad with sprite texture - sprite stands upright from ground
        half_width = self.sprite_size / 2
        height = self.sprite_size

        glBegin(GL_QUADS)
        glTexCoord2f(u0, v0); glVertex3f(-half_width, 0, 0)       # bottom-left
        glTexCoord2f(u1, v0); glVertex3f(half_width, 0, 0)        # bottom-right
        glTexCoord2f(u1, v1); glVertex3f(half_width, height, 0)   # top-right
        glTexCoord2f(u0, v1); glVertex3f(-half_width, height, 0)  # top-left
        glEnd()

        glPopMatrix()

        glDepthMask(GL_TRUE)
        glPopAttrib()

    def _draw_fallback_cube(self):
        """Draw a simple colored cube if texture is missing."""
        glPushAttrib(GL_ENABLE_BIT | GL_CURRENT_BIT)
        glDisable(GL_TEXTURE_2D)
        glEnable(GL_LIGHTING)
        glColor3f(0.2, 0.8, 0.2)  # Green cube

        glPushMatrix()
        glTranslatef(self.x, self.y, self.z)

        # Draw a simple cube
        size = self.sprite_size / 2
        glBegin(GL_QUADS)
        # Top
        glNormal3f(0, 1, 0)
        glVertex3f(-size, size * 2, -size)
        glVertex3f(size, size * 2, -size)
        glVertex3f(size, size * 2, size)
        glVertex3f(-size, size * 2, size)
        # Bottom
        glNormal3f(0, -1, 0)
        glVertex3f(-size, 0, -size)
        glVertex3f(-size, 0, size)
        glVertex3f(size, 0, size)
        glVertex3f(size, 0, -size)
        # Front
        glNormal3f(0, 0, 1)
        glVertex3f(-size, 0, size)
        glVertex3f(-size, size * 2, size)
        glVertex3f(size, size * 2, size)
        glVertex3f(size, 0, size)
        # Back
        glNormal3f(0, 0, -1)
        glVertex3f(-size, 0, -size)
        glVertex3f(size, 0, -size)
        glVertex3f(size, size * 2, -size)
        glVertex3f(-size, size * 2, -size)
        # Right
        glNormal3f(1, 0, 0)
        glVertex3f(size, 0, -size)
        glVertex3f(size, 0, size)
        glVertex3f(size, size * 2, size)
        glVertex3f(size, size * 2, -size)
        # Left
        glNormal3f(-1, 0, 0)
        glVertex3f(-size, 0, -size)
        glVertex3f(-size, size * 2, -size)
        glVertex3f(-size, size * 2, size)
        glVertex3f(-size, 0, size)
        glEnd()

        glPopMatrix()
        glPopAttrib()


# ====================================================
#   CAMERA + OPENGL INIT
# ====================================================

class Camera:
    """
    Isometric camera for Diablo-like top-down view.

    Classic isometric uses:
    - 45° yaw rotation (diamond-shaped tiles)
    - ~35.264° pitch (arctan(1/sqrt(2)) - true isometric angle)

    For a more Diablo 2-like view, we use ~60° pitch for a steeper top-down angle.
    """

    # Isometric angle constants
    ISOMETRIC_YAW = -45.0     # 45° rotation for diamond tiles (negative to fix orientation)
    ISOMETRIC_PITCH = 60.0    # Steep top-down angle (positive = looking down from above)

    def __init__(self, x=0.0, y=50.0, z=0.0):
        # Target position (what the camera looks at - usually player position)
        self.target_x = x
        self.target_y = 0.0
        self.target_z = z

        # Fixed isometric angles
        self.yaw = self.ISOMETRIC_YAW
        self.pitch = self.ISOMETRIC_PITCH

        # Camera height offset for orthographic view
        self.height_offset = y

    def apply_view(self):
        """Apply the isometric camera transformation."""
        # First rotate to get isometric angle
        glRotatef(self.pitch, 1, 0, 0)
        glRotatef(self.yaw, 0, 1, 0)
        # Then translate to center on target
        glTranslatef(-self.target_x, -self.height_offset, -self.target_z)

    def follow_target(self, x, y, z):
        """Update camera to follow a target position (e.g., player)."""
        self.target_x = x
        self.target_y = y
        self.target_z = z


def init_opengl(width, height, zoom=20.0):
    """
    Initialize OpenGL with orthographic projection for Diablo-like isometric view.

    Args:
        width: Screen width
        height: Screen height
        zoom: Orthographic zoom level (smaller = more zoomed in)
    """
    glViewport(0, 0, width, height)
    glMatrixMode(GL_PROJECTION)
    glLoadIdentity()

    # Orthographic projection for Diablo-like view
    aspect = width / float(height)
    glOrtho(-zoom * aspect, zoom * aspect, -zoom, zoom, -100.0, 500.0)

    glMatrixMode(GL_MODELVIEW)
    glLoadIdentity()

    glEnable(GL_DEPTH_TEST)
    glDisable(GL_CULL_FACE)

    glEnable(GL_LIGHTING)
    glEnable(GL_LIGHT0)
    glLightfv(GL_LIGHT0, GL_POSITION, (0.5, 1.0, 0.3, 0.0))  # Directional light from above-front
    glLightfv(GL_LIGHT0, GL_DIFFUSE, (1.0, 1.0, 1.0, 1.0))
    glLightfv(GL_LIGHT0, GL_AMBIENT, (0.5, 0.5, 0.5, 1.0))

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
    # Starting room - player always spawns here
    starting_room = RoomPrefabGL(
        name="StartingRoom",
        size_voxels=(8, 3, 8),
        min_count=1,
        max_count=1,
        is_starting_room=True,
    )

    big_room = RoomPrefabGL(
        name="BigRoom",
        size_voxels=(6, 3, 6),
        min_count=2,
        max_count=3,
    )

    small_room = RoomPrefabGL(
        name="SmallRoom",
        size_voxels=(4, 3, 4),
        min_count=7,
        max_count=9,
    )

    corridor_prefab = RoomPrefabGL(
        name="Corridor",
        size_voxels=(1, 1, 1),
    )

    dungeon = DungeonGeneratorGL(
        dungeon_size=(40, 3, 40),
        voxel_scale=(2.0, 2.0, 2.0),
        room_prefabs=[starting_room, big_room, small_room],
        corridor_prefab=corridor_prefab,
        max_retries=5,
    )

    if not dungeon.generate():
        print("Failed to generate dungeon")
    else:
        print("Dungeon generated with", len(dungeon.placed_rooms), "rooms")

    # Load player sprite texture
    import os
    script_dir = os.path.dirname(os.path.abspath(__file__))
    sprite_path = os.path.join(script_dir, "Assets", "enemy.png")
    player_texture = load_texture(sprite_path)

    # Create player at center of first big room
    spawn_room = None
    for room in dungeon.placed_rooms:
        if room.prefab.name == "BigRoom":
            spawn_room = room
            break

    if spawn_room:
        room_center_x, room_center_y, room_center_z = spawn_room.world_position(dungeon.voxel_scale)
        sx, sy, sz = spawn_room.prefab.size_voxels
        vx, vy, vz = dungeon.voxel_scale
        player_x = room_center_x + (sx * vx) / 2
        player_y = room_center_y + vy * 0.1  # Slightly above floor
        player_z = room_center_z + (sz * vz) / 2
        print(f"Player spawned in first big room at ({player_x:.1f}, {player_y:.1f}, {player_z:.1f})")
    else:
        # Fallback to first room if no big room found
        if dungeon.placed_rooms:
            first_room = dungeon.placed_rooms[0]
            room_center_x, room_center_y, room_center_z = first_room.world_position(dungeon.voxel_scale)
            sx, sy, sz = first_room.prefab.size_voxels
            vx, vy, vz = dungeon.voxel_scale
            player_x = room_center_x + (sx * vx) / 2
            player_y = room_center_y + vy * 0.1
            player_z = room_center_z + (sz * vz) / 2
            print(f"Player spawned in first available room at ({player_x:.1f}, {player_y:.1f}, {player_z:.1f})")
        else:
            player_x, player_y, player_z = 20.0, 0.2, 20.0
            print("Warning: No rooms generated, using default spawn position")

    # Player sprite scaled for isometric view (larger for orthographic projection)
    player = Player(player_x, player_y, player_z, player_texture, sprite_size=4.0)

    # Isometric camera setup - follows player with fixed angle
    camera = Camera(x=player_x, y=30.0, z=player_z)

    clock = pygame.time.Clock()
    running = True

    move_speed = 8.0  # Player movement speed

    # Show mouse cursor since we don't need mouse look
    pygame.mouse.set_visible(True)
    pygame.event.set_grab(False)

    while running:
        dt = clock.tick(60) / 1000.0
        for event in pygame.event.get():
            if event.type == QUIT:
                running = False
            if event.type == KEYDOWN and event.key == K_ESCAPE:
                running = False

        # Keyboard movement - isometric controls
        # W/S move along the isometric "up/down" axis
        # A/D move along the isometric "left/right" axis
        keys = pygame.key.get_pressed()

        # For isometric view with 45° rotation, we need to transform input
        # W = move "up" on screen = -X, -Z in world space
        # S = move "down" on screen = +X, +Z in world space
        # A = move "left" on screen = -X, +Z in world space
        # D = move "right" on screen = +X, -Z in world space
        move_x = 0.0
        move_z = 0.0

        if keys[K_w]:
            move_x -= 1.0
            move_z -= 1.0
        if keys[K_s]:
            move_x += 1.0
            move_z += 1.0
        if keys[K_a]:
            move_x -= 1.0
            move_z += 1.0
        if keys[K_d]:
            move_x += 1.0
            move_z -= 1.0

        # Normalize movement vector
        if move_x or move_z:
            length = math.sqrt(move_x * move_x + move_z * move_z)
            if length > 0:
                move_x /= length
                move_z /= length

            dx = move_x * move_speed * dt
            dz = move_z * move_speed * dt
            player.move(dx, dz, dungeon)

        # Camera follows player
        camera.follow_target(player.x, player.y, player.z)

        glClear(GL_COLOR_BUFFER_BIT | GL_DEPTH_BUFFER_BIT)
        glLoadIdentity()
        camera.apply_view()

        glMaterialfv(GL_FRONT_AND_BACK, GL_AMBIENT_AND_DIFFUSE, (0.9, 0.9, 0.9, 1.0))

        draw_dungeon_gl(dungeon)

        # Render player sprite
        player.render(camera)

        pygame.display.flip()

    pygame.quit()


if __name__ == "__main__":
    main()