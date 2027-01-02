import type { ScultaEngine } from 'sculta-3d';
import type { DesignPart, DesignPreview } from './types';

/**
 * The 3D model of a designed unit, built in the browser by Sculta.
 *
 * It is for looking and checking only. Every size comes from the server's
 * carcass rules, and the cutting plan is made from those, never from this model.
 */

let engine: Promise<ScultaEngine> | null = null;

/** The engine is a 3 MB download, so it is fetched once, when a design is first opened. */
function loadEngine(): Promise<ScultaEngine> {
  engine ??= import('sculta-3d').then(m => m.loadSculta()).catch(err => {
    engine = null; // let the next try download it again
    throw err;
  });
  return engine;
}

const CARCASS = '0.80, 0.66, 0.47';
const BACK = '0.70, 0.56, 0.39';
const FRONT = '0.93, 0.89, 0.82';

/** Shutters and outside drawer fronts: what you see with the unit closed. */
export function isFront(name: string): boolean {
  return /^Shutter/.test(name) || /^Drawer( \d+)? front$/.test(name);
}

/** The tool that makes one hole: a little longer than the board is thick, and past any edge it reaches. */
function cutter(part: DesignPart, hole: DesignPart['holes'][number]): string {
  const size = [0, 1, 2].map(i => part.box[i + 3] - part.box[i]);
  const through = size.indexOf(Math.min(...size));
  const low = [0, 1, 2].map(i => hole.box[i] - (i === through || hole.box[i] - part.box[i] < 0.01 ? 5 : 0));
  const high = [0, 1, 2].map(i => hole.box[i + 3] + (i === through || part.box[i + 3] - hole.box[i + 3] < 0.01 ? 5 : 0));
  const span = [0, 1, 2].map(i => high[i] - low[i]);
  const at = `at=(${[0, 1, 2].map(i => (low[i] + high[i]) / 2).join(', ')})`;
  if (hole.shape === 'rect') return ` | cut(box(${span.join(', ')}, ${at}))`;
  return ` | cut(cyl(${span[(through + 1) % 3] / 2}, ${span[through]}, segs=48, axis=${'xyz'[through]}, ${at}))`;
}

/** One solid per board, named b0, b1… in the order of `parts`. Only numbers from the server go in. */
function toScript(parts: DesignPart[], rails: DesignPreview['rails']): string {
  const lines = parts.map((part, i) => {
    const [x0, y0, z0, x1, y1, z1] = part.box.map(Number);
    const color = isFront(part.name) ? FRONT : part.name.startsWith('Back') ? BACK : CARCASS;
    return `b${i} = box(${x1 - x0}, ${y1 - y0}, ${z1 - z0}, at=(${(x0 + x1) / 2}, ${(y0 + y1) / 2}, ${(z0 + z1) / 2}))`
      + part.holes.map(hole => cutter(part, hole)).join('')
      + ` | mat("m${i}", color=(${color}), roughness=0.75)`;
  });
  // Hanging rails are hardware: shown, but not boards, so they are named r0, r1… and cannot be picked.
  rails.forEach(({ length, start: [x, y, z] }, i) => {
    lines.push(`r${i} = cyl(12.5, ${length - 2}, axis=x, at=(${x + length / 2}, ${y}, ${z})) | mat("rail", color=(0.55, 0.57, 0.6), metallic=0.4, roughness=0.4)`);
  });
  return `units("mm")\n${lines.join('\n')}\n`;
}

export interface BuiltModel {
  glb: ArrayBuffer;
  /** Pairs of boards that run into each other. Empty for a unit that can be built. */
  clashes: [string, string][];
}

export async function buildModel(parts: DesignPart[], rails: DesignPreview['rails']): Promise<BuiltModel> {
  const session = (await loadEngine()).createSession();
  try {
    session.eval(toScript(parts, rails), { strict: true });
    const name = (id: string) => (id.startsWith('r') ? 'Hanging rail' : parts[Number(id.slice(1))]?.name ?? id);
    const clashes = session.lint({ includeRawBox: true }).contacts
      .filter(c => c.kind === 'Intersecting')
      .map((c): [string, string] => [name(c.a), name(c.b)]);
    return { glb: new Uint8Array(session.exportSceneBytes('glb')).buffer, clashes };
  } finally {
    session.free();
  }
}
