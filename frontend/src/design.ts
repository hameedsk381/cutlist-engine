import type { Design, DesignCutout, DesignInput, DesignKind, DesignPart, SheetSize } from './types';

/** What each kind of unit starts as. Sizes are common Indian ones and are meant to be changed. */
type Start = Omit<DesignInput, 'kind' | 'thickness'>;
export const DESIGN_KINDS: ({ kind: DesignKind; label: string; start: Start } | { kind: 'kitchen'; label: string; start: null })[] = [
  { kind: 'kitchen', label: 'Whole kitchen', start: null },
  { kind: 'wardrobe', label: 'Wardrobe', start: { width: 1800, height: 2100, depth: 600, shutters: 3, drawers: 2, shelves: 5, partitions: null, plinth: 75 } },
  { kind: 'base_cabinet', label: 'Kitchen base', start: { width: 900, height: 720, depth: 560, shutters: 2, drawers: 0, shelves: 1, partitions: null, plinth: 0 } },
  { kind: 'wall_cabinet', label: 'Wall unit', start: { width: 900, height: 600, depth: 300, shutters: 2, drawers: 0, shelves: 1, partitions: null, plinth: 0 } },
  { kind: 'tall_unit', label: 'Tall unit', start: { width: 600, height: 2100, depth: 560, shutters: 1, drawers: 0, shelves: 5, partitions: null, plinth: 75 } },
  { kind: 'loft', label: 'Loft', start: { width: 1800, height: 600, depth: 600, shutters: 3, drawers: 0, shelves: 0, partitions: null, plinth: 0 } },
  { kind: 'bookshelf', label: 'Bookshelf', start: { width: 800, height: 1800, depth: 300, shutters: 0, drawers: 0, shelves: 5, partitions: null, plinth: 0 } },
];

export function startDesign(kind: Design['kind'], thickness: number): Design {
  for (const k of DESIGN_KINDS) if (k.kind === kind && k.kind !== 'kitchen') return { kind: k.kind, thickness, ...k.start };
  return { kind: 'kitchen', thickness, walls: {}, units: [], brief: null };   // the planner asks for the rest
}

/** Two designs with the same key are the same boards. */
export function designKey(d: Design, sheet: SheetSize): string {
  if (d.kind === 'kitchen') return JSON.stringify([sheet.w, sheet.h, { ...d, brief: null }]);
  return JSON.stringify([sheet.w, sheet.h, d.kind, d.width, d.height, d.depth, d.thickness, d.plinth, d.shelves, d.shutters, d.drawers, d.partitions,
    (d.sections ?? []).map(s => [s.width, s.drawers, s.shelves, s.heights, s.rails ?? []]),
    (d.cutouts ?? []).map(c => [c.board, c.shape, c.width, c.height, c.left, c.bottom])]);
}

/** A cutout in the middle of a board, for the designer to size and move. */
export function newCutout(part: DesignPart): DesignCutout {
  const width = Math.max(10, Math.min(400, Math.round(part.face[0] / 2)));
  const height = Math.max(10, Math.min(300, Math.round(part.face[1] / 2)));
  return {
    board: part.name, shape: 'rect', width, height,
    left: Math.round((part.face[0] - width) / 2), bottom: Math.round((part.face[1] - height) / 2),
  };
}
