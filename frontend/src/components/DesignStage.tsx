import { lazy, Suspense, useEffect, useState } from 'react';
import type { ReactNode } from 'react';
import { ChevronRight, CircleCheck, LoaderCircle, TriangleAlert } from 'lucide-react';
import { friendlyError, previewDesign } from '../api';
import { designKey } from '../design';
import { t, tf } from '../i18n';
import { isFront } from '../sculta';
import type { Design, DesignAdvice, DesignPart, DesignPreview, SheetSize } from '../types';

// The viewer brings a 3D library with it, so it is only downloaded on this screen.
const DesignViewer = lazy(() => import('./DesignViewer'));

export interface Stage {
  preview: DesignPreview | null;
  error: string | null;
  working: boolean;
  selected: number | null;
  setSelected: (index: number | null) => void;
  showFronts: boolean;
  setShowFronts: (show: boolean) => void;
  /** Pick a board by name, opening or closing the front so it can be seen. */
  show: (board: string) => void;
}

/** Asks the server for every board of the design as it changes. Pass null while there is nothing to build yet. */
// eslint-disable-next-line react-refresh/only-export-components
export function useStage(value: Design | null, sheet: SheetSize, onChecked: (key: string | null) => void): Stage {
  const [preview, setPreview] = useState<DesignPreview | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [working, setWorking] = useState(true);
  const [showFronts, setShowFronts] = useState(true);
  const [selected, setSelected] = useState<number | null>(null);
  const key = value ? designKey(value, sheet) : null;

  useEffect(() => {
    if (!value) { onChecked(null); return; }
    let stale = false;
    // Wait for a pause in typing, so 1800 is not asked about as 1, 18 and 180.
    const timer = window.setTimeout(() => {
      setWorking(true);
      previewDesign(value, sheet)
        .then(found => {
          if (stale) return;
          setPreview(found);
          setSelected(old => { const name = old === null ? undefined : preview?.parts[old]?.name; const i = found.parts.findIndex(p => p.name === name); return i < 0 ? null : i; });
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
    // `preview` is only read to keep the same board picked. `key` holds every field of `value` and `sheet`.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);

  const show = (board: string) => {
    const i = preview?.parts.findIndex(p => p.name === board) ?? -1;
    if (i < 0) return;
    setSelected(i);
    setShowFronts(isFront(board));
  };
  return { preview, error, working, selected, setSelected, showFronts, setShowFronts, show };
}

/** The 3D view with its bar: the picked board's size, and opening the fronts. */
export function DesignPicture({ stage, view, action }: { stage: Stage; view?: [number, number, number]; action?: (part: DesignPart) => ReactNode }) {
  const { preview, error, selected, setSelected, showFronts, setShowFronts } = stage;
  const picked = selected === null ? undefined : preview?.parts[selected];
  return (
    <div className="design-stage">
      {preview
        ? <Suspense fallback={<div className="design-view"><div className="design-note"><LoaderCircle size={20} className="spinner" /> {t('Opening the 3D view…')}</div></div>}>
            <DesignViewer parts={preview.parts} rails={preview.rails} props={preview.props} view={view} showFronts={showFronts} selected={selected} onSelect={setSelected} />
          </Suspense>
        : <div className="design-view"><div className="design-note">{!error && <><LoaderCircle size={20} className="spinner" /> {t('Opening the 3D view…')}</>}</div></div>}
      <div className="design-bar">
        <span className="small muted" aria-live="polite">
          {picked
            ? <><strong>{picked.name}</strong> <span className="num">{picked.length} × {picked.width} × {picked.thickness} mm</span></>
            : t('Drag to turn it. Tap a board to see its size.')}
        </span>
        {picked && action?.(picked)}
        {preview?.parts.some(p => isFront(p.name)) && (
          <button type="button" className="btn" aria-pressed={!showFronts} onClick={() => { setShowFronts(!showFronts); setSelected(null); }}>
            {showFronts ? t('Look inside') : t('Close the front')}
          </button>
        )}
      </div>
    </div>
  );
}

export function StageProblems({ stage, sheet }: { stage: Stage; sheet: SheetSize }) {
  const { preview, error } = stage;
  if (error) {
    return <div className="notice notice-danger design-error" role="alert"><TriangleAlert size={20} /><div>{error}{preview && <> {t('The picture shows the last unit that worked.')}</>}</div></div>;
  }
  if (!preview?.too_big.length) return null;
  return (
    <div className="notice notice-danger design-error" role="alert">
      <TriangleAlert size={20} />
      <div>{tf('{board} is too big for a {w} × {h} mm sheet. Make the unit smaller, or make it as two units.', { board: preview.too_big[0], w: sheet.w, h: sheet.h })}</div>
    </div>
  );
}

export function AdviceCard({ advice, clear }: { advice: DesignAdvice[]; clear: string }) {
  return (
    <section className="card stack" aria-label={t('Designer check')}>
      <h2>{t('Designer check')}</h2>
      {advice.length === 0
        ? <p className="small muted row" style={{ flexWrap: 'nowrap' }}><CircleCheck size={16} color="var(--ok)" /> {clear}</p>
        : <ul className="advice-list">
            {advice.map((a, i) => (
              <li key={i}>
                <span className={`tag ${a.level === 'fix' ? 'tag-warn' : 'tag-muted'}`}>{a.level === 'fix' ? t('Fix') : t('Consider')}</span>
                <div>{tf(a.text, a.values)}{a.why && <div className="small muted">{t(a.why)} {a.source && `(${a.source})`}</div>}</div>
              </li>
            ))}
          </ul>}
      <p className="small muted">{t('These are starting rules from published guides. Use your own judgement where you build differently.')}</p>
    </section>
  );
}

export function BoardsList({ stage }: { stage: Stage }) {
  const { preview, working, selected, setSelected, setShowFronts } = stage;
  if (!preview) return null;
  return (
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
  );
}
