https://www.boristhebrave.com/2019/07/14/dungeon-generation-in-diablo-1/
https://github.com/diasurgical/devilution/blob/master/

## Dungeon Layout Contract

The renderer and gameplay code consume dungeons exclusively through the
`DungeonLayout` dataclass (`dungeon_layout.py`). Every future generator must
populate the following fields:

- `width` / `height`: integer tile dimensions for the 2D grid.
- `tiles`: raw numeric tile IDs (kept compatible with Diablo/SimpleDungeons sets).
- `classes`: per-tile `TileType` tags so renderers can pick the correct atlas.
- `edge_map`: `[x][z]` bitmask (N=1, W=2, S=4, E=8) for wall band placement.
- `wall_slots`: `(x, z)` positions reserved for explicit wall meshes.
- `metadata`: optional dictionary for generator-specific annotations.

For backwards compatibility `ClassicDungeon` now aliases `DungeonLayout`, meaning
existing imports continue to function until the new hybrid generator lands.

## Generation Config Scaffolding

`DungeonGenerationConfig` defines the knobs that the upcoming hybrid generator
must honor:

- `width` / `height`: grid bounds (mirrors the old function arguments).
- `seed`: RNG seed (`None` => random).
- `enable_boss_room`: preserve the current boss/stair placement behavior.
- `enable_quest_rooms` & `quest_flags`: opt-in quest/set pieces when mixing Diablo layouts.
- `simple_room_weight` / `diablo_room_weight`: ratio when blending SimpleDungeons rooms with Diablo L1 rooms.
- `allow_boss_overwrite`: useful when testing prefab injections that may claim the boss slot.

`generate_classic_level` accepts an optional config object today so newer
generators can drop in without having to re-thread parameters through the
rendering entry points.

## Diablo L1 Room Templates & Sprites

- `diablo_tiles.py` enumerates the Diablo L1 tile IDs we currently replicate and
  lists placeholder sprite keys (`required_sprite_key_map()`) that the renderer
  should eventually provide. These keys are human-readable (e.g.
  `l1_wall_arch_a`) to make asset tracking easier.
- `diablo_rooms.py` recreates Diablo's chamber/hall/stair minisets via
  `RoomTemplate` objects. Use `template_catalog()` to fetch every variant
  (including the 16 chamber combinations, horizontal/vertical halls, and both
  stair types) or `chamber_variants()`/`build_chamber(...)` for targeted access.
- Templates expose doorway metadata so the hybrid generator can route corridors
  exactly where Diablo would expect them, while the renderer can query the tile
  IDs to pick the appropriate placeholder sprites until the real assets land.

## Hybrid Generator Scaffolding

- `hybrid_generator.py` introduces `HybridDungeonGenerator`, a staged pipeline
  modeled after SimpleDungeons' BuildStage flow. Today it stamps a single
  Diablo chamber prefab into the requested grid (so rendering/debugging can
  begin) while keeping the stage transitions, retries, and metadata hooks we'll
  need when full room placement/corridor stitching logic is ported.
- `main.py` uses the hybrid generator by default. Set the environment variable
  `DUNGEON_GEN_MODE=classic` before launching to fall back to the original
  rectangular layout generator for comparison.
- Set `DUNGEON_DEBUG_META=1` to print detailed hybrid metadata (room placements,
  corridor connections, etc.) to the console for debugging.
- `simple_prefabs.py` contains placeholder SimpleDungeons-style rooms. The hybrid
  generator blends these with the Diablo chambers according to the
  `simple_room_weight` / `diablo_room_weight` settings in
  `DungeonGenerationConfig`, so you can exercise the mixing logic ahead of the
  full asset import.
- Dedicated start/end prefabs (with stairs up/down) are always placed first so
  every layout has a spawn point and exit. Their positions are exposed via the
  hybrid metadata (`start_room`, `end_room`).
- `tile_atlas.py` now maps Diablo sprite keys (see `diablo_tiles.py`) to actual
  atlas regions. When you add new textures/meshes, update the sprite map so the
  renderer can resolve keys (missing keys are logged at load time).
