from OpenGL.GL import *
from tile_atlas import DungeonAtlas
from perspective import ViewState  # type hints only, optional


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

def _edge_bits(grid, edge_map, x: int, z: int, width: int, depth: int) -> int:
    """Compute edge bits from grid neighbors, OR with edge_map if provided."""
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
) -> None:
    grid = dungeon.grid
    edge_map = getattr(dungeon, "edge_map", None)
    vx, vy, vz = dungeon.voxel_scale  # unused but kept if you need later

    depth = len(grid[0])
    width = len(grid[0][0])

    tile_w = atlas.tile_w
    tile_h = atlas.tile_h
    half_w = tile_w * 0.5
    half_h = tile_h * 0.5

    center_sx = screen_w // 2
    center_sy = screen_h // 2
    center_tx = float(view.tile_x)
    center_tz = float(view.tile_y)

    CELL_W, CELL_H = 128.0, 144.0

    glDisable(GL_LIGHTING)
    glEnable(GL_TEXTURE_2D)
    glEnable(GL_BLEND)
    glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)
    # Floors: no depth test/writes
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

    min_x = max(0, int(center_tx - radius))
    max_x = min(width, int(center_tx + radius))
    min_z = max(0, int(center_tz - radius))
    max_z = min(depth, int(center_tz + radius))

    # --------------------------------------------------------
    # PASS 1: FLOORS (draw only floor-ish tiles)
    # --------------------------------------------------------
    def depth_for(tx: int, tz: int, offset: float = 0.0) -> float:
        return -0.001 * (tx + tz) + offset

    glBegin(GL_QUADS)
    for tz in range(min_z, max_z):
        for tx in range(min_x, max_x):
            cell = grid[0][tz][tx]
            if not _is_floorish(cell):
                continue

            if cell == "STAIRS":
                region = atlas.stairs
            elif cell == "PILLAR":
                region = atlas.pillar_floor
            else:  # FLOOR / DOOR variants
                region = atlas.floor

            dx = tx - center_tx
            dz = tz - center_tz
            sx = center_sx + (dx - dz) * half_w
            sy = center_sy + (dx + dz) * half_h

            left   = sx - CELL_W * 0.5
            right  = sx + CELL_W * 0.5
            bottom = sy
            top    = sy - CELL_H

            u0, v0, u1, v1 = region.u0, region.v0, region.u1, region.v1

            z_floor = depth_for(tx, tz, 0.0)

            glTexCoord2f(u0, v0); glVertex3f(left,  top, z_floor)
            glTexCoord2f(u1, v0); glVertex3f(right, top, z_floor)
            glTexCoord2f(u1, v1); glVertex3f(right, bottom, z_floor)
            glTexCoord2f(u0, v1); glVertex3f(left,  bottom, z_floor)
    glEnd()

    # Walls/doors use depth; enable alpha test so fully transparent pixels don't write depth
    glDepthMask(GL_TRUE)
    glClear(GL_DEPTH_BUFFER_BIT)
    glEnable(GL_DEPTH_TEST)
    glDepthFunc(GL_LEQUAL)
<<<<<<< ours
    glDisable(GL_ALPHA_TEST)
=======
    glEnable(GL_ALPHA_TEST)
    glAlphaFunc(GL_GREATER, 0.1)
>>>>>>> theirs
    glEnable(GL_BLEND)
    glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)

    z_north_offset = -0.1
    z_south_offset = -0.2
    z_door_offset = -0.15

    # --------------------------------------------------------
    # PASS 2A: NORTH EDGE WALLS (NORTH-EAST sprite)
    # --------------------------------------------------------
    glBegin(GL_QUADS)

    for tz in range(min_z, max_z):
        for tx in range(min_x, max_x):
            cell = grid[0][tz][tx]
            if not _is_floorish(cell):
                continue
            if cell in ("DOOR", "DOOR_L", "DOOR_R"):
                continue  # doors handled in their own pass

            bits = _edge_bits(grid, edge_map, tx, tz, width, depth)
            north_edge = bool(bits & EDGE_N)
            west_edge = bool(bits & EDGE_W)

            # pure north edge only (not the corner tile)
            if not north_edge or west_edge:
                continue

            region = atlas.wall_right  # NE wall

            dx = tx - center_tx
            dz = tz - center_tz
            sx = center_sx + (dx - dz) * half_w
            sy = center_sy + (dx + dz) * half_h

            left = sx - CELL_W * 0.5
            right = sx + CELL_W * 0.5
            bottom = sy
            top = sy - CELL_H

            u0, v0, u1, v1 = region.u0, region.v0, region.u1, region.v1
            z_north = depth_for(tx, tz, z_north_offset)

            glTexCoord2f(u0, v0);
            glVertex3f(left, top, z_north)
            glTexCoord2f(u1, v0);
            glVertex3f(right, top, z_north)
            glTexCoord2f(u1, v1);
            glVertex3f(right, bottom, z_north)
            glTexCoord2f(u0, v1);
            glVertex3f(left, bottom, z_north)

    glEnd()

    # --------------------------------------------------------
    # PASS 2B: WEST EDGE WALLS (NORTH-WEST sprite)
    # --------------------------------------------------------
    glBegin(GL_QUADS)

    for tz in range(min_z, max_z):
        for tx in range(min_x, max_x):
            cell = grid[0][tz][tx]
            if not _is_floorish(cell):
                continue
            if cell in ("DOOR", "DOOR_L", "DOOR_R"):
                continue  # doors handled separately

            bits = _edge_bits(grid, edge_map, tx, tz, width, depth)
            north_edge = bool(bits & EDGE_N)
            west_edge = bool(bits & EDGE_W)

            # pure west edge only (not corner)
            if not west_edge or north_edge:
                continue

            region = atlas.wall_left  # NW wall

            dx = tx - center_tx
            dz = tz - center_tz
            sx = center_sx + (dx - dz) * half_w
            sy = center_sy + (dx + dz) * half_h

            left = sx - CELL_W * 0.5
            right = sx + CELL_W * 0.5
            bottom = sy
            top = sy - CELL_H

            u0, v0, u1, v1 = region.u0, region.v0, region.u1, region.v1

            glTexCoord2f(u0, v0);
            glVertex3f(left, top, z_north)
            glTexCoord2f(u1, v0);
            glVertex3f(right, top, z_north)
            glTexCoord2f(u1, v1);
            glVertex3f(right, bottom, z_north)
            glTexCoord2f(u0, v1);
            glVertex3f(left, bottom, z_north)

    glEnd()

    # --------------------------------------------------------
    # PASS 2C: TOP CORNER WALLS (corner sprite)
    # --------------------------------------------------------
    glBegin(GL_QUADS)

    for tz in range(min_z, max_z):
        for tx in range(min_x, max_x):
            cell = grid[0][tz][tx]
            if not _is_floorish(cell):
                continue
            if cell in ("DOOR", "DOOR_L", "DOOR_R"):
                continue  # don't put corners on door tiles

            bits = _edge_bits(grid, edge_map, tx, tz, width, depth)
            north_edge = bool(bits & EDGE_N)
            west_edge = bool(bits & EDGE_W)

            # need BOTH edges to be exposed
            if not (north_edge and west_edge):
                continue

            # require interior continuation south + east
            if not _floor_at(grid, tx, tz + 1, width, depth):
                continue
            if not _floor_at(grid, tx + 1, tz, width, depth):
                continue

            region = atlas.wall_corner

            dx = tx - center_tx
            dz = tz - center_tz
            sx = center_sx + (dx - dz) * half_w
            sy = center_sy + (dx + dz) * half_h

            left = sx - CELL_W * 0.5
            right = sx + CELL_W * 0.5
            bottom = sy
            top = sy - CELL_H

            u0, v0, u1, v1 = region.u0, region.v0, region.u1, region.v1
            z_corner = depth_for(tx, tz, z_north_offset)

            glTexCoord2f(u0, v0);
            glVertex3f(left, top, z_corner)
            glTexCoord2f(u1, v0);
            glVertex3f(right, top, z_corner)
            glTexCoord2f(u1, v1);
            glVertex3f(right, bottom, z_corner)
            glTexCoord2f(u0, v1);
            glVertex3f(left, bottom, z_corner)

    glEnd()

    # --------------------------------------------------------
    # --------------------------------------------------------
    # PASS 3: SOUTH/EAST WALL BANDS (edge-map driven)
    # --------------------------------------------------------
    glBegin(GL_QUADS)

    for tz in range(min_z, max_z):
        for tx in range(min_x, max_x):
            cell = grid[0][tz][tx]
            if not _is_floorish(cell):
                continue
            if not edge_map:
                continue
            bits = _edge_bits(grid, edge_map, tx, tz, width, depth)

            # South-facing band (NE wall sprite)
            if bits & EDGE_S:
                region = atlas.wall_right
                dx = tx - center_tx
                dz = tz - center_tz
                sx = center_sx + (dx - dz) * half_w - half_w
                sy = center_sy + (dx + dz) * half_h + half_h

                left = sx - CELL_W * 0.5
                right = sx + CELL_W * 0.5
                bottom = sy
                top = sy - CELL_H

                u0, v0, u1, v1 = region.u0, region.v0, region.u1, region.v1
                z_south = depth_for(tx, tz, z_south_offset)

                glTexCoord2f(u0, v0); glVertex3f(left, top, z_south)
                glTexCoord2f(u1, v0); glVertex3f(right, top, z_south)
                glTexCoord2f(u1, v1); glVertex3f(right, bottom, z_south)
                glTexCoord2f(u0, v1); glVertex3f(left, bottom, z_south)

            # East-facing band (NW wall sprite)
            if bits & EDGE_E:
                region = atlas.wall_left
                dx = tx - center_tx
                dz = tz - center_tz
                sx = center_sx + (dx - dz) * half_w + half_w
                sy = center_sy + (dx + dz) * half_h + half_h

                left = sx - CELL_W * 0.5
                right = sx + CELL_W * 0.5
                bottom = sy
                top = sy - CELL_H

                u0, v0, u1, v1 = region.u0, region.v0, region.u1, region.v1
                z_south = depth_for(tx, tz, z_south_offset)

                glTexCoord2f(u0, v0); glVertex3f(left, top, z_south)
                glTexCoord2f(u1, v0); glVertex3f(right, top, z_south)
                glTexCoord2f(u1, v1); glVertex3f(right, bottom, z_south)
                glTexCoord2f(u0, v1); glVertex3f(left, bottom, z_south)

    glEnd()

    # --------------------------------------------------------
    # PASS 4: SOUTH CORNERS (caps for EDGE_S runs)
    # --------------------------------------------------------
    glBegin(GL_QUADS)

    for tz in range(min_z, max_z):
        for tx in range(min_x, max_x):
            cell = grid[0][tz][tx]
            if not _is_floorish(cell) or not edge_map:
                continue

            bits = _edge_bits(grid, edge_map, tx, tz, width, depth)
            if not (bits & EDGE_S):
                continue

            dx = tx - center_tx
            dz = tz - center_tz
            sx = center_sx + (dx - dz) * half_w - half_w
            sy = center_sy + (dx + dz) * half_h + half_h

            def draw_corner(region):
                left = sx - CELL_W * 0.5
                right = sx + CELL_W * 0.5
                bottom = sy
                top = sy - CELL_H
                u0, v0, u1, v1 = region.u0, region.v0, region.u1, region.v1
                glTexCoord2f(u0, v0); glVertex3f(left, top, z_south)
                glTexCoord2f(u1, v0); glVertex3f(right, top, z_south)
                glTexCoord2f(u1, v1); glVertex3f(right, bottom, z_south)
                glTexCoord2f(u0, v1); glVertex3f(left, bottom, z_south)

            west_same = tx > 0 and (_edge_bits(grid, edge_map, tx - 1, tz, width, depth) & EDGE_S)
            east_same = tx + 1 < width and (_edge_bits(grid, edge_map, tx + 1, tz, width, depth) & EDGE_S)

            # Left/right caps disabled per request
            # if not west_same:
            #     draw_corner(atlas.wall_corner_left)
            # if not east_same:
            #     draw_corner(atlas.wall_corner_right)

            south_cell = grid[0][tz + 1][tx] if tz + 1 < depth else None
            # Bottom cap disabled per request
            # if south_cell not in ("WALL_R", "WALL_L") and not _floor_at(grid, tx, tz + 1, width, depth):
            #     draw_corner(atlas.wall_corner_bottom)

    glEnd()

    # --------------------------------------------------------
    # PASS 5: DOORS (use baked orientation when available)
    # --------------------------------------------------------
    glBegin(GL_QUADS)

    for tz in range(min_z, max_z):
        for tx in range(min_x, max_x):
            cell = grid[0][tz][tx]
            if cell not in ("DOOR", "DOOR_L", "DOOR_R"):
                continue

            floor_n = _floor_at(grid, tx, tz - 1, width, depth)
            floor_s = _floor_at(grid, tx, tz + 1, width, depth)
            floor_w = _floor_at(grid, tx - 1, tz, width, depth)
            floor_e = _floor_at(grid, tx + 1, tz, width, depth)

            band_dx = 0.0
            band_dy = 0.0

            if cell == "DOOR_L":
                region = atlas.door_left
                band_dx = 1
                band_dy = 1
            elif cell == "DOOR_R":
                region = atlas.door_right
                band_dx = -1
                band_dy = 1
            else:
                # Fallback: infer from surrounding floors
                region = None
                if floor_n and floor_s and not floor_w and not floor_e:
                    region = atlas.door_right
                elif floor_w and floor_e and not floor_n and not floor_s:
                    region = atlas.door_left
                elif floor_w and floor_e:
                    region = atlas.door_left
                elif floor_n and floor_s:
                    region = atlas.door_right
                if region is None:
                    continue
                # default to NE band for inferred vertical
                if region is atlas.door_right:
                    band_dx = -1
                    band_dy = 1
                else:
                    band_dx = 1
                    band_dy = 1

            # Base iso position from the DOOR tile
            dx = tx - center_tx
            dz = tz - center_tz
            sx = center_sx + (dx - dz) * half_w
            sy = center_sy + (dx + dz) * half_h

            # --------------------------------------------------------
            # SHIFT INTO THE WALL BAND
            #
            # Our door sprites include their own floor (just like walls),
            # so they need to sit on the *same* diamonds as the walls:
            #
            #   - NW door  → move 1 tile down-right
            #   - NE door  → move 1 tile down-left
            #
            # "Down-right" / "down-left" in iso terms means +/- half_w,
            # + half_h in screen space.
            # --------------------------------------------------------
            if band_dx != 0 or band_dy != 0:
                sx += band_dx * half_w
                sy += band_dy * half_h

            left = sx - CELL_W * 0.5
            right = sx + CELL_W * 0.5
            bottom = sy
            top = sy - CELL_H

            u0, v0, u1, v1 = region.u0, region.v0, region.u1, region.v1
            z_north = depth_for(tx, tz, z_north_offset)

            glTexCoord2f(u0, v0);
            glVertex3f(left, top, z_north)
            glTexCoord2f(u1, v0);
            glVertex3f(right, top, z_north)
            glTexCoord2f(u1, v1);
            glVertex3f(right, bottom, z_north)
            glTexCoord2f(u0, v1);
            glVertex3f(left, bottom, z_north)

    glEnd()

    glDepthMask(GL_FALSE)
    glDisable(GL_DEPTH_TEST)
    glDisable(GL_ALPHA_TEST)

    # restore state
    glPopMatrix()
    glMatrixMode(GL_PROJECTION)
    glPopMatrix()
    glMatrixMode(GL_MODELVIEW)

    glDepthMask(True)
    glEnable(GL_DEPTH_TEST)
    glDisable(GL_BLEND)
