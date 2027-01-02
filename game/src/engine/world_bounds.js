/**
 * Canonical world dimensions, field texture bounds, and playable minimap extents.
 * Shared across terrain, flora, renderer, and minimap to keep clamping 1:1.
 */

export const TERRAIN_SIZE = 760;
export const TERRAIN_SEGMENTS = 240;

export const FIELD_SIZE = 380;
export const FIELD_HALF = FIELD_SIZE * 0.5;
export const FIELD_RES = 768;

// Playable world edges: minimap frame = exact world boundary (166 x 152 m)
export const PLAYABLE_MIN_X = -92;
export const PLAYABLE_MAX_X = 74;
export const PLAYABLE_MIN_Z = -74;
export const PLAYABLE_MAX_Z = 78;

export const MINIMAP_VIEW_PAD = 1.5;
export const MINIMAP_WIDTH = 201;
export const MINIMAP_HEIGHT = 184;
