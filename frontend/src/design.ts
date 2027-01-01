import type { DesignInput, DesignKind, SheetSize } from './types';

/** What each kind of unit starts as. Sizes are common Indian ones and are meant to be changed. */
export const DESIGN_KINDS: { kind: DesignKind; label: string; start: Omit<DesignInput, 'kind' | 'thickness'> }[] = [
  { kind: 'wardrobe', label: 'Wardrobe', start: { width: 1800, height: 2100, depth: 600, shutters: 3, drawers: 2, shelves: 5, partitions: null, plinth: 75 } },
  { kind: 'base_cabinet', label: 'Kitchen base', start: { width: 900, height: 720, depth: 560, shutters: 2, drawers: 0, shelves: 1, partitions: null, plinth: 0 } },
  { kind: 'wall_cabinet', label: 'Wall unit', start: { width: 900, height: 600, depth: 300, shutters: 2, drawers: 0, shelves: 1, partitions: null, plinth: 0 } },
  { kind: 'tall_unit', label: 'Tall unit', start: { width: 600, height: 2100, depth: 560, shutters: 1, drawers: 0, shelves: 5, partitions: null, plinth: 75 } },
  { kind: 'loft', label: 'Loft', start: { width: 1800, height: 600, depth: 600, shutters: 3, drawers: 0, shelves: 0, partitions: null, plinth: 0 } },
  { kind: 'bookshelf', label: 'Bookshelf', start: { width: 800, height: 1800, depth: 300, shutters: 0, drawers: 0, shelves: 5, partitions: null, plinth: 0 } },
];

export function startDesign(kind: DesignKind, thickness: number): DesignInput {
  const found = DESIGN_KINDS.find(k => k.kind === kind) ?? DESIGN_KINDS[0];
  return { kind: found.kind, thickness, ...found.start };
}

/** Two designs with the same key are the same boards. */
export function designKey(d: DesignInput, sheet: SheetSize): string {
  return JSON.stringify([sheet.w, sheet.h, d.kind, d.width, d.height, d.depth, d.thickness, d.plinth, d.shelves, d.shutters, d.drawers, d.partitions]);
}
