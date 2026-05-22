from array import array
from dataclasses import dataclass, field
import math

from OpenGL.GL import *
from game.assets_loaders.tile_atlas import AtlasRegion, DungeonAtlas
from game.rendering.perspective import ViewState, iso_half_extents  # type hints only, optional
from game.rendering.shader_program import ShaderProgram
from game.systems.lighting import LightSource, light_signature, sample_tile_light


# ------------------------------------------------------------
# Helpers
# ------------------------------------------------------------

def _is_floorish(cell: str | None) -> bool:
    return cell in ("FLOOR", "STAIRS", "PILLAR", "DOOR", "DOOR_L", "DOOR_R")


def _floor_at(grid, nx: int, nz: int, width: int, depth: int) -> bool:
    if not (0 <= nx < width and 0 <= nz < depth):
        return False
    return _is_floorish(grid[0][nz][nx])


EDGE_N = 1
EDGE_W = 2
EDGE_S = 4
EDGE_E = 8

DOOR_CELLS = {"DOOR", "DOOR_L", "DOOR_R"}
STAIR_CELLS = {"STAIRS"}
DOWN_STAIRS_KEYS = {
    "l1_stairs_down_piece_a",
    "l1_stairs_down_piece_b",
    "l1_stairs_down_piece_c",
    "l1_stairs_down_piece_d",
}


def _tile_key_at(dungeon, x: int, z: int) -> str | None:
    keys = getattr(dungeon, "tile_keys", None)
    if not keys:
        return None
    if 0 <= z < len(keys) and 0 <= x < len(keys[z]):
        return keys[z][x]
    return None


def _atlas_region_for_key(atlas: DungeonAtlas, key: str | None):
    if not key:
        return None
    return atlas.region_for_sprite(key)


def _floor_region_for_cell(atlas: DungeonAtlas, cell: str, tile_key: str | None):
    """
    Resolve the atlas region for a tile's floor pass.
    Door cells keep using the generic floor because their upright sprite renders
    later in the door pass.
    """
    if cell not in DOOR_CELLS:
        region = _atlas_region_for_key(atlas, tile_key)
        if region is not None:
            return region

    if cell == "STAIRS":
        return atlas.stairs
    if cell == "PILLAR":
        return atlas.pillar_floor
    return atlas.floor


def _edge_bits(grid, edge_map, x: int, z: int, width: int, depth: int) -> int:
    """Combine edge_map bits (if present) with adjacency-derived edges."""
    bits = 0
    if edge_map:
        bits |= edge_map[x][z]
    if not _floor_at(grid, x, z, width, depth):
        return bits
    if not _floor_at(grid, x, z - 1, width, depth):
        bits |= EDGE_N
    if not _floor_at(grid, x - 1, z, width, depth):
        bits |= EDGE_W
    if not _floor_at(grid, x, z + 1, width, depth):
        bits |= EDGE_S
    if not _floor_at(grid, x + 1, z, width, depth):
        bits |= EDGE_E
    return bits


def _iter_tiles_isometric(min_x: int, max_x: int, min_z: int, max_z: int):
    """
    Yield (tx, tz) pairs in ScrollRT painting order.
    We traverse diagonals (increasing tx+tz) so far tiles draw first and
    south/east tiles resolve last to match the painter order.
    """
    if min_x >= max_x or min_z >= max_z:
        return
    min_diag = min_x + min_z
    max_diag = (max_x - 1) + (max_z - 1)
    for diag in range(min_diag, max_diag + 1):
        for tz in range(min_z, max_z):
            tx = diag - tz
            if min_x <= tx < max_x:
                yield tx, tz


def _wall_fade_alpha(
    tx: float,
    tz: float,
    player_tile: tuple[float, float] | None,
    fade_distance: float = 3.5,
    lateral_threshold: float = 6.0,
) -> float:
    if player_tile is None:
        return 1.0
    px, pz = player_tile
    dz = tz - pz
    if dz <= 0:
        return 1.0
    if abs(tx - px) > lateral_threshold:
        return 1.0
    fade = min(1.0, dz / fade_distance)
    return max(0.2, 1.0 - fade)


def _iso_metrics(tx: float, tz: float) -> tuple[float, float]:
    """Return (diag, iso_x) coordinates for a tile-space position."""
    diag = tx + tz
    iso_x = tx - tz
    return diag, iso_x


def _should_occlude(
    player_diag: float | None,
    player_iso_x: float | None,
    occ_diag: float | None,
    occ_iso_x: float | None,
    max_diag_delta: float = 7.0,
    lateral_threshold: float = 7.5,
) -> bool:
    if (
        player_diag is None
        or player_iso_x is None
        or occ_diag is None
        or occ_iso_x is None
    ):
        return False
    diag_delta = occ_diag - player_diag
    if diag_delta < -0.35 or diag_delta > max_diag_delta:
        return False
    if abs(occ_iso_x - player_iso_x) > lateral_threshold:
        return False
    return True


@dataclass
class QuadBatchBuffers:
    vertex_vbo: int
    uv_vbo: int
    color_vbo: int


@dataclass
class PassCache:
    name: str
    positions: array = field(default_factory=lambda: array("f"))
    uvs: array = field(default_factory=lambda: array("f"))
    colors: array = field(default_factory=lambda: array("f"))
    dirty: bool = True

    def clear(self) -> None:
        self.positions = array("f")
        self.uvs = array("f")
        self.colors = array("f")
        self.dirty = True


@dataclass
class DungeonRenderCache:
    dungeon_id: int | None = None
    center_tx: float = math.nan
    center_tz: float = math.nan
    radius: int = -1
    screen_w: int = 0
    screen_h: int = 0
    player_tile_x: float = math.nan
    player_tile_z: float = math.nan
    light_signature: tuple = field(default_factory=tuple)
    floor_pass: PassCache = field(default_factory=lambda: PassCache("floors"))
    stairs_pass: PassCache = field(default_factory=lambda: PassCache("stairs"))
    wall_back_pass: PassCache = field(default_factory=lambda: PassCache("walls_back"))
    wall_front_pass: PassCache = field(default_factory=lambda: PassCache("walls_front"))


CACHE_EPSILON = 1e-4

_QUAD_BATCHES: dict[str, QuadBatchBuffers] = {}
_RENDER_CACHE = DungeonRenderCache()


def _get_quad_batch(name: str) -> QuadBatchBuffers:
    batch = _QUAD_BATCHES.get(name)
    if batch is None:
        vertex_vbo = glGenBuffers(1)
        uv_vbo = glGenBuffers(1)
        color_vbo = glGenBuffers(1)
        batch = QuadBatchBuffers(vertex_vbo=vertex_vbo, uv_vbo=uv_vbo, color_vbo=color_vbo)
        _QUAD_BATCHES[name] = batch
    return batch


def _cache_needs_update(
    cache: DungeonRenderCache,
    dungeon_id: int,
    center_tx: float,
    center_tz: float,
    radius: int,
    screen_w: int,
    screen_h: int,
    player_tile_x: float,
    player_tile_z: float,
    lights_sig: tuple,
) -> bool:
    if cache.dungeon_id != dungeon_id:
        return True
    if cache.radius != radius or cache.screen_w != screen_w or cache.screen_h != screen_h:
        return True
    if math.isnan(cache.center_tx) or math.isnan(cache.center_tz):
        return True
    if abs(cache.center_tx - center_tx) > CACHE_EPSILON:
        return True
    if abs(cache.center_tz - center_tz) > CACHE_EPSILON:
        return True
    if math.isnan(cache.player_tile_x) or math.isnan(cache.player_tile_z):
        return True
    if abs(cache.player_tile_x - player_tile_x) > CACHE_EPSILON:
        return True
    if abs(cache.player_tile_z - player_tile_z) > CACHE_EPSILON:
        return True
    if cache.light_signature != lights_sig:
        return True
    return False


def _upload_quad_batch(batch: QuadBatchBuffers, positions: array, uvs: array, colors: array) -> None:
    pos_data = positions.tobytes()
    uv_data = uvs.tobytes()
    color_data = colors.tobytes()

    glBindBuffer(GL_ARRAY_BUFFER, batch.vertex_vbo)
    glBufferData(GL_ARRAY_BUFFER, len(pos_data), pos_data, GL_DYNAMIC_DRAW)

    glBindBuffer(GL_ARRAY_BUFFER, batch.uv_vbo)
    glBufferData(GL_ARRAY_BUFFER, len(uv_data), uv_data, GL_DYNAMIC_DRAW)

    glBindBuffer(GL_ARRAY_BUFFER, batch.color_vbo)
    glBufferData(GL_ARRAY_BUFFER, len(color_data), color_data, GL_DYNAMIC_DRAW)


def _issue_quad_draw(batch: QuadBatchBuffers, vertex_count: int) -> None:
    glEnableClientState(GL_VERTEX_ARRAY)
    glEnableClientState(GL_TEXTURE_COORD_ARRAY)
    glEnableClientState(GL_COLOR_ARRAY)

    glBindBuffer(GL_ARRAY_BUFFER, batch.vertex_vbo)
    glVertexPointer(3, GL_FLOAT, 0, None)

    glBindBuffer(GL_ARRAY_BUFFER, batch.uv_vbo)
    glTexCoordPointer(2, GL_FLOAT, 0, None)

    glBindBuffer(GL_ARRAY_BUFFER, batch.color_vbo)
    glColorPointer(4, GL_FLOAT, 0, None)

    glDrawArrays(GL_QUADS, 0, vertex_count)

    glBindBuffer(GL_ARRAY_BUFFER, 0)
    glDisableClientState(GL_COLOR_ARRAY)
    glDisableClientState(GL_TEXTURE_COORD_ARRAY)
    glDisableClientState(GL_VERTEX_ARRAY)


def _append_quad(
    position_buf: array,
    uv_buf: array,
    color_buf: array,
    left: float,
    right: float,
    top: float,
    bottom: float,
    z_val: float,
    region: AtlasRegion,
    color: tuple[float, float, float, float],
) -> None:
    u0, v0, u1, v1 = region.u0, region.v0, region.u1, region.v1
    r, g, b, a = color
    position_buf.extend(
        [
            left,
            top,
            z_val,
            right,
            top,
            z_val,
            right,
            bottom,
            z_val,
            left,
            bottom,
            z_val,
        ]
    )
    uv_buf.extend([u0, v0, u1, v0, u1, v1, u0, v1])
    color_buf.extend([r, g, b, a] * 4)


def _draw_quad_pass(pass_cache: PassCache) -> None:
    positions = pass_cache.positions
    uvs = pass_cache.uvs
    colors = pass_cache.colors
    if not positions:
        return
    vertex_count = len(positions) // 3
    if vertex_count == 0:
        return
    if len(uvs) // 2 != vertex_count:
        raise ValueError(f"UV/vertex count mismatch for quad batch '{pass_cache.name}'")
    if len(colors) // 4 != vertex_count:
        raise ValueError(f"Color/vertex count mismatch for quad batch '{pass_cache.name}'")

    batch = _get_quad_batch(pass_cache.name)
    if pass_cache.dirty:
        _upload_quad_batch(batch, positions, uvs, colors)
        pass_cache.dirty = False
    _issue_quad_draw(batch, vertex_count)


def _rebuild_render_cache(
    cache: DungeonRenderCache,
    dungeon,
    atlas: DungeonAtlas,
    center_tx: float,
    center_tz: float,
    center_sx: float,
    center_sy: float,
    radius: int,
    screen_w: int,
    screen_h: int,
    lights: list[LightSource] | None,
    ambient_light: float,
    player_tile: tuple[float, float] | None,
) -> None:
    grid = dungeon.grid
    edge_map = getattr(dungeon, "edge_map", None)
    wall_slots = getattr(dungeon, "wall_slots", set())

    depth = len(grid[0])
    width = len(grid[0][0])

    tile_w = atlas.tile_w
    sprite_h = atlas.tile_h
    half_w, half_h = iso_half_extents(tile_w)
    CELL_W = tile_w
    CELL_H = sprite_h

    min_x = max(0, int(center_tx - radius))
    max_x = min(width, int(center_tx + radius))
    min_z = max(0, int(center_tz - radius))
    max_z = min(depth, int(center_tz + radius))
    tile_coords = list(_iter_tiles_isometric(min_x, max_x, min_z, max_z))

    floor_pass = cache.floor_pass
    stairs_pass = cache.stairs_pass
    floor_pass.clear()
    stairs_pass.clear()

    wall_quads: list[
        tuple[float, AtlasRegion, float, float, float, float, float, tuple[float, float, float, float], float | None, float | None]
    ] = []

    z_floor = 0.0
    z_stairs = -0.05
    for tx, tz in tile_coords:
        if (tx, tz) in wall_slots:
            continue

        cell = grid[0][tz][tx]
        if not _is_floorish(cell):
            continue

        tile_key = _tile_key_at(dungeon, tx, tz)
        region = _floor_region_for_cell(atlas, cell, tile_key)
        if region is None:
            continue

        dx = tx - center_tx
        dz = tz - center_tz
        sx = center_sx + (dx - dz) * half_w
        sy = center_sy + (dx + dz) * half_h

        left = sx - CELL_W * 0.5
        right = sx + CELL_W * 0.5
        bottom = sy
        top = sy - CELL_H

        tile_light = sample_tile_light(lights, tx + 0.5, tz + 0.5, ambient_light)
        color = (tile_light, tile_light, tile_light, 1.0)
        is_stair = cell in STAIR_CELLS
        target_pass = stairs_pass if is_stair else floor_pass
        z_val = z_stairs if is_stair else z_floor
        _append_quad(target_pass.positions, target_pass.uvs, target_pass.colors, left, right, top, bottom, z_val, region, color)

        if is_stair and tile_key in DOWN_STAIRS_KEYS:
            occ_alpha = _wall_fade_alpha(tx, tz, player_tile) * 0.55
            occ_color = (tile_light, tile_light, tile_light, occ_alpha)
            sample_tx = tx + 0.5
            sample_tz = tz + 0.5
            occ_diag, occ_iso = _iso_metrics(sample_tx, sample_tz)
            wall_quads.append((top, region, left, right, top, bottom, z_stairs, occ_color, occ_diag, occ_iso))

    z_north = -0.2
    z_south = -0.3
    z_corner = -0.25
    z_door = -0.2

    def enqueue_quad(
        region: AtlasRegion,
        left: float,
        right: float,
        top: float,
        bottom: float,
        z_val: float,
        color: tuple[float, float, float, float],
        occlusion_sample: tuple[float, float] | None = None,
    ):
        occ_diag = occ_iso = None
        if occlusion_sample is not None:
            occ_diag, occ_iso = _iso_metrics(*occlusion_sample)
        wall_quads.append((top, region, left, right, top, bottom, z_val, color, occ_diag, occ_iso))

    for tx, tz in tile_coords:
        cell = grid[0][tz][tx]
        if not _is_floorish(cell) or cell in DOOR_CELLS or cell in STAIR_CELLS:
            continue

        bits = _edge_bits(grid, edge_map, tx, tz, width, depth)
        north_edge = bool(bits & EDGE_N)
        west_edge = bool(bits & EDGE_W)

        dx = tx - center_tx
        dz = tz - center_tz
        sx = center_sx + (dx - dz) * half_w
        sy = center_sy + (dx + dz) * half_h

        tile_light = sample_tile_light(lights, tx + 0.5, tz + 0.5, ambient_light)
        base_alpha = _wall_fade_alpha(tx, tz, player_tile)
        wall_color = (tile_light, tile_light, tile_light, base_alpha)

        if north_edge and not west_edge:
            region = atlas.wall_right
            if region is not None:
                left = sx - CELL_W * 0.5
                right = sx + CELL_W * 0.5
                bottom = sy
                top = sy - CELL_H
                enqueue_quad(region, left, right, top, bottom, z_north, wall_color)

        if west_edge and not north_edge:
            region = atlas.wall_left
            if region is not None:
                left = sx - CELL_W * 0.5
                right = sx + CELL_W * 0.5
                bottom = sy
                top = sy - CELL_H
                enqueue_quad(region, left, right, top, bottom, z_north, wall_color)

        if north_edge and west_edge:
            if _floor_at(grid, tx, tz + 1, width, depth) and _floor_at(grid, tx + 1, tz, width, depth):
                region = atlas.wall_corner
                if region is not None:
                    left = sx - CELL_W * 0.5
                    right = sx + CELL_W * 0.5
                    bottom = sy
                    top = sy - CELL_H
                    enqueue_quad(region, left, right, top, bottom, z_corner, wall_color)

        if bits & EDGE_S:
            region = atlas.wall_right
            if region is not None:
                band_sx = center_sx + (dx - dz) * half_w - half_w
                band_sy = center_sy + (dx + dz) * half_h + half_h
                left = band_sx - CELL_W * 0.5
                right = band_sx + CELL_W * 0.5
                bottom = band_sy
                top = band_sy - CELL_H
                edge_light = sample_tile_light(lights, tx + 0.5, tz + 1.5, ambient_light)
                edge_alpha = _wall_fade_alpha(tx, tz + 1, player_tile)
                color = (edge_light, edge_light, edge_light, edge_alpha)
                sample_tx = tx + 0.5
                sample_tz = tz + 1.0
                enqueue_quad(region, left, right, top, bottom, z_south, color, (sample_tx, sample_tz))

        if bits & EDGE_E:
            region = atlas.wall_left
            if region is not None:
                band_sx = center_sx + (dx - dz) * half_w + half_w
                band_sy = center_sy + (dx + dz) * half_h + half_h
                left = band_sx - CELL_W * 0.5
                right = band_sx + CELL_W * 0.5
                bottom = band_sy
                top = band_sy - CELL_H
                edge_light = sample_tile_light(lights, tx + 1.5, tz + 0.5, ambient_light)
                edge_alpha = _wall_fade_alpha(tx + 1, tz, player_tile)
                color = (edge_light, edge_light, edge_light, edge_alpha)
                sample_tx = tx + 1.0
                sample_tz = tz + 0.5
                enqueue_quad(region, left, right, top, bottom, z_south, color, (sample_tx, sample_tz))

    for tx, tz in tile_coords:
        cell = grid[0][tz][tx]
        if cell not in DOOR_CELLS:
            continue

        floor_n = _floor_at(grid, tx, tz - 1, width, depth)
        floor_s = _floor_at(grid, tx, tz + 1, width, depth)
        floor_w = _floor_at(grid, tx - 1, tz, width, depth)
        floor_e = _floor_at(grid, tx + 1, tz, width, depth)

        band_dx = 0.0
        band_dy = 0.0
        orientation: str | None = None

        if cell == "DOOR_L":
            orientation = "horizontal"
        elif cell == "DOOR_R":
            orientation = "vertical"
        else:
            if floor_n and floor_s and not floor_w and not floor_e:
                orientation = "vertical"
            elif floor_w and floor_e and not floor_n and not floor_s:
                orientation = "horizontal"
            elif floor_w and floor_e:
                orientation = "horizontal"
            elif floor_n and floor_s:
                orientation = "vertical"

        if orientation is None:
            continue

        if orientation == "vertical":
            band_dx = -1
            band_dy = 1
        else:
            band_dx = 1
            band_dy = 1

        tile_key = _tile_key_at(dungeon, tx, tz)
        region = _atlas_region_for_key(atlas, tile_key)
        if region is None:
            region = atlas.door_right if orientation == "vertical" else atlas.door_left
        if region is None:
            continue

        dx = tx - center_tx
        dz = tz - center_tz
        sx = center_sx + (dx - dz) * half_w
        sy = center_sy + (dx + dz) * half_h

        if band_dx != 0 or band_dy != 0:
            sx += band_dx * half_w
            sy += band_dy * half_h
        sample_tx = tx + 0.5 + band_dx * 0.5
        sample_tz = tz + 0.5 + band_dy * 0.5

        left = sx - CELL_W * 0.5
        right = sx + CELL_W * 0.5
        bottom = sy
        top = sy - CELL_H

        light_val = sample_tile_light(lights, sample_tx, sample_tz, ambient_light)
        alpha = _wall_fade_alpha(sample_tx, sample_tz, player_tile)
        color = (light_val, light_val, light_val, alpha)
        enqueue_quad(region, left, right, top, bottom, z_door, color, (sample_tx, sample_tz))

    wall_quads.sort(key=lambda item: item[0])

    wall_back = cache.wall_back_pass
    wall_front = cache.wall_front_pass
    wall_back.clear()
    wall_front.clear()
    player_diag = player_tile[0] + player_tile[1] if player_tile is not None else None
    player_iso = player_tile[0] - player_tile[1] if player_tile is not None else None
    for _, region, left, right, top, bottom, z_val, color, occ_diag, occ_iso in wall_quads:
        is_front = _should_occlude(player_diag, player_iso, occ_diag, occ_iso)
        target_pass = wall_front if is_front else wall_back
        _append_quad(target_pass.positions, target_pass.uvs, target_pass.colors, left, right, top, bottom, z_val, region, color)

    cache.center_tx = center_tx
    cache.center_tz = center_tz
    cache.radius = radius
    cache.screen_w = screen_w
    cache.screen_h = screen_h
    cache.dungeon_id = id(dungeon.grid)
    if player_tile is not None:
        cache.player_tile_x, cache.player_tile_z = player_tile
    else:
        cache.player_tile_x = math.nan
        cache.player_tile_z = math.nan
    cache.light_signature = light_signature(lights)


# ------------------------------------------------------------
# Main draw
# ------------------------------------------------------------

def draw_dungeon_iso_2d(
    dungeon,
    atlas: DungeonAtlas,
    view: ViewState,
    screen_w: int,
    screen_h: int,
    radius: int = 25,
    shader: ShaderProgram | None = None,
    draw_occluders_only: bool = False,
    lights: list[LightSource] | None = None,
    ambient_light: float = 0.15,
    player_tile: tuple[float, float] | None = None,
) -> None:
    vx, vy, vz = dungeon.voxel_scale  # unused but kept if you need later

    center_sx = screen_w // 2
    center_sy = screen_h // 2
    center_tx = float(view.tile_x)
    center_tz = float(view.tile_y)

    glDisable(GL_LIGHTING)
    glEnable(GL_TEXTURE_2D)
    glEnable(GL_BLEND)
    glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)

    if shader is not None:
        shader.use()
        shader.set_uniform_1i("u_texture", 0)
        shader.set_uniform_4f("u_tint", 1.0, 1.0, 1.0, 1.0)
    else:
        glUseProgram(0)

    # Floors do not write depth
    glDisable(GL_DEPTH_TEST)
    glDepthMask(GL_FALSE)

    glBindTexture(GL_TEXTURE_2D, atlas.texture_id)
    glColor4f(1.0, 1.0, 1.0, 1.0)

    glMatrixMode(GL_PROJECTION)
    glPushMatrix()
    glLoadIdentity()
    glOrtho(0, screen_w, screen_h, 0, -1, 1)

    glMatrixMode(GL_MODELVIEW)
    glPushMatrix()
    glLoadIdentity()

    active_lights = list(lights) if lights else []
    cache = _RENDER_CACHE
    dungeon_id = id(dungeon.grid)
    player_tile_x, player_tile_z = player_tile if player_tile is not None else (center_tx, center_tz)
    lights_sig = light_signature(active_lights)
    if _cache_needs_update(
        cache,
        dungeon_id,
        center_tx,
        center_tz,
        radius,
        screen_w,
        screen_h,
        player_tile_x,
        player_tile_z,
        lights_sig,
    ):
        _rebuild_render_cache(
            cache,
            dungeon,
            atlas,
            center_tx,
            center_tz,
            center_sx,
            center_sy,
            radius,
            screen_w,
            screen_h,
            active_lights,
            ambient_light,
            (player_tile_x, player_tile_z),
        )

    if draw_occluders_only:
        _draw_quad_pass(cache.wall_front_pass)
    else:
        _draw_quad_pass(cache.floor_pass)
        _draw_quad_pass(cache.stairs_pass)
        _draw_quad_pass(cache.wall_back_pass)

    # restore state
    glPopMatrix()
    glMatrixMode(GL_PROJECTION)
    glPopMatrix()
    glMatrixMode(GL_MODELVIEW)
    glDisable(GL_BLEND)

    if shader is not None:
        shader.stop()
