import { useEffect, useMemo, useState } from 'react';
import { ClipboardCopy, FileDown, LoaderCircle, Plus, ShoppingCart, X } from 'lucide-react';
import { t, tf } from '../i18n';
import { tidyName } from '../format';
import { downloadOrderCsv, friendlyError, getOrder, saveOrder } from '../api';
import type { HardwareLine, LaminateChoice, MaterialOrder, OrderSettings, ProcessResult } from '../types';

const LAMINATE: { value: LaminateChoice; label: string }[] = [
  { value: '', label: 'No laminate' },
  { value: 'A', label: 'Main, 1 side' },
  { value: 'AA', label: 'Main, 2 sides' },
  { value: 'AB', label: 'Main + inner' },
  { value: 'B', label: 'Inner, 1 side' },
  { value: 'BB', label: 'Inner, 2 sides' },
];

/** The fixed choices, one and two sides of each extra laminate of a whole home, and any mix already in use. */
function laminateOptions(names: Record<string, string>, laminate: Record<string, string>) {
  const inUse = [...new Set(Object.values(laminate))];
  const extra = [...new Set([...Object.keys(names).filter(k => /^laminate:[C-Z]$/.test(k)).map(k => k.slice(-1)), ...inUse.join('')])]
    .filter(k => k > 'B').sort();
  const called = (k: string) => names[`laminate:${k}`] || (k === 'A' ? t('Main laminate') : k === 'B' ? t('Inner laminate') : `${t('Laminate')} ${k}`);
  const options = [
    ...LAMINATE.map(c => ({ value: c.value, label: t(c.label) })),
    ...extra.flatMap(k => [
      { value: k, label: tf('{name}, 1 side', { name: called(k) }) },
      { value: k + k, label: tf('{name}, 2 sides', { name: called(k) }) },
    ]),
  ];
  const mixes = inUse.filter(c => !options.some(o => o.value === c)).map(c => ({ value: c, label: [...c].map(called).join(' + ') }));
  return [...options, ...mixes];
}

interface Props {
  projectId: number;
  projectName: string;
  /** A new result means a new plan, so the order is read again. */
  result: ProcessResult;
  onSaved: () => void;
}

type Draft = Omit<OrderSettings, 'hardware'> & { hardware: HardwareLine[] };

const toDraft = (order: MaterialOrder): Draft => ({ ...order.settings, hardware: order.hardware });

export function OrderCard({ projectId, projectName, result, onSaved }: Props) {
  const [order, setOrder] = useState<MaterialOrder | null>(null);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [busy, setBusy] = useState(false);
  const [copied, setCopied] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let live = true;
    getOrder(projectId)
      .then(o => { if (live) { setOrder(o); setDraft(toDraft(o)); setError(null); } })
      .catch(err => { if (live) setError(friendlyError(err, t('Could not load the order list.'))); });
    return () => { live = false; };
  }, [projectId, result]);

  const parts = useMemo(() => result.cutlist.map(item => ({
    key: item.id,
    ids: item.board_ids || [],
    label: [...new Set((item.labels || []).map(tidyName))].join(', ') || item.id,
    size: `${Math.round(item.finished_length || item.length)} × ${Math.round(item.finished_width || item.width)} × ${item.thickness.toFixed(0)}`,
    quantity: item.quantity,
  })), [result.cutlist]);

  const dirty = !!order && !!draft && JSON.stringify(draft) !== JSON.stringify(toDraft(order));
  const patch = (p: Partial<Draft>) => { setCopied(false); setDraft(d => (d ? { ...d, ...p } : d)); };

  const setLaminate = (ids: string[], choice: string) => {
    if (!draft) return;
    const laminate = { ...draft.laminate };
    ids.forEach(id => { if (choice) laminate[id] = choice; else delete laminate[id]; });
    patch({ laminate });
  };
  const setHardware = (index: number, p: Partial<HardwareLine>) =>
    patch({ hardware: (draft?.hardware || []).map((h, i) => (i === index ? { ...h, ...p } : h)) });
  const setKeyed = (field: 'names' | 'spare', key: string, value: string | number) => {
    if (!draft) return;
    const next: Record<string, string | number> = { ...draft[field] };
    if (value) next[key] = value; else delete next[key];
    patch({ [field]: next } as Partial<Draft>);
  };

  const run = async (work: () => Promise<void>, fallback: string) => {
    setBusy(true); setError(null);
    try { await work(); } catch (err) { setError(friendlyError(err, fallback)); } finally { setBusy(false); }
  };
  const save = () => run(async () => {
    if (!draft || !order) return;
    // Suggested hardware stays a suggestion until the user changes it.
    const untouched = order.hardware_is_suggested && JSON.stringify(draft.hardware) === JSON.stringify(order.hardware);
    const saved = await saveOrder(projectId, { ...draft, hardware: untouched ? null : draft.hardware });
    setOrder(saved); setDraft(toDraft(saved)); onSaved();
  }, t('Could not save the order list.'));
  const copy = () => run(async () => {
    if (!order) return;
    await navigator.clipboard.writeText(order.text);
    setCopied(true);
  }, t('Could not copy. Download the list instead.'));

  const options = draft ? laminateOptions(draft.names, draft.laminate) : [];
  const sheets = order ? [...order.boards, ...order.laminates] : [];
  const boardCount = order ? order.boards.reduce((n, b) => n + b.quantity, 0) : 0;

  return (
    <details className="more card">
      <summary><ShoppingCart size={18} /> {t('Material order list')}{order ? ` · ${tf('{count} board sheets', { count: boardCount })}` : ''}</summary>
      <div className="stack" style={{ marginTop: 8 }}>
        <p className="small muted">{t('What to buy for this plan. No prices are included, so you can send it to a dealer as it is.')}</p>
        {error && <div className="notice notice-danger" role="alert">{error}</div>}
        {order?.warnings.map(w => <div key={w} className="notice notice-warn" role="status">{w}</div>)}

        {order && draft && (
          <>
            <strong>{t('Sheets')}</strong>
            <div className="band-list">
              {sheets.map(row => (
                <div key={row.key} className="order-row">
                  <div className="field">
                    <label htmlFor={`name-${row.key}`}>{t(row.default_name)}</label>
                    <input
                      id={`name-${row.key}`} className="input" maxLength={80} value={draft.names[row.key] || ''}
                      placeholder={t('Brand or grade')} onChange={e => setKeyed('names', row.key, e.target.value)}
                    />
                    <span className="small muted num">{row.size}</span>
                    {!!row.from_offcuts && <span className="small muted">{tf('{count} more from your saved offcuts', { count: row.from_offcuts })}</span>}
                  </div>
                  <div className="field">
                    <label htmlFor={`spare-${row.key}`}>{t('Spare')}</label>
                    <input
                      id={`spare-${row.key}`} className="input num" type="number" inputMode="numeric" min={0} max={100} step={1}
                      value={draft.spare[row.key] || ''} placeholder="0"
                      onChange={e => setKeyed('spare', row.key, Math.min(100, Math.max(0, Math.floor(Number(e.target.value) || 0))))}
                    />
                  </div>
                  <strong className="num order-qty">{row.planned + (draft.spare[row.key] || 0)}</strong>
                </div>
              ))}
            </div>
            <p className="small muted">{t('Board sheets come from the cutting plan, so its waste is already counted.')}</p>

            {order.tape.length > 0 && (
              <>
                <strong>{t('Edge tape')}</strong>
                {order.tape.map(row => (
                  <p key={`${row.board_thickness}-${row.thickness}`} className="small num">
                    {tf('{metres} m of {tape} mm tape for {board} mm board', { metres: row.quantity, tape: row.thickness, board: row.board_thickness })}
                    <span className="muted"> ({tf('{metres} m plus 10%', { metres: row.planned_m })})</span>
                  </p>
                ))}
              </>
            )}

            <details className="more">
              <summary>{t('Choose laminate for each part')}</summary>
              <div className="stack" style={{ marginTop: 8 }}>
                <p className="small muted">{t('Skip this if you buy boards that are already laminated. Laminate is counted 5 mm bigger on every edge, for trimming, on 8 × 4 ft sheets.')}</p>
                <div className="field">
                  <label htmlFor="laminate-all">{t('Set all parts')}</label>
                  <select id="laminate-all" className="input" value="-" onChange={e => setLaminate(parts.flatMap(p => p.ids), e.target.value)}>
                    <option value="-" disabled>{t('Choose…')}</option>
                    {options.map(c => <option key={c.value} value={c.value}>{c.label}</option>)}
                  </select>
                </div>
                <div className="band-list">
                  {parts.map(p => (
                    <div key={p.key} className="band-row">
                      <span><strong>{p.quantity} × {p.label}</strong> <span className="small muted num">{p.size}</span></span>
                      <select className="input" value={draft.laminate[p.ids[0]] || ''} aria-label={`${t('Laminate')}: ${p.label}`} onChange={e => setLaminate(p.ids, e.target.value)}>
                        {options.map(c => <option key={c.value} value={c.value}>{c.label}</option>)}
                      </select>
                    </div>
                  ))}
                </div>
              </div>
            </details>

            <strong>{t('Hardware')}</strong>
            {order.hardware_is_suggested && <p className="small muted">{t('Suggested from the part names. Check the numbers before you order.')}</p>}
            <div className="band-list">
              {draft.hardware.map((line, i) => (
                <div key={i} className="hardware-row">
                  <input className="input" maxLength={80} aria-label={t('Item')} placeholder={t('Item')} value={line.item} onChange={e => setHardware(i, { item: e.target.value })} />
                  <input className="input" maxLength={80} aria-label={t('Brand or size')} placeholder={t('Brand or size')} value={line.detail} onChange={e => setHardware(i, { detail: e.target.value })} />
                  <input
                    className="input num" type="number" inputMode="numeric" min={0} step={1} aria-label={t('Quantity')} value={line.quantity || ''} placeholder="0"
                    onChange={e => setHardware(i, { quantity: Math.max(0, Math.floor(Number(e.target.value) || 0)) })}
                  />
                  <button type="button" className="btn btn-ghost" aria-label={`${t('Remove')} ${line.item}`} onClick={() => patch({ hardware: draft.hardware.filter((_, n) => n !== i) })}><X size={18} /></button>
                </div>
              ))}
            </div>
            <div className="row">
              <button type="button" className="btn btn-ghost" onClick={() => patch({ hardware: [...draft.hardware, { item: '', detail: '', quantity: 1 }] })}>
                <Plus size={18} /> {t('Add hardware')}
              </button>
              {!order.hardware_is_suggested && order.suggested_hardware.length > 0 && (
                <button type="button" className="btn btn-ghost" onClick={() => patch({ hardware: order.suggested_hardware })}>{t('Use the suggested numbers')}</button>
              )}
            </div>

            {dirty ? (
              <button type="button" className="btn btn-primary btn-block" disabled={busy} onClick={() => void save()}>
                {busy ? <><LoaderCircle size={18} className="spinner" /> {t('Working…')}</> : t('Update the order list')}
              </button>
            ) : (
              <div className="row">
                <button type="button" className="btn btn-primary" disabled={busy} onClick={() => void copy()}>
                  <ClipboardCopy size={18} /> {copied ? t('Copied') : t('Copy as a message')}
                </button>
                <button type="button" className="btn" disabled={busy} onClick={() => void run(() => downloadOrderCsv(projectId, projectName), t('Could not download the list.'))}>
                  <FileDown size={18} /> {t('Download for Excel (CSV)')}
                </button>
              </div>
            )}
          </>
        )}
      </div>
    </details>
  );
}
