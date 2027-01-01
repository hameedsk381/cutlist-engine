import type { ScultaEngine } from 'sculta-3d';
import type { DesignPart } from './types';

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

/** One solid per board, named b0, b1… in the order of `parts`. Only numbers from the server go in. */
function toScript(parts: DesignPart[]): string {
  const lines = parts.map((part, i) => {
    const [x0, y0, z0, x1, y1, z1] = part.box.map(Number);
    const color = isFront(part.name) ? FRONT : part.name.startsWith('Back') ? BACK : CARCASS;
    return `b${i} = box(${x1 - x0}, ${y1 - y0}, ${z1 - z0}, at=(${(x0 + x1) / 2}, ${(y0 + y1) / 2}, ${(z0 + z1) / 2}))`
      + ` | mat("m${i}", color=(${color}), roughness=0.75)`;
  });
  return `units("mm")\n${lines.join('\n')}\n`;
}

export interface BuiltModel {
  glb: ArrayBuffer;
  /** Pairs of boards that run into each other. Empty for a unit that can be built. */
  clashes: [string, string][];
}

export async function buildModel(parts: DesignPart[]): Promise<BuiltModel> {
  const session = (await loadEngine()).createSession();
  try {
    session.eval(toScript(parts), { strict: true });
    const name = (id: string) => parts[Number(id.slice(1))]?.name ?? id;
    const clashes = session.lint({ includeRawBox: true }).contacts
      .filter(c => c.kind === 'Intersecting')
      .map((c): [string, string] => [name(c.a), name(c.b)]);
    return { glb: new Uint8Array(session.exportSceneBytes('glb')).buffer, clashes };
  } finally {
    session.free();
  }
}
