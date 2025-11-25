# -------- FLOORS (dark slab) --------
glDisable(GL_LIGHTING)
glColor3f(0.20, 0.20, 0.25)
glBegin(GL_QUADS)
for z in range(depth):
    for x in range(width):
        cell = dungeon.grid[0][z][x]
        if cell not in ("FLOOR", "WALL", "DOOR", "STAIRS"):
            continue

        base_x = x * vx
        base_z = z * vz
        y = 0.0

        x1 = base_x
        x2 = base_x + vx
        z1 = base_z
        z2 = base_z + vz

        glVertex3f(x1, y, z1)
        glVertex3f(x2, y, z1)
        glVertex3f(x2, y, z2)
        glVertex3f(x1, y, z2)
glEnd()

# -------- WALLS (light grey boxes) --------
glEnable(GL_LIGHTING)
glColor3f(0.60, 0.60, 0.70)
wall_height = vy * 3.0

glBegin(GL_QUADS)
for z in range(depth):
    for x in range(width):
        cell = dungeon.grid[0][z][x]
        if cell != "WALL":
            continue

        base_x = x * vx
        base_z = z * vz
        y0 = 0.0
        y1 = wall_height
        x1 = base_x
        x2 = base_x + vx
        z1 = base_z
        z2 = base_z + vz

        # +X
        glNormal3f(1, 0, 0)
        glVertex3f(x2, y0, z1)
        glVertex3f(x2, y0, z2)
        glVertex3f(x2, y1, z2)
        glVertex3f(x2, y1, z1)

        # -X
        glNormal3f(-1, 0, 0)
        glVertex3f(x1, y0, z2)
        glVertex3f(x1, y0, z1)
        glVertex3f(x1, y1, z1)
        glVertex3f(x1, y1, z2)

        # +Z
        glNormal3f(0, 0, 1)
        glVertex3f(x1, y0, z2)
        glVertex3f(x2, y0, z2)
        glVertex3f(x2, y1, z2)
        glVertex3f(x1, y1, z2)

        # -Z
        glNormal3f(0, 0, -1)
        glVertex3f(x2, y0, z1)
        glVertex3f(x1, y0, z1)
        glVertex3f(x1, y1, z1)
        glVertex3f(x2, y1, z1)
glEnd()

# -------- DOORS (full-tile bright green) --------
glEnable(GL_LIGHTING)
glColor3f(0.0, 1.0, 0.0)
glBegin(GL_QUADS)
for z in range(depth):
    for x in range(width):
        if dungeon.grid[0][z][x] != "DOOR":
            continue
        base_x = x * vx
        base_z = z * vz
        y = 0.05
        x1 = base_x
        x2 = base_x + vx
        z1 = base_z
        z2 = base_z + vz
        glVertex3f(x1, y, z1)
        glVertex3f(x2, y, z1)
        glVertex3f(x2, y, z2)
        glVertex3f(x1, y, z2)
glEnd()

# -------- STAIRS (full-tile bright magenta) --------
glEnable(GL_LIGHTING)
glColor3f(1.0, 0.0, 1.0)
glBegin(GL_QUADS)
for z in range(depth):
    for x in range(width):
        if dungeon.grid[0][z][x] != "STAIRS":
            continue
        base_x = x * vx
        base_z = z * vz
        y = 0.06
        x1 = base_x
        x2 = base_x + vx
        z1 = base_z
        z2 = base_z + vz
        glVertex3f(x1, y, z1)
        glVertex3f(x2, y, z1)
        glVertex3f(x2, y, z2)
        glVertex3f(x1, y, z2)
glEnd()
