import { lazy, Suspense, useEffect, useState } from 'react';
import { ChevronRight, LoaderCircle, Minus, Plus, TriangleAlert } from 'lucide-react';
import { friendlyError, previewDesign } from '../api';
import { DESIGN_KINDS, designKey, startDesign } from '../design';
import { t, tf } from '../i18n';
import { isFront } from '../sculta';
import type { DesignInput, DesignPreview, SheetSize } from '../types';

// The viewer brings a 3D library with it, so it is only downloaded on this screen.
const DesignViewer = lazy(() => import('./DesignViewer'));

interface Props {
  value: DesignInput;
  sheet: SheetSize;
  onChange: (value: DesignInput) => void;
  /** Called with the key of a design once the server has worked out its boards, or null when it cannot be built. */
  onChecked: (key: string | null) => void;
}

function Counter({ label, value, max, shown, onChange }: {
  label: string; value: number; max: number; shown?: string; onChange: (value: number) => void;
}) {
  return (
    <div className="counter" role="group" aria-label={label}>
      <span className="field-label">{label}</span>
      <div className="counter-box">
        <button type="button" className="icon-btn" aria-label={tf('Fewer: {what}', { what: label })} disabled={value <= 0} onClick={() => onChange(value - 1)}><Minus size={16} /></button>
        <output className="num">{shown ?? value}</output>
        <button type="button" className="icon-btn" aria-label={tf('More: {what}', { what: label })} disabled={value >= max} onClick={() => onChange(value + 1)}><Plus size={16} /></button>
      </div>
    </div>
  );
}

export default function DesignForm({ value, sheet, onChange, onChecked }: Props) {
  const [preview, setPreview] = useState<DesignPreview | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [working, setWorking] = useState(true);
  const [showFronts, setShowFronts] = useState(true);
  const [selected, setSelected] = useState<number | null>(null);
  const key = designKey(value, sheet);

  useEffect(() => {
    let stale = false;
    // Wait for a pause in typing, so 1800 is not asked about as 1, 18 and 180.
    const timer = window.setTimeout(() => {
      setWorking(true);
      previewDesign(value, sheet)
        .then(found => {
          if (stale) return;
          setPreview(found);
          setSelected(null);
          setError(null);
          onChecked(found.too_big.length ? null : key);
        })
        .catch(err => {
          if (stale) return;
          setError(friendlyError(err, t('We could not work out this unit. Check the sizes.')));
          onChecked(null);
        })
        .finally(() => { if (!stale) setWorking(false); });
    }, 300);
    return () => { stale = true; window.clearTimeout(timer); };
    // `key` holds every field of `value` and `sheet`.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);

  const set = (change: Partial<DesignInput>) => onChange({ ...value, ...change });
  const size = (field: 'width' | 'height' | 'depth' | 'plinth', label: string) => (
    <div className="field">
      <label htmlFor={`design-${field}`}>{label}</label>
      <div className="input-row">
        <input
          id={`design-${field}`} className="input num" type="number" inputMode="numeric" min={0} step={10}
          value={field === 'plinth' ? value.plinth : value[field] || ''}
          onChange={e => { const n = parseFloat(e.target.value); set({ [field]: Number.isFinite(n) ? n : 0 }); }}
        />
        <span className="input-affix">mm</span>
      </div>
    </div>
  );
  const picked = selected === null ? undefined : preview?.parts[selected];
  const hasFronts = preview?.parts.some(p => isFront(p.name));

  return (
    <section className="stack" aria-label={t('Design a unit')}>
      <div className="chips" role="group" aria-label={t('What are you designing?')}>
        {DESIGN_KINDS.map(({ kind, label }) => (
          <button key={kind} type="button" className="chip" aria-pressed={value.kind === kind}
            onClick={() => { if (value.kind !== kind) onChange(startDesign(kind, value.thickness)); }}>
            {t(label)}
          </button>
        ))}
      </div>

      <div className="design-layout">
      <div className="design-stage">
        {preview
          ? <Suspense fallback={<div className="design-view"><div className="design-note"><LoaderCircle size={20} className="spinner" /> {t('Opening the 3D view…')}</div></div>}>
              <DesignViewer parts={preview.parts} showFronts={showFronts} selected={selected} onSelect={setSelected} />
            </Suspense>
          : <div className="design-view"><div className="design-note">{!error && <><LoaderCircle size={20} className="spinner" /> {t('Opening the 3D view…')}</>}</div></div>}
        <div className="design-bar">
          <span className="small muted" aria-live="polite">
            {picked
              ? <><strong>{picked.name}</strong> <span className="num">{picked.length} × {picked.width} × {picked.thickness} mm</span></>
              : t('Drag to turn it. Tap a board to see its size.')}
          </span>
          {hasFronts && (
            <button type="button" className="btn" aria-pressed={!showFronts} onClick={() => { setShowFronts(v => !v); setSelected(null); }}>
              {showFronts ? t('Look inside') : t('Close the front')}
            </button>
          )}
        </div>
      </div>

      <div className="design-fields">
        {size('width', t('Width'))}
        {size('height', t('Height'))}
        {size('depth', t('Depth'))}
        {size('plinth', t('Skirting'))}
        <Counter label={t('Shutters')} value={value.shutters} max={12} onChange={shutters => set({ shutters })} />
        <Counter label={t('Drawers')} value={value.drawers} max={12} onChange={drawers => set({ drawers })} />
        <Counter label={t('Shelves')} value={value.shelves} max={40} onChange={shelves => set({ shelves })} />
        {/* 0 is "auto"; the server counts the uprights between sections, which is one fewer. */}
        <Counter label={t('Sections')} value={value.partitions === null ? 0 : value.partitions + 1} max={11}
          shown={value.partitions === null ? t('Auto') : undefined}
          onChange={n => set({ partitions: n === 0 ? null : n - 1 })} />
      </div>
      </div>

      {error && <div className="notice notice-danger" role="alert"><TriangleAlert size={20} /><div>{error}{preview && <> {t('The picture shows the last unit that worked.')}</>}</div></div>}

      {!error && preview && preview.too_big.length > 0 && (
        <div className="notice notice-danger" role="alert">
          <TriangleAlert size={20} />
          <div>{tf('{board} is too big for a {w} × {h} mm sheet. Make the unit smaller, or make it as two units.', { board: preview.too_big[0], w: sheet.w, h: sheet.h })}</div>
        </div>
      )}

      {preview?.notes.some(n => n.startsWith('Shelves were left out')) && <p className="small muted">{t('The drawers fill this unit, so no shelves are added.')}</p>}

      {preview && (
        <details className="more">
          <summary><ChevronRight size={18} /> {tf('{count} boards, and how the sizes were worked out', { count: preview.parts.length })}{working && <LoaderCircle size={16} className="spinner" />}</summary>
          <ul className="design-parts">
            {preview.parts.map((p, i) => (
              <li key={p.name}>
                <button type="button" aria-pressed={selected === i} onClick={() => { setSelected(selected === i ? null : i); if (isFront(p.name)) setShowFronts(true); }}>
                  <span>{p.name}</span><span className="num muted">{p.length} × {p.width} × {p.thickness}</span>
                </button>
              </li>
            ))}
          </ul>
          <div className="notice notice-info" style={{ marginTop: 8 }}>
            <div><ul style={{ marginTop: 0 }}>{preview.notes.map(n => <li key={n}>{n}</li>)}</ul></div>
          </div>
        </details>
      )}
    </section>
  );
}
