import { useState } from 'react';
import { t, tf } from '../i18n';
import type { Design, KitchenDesign, KitchenUnit, SheetSize } from '../types';
import Counter from './Counter';
import { AdviceCard, BoardsList, DesignPicture, StageProblems, useStage } from './DesignStage';
import FloorPlan from './FloorPlan';
import KitchenPlanner from './KitchenPlanner';

interface Props {
  value: KitchenDesign;
  sheet: SheetSize;
  aiEnabled?: boolean;
  onChange: (value: Design) => void;
  onChecked: (key: string | null) => void;
}

const ROLES: Record<KitchenUnit['role'], string> = {
  base: 'Base unit', corner: 'Corner unit', sink: 'Sink unit', hob: 'Hob unit', wall: 'Wall unit', wall_corner: 'Corner wall unit', tall: 'Tall unit',
};
type Front = 'shutters' | 'drawers' | 'open';
const FRONTS: { value: Front; label: string }[] = [{ value: 'shutters', label: 'Shutters' }, { value: 'drawers', label: 'Drawers' }, { value: 'open', label: 'Open' }];
const frontOf = (u: KitchenUnit): Front => (u.drawers ? 'drawers' : u.shutters ? 'shutters' : 'open');

/** A whole kitchen: planned from the room, looked at, then adjusted cabinet by cabinet. */
export default function KitchenForm({ value, sheet, aiEnabled = false, onChange, onChecked }: Props) {
  const planned = value.units.length > 0;
  const stage = useStage(planned ? value : null, sheet, onChecked);
  const [chosen, setChosen] = useState<string | null>(null);
  const { preview, error } = stage;
  // A board tapped in the 3D view belongs to the cabinet its name starts with.
  const tapped = stage.selected === null ? undefined : preview?.parts[stage.selected]?.name.split(': ')[0];
  const unit = value.units.find(u => u.name === (tapped ?? chosen));
  const pick = (name: string) => { setChosen(name); stage.setSelected(null); };
  const change = (next: Partial<KitchenUnit>) => unit && onChange({ ...value, units: value.units.map(u => (u.name === unit.name ? { ...u, ...next } : u)) });
  const setFront = (front: Front) => {
    if (!unit || frontOf(unit) === front) return;
    if (front === 'drawers') change({ drawers: 3, shutters: 0, shelves: 0 });
    else change({ drawers: 0, shutters: front === 'open' ? 0 : unit.width > 610 ? 2 : 1, shelves: unit.role === 'sink' ? 0 : 1 });
  };
  const corner = unit?.role === 'corner' || unit?.role === 'wall_corner';
  const upper = unit?.role === 'wall' || unit?.role === 'wall_corner' || unit?.role === 'tall';
  const fronts = FRONTS.filter(f => f.value !== 'drawers' || !upper);
  const sides = 'left' in value.walls && 'right' in value.walls;
  const view: [number, number, number] = sides ? SIDES : 'right' in value.walls ? FROM_LEFT : FROM_RIGHT;

  return (
    <>
      <KitchenPlanner design={value} aiEnabled={aiEnabled} onPlan={made => { setChosen(null); stage.setSelected(null); onChange(made); }} />
      {planned && (
        <>
          <DesignPicture stage={stage} view={view} />
          <StageProblems stage={stage} sheet={sheet} />

          {preview?.floor_plan && (
            <section className="card stack" aria-label={t('Cabinets')}>
              <div className="design-head">
                <h2>{t('Cabinets')}</h2>
                {!!preview.counter_length && <span className="small muted">{tf('Counter top: about {m} m', { m: (preview.counter_length / 1000).toFixed(1) })}</span>}
              </div>
              <div className="kitchen-layout">
                <FloorPlan plan={preview.floor_plan} selected={unit?.name ?? null} onSelect={pick} />
                <div className="stack">
                  <div className="chips" role="group" aria-label={t('Cabinets')}>
                    {value.units.map(u => (
                      <button key={u.name} type="button" className="chip" aria-pressed={unit?.name === u.name} onClick={() => pick(u.name)}>{u.name}</button>
                    ))}
                  </div>
                  {unit ? (
                    <div className="stack">
                      <p><strong>{unit.name}</strong> {t(ROLES[unit.role])} <span className="num muted">{unit.width} × {unit.height} mm</span></p>
                      {corner
                        ? <p className="small muted">{t('A corner unit keeps its one shutter, beside the part hidden by the next cabinet.')}</p>
                        : (
                          <div className="chips" role="group" aria-label={t('Front')}>
                            {fronts.map(f => <button key={f.value} type="button" className="chip" aria-pressed={frontOf(unit) === f.value} onClick={() => setFront(f.value)}>{t(f.label)}</button>)}
                          </div>
                        )}
                      <div className="section-fields">
                        {unit.drawers > 0
                          ? <Counter label={t('Drawers')} value={unit.drawers} max={5} onChange={drawers => (drawers ? change({ drawers }) : setFront('open'))} />
                          : <Counter label={t('Shelves')} value={unit.shelves} max={10} onChange={shelves => change({ shelves })} />}
                        {unit.shutters > 0 && !corner && <Counter label={t('Shutters')} value={unit.shutters} max={4} onChange={shutters => change({ shutters })} />}
                      </div>
                    </div>
                  ) : <p className="small muted">{t('Tap a cabinet to change its front and shelves. To move or resize cabinets, change the room above and plan again.')}</p>}
                </div>
              </div>
            </section>
          )}

          {!error && preview?.advice && <AdviceCard advice={preview.advice} clear={t('Nothing to change in the counters, distances and cabinets.')} />}
          <BoardsList stage={stage} />
        </>
      )}
    </>
  );
}

const SIDES: [number, number, number] = [0.02, 0.62, 1];
const FROM_LEFT: [number, number, number] = [-0.55, 0.5, 1];
const FROM_RIGHT: [number, number, number] = [0.55, 0.5, 1];
