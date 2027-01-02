import { useState } from 'react';
import { ChevronRight, CircleCheck, CookingPot, Info, LoaderCircle, Sparkles, TriangleAlert } from 'lucide-react';
import { friendlyError, planKitchen, readKitchenBrief } from '../api';
import { t } from '../i18n';
import type { KitchenBrief, KitchenDesign, KitchenPlan, WallName } from '../types';
import Counter from './Counter';

interface Props {
  design: KitchenDesign;
  aiEnabled: boolean;
  onPlan: (design: KitchenDesign) => void;
}

const LAYOUTS: { walls: WallName[]; label: string }[] = [
  { walls: ['back'], label: 'One wall' },
  { walls: ['left', 'back'], label: 'L, corner on the left' },
  { walls: ['back', 'right'], label: 'L, corner on the right' },
  { walls: ['left', 'right'], label: 'Two facing walls' },
  { walls: ['left', 'back', 'right'], label: 'Three walls (U)' },
];
const WALL_LENGTHS: Record<WallName, string> = { left: 'Left wall', back: 'Back wall', right: 'Right wall' };
const USUAL: Record<WallName, number> = { left: 2400, back: 3000, right: 2400 };
const QUESTIONS: Record<string, string> = {
  walls: 'Which walls get cabinets, and how long is each one?',
  room_width: 'How far apart are the two walls?',
  water: 'Where is the water point for the sink?',
  gas: 'Where is the gas point for the hob?',
  window: 'Where is the window, and how wide is it?',
};
/** Which question each answer settles. */
const ANSWERS: Partial<Record<keyof KitchenBrief, string>> = { walls: 'walls', room_width: 'room_width', sink_at: 'water', hob_at: 'gas', window: 'window' };
const FIRST: KitchenBrief = {
  walls: { left: 2400, back: 3000 }, room_width: 2700, ceiling: 2700, elbow: null, sink: 600, hob: 600, chimney: 600, fridge: 700,
  dishwasher: false, tall: 0, drawer_units: 1, wall_units: true, cooks: 1, sink_at: null, hob_at: null, window: null,
};
const same = (a: string[], b: string[]) => a.length === b.length && a.every(x => b.includes(x));

/** The kitchen skill: the room and how it is used in, a whole kitchen out. */
export default function KitchenPlanner({ design, aiEnabled, onPlan }: Props) {
  const [brief, setBrief] = useState<KitchenBrief>(design.brief ?? FIRST);
  const [words, setWords] = useState('');
  const [ask, setAsk] = useState<string[]>([]);
  const [busy, setBusy] = useState<'read' | 'plan' | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [plan, setPlan] = useState<KitchenPlan | null>(null);

  const walls = (Object.keys(WALL_LENGTHS) as WallName[]).filter(w => brief.walls[w] !== undefined);
  const set = (change: Partial<KitchenBrief>) => {
    setBrief({ ...brief, ...change });
    setAsk(ask.filter(field => !Object.keys(change).some(key => ANSWERS[key as keyof KitchenBrief] === field)));
  };
  /** A point on a wall that is no longer used would stop the plan, so it is dropped. */
  const withWalls = (from: KitchenBrief, next: KitchenBrief['walls']): KitchenBrief => ({
    ...from, walls: next,
    sink_at: from.sink_at && next[from.sink_at.wall] !== undefined ? from.sink_at : null,
    hob_at: from.hob_at && next[from.hob_at.wall] !== undefined ? from.hob_at : null,
    window: from.window && next[from.window.wall] !== undefined ? from.window : null,
  });
  const choose = (next: WallName[]) =>
    set(withWalls(brief, Object.fromEntries(next.map(w => [w, brief.walls[w] ?? USUAL[w]]))));

  const mm = (label: string, value: number | null, change: (value: number) => void, hint?: string) => (
    <label className="mm-field">
      <span className="field-label">{label}</span>
      <input className="input num" type="number" inputMode="numeric" min={0} step={10} value={value || ''} placeholder={hint ?? '0'}
        onChange={e => { const n = parseFloat(e.target.value); change(Number.isFinite(n) && n > 0 ? n : 0); }} />
    </label>
  );
  const place = (id: string, label: string, free: string, value: { wall: WallName; at: number } | null, change: (wall: WallName | null, at: number) => void, more?: React.ReactNode) => (
    <div className="section-fields">
      <label className="mm-field" htmlFor={id}>
        <span className="field-label">{label}</span>
        <select id={id} className="input" value={value?.wall ?? ''}
          onChange={e => { const wall = (e.target.value || null) as WallName | null; change(wall, value?.at ?? Math.round((wall ? brief.walls[wall] ?? 0 : 0) / 2)); }}>
          <option value="">{free}</option>
          {walls.map(w => <option key={w} value={w}>{t(WALL_LENGTHS[w])}</option>)}
        </select>
      </label>
      {value && mm(t('From the left end'), value.at, at => change(value.wall, at))}
      {value && more}
    </div>
  );

  const read = async () => {
    setBusy('read');
    setError(null);
    try {
      const found = await readKitchenBrief(words.trim());
      const { walls: given, ...rest } = found.brief;
      const usable = given && LAYOUTS.some(l => same(l.walls, Object.keys(given)));
      const next = { ...brief, ...rest };
      setBrief(usable ? withWalls(next, given) : next);
      setAsk(found.ask);
    } catch (err) {
      setError(friendlyError(err, t('We could not read that. Fill in the numbers below instead.')));
    } finally {
      setBusy(null);
    }
  };

  const make = async () => {
    setBusy('plan');
    setError(null);
    try {
      const made = await planKitchen({ ...brief, elbow: brief.elbow || null, thickness: design.thickness });
      setPlan(made);
      onPlan(made.design);
    } catch (err) {
      setError(friendlyError(err, t('We could not plan this kitchen. Check the sizes.')));
    } finally {
      setBusy(null);
    }
  };

  const planned = design.units.length > 0;
  return (
    <details className="card planner" open={!planned || undefined}>
      <summary><CookingPot size={18} /> <strong>{t('Plan it from the room')}</strong><ChevronRight size={18} className="planner-chevron" /></summary>
      <div className="stack">
        <p className="small muted">{t('Say what the room is like. We place the sink, hob, fridge and cabinets, and you can change the cabinets after.')}</p>

        {aiEnabled && (
          <div className="field">
            <label htmlFor="client-words">{t('What did your client say?')}</label>
            <textarea id="client-words" className="textarea" value={words} maxLength={3000} onChange={e => setWords(e.target.value)}
              placeholder={t('Example: L shape, 10 feet on the back and 8 feet on the left. Double door fridge, 3 burner hob, two of us cook.')} />
            <button type="button" className="btn" style={{ alignSelf: 'flex-start' }} disabled={!!busy || words.trim().length < 5} onClick={() => void read()}>
              {busy === 'read' ? <LoaderCircle size={18} className="spinner" /> : <Sparkles size={18} />} {t('Fill in from these words')}
            </button>
          </div>
        )}
        {ask.length > 0 && (
          <div className="notice notice-info" role="status">
            <Info size={18} />
            <div><strong>{t('Ask your client:')}</strong><ul>{ask.map(field => <li key={field}>{t(QUESTIONS[field] ?? field)}</li>)}</ul></div>
          </div>
        )}

        <div className="field">
          <span className="field-label" id="layout-label">{t('Walls with cabinets')}</span>
          <div className="chips" role="group" aria-labelledby="layout-label">
            {LAYOUTS.map(l => (
              <button key={l.label} type="button" className="chip" aria-pressed={same(l.walls, walls)} onClick={() => choose(l.walls)}>{t(l.label)}</button>
            ))}
          </div>
        </div>
        <div className="section-fields">
          {walls.map(w => <div key={w} className="mm-slot">{mm(`${t(WALL_LENGTHS[w])} (mm)`, brief.walls[w] ?? 0, n => set({ walls: { ...brief.walls, [w]: n } }))}</div>)}
          {!walls.includes('back') && mm(`${t('Between the two walls')} (mm)`, brief.room_width, room_width => set({ room_width }))}
        </div>
        <p className="small muted">{t('Stand facing the back wall. Give the length you can use, stopping at doors.')}</p>

        {place('kitchen-water', t('Water point'), t('You choose'), brief.sink_at, (wall, at) => set({ sink_at: wall && { wall, at } }))}
        {place('kitchen-gas', t('Gas point'), t('You choose'), brief.hob_at, (wall, at) => set({ hob_at: wall && { wall, at } }))}
        {place('kitchen-window', t('Window'), t('None on these walls'), brief.window, (wall, at) => set({ window: wall && { wall, at, width: brief.window?.width ?? 900 } }),
          brief.window && mm(t('Window width'), brief.window.width, width => set({ window: brief.window && { ...brief.window, width } })))}
        <p className="small muted">{t('Measure from the left end of a wall as you face it. To the middle of the sink or hob, and to the edge of the window.')}</p>

        <div className="section-fields">
          {mm(t('Fridge width'), brief.fridge, fridge => set({ fridge }), t('None'))}
          {mm(t('Hob width'), brief.hob, hob => set({ hob }))}
          {mm(t('Chimney width'), brief.chimney, chimney => set({ chimney }))}
          {mm(t('Sink width'), brief.sink, sink => set({ sink }))}
          <Counter label={t('Drawer units')} value={brief.drawer_units} max={6} onChange={drawer_units => set({ drawer_units })} />
          <Counter label={t('Tall units')} value={brief.tall} max={2} onChange={tall => set({ tall })} />
          {mm(t('Ceiling height'), brief.ceiling, ceiling => set({ ceiling }))}
          {mm(t('Elbow height of the cook'), brief.elbow, elbow => set({ elbow: elbow || null }), t('Not measured'))}
        </div>
        <div className="row">
          <label className="grain-toggle"><input type="checkbox" checked={brief.dishwasher} onChange={e => set({ dishwasher: e.target.checked })} /> {t('Dishwasher')}</label>
          <label className="grain-toggle"><input type="checkbox" checked={brief.wall_units} onChange={e => set({ wall_units: e.target.checked })} /> {t('Wall units')}</label>
          <label className="grain-toggle"><input type="checkbox" checked={brief.cooks === 2} onChange={e => set({ cooks: e.target.checked ? 2 : 1 })} /> {t('Two people cook together')}</label>
        </div>

        {error && <div className="notice notice-danger" role="alert"><TriangleAlert size={18} /><div>{error}</div></div>}
        <div className="row">
          <button type="button" className="btn btn-primary" disabled={!!busy} onClick={() => void make()}>
            {busy === 'plan' ? <LoaderCircle size={18} className="spinner" /> : <CookingPot size={18} />} {planned ? t('Plan it again') : t('Plan this kitchen')}
          </button>
          {planned && <span className="small muted">{t('This replaces changes you made to single cabinets.')}</span>}
        </div>

        {plan && !error && (
          <div className="notice notice-ok" role="status">
            <CircleCheck size={18} />
            <div>
              <strong>{t('Planned. Look at the kitchen and the designer check.')}</strong>
              <details>
                <summary>{t('Why it is planned this way')}</summary>
                <ul>{plan.used_rules.map(r => <li key={r.id}>{t(r.says)}: <span className="num">{r.value} {r.unit}</span>. {t(r.why)} <span className="muted">({r.source}{r.confirmed ? '' : `; ${t('not confirmed yet')}`})</span></li>)}</ul>
              </details>
            </div>
          </div>
        )}
        <p className="small muted">{t('A gas cylinder gets no cabinet here. Settle its place and ventilation with the gas supplier.')}</p>
      </div>
    </details>
  );
}
