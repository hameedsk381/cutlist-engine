import { Circle, Plus, Square, Trash2 } from 'lucide-react';
import { t, tf } from '../i18n';
import type { DesignCutout, DesignPart, DesignSection } from '../types';
import { newCutout } from '../design';
import Counter from './Counter';

const MAX_SHELF_SPAN = 900;

function Mm({ label, value, placeholder, onChange }: {
  label: string; value: number | null; placeholder?: string; onChange: (value: number | null) => void;
}) {
  return (
    <label className="mm-field">
      <span className="field-label">{label}</span>
      <span className="input-row">
        <input
          className="input num" type="number" inputMode="decimal" min={0} value={value ?? ''} placeholder={placeholder}
          onChange={e => { const n = parseFloat(e.target.value); onChange(Number.isFinite(n) ? n : null); }}
        />
        <span className="input-affix">mm</span>
      </span>
    </label>
  );
}

/** A first place for a rail: shirt height above the drawers, or under the lowest shelf that leaves room for it. */
function railHeight(now: DesignSection | undefined): number {
  const shelf = (now?.heights ?? []).find(h => h >= 1095);
  return shelf ? Math.round(shelf - 75) : 1020;
}

/** Each section's own width, drawers and shelf heights. `built` is how the server last laid them out. */
export function SectionsEditor({ sections, built, onChange }: {
  sections: DesignSection[]; built: DesignSection[]; onChange: (sections: DesignSection[]) => void;
}) {
  const set = (i: number, change: Partial<DesignSection>) => onChange(sections.map((s, n) => (n === i ? { ...s, ...change } : s)));
  const matches = built.length === sections.length;
  return (
    <div className="section-list">
      {sections.map((s, i) => {
        const now = matches ? built[i] : undefined;
        const tooWide = !!now && s.shelves > 0 && (now.width ?? 0) > MAX_SHELF_SPAN;
        return (
          <fieldset key={i} className="section-card">
            <legend>{tf('Section {n}', { n: i + 1 })}</legend>
            {sections.length > 1 && (
              <button type="button" className="icon-btn section-remove" aria-label={tf('Remove section {n}', { n: i + 1 })}
                onClick={() => onChange(sections.filter((_, n) => n !== i))}><Trash2 size={16} /></button>
            )}
            <div className="section-fields">
              <Mm label={t('Width')} value={s.width} placeholder={now?.width ? String(now.width) : t('Auto')} onChange={width => set(i, { width })} />
              <Counter label={t('Drawers')} value={s.drawers} max={12} onChange={drawers => set(i, { drawers })} />
              <Counter label={t('Shelves')} value={s.shelves} max={40} onChange={shelves => set(i, { shelves, heights: null })} />
            </div>
            {s.shelves > 0 && (s.heights
              ? <>
                  <div className="section-fields">
                    {s.heights.map((h, k) => (
                      <Mm key={k} label={tf('Shelf {n}', { n: k + 1 })} value={h}
                        onChange={v => set(i, { heights: (s.heights ?? []).map((old, n) => (n === k ? v ?? 0 : old)) })} />
                    ))}
                  </div>
                  <span className="field-help">{t('From the top of the bottom board to the underside of the shelf.')}</span>
                  <button type="button" className="btn btn-ghost" onClick={() => set(i, { heights: null })}>{t('Space them evenly')}</button>
                </>
              : <button type="button" className="btn btn-ghost" disabled={now?.heights?.length !== s.shelves} onClick={() => set(i, { heights: now?.heights ?? null })}>{t('Set shelf heights')}</button>)}
            <div className="section-fields">
              {(s.rails ?? []).map((r, k) => (
                <Mm key={k} label={t('Hanging rail')} value={r} onChange={v => set(i, { rails: v === null ? (s.rails ?? []).filter((_, n) => n !== k) : (s.rails ?? []).map((old, n) => (n === k ? v : old)) })} />
              ))}
            </div>
            {(s.rails ?? []).length > 0 && <span className="field-help">{t('Measured from the top of the bottom board. Empty the box to take the rail out.')}</span>}
            {(s.rails ?? []).length === 0 && (
              <button type="button" className="btn btn-ghost" onClick={() => set(i, { rails: [railHeight(now)] })}>{t('Add a hanging rail')}</button>
            )}
            {tooWide && <span className="field-help">{tf('Shelves here are {w} mm long and may sag. Keep them under {max} mm.', { w: Math.round(now?.width ?? 0), max: MAX_SHELF_SPAN })}</span>}
          </fieldset>
        );
      })}
      <div className="row">
        {sections.length < 11 && (
          <button type="button" className="btn" onClick={() => onChange([...sections, { width: null, drawers: 0, shelves: 0, heights: null }])}><Plus size={18} /> {t('Add a section')}</button>
        )}
        <span className="field-help">{t('Leave a width empty to share what is left.')}</span>
      </div>
    </div>
  );
}

const FROM: Record<string, string> = { left: 'From the left', front: 'From the front', bottom: 'From the bottom' };

export function CutoutsEditor({ cutouts, parts, onChange, onFocus }: {
  cutouts: DesignCutout[]; parts: DesignPart[]; onChange: (cutouts: DesignCutout[]) => void; onFocus: (board: string) => void;
}) {
  const set = (i: number, change: Partial<DesignCutout>) => onChange(cutouts.map((c, n) => (n === i ? { ...c, ...change } : c)));
  return (
    <div className="section-list">
      {cutouts.map((c, i) => {
        const part = parts.find(p => p.name === c.board);
        const round = c.shape === 'round';
        return (
          <fieldset key={i} className="section-card" onFocus={() => onFocus(c.board)}>
            <legend>{tf('Cutout {n}', { n: i + 1 })}</legend>
            <button type="button" className="icon-btn section-remove" aria-label={tf('Remove cutout {n}', { n: i + 1 })}
              onClick={() => onChange(cutouts.filter((_, n) => n !== i))}><Trash2 size={16} /></button>
            <div className="cutout-head">
              <label className="mm-field">
                <span className="field-label">{t('Board')}</span>
                <select className="input" value={c.board} onChange={e => { set(i, { board: e.target.value }); onFocus(e.target.value); }}>
                  {!part && <option>{c.board}</option>}
                  {parts.map(p => <option key={p.name}>{p.name}</option>)}
                </select>
              </label>
              <div className="chips" role="group" aria-label={t('Shape')}>
                <button type="button" className="chip" aria-pressed={!round} onClick={() => set(i, { shape: 'rect' })}><Square size={16} /> {t('Rectangle')}</button>
                <button type="button" className="chip" aria-pressed={round} onClick={() => set(i, { shape: 'round', height: c.width })}><Circle size={16} /> {t('Round')}</button>
              </div>
            </div>
            <div className="section-fields">
              <Mm label={round ? t('Across') : t('Width')} value={c.width} onChange={v => set(i, round ? { width: v ?? 0, height: v ?? 0 } : { width: v ?? 0 })} />
              {!round && <Mm label={part?.edges[1] === 'front' ? t('Depth') : t('Height')} value={c.height} onChange={v => set(i, { height: v ?? 0 })} />}
              <Mm label={t(FROM[part?.edges[0] ?? 'left'])} value={c.left} onChange={v => set(i, { left: v ?? 0 })} />
              <Mm label={t(FROM[part?.edges[1] ?? 'bottom'])} value={c.bottom} onChange={v => set(i, { bottom: v ?? 0 })} />
            </div>
            {part && <span className="field-help">{tf('This board is {a} × {b} mm. Measure to the nearest side of the cutout. Use 0 for a notch at the edge.', { a: part.face[0], b: part.face[1] })}</span>}
          </fieldset>
        );
      })}
      <div className="row">
        <button type="button" className="btn" disabled={parts.length === 0 || cutouts.length >= 20}
          onClick={() => { const on = parts.find(p => p.name === 'Top') ?? parts[0]; onChange([...cutouts, newCutout(on)]); onFocus(on.name); }}>
          <Plus size={18} /> {t('Add a cutout')}
        </button>
      </div>
      {cutouts.length > 0 && <span className="field-help">{t('Take the cut-out size of a sink or hob from its own manual, not from its outside size.')}</span>}
    </div>
  );
}
