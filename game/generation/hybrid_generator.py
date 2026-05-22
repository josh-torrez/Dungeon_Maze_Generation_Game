from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import List, Optional, Sequence, Tuple

from game.generation.classic_dungeon import (
    STAIRS_DOWN_ID,
    STAIRS_DOWN_PIECE_A_ID,
    STAIRS_DOWN_PIECE_B_ID,
    STAIRS_DOWN_PIECE_C_ID,
    STAIRS_DOWN_PIECE_D_ID,
)
from game.generation.dungeon_layout import DungeonGenerationConfig, DungeonLayout, TileType
from game.generation.diablo_rooms import RoomTemplate, end_room_prefab, simple_prefabs, start_room_prefab
from game.generation.diablo_tiles import describe_tile

START_STAIR_TILE_IDS = {57, 58, 59, 60}
END_STAIR_TILE_IDS = {
    STAIRS_DOWN_ID,
    STAIRS_DOWN_PIECE_A_ID,
    STAIRS_DOWN_PIECE_B_ID,
    STAIRS_DOWN_PIECE_C_ID,
    STAIRS_DOWN_PIECE_D_ID,
}
FLOOR_TILE_ID = 13


EDGE_N = 1
EDGE_W = 2
EDGE_S = 4
EDGE_E = 8


def _compute_edge_map(
    ownership: List[List[Optional[str]]],
    width: int,
    height: int,
) -> tuple[List[List[int]], set[tuple[int, int]]]:
    """
    Rebuild the edge bitmask from walkable ownership data so the renderer can
    keep drawing north/west wall bands.
    """

    edge_map = [[0 for _ in range(height)] for _ in range(width)]
    wall_slots: set[tuple[int, int]] = set()

    def walkable(x: int, y: int) -> bool:
        if not (0 <= x < width and 0 <= y < height):
            return False
        return ownership[x][y] is not None

    def seam_owner(x: int, y: int, dx: int, dy: int) -> Optional[bool]:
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


@dataclass
class PlacedRoom:
    template: RoomTemplate
    origin: Tuple[int, int]
    source: str


@dataclass
class HybridDungeonGenerator:
    """
    Simplified generator that tiles a handful of SimpleDungeons prefabs.

    The goal is to keep a small, predictable dungeon footprint until the
    legacy hybrid logic is ready again. Start and end rooms come from the
    dedicated prefabs, while one or two filler rooms are sampled from the
    simple_prefabs() catalog.
    """

    config: DungeonGenerationConfig = field(default_factory=DungeonGenerationConfig)
    max_simple_rooms: int = 2

    def __post_init__(self) -> None:
        self.rng = random.Random()
        self._carve_blockers: set[tuple[int, int]] = set()

    def generate(self, seed: Optional[int] = None) -> DungeonLayout:
        width = max(20, self.config.width)
        height = max(20, self.config.height)
        tiles: List[List[int]] = [[2 for _ in range(height)] for _ in range(width)]
        ownership: List[List[Optional[str]]] = [
            [None for _ in range(height)] for _ in range(width)
        ]

        chosen_seed = seed if seed is not None else self.config.seed
        if chosen_seed is None:
            chosen_seed = random.randint(0, 2**31 - 1)
        self.rng.seed(chosen_seed)

        padding = 2
        placement_queue = self._build_room_queue(width, height, padding)
        placements = self._place_rooms(
            placement_queue, tiles, ownership, width, height, padding
        )
        if not placements:
            raise RuntimeError("Failed to place any rooms; try increasing map size.")

        for placement in placements:
            self._carve_room_interior(placement, tiles, ownership)

        self._register_start_room_padding(placements, width, height)
        allowed_start = self._collect_allowed_stairs(placements, "start", START_STAIR_TILE_IDS)
        allowed_end = self._collect_allowed_stairs(placements, "end", END_STAIR_TILE_IDS)

        corridors = self._connect_rooms(placements, tiles, ownership)
        self._constrain_stair_tiles(tiles, allowed_start, allowed_end)

        classes = [
            [describe_tile(tiles[x][y]).tile_type for y in range(height)]
            for x in range(width)
        ]
        edge_map, wall_slots = _compute_edge_map(ownership, width, height)

        metadata = {
            "generator": "simple_sd",
            "seed": chosen_seed,
            "rooms": [self._room_meta(p) for p in placements],
            "corridors": corridors,
            "start_stairs": self._stairs_tile_for_source(placements, "start"),
            "end_stairs": self._stairs_tile_for_source(placements, "end"),
        }

        return DungeonLayout(
            width=width,
            height=height,
            tiles=tiles,
            classes=classes,
            edge_map=edge_map,
            wall_slots=wall_slots,
            metadata=metadata,
        )

    # ------------------------------------------------------------------
    # Room prep / placement
    # ------------------------------------------------------------------

    def _build_room_queue(
        self,
        width: int,
        height: int,
        padding: int,
    ) -> List[tuple[str, RoomTemplate]]:
        queue: List[tuple[str, RoomTemplate]] = []

        max_room_w = max(6, width - padding * 2 - 2)
        max_room_h = max(6, height - padding * 2 - 2)

        def random_room_size(base: int, limit: int) -> int:
            size = base + self.rng.randint(-2, 2)
            return max(6, min(size, limit))

        start_template = start_room_prefab(
            width=random_room_size(12, max_room_w),
            height=random_room_size(12, max_room_h),
        )
        end_template = end_room_prefab(
            width=random_room_size(12, max_room_w),
            height=random_room_size(12, max_room_h),
        )
        queue.append(("start", start_template))
        queue.append(("end", end_template))

        extras = simple_prefabs()
        extras = [
            room.clone() for room in extras if room.width <= max_room_w and room.height <= max_room_h
        ]
        if not extras:
            extras = [start_template.clone()]
        self.rng.shuffle(extras)

        base_capacity = self._estimate_room_capacity(
            width, height, padding, extras + [start_template, end_template]
        )
        desired_simple = max(0, base_capacity - 2)

        idx = 0
        while idx < desired_simple:
            template = extras[idx % len(extras)].clone()
            queue.append(("simple", template))
            idx += 1

        return queue

    def _estimate_room_capacity(
        self,
        width: int,
        height: int,
        padding: int,
        templates: Sequence[RoomTemplate],
    ) -> int:
        if not templates:
            return 2
        min_width = min(t.width for t in templates)
        min_height = min(t.height for t in templates)
        usable_w = max(1, width - padding * 2)
        usable_h = max(1, height - padding * 2)
        cols = max(1, usable_w // max(1, min_width + padding))
        rows = max(1, usable_h // max(1, min_height + padding))
        return max(2, cols * rows)

    def _place_rooms(
        self,
        queue: Sequence[tuple[str, RoomTemplate]],
        tiles: List[List[int]],
        ownership: List[List[Optional[str]]],
        width: int,
        height: int,
        padding: int,
    ) -> List[PlacedRoom]:
        mask = [[False for _ in range(height)] for _ in range(width)]
        placements: List[PlacedRoom] = []

        for source, template in queue:
            placed = self._place_single_room(
                source, template, mask, tiles, ownership, width, height, padding
            )
            if placed is None:
                if source in ("start", "end"):
                    raise RuntimeError(f"Failed to place required {source} room")
                continue
            placements.append(placed)
        return placements

    def _stamp_room(
        self,
        template: RoomTemplate,
        ox: int,
        oy: int,
        owner: str,
        tiles: List[List[int]],
        ownership: List[List[Optional[str]]],
    ) -> None:
        width = len(tiles)
        height = len(tiles[0]) if tiles else 0
        for local_y, row in enumerate(template.tiles):
            for local_x, tile_id in enumerate(row):
                gx = ox + local_x
                gy = oy + local_y
                if not (0 <= gx < width and 0 <= gy < height):
                    continue
                if tile_id == 0:
                    continue
                tile_type = describe_tile(tile_id).tile_type
                if tile_type == TileType.FLOOR:
                    continue
                tiles[gx][gy] = tile_id

    def _place_single_room(
        self,
        source: str,
        template: RoomTemplate,
        mask: List[List[bool]],
        tiles: List[List[int]],
        ownership: List[List[Optional[str]]],
        width: int,
        height: int,
        padding: int,
    ) -> PlacedRoom | None:
        attempts = 200
        for _ in range(attempts):
            max_x = width - padding - template.width
            max_y = height - padding - template.height
            if max_x <= padding or max_y <= padding:
                continue
            ox = self.rng.randint(padding, max_x)
            oy = self.rng.randint(padding, max_y)
            if not self._can_place(mask, template, ox, oy, width, height):
                continue
            self._stamp_room(template, ox, oy, source, tiles, ownership)
            self._mark_mask(mask, template, ox, oy)
            return PlacedRoom(template=template, origin=(ox, oy), source=source)

        max_x = width - padding - template.width
        max_y = height - padding - template.height
        if max_x >= padding and max_y >= padding:
            for oy in range(padding, max_y + 1):
                for ox in range(padding, max_x + 1):
                    if not self._can_place(mask, template, ox, oy, width, height):
                        continue
                    self._stamp_room(template, ox, oy, source, tiles, ownership)
                    self._mark_mask(mask, template, ox, oy)
                    return PlacedRoom(template=template, origin=(ox, oy), source=source)
        return None

    def _can_place(
        self,
        mask: List[List[bool]],
        template: RoomTemplate,
        ox: int,
        oy: int,
        width: int,
        height: int,
    ) -> bool:
        for x in range(ox - 1, ox + template.width + 1):
            for y in range(oy - 1, oy + template.height + 1):
                if x < 0 or y < 0 or x >= width or y >= height:
                    return False
                if mask[x][y]:
                    return False
        return True

    def _mark_mask(
        self,
        mask: List[List[bool]],
        template: RoomTemplate,
        ox: int,
        oy: int,
    ) -> None:
        for x in range(ox, ox + template.width):
            for y in range(oy, oy + template.height):
                if 0 <= x < len(mask) and 0 <= y < len(mask[0]):
                    mask[x][y] = True

    # ------------------------------------------------------------------
    # Corridors
    # ------------------------------------------------------------------

    def _connect_rooms(
        self,
        placements: Sequence[PlacedRoom],
        tiles: List[List[int]],
        ownership: List[List[Optional[str]]],
    ) -> List[dict]:
        corridors: List[dict] = []
        if len(placements) <= 1:
            return corridors

        centers = [self._room_center(p) for p in placements]
        connected = {0}
        edges: List[Tuple[int, int]] = []

        while len(connected) < len(placements):
            best_edge: Tuple[int, int] | None = None
            best_dist = float("inf")
            for a in connected:
                for b in range(len(placements)):
                    if b in connected:
                        continue
                    dist = abs(centers[a][0] - centers[b][0]) + abs(centers[a][1] - centers[b][1])
                    if dist < best_dist:
                        best_dist = dist
                        best_edge = (a, b)
            if best_edge is None:
                break
            edges.append(best_edge)
            connected.add(best_edge[1])

        extra_pairs = self._nearest_neighbors(placements, centers, count=2)
        for pair in extra_pairs:
            edges.append(pair)

        seen = set()
        for a, b in edges:
            key = tuple(sorted((a, b)))
            if key in seen:
                continue
            seen.add(key)
            corridors.append(self._connect_pair(placements[a], placements[b], tiles, ownership))

        return [c for c in corridors if c]

    def _connect_pair(
        self,
        room_a: PlacedRoom,
        room_b: PlacedRoom,
        tiles: List[List[int]],
        ownership: List[List[Optional[str]]],
    ) -> dict | None:
        door_a = self._closest_doorway(room_a, room_b)
        door_b = self._closest_doorway(room_b, room_a)
        start = self._connection_point(room_a, door_a, tiles)
        end = self._connection_point(room_b, door_b, tiles)
        path = self._manhattan_path(start, end)
        self._carve_path(path, tiles, ownership, f"corridor_{room_a.source}_{room_b.source}")
        return {"path": path, "from": start, "to": end}

    def _nearest_neighbors(
        self,
        placements: Sequence[PlacedRoom],
        centers: Sequence[Tuple[int, int]],
        count: int = 1,
    ) -> List[Tuple[int, int]]:
        pairs: List[Tuple[int, int]] = []
        for idx, center in enumerate(centers):
            dists = [
                (abs(center[0] - centers[j][0]) + abs(center[1] - centers[j][1]), j)
                for j in range(len(placements))
                if j != idx
            ]
            dists.sort()
            for _, neighbor in dists[:count]:
                pairs.append((idx, neighbor))
        return pairs

    def _carve_path(
        self,
        path: Sequence[Tuple[int, int]],
        tiles: List[List[int]],
        ownership: List[List[Optional[str]]],
        owner: str,
    ) -> None:
        width = len(tiles)
        height = len(tiles[0]) if tiles else 0
        if not path:
            return

        def carve_cell(cx: int, cy: int) -> bool:
            if not (0 <= cx < width and 0 <= cy < height):
                return False
            if (cx, cy) in self._carve_blockers:
                return False
            current = ownership[cx][cy]
            if current is not None and not self._is_corridor_owner(current):
                return False
            tiles[cx][cy] = 13
            ownership[cx][cy] = owner
            return True

        def carve_horizontal(cx: int, cy: int) -> None:
            carve_cell(cx, cy)
            if not carve_cell(cx, cy + 1):
                carve_cell(cx, cy - 1)

        def carve_vertical(cx: int, cy: int) -> None:
            carve_cell(cx, cy)
            if not carve_cell(cx + 1, cy):
                carve_cell(cx - 1, cy)

        path_list = list(path)
        for idx, (x, y) in enumerate(path_list):
            prev = path_list[idx - 1] if idx > 0 else None
            next_pt = path_list[idx + 1] if idx + 1 < len(path_list) else None
            dx = (x - prev[0]) if prev else (next_pt[0] - x if next_pt else 0)
            dy = (y - prev[1]) if prev else (next_pt[1] - y if next_pt else 0)
            horizontal = dx != 0
            vertical = dy != 0
            if not horizontal and not vertical:
                carve_cell(x, y)
                continue
            if horizontal:
                carve_horizontal(x, y)
            if vertical:
                carve_vertical(x, y)

    def _manhattan_path(
        self,
        start: Tuple[int, int],
        end: Tuple[int, int],
    ) -> List[Tuple[int, int]]:
        path: List[Tuple[int, int]] = []
        x, y = start
        end_x, end_y = end
        step_x = 1 if end_x >= x else -1
        while x != end_x:
            path.append((x, y))
            x += step_x
        step_y = 1 if end_y >= y else -1
        while y != end_y:
            path.append((x, y))
            y += step_y
        path.append((x, y))
        return path

    # ------------------------------------------------------------------
    # Metadata helpers
    # ------------------------------------------------------------------

    def _room_center(self, placement: PlacedRoom) -> Tuple[int, int]:
        cx = placement.origin[0] + placement.template.width // 2
        cy = placement.origin[1] + placement.template.height // 2
        return cx, cy

    def _corridor_anchor(self, placement: PlacedRoom) -> Tuple[int, int]:
        cx, cy = self._room_center(placement)
        if placement.source == "start":
            return self._start_corridor_anchor(placement, cx, cy)
        return cx, cy

    def _start_corridor_anchor(
        self,
        placement: PlacedRoom,
        cx: int,
        cy: int,
    ) -> Tuple[int, int]:
        cols = placement.template.metadata.get("start_stair_cols")
        if not cols:
            return cx, cy
        ox = placement.origin[0]
        blocked = {ox + col for col in cols}
        interior_min = ox + 1
        interior_max = ox + placement.template.width - 2
        if interior_min > interior_max or cx not in blocked:
            return cx, cy
        search_span = placement.template.width
        for offset in range(1, search_span):
            for direction in (1, -1):
                candidate = cx + offset * direction
                if candidate < interior_min or candidate > interior_max:
                    continue
                if candidate not in blocked:
                    return candidate, cy
        return cx, cy

    def _room_meta(self, placement: PlacedRoom) -> dict:
        return {
            "template": placement.template.name,
            "origin": placement.origin,
            "size": (placement.template.width, placement.template.height),
            "source": placement.source,
        }

    def _stairs_tile_for_source(
        self,
        placements: Sequence[PlacedRoom],
        source: str,
    ) -> Optional[Tuple[int, int]]:
        for placement in placements:
            if placement.source != source:
                continue
            return self._room_center(placement)
        return None

    def _collect_allowed_stairs(
        self,
        placements: Sequence[PlacedRoom],
        source: str,
        tile_ids: set[int],
    ) -> set[Tuple[int, int]]:
        coords: set[Tuple[int, int]] = set()
        for placement in placements:
            if placement.source != source:
                continue
            ox, oy = placement.origin
            for local_y, row in enumerate(placement.template.tiles):
                for local_x, tile_id in enumerate(row):
                    if tile_id in tile_ids:
                        coords.add((ox + local_x, oy + local_y))
        return coords

    def _constrain_stair_tiles(
        self,
        tiles: List[List[int]],
        allowed_start: set[Tuple[int, int]],
        allowed_end: set[Tuple[int, int]],
    ) -> None:
        width = len(tiles)
        height = len(tiles[0]) if tiles else 0
        for x in range(width):
            for y in range(height):
                val = tiles[x][y]
                if val in START_STAIR_TILE_IDS and (x, y) not in allowed_start:
                    tiles[x][y] = FLOOR_TILE_ID
                elif val in END_STAIR_TILE_IDS and (x, y) not in allowed_end:
                    tiles[x][y] = FLOOR_TILE_ID

    def _is_corridor_owner(self, owner: Optional[str]) -> bool:
        return bool(owner and owner.startswith("corridor"))
    def _stamp_doorway(
        self,
        placement: PlacedRoom,
        doorway,
        tiles: List[List[int]],
    ) -> None:
        gx = placement.origin[0] + doorway.x
        gy = placement.origin[1] + doorway.y
        if not (0 <= gx < len(tiles) and 0 <= gy < len(tiles[0])):
            return
        tiles[gx][gy] = 13

    def _door_exit_point(self, placement: PlacedRoom, doorway) -> Tuple[int, int]:
        dx = dy = 0
        if doorway.direction == "N":
            dy = -1
        elif doorway.direction == "S":
            dy = 1
        elif doorway.direction == "E":
            dx = 1
        elif doorway.direction == "W":
            dx = -1
        return placement.origin[0] + doorway.x + dx, placement.origin[1] + doorway.y + dy

    def _connection_point(
        self,
        placement: PlacedRoom,
        doorway,
        tiles: List[List[int]],
    ) -> Tuple[int, int]:
        if doorway is not None:
            self._stamp_doorway(placement, doorway, tiles)
            return self._door_exit_point(placement, doorway)
        return self._corridor_anchor(placement)

    def _carve_room_interior(
        self,
        placement: PlacedRoom,
        tiles: List[List[int]],
        ownership: List[List[Optional[str]]],
    ) -> None:
        ox, oy = placement.origin
        w = placement.template.width
        h = placement.template.height
        for x in range(ox + 1, ox + w - 1):
            for y in range(oy + 1, oy + h - 1):
                if not (0 <= x < len(tiles) and 0 <= y < len(tiles[0])):
                    continue
                existing = tiles[x][y]
                existing_type = describe_tile(existing).tile_type
                if existing_type in (TileType.STAIRS_UP, TileType.STAIRS_DOWN):
                    ownership[x][y] = placement.source
                    continue
                tiles[x][y] = 13
                ownership[x][y] = placement.source

    def _register_start_room_padding(
        self,
        placements: Sequence[PlacedRoom],
        width: int,
        height: int,
    ) -> None:
        self._carve_blockers = set()
        for placement in placements:
            if placement.source != "start":
                continue
            cols = placement.template.metadata.get("start_stair_cols")
            wall_row = placement.template.metadata.get("start_stair_wall_row")
            if not cols or wall_row is None:
                continue
            wall_y = placement.origin[1] + wall_row
            rows = {wall_y}
            if wall_y > 0:
                rows.add(wall_y - 1)
            inner_row = wall_y + 1
            if inner_row < height:
                rows.add(inner_row)
            for local_col in cols:
                gx = placement.origin[0] + local_col
                if not (0 <= gx < width):
                    continue
                for gy in rows:
                    if 0 <= gy < height:
                        self._carve_blockers.add((gx, gy))

    def _closest_doorway(
        self,
        source: PlacedRoom,
        target: PlacedRoom,
    ):
        doorways = source.template.doorways
        if not doorways:
            return None
        target_cx, target_cy = self._room_center(target)
        best = None
        best_dist = float("inf")
        for doorway in doorways:
            wx = source.origin[0] + doorway.x
            wy = source.origin[1] + doorway.y
            dist = abs(wx - target_cx) + abs(wy - target_cy)
            if dist < best_dist:
                best = doorway
                best_dist = dist
        return best
