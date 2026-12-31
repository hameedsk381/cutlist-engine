import { useMemo, useState } from 'react';
import { t, tf } from '../i18n';
import { ChevronRight, ClipboardCopy, ExternalLink, FileDown, LoaderCircle, Plus, Receipt, Ruler, X } from 'lucide-react';
import { tidyName } from '../format';
import { downloadQuotePdf, friendlyError, shareProject, unshareProject } from '../api';
import type { BoardPrice, FrontArea, PartOverrides, ProcessResult, QuoteInput, QuoteTotals } from '../types';

type Choice = 'none' | 'front' | 'long' | 'all';

const CHOICES: { value: Choice; label: string }[] = [
  { value: 'none', label: 'No tape' },
  { value: 'front', label: 'Front edge' },
  { value: 'long', label: 'Both long edges' },
  { value: 'all', label: 'All 4 edges' },
];
const TAPES = [0.5, 1, 2];

/** [top, right, bottom, left]: top/bottom are the short edges, left/right the long ones. */
function toBand(choice: Choice, t: number): number[] {
  if (choice === 'front') return [0, 0, 0, t];
  if (choice === 'long') return [0, t, 0, t];
  if (choice === 'all') return [t, t, t, t];
  return [0, 0, 0, 0];
}

function fromBand(band: number[] | undefined): Choice {
  if (!band || !band.some(v => v > 0)) return 'none';
  const [top, right, bottom, left] = band;
  if (top > 0 && bottom > 0 && left > 0 && right > 0) return 'all';
  if (left > 0 && right > 0) return 'long';
  return 'front';
}

interface BandingProps {
  result: ProcessResult;
  /** Part settings already saved on the project. Kept as they are unless changed here. */
  saved?: PartOverrides;
  onApply: (overrides: PartOverrides) => void;
  busy: boolean;
}

export function EdgeBandingCard({ result, saved = {}, onApply, busy }: BandingProps) {
  const boards = useMemo(() => Object.fromEntries(result.boards.map(b => [b.id, b])), [result.boards]);
  const rows = useMemo(
    () => result.cutlist.map(item => {
      const ids = item.board_ids || [];
      const band = boards[ids[0]]?.edge_band;
      return {
        key: item.id,
        ids,
        label: [...new Set((item.labels || []).map(tidyName))].join(', ') || item.id,
        size: `${Math.round(item.finished_length || item.length)} × ${Math.round(item.finished_width || item.width)}`,
        quantity: item.quantity,
        saved: fromBand(band),
        grain: !!boards[ids[0]]?.grain_locked,
      };
    }),
    [result.cutlist, boards],
  );
  const savedTape = useMemo(() => {
    const all = result.boards.flatMap(b => b.edge_band || []).filter(v => v > 0);
    return all.length ? Math.max(...all) : 2;
  }, [result.boards]);

  const [tape, setTape] = useState(savedTape);
  const [choices, setChoices] = useState<Record<string, Choice>>(() => Object.fromEntries(rows.map(r => [r.key, r.saved])));

  const [grains, setGrains] = useState<Record<string, boolean>>(() => Object.fromEntries(rows.map(r => [r.key, r.grain])));

  const tapeDirty = tape !== savedTape ? rows.some(r => choices[r.key] !== 'none') : rows.some(r => choices[r.key] !== r.saved);
  const dirty = tapeDirty || rows.some(r => grains[r.key] !== r.grain);
  const setAll = (choice: Choice) => setChoices(Object.fromEntries(rows.map(r => [r.key, choice])));
  const setAllGrain = (on: boolean) => setGrains(Object.fromEntries(rows.map(r => [r.key, on])));
  const apply = () => {
    // Start from what is saved: names and other settings must survive a change of tape or grain.
    const overrides: PartOverrides = Object.fromEntries(Object.entries(saved).map(([id, v]) => [id, { ...v }]));
    rows.forEach(r => {
      const choice = choices[r.key];
      r.ids.forEach(id => {
        const entry = { ...(overrides[id] || {}) };
        if (choice === 'none') delete entry.edge_band; else entry.edge_band = toBand(choice, tape);
        // Only a grain setting the user changed is pinned; the rest keep following the project and material.
        if (grains[r.key] !== r.grain) entry.grain_locked = grains[r.key];
        if (Object.keys(entry).length) overrides[id] = entry; else delete overrides[id];
      });
    });
    onApply(overrides);
  };
  const banding = result.edge_banding;
  const [open, setOpen] = useState(!!banding && banding.total_m > 0);

  return (
    <details className="more card" open={open} onToggle={e => setOpen(e.currentTarget.open)}>
      <summary><Ruler size={18} /> {t('Tape and grain')}{banding && banding.total_m > 0 ? ` · ${tf('{metres} m of tape', { metres: banding.total_m })}` : ''}</summary>
      <div className="stack" style={{ marginTop: 8 }}>
        <p className="small muted">
          {t('Choose which edges get tape. Taped parts are cut smaller by the tape thickness, so they finish at the right size.')}
        </p>
        <div className="field">
          <span className="field-label" id="tape-label">{t('Tape thickness')}</span>
          <div className="chips" role="group" aria-labelledby="tape-label">
            {TAPES.map(t => (
              <button key={t} type="button" className="chip" aria-pressed={tape === t} onClick={() => setTape(t)}>{t} mm</button>
            ))}
          </div>
        </div>
        <p className="small muted">
          {t('Grain: a part with its grain locked keeps its length along the sheet and is never turned 90°.')}
        </p>
        <div className="row">
          <button type="button" className="btn btn-ghost" onClick={() => setAll('front')}>{t('Front edge on all')}</button>
          <button type="button" className="btn btn-ghost" onClick={() => setAll('none')}>{t('Clear all')}</button>
          <button type="button" className="btn btn-ghost" onClick={() => setAllGrain(true)}>{t('Grain on all')}</button>
          <button type="button" className="btn btn-ghost" onClick={() => setAllGrain(false)}>{t('Grain off on all')}</button>
        </div>
        <div className="band-list">
          {rows.map(r => (
            <div key={r.key} className="band-row">
              <span>
                <strong>{r.quantity} × {r.label}</strong>
                <span className="small muted num"> {r.size}</span>
                <label className="grain-toggle small">
                  <input
                    type="checkbox" checked={grains[r.key] ?? false}
                    onChange={e => setGrains(g => ({ ...g, [r.key]: e.target.checked }))}
                  />
                  {t('Lock the grain')}
                </label>
              </span>
              <select
                className="input" value={choices[r.key]} aria-label={`${t('Tape')}: ${r.label}`}
                onChange={e => setChoices(c => ({ ...c, [r.key]: e.target.value as Choice }))}
              >
                {CHOICES.map(c => <option key={c.value} value={c.value}>{t(c.label)}</option>)}
              </select>
            </div>
          ))}
        </div>
        {banding && banding.total_m > 0 && (
          <p className="small">
            <strong className="num">{tf('{metres} m of tape needed', { metres: banding.total_m })}</strong>
            {banding.by_thickness.length > 1 && ` (${banding.by_thickness.map(b => `${b.metres} m of ${b.thickness} mm`).join(', ')})`}.
            {' '}{t('Buy about 10% extra for trimming.')}
          </p>
        )}
        <button type="button" className="btn btn-primary btn-block" disabled={!dirty || busy} onClick={apply}>
          {t('Update the cutting plan')}
        </button>
      </div>
    </details>
  );
}

/** The client's own link: make it, copy it, look at it, turn it off. */
function ClientLink({ projectId, url, onUrl, hasQuote }: { projectId: number; url: string | null; onUrl: (url: string | null) => void; hasQuote: boolean }) {
  const [busy, setBusy] = useState(false);
  const [copied, setCopied] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const run = async (work: () => Promise<void>) => {
    setBusy(true); setError(null); setCopied(false);
    try { await work(); } catch (err) { setError(friendlyError(err, t('That did not work. Try again.'))); } finally { setBusy(false); }
  };
  const address = url ? `${window.location.origin}${url}` : '';
  const copy = async () => {
    setError(null);
    try { await navigator.clipboard.writeText(address); setCopied(true); }
    catch { setError(t('Could not copy. Select the link and copy it yourself.')); }
  };
  return (
    <div className="stack" style={{ gap: 8, borderTop: '1px solid var(--border)', paddingTop: 12 }}>
      <strong>{t('Link for your client')}</strong>
      <p className="small muted">{t('Shows your studio details, what the job covers and the price, always up to date. It opens without signing in.')}</p>
      {!hasQuote && <p className="small" style={{ color: 'var(--warn)' }}>{t('No quote is saved yet, so the link shows no price.')}</p>}
      {error && <div className="notice notice-danger" role="alert">{error}</div>}
      {url ? (
        <>
          <input className="input" readOnly aria-label={t('Link for your client')} value={address} onFocus={e => e.target.select()} />
          <div className="row">
            <button type="button" className="btn btn-primary" onClick={() => void copy()}><ClipboardCopy size={18} /> {copied ? t('Copied') : t('Copy the link')}</button>
            <a className="btn" href={url} target="_blank" rel="noreferrer"><ExternalLink size={18} /> {t('See what they see')}</a>
            <button
              type="button" className="btn btn-ghost" disabled={busy}
              onClick={() => {
                if (window.confirm(t('Turn this link off? Your client will not be able to open it any more, and a new link will have a different address.'))) {
                  void run(async () => { await unshareProject(projectId); onUrl(null); });
                }
              }}
            >{t('Turn the link off')}</button>
          </div>
        </>
      ) : (
        <button type="button" className="btn" disabled={busy} style={{ alignSelf: 'flex-start' }} onClick={() => void run(async () => onUrl((await shareProject(projectId)).share_url))}>
          {busy ? <LoaderCircle size={18} className="spinner" /> : <ExternalLink size={18} />} {t('Make the link')}
        </button>
      )}
    </div>
  );
}

interface QuoteProps {
  result: ProcessResult;
  saved: QuoteInput | null;
  totals: QuoteTotals | null;
  /** What one sheet of each board costs. Empty hides the price fields. */
  boardPrices?: BoardPrice[];
  /** Prices are passed only when they changed. */
  onSave: (quote: QuoteInput | null, prices?: Record<string, number | null>) => void;
  busy: boolean;
  /** Needed to download the PDF quote. */
  projectId?: number;
  projectName?: string;
  /** The client's link, or null while there is none. */
  shareUrl?: string | null;
  onShareUrl?: (url: string | null) => void;
}

const EMPTY: QuoteInput = { labour: 0, hardware: 0, other: 0, edge_band_rate: 0, margin_percent: 0, customer: '', note: '', pricing: 'cost', areas: [] };

const sqft = (a: FrontArea) => Math.round((a.width * a.height) / (304.8 * 304.8) * 100) / 100;

/** The unit's face, guessed from the model: depth is taken to be its smallest side. */
function measuredFront(size: [number, number, number] | null | undefined, name = ''): FrontArea | null {
  if (!size) return null;
  const [x, y, z] = size.map(Math.round);
  const depth = Math.min(x, y, z);
  // Width runs along x in models drawn facing front, whichever way is up.
  const [width, height] = depth === x ? [y, z] : [x, depth === y ? z : y];
  return width > 0 && height > 0 ? { name, width, height, rate: 0 } : null;
}

/** One front for a single unit; in a whole home, one for each unit, or none if any could not be measured. */
function measuredFronts(result: ProcessResult): FrontArea[] {
  if (!result.home) return [measuredFront(result.model_size)].filter((f): f is FrontArea => !!f);
  const fronts = result.home.units.flatMap(u => Array.from({ length: u.quantity }, (_, i) =>
    measuredFront(u.model_size, u.quantity > 1 ? `${u.name} ${i + 1}` : u.name)));
  return fronts.length <= 50 && fronts.every(f => f) ? (fronts as FrontArea[]) : [];
}

export function QuoteCard({ result, saved, totals, boardPrices = [], onSave, busy, projectId, projectName = 'quote', shareUrl = null, onShareUrl }: QuoteProps) {
  const measured = useMemo(() => measuredFronts(result), [result]);
  const [quote, setQuote] = useState<QuoteInput>({ ...EMPTY, ...saved });
  const [prices, setPrices] = useState<Record<string, string>>(() => Object.fromEntries(boardPrices.map(b => [b.key, b.priced ? String(b.price) : ''])));
  const [withParts, setWithParts] = useState(false);
  const [pdfBusy, setPdfBusy] = useState(false);
  const [pdfError, setPdfError] = useState<string | null>(null);
  const modelHasProblems = result.model_problems?.severity === 'medium' || result.model_problems?.severity === 'high';
  const makePdf = async () => {
    if (projectId === undefined) return;
    setPdfBusy(true); setPdfError(null);
    try {
      await downloadQuotePdf(projectId, projectName, withParts);
    } catch (err) {
      setPdfError(friendlyError(err, 'Could not make the PDF. Try again.'));
    } finally {
      setPdfBusy(false);
    }
  };
  const [open, setOpen] = useState(!!totals);
  const currency = result.material_summary.currency || 'INR';
  const money = (v: number) =>
    new Intl.NumberFormat('en-IN', { style: 'currency', currency, maximumFractionDigits: 0 }).format(v);

  // The plan's own total, unless a price is being changed here.
  const savedPrice = (b: BoardPrice) => (b.priced ? String(b.price) : '');
  const typed = (b: BoardPrice) => prices[b.key] ?? savedPrice(b);
  const pricesChanged = boardPrices.some(b => typed(b) !== savedPrice(b));
  const mainBoard = boardPrices.find(b => b.key === 'default');
  const mainPrice = mainBoard && typed(mainBoard) !== '' ? Number(typed(mainBoard)) : mainBoard?.price ?? 0;
  // Without a main board in the plan, the server's assumed price is on the row itself.
  const priceOf = (b: BoardPrice) => (typed(b) !== '' ? Number(typed(b)) : mainBoard ? mainPrice : b.price);
  const unpriced = boardPrices.filter(b => b.sheets > 0 && b.key !== 'default' && typed(b) === '');
  const material = pricesChanged
    ? boardPrices.reduce((sum, b) => sum + b.sheets * priceOf(b), 0)
    : result.material_summary.total_material_cost;
  const tapeM = result.edge_banding?.total_m || 0;
  const tape = tapeM * quote.edge_band_rate;
  const subtotal = material + tape + quote.labour + quote.hardware + quote.other;
  const byArea = quote.pricing === 'area';
  const areas = quote.areas || [];
  const areaTotal = areas.reduce((sum, a) => sum + Math.round(sqft(a) * a.rate), 0);
  const total = byArea ? areaTotal : subtotal * (1 + quote.margin_percent / 100);
  const margin = total - subtotal;
  // Costs per sq ft of front: from the areas typed in, or the measured front while there are none.
  const frontSqft = (areas.length ? areas : measured).reduce((sum, a) => sum + sqft(a), 0);
  const areasReady = areas.length > 0 && areas.every(a => a.width > 0 && a.height > 0 && a.rate > 0);
  const num = (v: string) => { const n = parseFloat(v); return Number.isFinite(n) && n >= 0 ? n : 0; };
  const set = (patch: Partial<QuoteInput>) => setQuote(q => ({ ...q, ...patch }));
  const setArea = (index: number, patch: Partial<FrontArea>) =>
    set({ areas: areas.map((a, i) => (i === index ? { ...a, ...patch } : a)) });
  const priceBy = (pricing: 'cost' | 'area') =>
    set({ pricing, areas: pricing === 'area' && !areas.length ? (measured.length ? measured : [{ name: '', width: 0, height: 0, rate: 0 }]) : areas });
  // Half-filled rows are fine while the price comes from costs; they are just not kept.
  const toSave = (): QuoteInput => (byArea ? quote : { ...quote, areas: areas.filter(a => a.width > 0 && a.height > 0) });

  const amount = (id: string, label: string, key: 'labour' | 'hardware' | 'other' | 'edge_band_rate', affix = '₹') => (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      <div className="input-row">
        <span className="input-affix">{affix}</span>
        <input id={id} className="input num" type="number" inputMode="decimal" min={0} value={quote[key] || ''} onChange={e => set({ [key]: num(e.target.value) })} />
      </div>
    </div>
  );

  return (
    <details className="more card" open={open} onToggle={e => setOpen(e.currentTarget.open)}>
      <summary><Receipt size={18} /> {t('Quote for your customer')}{totals ? ` · ${money(totals.total)}` : ''}</summary>
      <div className="stack" style={{ marginTop: 8 }}>
        <p className="small muted">{byArea
          ? t('Your customer sees each front area, its rate and the total, never your costs or margin.')
          : t('Your client sees the price, never your costs, margin or parts list.')}</p>
        <div className="field">
          <span className="field-label" id="q-pricing">{t('Set the price by')}</span>
          <div className="chips" role="group" aria-labelledby="q-pricing">
            <button type="button" className="chip" aria-pressed={!byArea} onClick={() => priceBy('cost')}>{t('Costs plus margin')}</button>
            <button type="button" className="chip" aria-pressed={byArea} onClick={() => priceBy('area')}>{t('Rate per sq ft of front')}</button>
          </div>
        </div>
        {byArea && (
          <div className="stack" style={{ gap: 10 }}>
            <p className="small muted">{t('Front area is the height × width of the unit as you face it. Check the size below. Add a row for each wall of an L-shaped kitchen, or for a loft with its own rate.')}</p>
            {areas.map((a, i) => (
              <div key={i} className="area-row">
                <input className="input" maxLength={80} aria-label={t('What it is')} placeholder={t('Example: Wardrobe')} value={a.name} onChange={e => setArea(i, { name: e.target.value })} />
                <button type="button" className="btn btn-ghost" aria-label={`${t('Remove')} ${a.name || i + 1}`} disabled={areas.length === 1} onClick={() => set({ areas: areas.filter((_, n) => n !== i) })}><X size={18} /></button>
                <div className="area-numbers">
                  {([['width', 'Width (mm)'], ['height', 'Height (mm)'], ['rate', 'Rate per sq ft']] as const).map(([key, label]) => (
                    <div key={key} className="field">
                      <label htmlFor={`q-area-${i}-${key}`} className="small">{t(label)}</label>
                      <input id={`q-area-${i}-${key}`} className="input num" type="number" inputMode="decimal" min={0} value={a[key] || ''} onChange={e => setArea(i, { [key]: num(e.target.value) })} />
                    </div>
                  ))}
                </div>
                <span className="small muted num area-sum">{sqft(a).toFixed(2)} {t('sq ft')}{a.rate > 0 && ` · ${money(Math.round(sqft(a) * a.rate))}`}</span>
              </div>
            ))}
            <button type="button" className="btn btn-ghost" style={{ alignSelf: 'flex-start' }} onClick={() => set({ areas: [...areas, { name: '', width: 0, height: 0, rate: areas[areas.length - 1]?.rate || 0 }] })}>
              <Plus size={18} /> {t('Add a front area')}
            </button>
            <strong>{t('Your costs, to see what the rate leaves you')}</strong>
          </div>
        )}
        {boardPrices.length > 0 && (
          <div className="stack" style={{ gap: 8 }}>
            <strong>{t('Price of one sheet')}</strong>
            <div className="quote-grid">
              {boardPrices.map(b => (
                <div key={b.key} className="field">
                  <label htmlFor={`q-sheet-${b.key}`}>{tf('{mm} mm board × {count}', { mm: b.thickness ?? '?', count: b.sheets })}</label>
                  <div className="input-row">
                    <span className="input-affix">₹</span>
                    <input
                      id={`q-sheet-${b.key}`} className="input num" type="number" inputMode="decimal" min={0}
                      value={typed(b)} placeholder={String(priceOf(b))}
                      onChange={e => setPrices(p => ({ ...p, [b.key]: e.target.value === '' ? '' : String(num(e.target.value)) }))}
                    />
                  </div>
                </div>
              ))}
            </div>
            {unpriced.length > 0 && (
              <p className="small" style={{ color: 'var(--warn)' }}>
                {tf('No price for the {list} board, so the main board price is used and your cost is probably too high.', { list: unpriced.map(b => `${b.thickness ?? '?'} mm`).join(', ') })}
              </p>
            )}
          </div>
        )}
        <div className="quote-grid">
          {amount('q-labour', 'Labour', 'labour')}
          {amount('q-hardware', 'Hardware', 'hardware')}
          {amount('q-other', 'Other costs', 'other')}
          {amount('q-tape', 'Tape price per metre', 'edge_band_rate')}
          {!byArea && <div className="field">
            <label htmlFor="q-margin">{t('Your margin')}</label>
            <div className="input-row">
              <input id="q-margin" className="input num" type="number" inputMode="decimal" min={0} max={500} value={quote.margin_percent || ''} onChange={e => set({ margin_percent: num(e.target.value) })} />
              <span className="input-affix">%</span>
            </div>
          </div>}
        </div>
        <div className="field">
          <label htmlFor="q-customer">{t('Customer name')}</label>
          <input id="q-customer" className="input" maxLength={120} value={quote.customer} onChange={e => set({ customer: e.target.value })} />
        </div>
        <div className="field">
          <label htmlFor="q-note">{t('Note on the quote')}</label>
          <input id="q-note" className="input" maxLength={500} placeholder={t('Example: Price valid for 15 days')} value={quote.note} onChange={e => set({ note: e.target.value })} />
        </div>

        <table className="cut quote-lines">
          <tbody>
            <tr><td>Material ({result.material_summary.sheet_count} sheets)</td><td className="num">{money(material)}</td></tr>
            {tape > 0 && <tr><td>Edge banding ({tapeM} m)</td><td className="num">{money(tape)}</td></tr>}
            {quote.labour > 0 && <tr><td>{t('Labour')}</td><td className="num">{money(quote.labour)}</td></tr>}
            {quote.hardware > 0 && <tr><td>{t('Hardware')}</td><td className="num">{money(quote.hardware)}</td></tr>}
            {quote.other > 0 && <tr><td>{t('Other')}</td><td className="num">{money(quote.other)}</td></tr>}
            {byArea && <tr><td>{t('Your costs')}</td><td className="num">{money(subtotal)}</td></tr>}
            {byArea && total > 0 && (
              <tr style={margin < 0 ? { color: 'var(--danger)' } : undefined}>
                <td>{margin < 0 ? t('Loss at this rate') : t('Left for you')}{subtotal > 0 && ` (${Math.round(margin / subtotal * 100)}%)`}</td>
                <td className="num">{money(margin)}</td>
              </tr>
            )}
            {!byArea && quote.margin_percent > 0 && <tr><td>Margin ({quote.margin_percent}%)</td><td className="num">{money(total - subtotal)}</td></tr>}
            <tr className="quote-total"><td><strong>{t('Quote total')}</strong></td><td className="num"><strong>{money(total)}</strong></td></tr>
          </tbody>
        </table>
        {frontSqft > 0 && subtotal > 0 && (
          <p className="small muted">
            {byArea
              ? tf('Your costs come to {cost} per sq ft of front.', { cost: money(subtotal / frontSqft) })
              : tf('This price is {price} per sq ft of front ({area} sq ft); your costs are {cost}.', { price: money(total / frontSqft), area: frontSqft.toFixed(1), cost: money(subtotal / frontSqft) })}
          </p>
        )}
        {byArea && (quote.labour === 0 || quote.hardware === 0) && (
          <p className="small" style={{ color: 'var(--warn)' }}>{t('Labour or hardware is still zero, so your real margin is smaller than shown.')}</p>
        )}

        <div className="row">
          <button type="button" className="btn btn-primary" style={{ flex: 1 }} disabled={busy || (byArea && !areasReady)} onClick={() => onSave(
            toSave(),
            pricesChanged ? Object.fromEntries(boardPrices.map(b => [b.key, typed(b) === '' ? null : Number(typed(b))])) : undefined,
          )}>
            {t('Save quote')} <ChevronRight size={18} />
          </button>
          {saved && <button type="button" className="btn btn-ghost" disabled={busy} onClick={() => { setQuote(EMPTY); onSave(null); }}>{t('Remove')}</button>}
        </div>
        {projectId !== undefined && onShareUrl && (
          <ClientLink projectId={projectId} url={shareUrl} onUrl={onShareUrl} hasQuote={!!totals} />
        )}

        {totals && projectId !== undefined && (
          <div className="stack" style={{ gap: 8, borderTop: '1px solid var(--border)', paddingTop: 12 }}>
            <strong>{t('PDF quote for your client')}</strong>
            <p className="small muted">{t('Carries your studio name, logo and terms. Your costs and margin are not shown.')}</p>
            {modelHasProblems && (
              <p className="small" style={{ color: 'var(--warn)' }}>{t('This 3D model has problems that affect the plan. Check it before you send a price.')}</p>
            )}
            <label className="grain-toggle">
              <input type="checkbox" checked={withParts} onChange={e => setWithParts(e.target.checked)} />
              {t('Include the parts list')}
            </label>
            {pdfError && <div className="notice notice-danger" role="alert">{pdfError}</div>}
            <button type="button" className="btn btn-primary" disabled={busy || pdfBusy} onClick={() => void makePdf()} style={{ alignSelf: 'flex-start' }}>
              {pdfBusy ? <><LoaderCircle size={18} className="spinner" /> {t('Working…')}</> : <><FileDown size={18} /> {t('Download PDF quote')}</>}
            </button>
          </div>
        )}
      </div>
    </details>
  );
}
