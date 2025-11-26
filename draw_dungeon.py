from OpenGL.GL import *
from tile_atlas import DungeonAtlas
from perspective import ViewState  # type hints only, optional


# ------------------------------------------------------------
# Helpers
# ------------------------------------------------------------

def _is_floorish(cell: str | None) -> bool:
    return cell in ("FLOOR", "STAIRS", "PILLAR", "DOOR")

def _floor_at(grid, nx: int, nz: int, width: int, depth: int) -> bool:
    if not (0 <= nx < width and 0 <= nz < depth):
        return False
    return _is_floorish(grid[0][nz][nx])

def _is_north_edge(grid, x: int, z: int, width: int, depth: int) -> bool:
    """Floor here, NO floor directly north."""
    if not _floor_at(grid, x, z, width, depth):
        return False
    return not _floor_at(grid, x, z - 1, width, depth)


def _is_west_edge(grid, x: int, z: int, width: int, depth: int) -> bool:
    """Floor here, NO floor directly west."""
    if not _floor_at(grid, x, z, width, depth):
        return False
    return not _floor_at(grid, x - 1, z, width, depth)

def _is_south_edge(grid, x: int, z: int, width: int, depth: int) -> bool:
    """Floor here, NO floor directly south."""
    if not _floor_at(grid, x, z, width, depth):
        return False
    return not _floor_at(grid, x, z + 1, width, depth)


def _is_east_edge(grid, x: int, z: int, width: int, depth: int) -> bool:
    """Floor here, NO floor directly east."""
    if not _floor_at(grid, x, z, width, depth):
        return False
    return not _floor_at(grid, x + 1, z, width, depth)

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

    glDisable(GL_DEPTH_TEST)
    glDisable(GL_LIGHTING)
    glEnable(GL_TEXTURE_2D)
    glEnable(GL_BLEND)
    glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)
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
    # PASS 1: FLOORS
    # --------------------------------------------------------
    glBegin(GL_QUADS)
    for tz in range(min_z, max_z):
        for tx in range(min_x, max_x):
            cell = grid[0][tz][tx]
            if not _is_floorish(cell):
                continue

            if cell == "FLOOR":
                region = atlas.floor
            elif cell == "STAIRS":
                region = atlas.stairs
            elif cell == "PILLAR":
                region = atlas.pillar_floor
            elif cell == "DOOR":
                region = atlas.floor
            else:
                continue

            dx = tx - center_tx
            dz = tz - center_tz
            sx = center_sx + (dx - dz) * half_w
            sy = center_sy + (dx + dz) * half_h

            left   = sx - CELL_W * 0.5
            right  = sx + CELL_W * 0.5
            bottom = sy
            top    = sy - CELL_H

            u0, v0, u1, v1 = region.u0, region.v0, region.u1, region.v1

            glTexCoord2f(u0, v0); glVertex2f(left,  top)
            glTexCoord2f(u1, v0); glVertex2f(right, top)
            glTexCoord2f(u1, v1); glVertex2f(right, bottom)
            glTexCoord2f(u0, v1); glVertex2f(left,  bottom)
    glEnd()

    # --------------------------------------------------------
    # PASS 2A: NORTH EDGE WALLS (NORTH-EAST sprite)
    # --------------------------------------------------------
    glBegin(GL_QUADS)

    for tz in range(min_z, max_z):
        for tx in range(min_x, max_x):
            cell = grid[0][tz][tx]
            if not _is_floorish(cell):
                continue
            if cell == "DOOR":
                continue  # doors handled in their own pass

            north_edge = _is_north_edge(grid, tx, tz, width, depth)
            west_edge = _is_west_edge(grid, tx, tz, width, depth)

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

            glTexCoord2f(u0, v0);
            glVertex2f(left, top)
            glTexCoord2f(u1, v0);
            glVertex2f(right, top)
            glTexCoord2f(u1, v1);
            glVertex2f(right, bottom)
            glTexCoord2f(u0, v1);
            glVertex2f(left, bottom)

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
            if cell == "DOOR":
                continue  # doors handled separately

            north_edge = _is_north_edge(grid, tx, tz, width, depth)
            west_edge = _is_west_edge(grid, tx, tz, width, depth)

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
            glVertex2f(left, top)
            glTexCoord2f(u1, v0);
            glVertex2f(right, top)
            glTexCoord2f(u1, v1);
            glVertex2f(right, bottom)
            glTexCoord2f(u0, v1);
            glVertex2f(left, bottom)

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
            if cell == "DOOR":
                continue  # don't put corners on door tiles

            north_edge = _is_north_edge(grid, tx, tz, width, depth)
            west_edge = _is_west_edge(grid, tx, tz, width, depth)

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

            glTexCoord2f(u0, v0);
            glVertex2f(left, top)
            glTexCoord2f(u1, v0);
            glVertex2f(right, top)
            glTexCoord2f(u1, v1);
            glVertex2f(right, bottom)
            glTexCoord2f(u0, v1);
            glVertex2f(left, bottom)

    glEnd()

    # --------------------------------------------------------
    # PASS 3: DOORS (use corridor shape: vertical / horizontal)
    # --------------------------------------------------------
    glBegin(GL_QUADS)

    for tz in range(min_z, max_z):
        for tx in range(min_x, max_x):
            cell = grid[0][tz][tx]
            if cell != "DOOR":
                continue

            # Look at *floor-ish* neighbors to detect corridor orientation
            floor_n = _floor_at(grid, tx, tz - 1, width, depth)
            floor_s = _floor_at(grid, tx, tz + 1, width, depth)
            floor_w = _floor_at(grid, tx - 1, tz, width, depth)
            floor_e = _floor_at(grid, tx + 1, tz, width, depth)

            region = None

            # ----- Vertical 1-tile corridor: floor N/S, no floor W/E -----
            if floor_n and floor_s and not floor_w and not floor_e:
                # NE-style door (front band)
                region = atlas.door_right

            # ----- Horizontal 1-tile corridor: floor W/E, no floor N/S -----
            elif floor_w and floor_e and not floor_n and not floor_s:
                # NW-style door (side band)
                region = atlas.door_left

            if region is None:
                continue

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
            if region is atlas.door_right:  # NE door
                # move DOWN + LEFT 1 iso tile
                sx -= half_w
                sy += half_h
            elif region is atlas.door_left:  # NW door
                # move DOWN + RIGHT 1 iso tile
                sx += half_w
                sy += half_h

            left = sx - CELL_W * 0.5
            right = sx + CELL_W * 0.5
            bottom = sy
            top = sy - CELL_H

            u0, v0, u1, v1 = region.u0, region.v0, region.u1, region.v1

            glTexCoord2f(u0, v0);
            glVertex2f(left, top)
            glTexCoord2f(u1, v0);
            glVertex2f(right, top)
            glTexCoord2f(u1, v1);
            glVertex2f(right, bottom)
            glTexCoord2f(u0, v1);
            glVertex2f(left, bottom)

    glEnd()

    # restore state
    glPopMatrix()
    glMatrixMode(GL_PROJECTION)
    glPopMatrix()
    glMatrixMode(GL_MODELVIEW)

    glDepthMask(True)
    glEnable(GL_DEPTH_TEST)
    glDisable(GL_BLEND)