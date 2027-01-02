import { useEffect, useRef, useState } from 'react';
import { ClipboardCopy, LoaderCircle, Plus, ShoppingCart, X } from 'lucide-react';
import { t, tf } from '../i18n';
import {
  addJobPayment, addPurchase, cancelPurchase, deletePurchase, editPurchase, friendlyError, getClientJob, getPurchases, placePurchase, setPurchaseReceived,
} from '../api';
import type { ClientJob, PurchaseDraft, PurchaseOrder, Purchases } from '../types';
import { EntryForm } from './MoneyPanel';

const money = (v: number) => new Intl.NumberFormat('en-IN', {
  style: 'currency', currency: 'INR', minimumFractionDigits: Number.isInteger(v) ? 0 : 2, maximumFractionDigits: 2,
}).format(v);
const amount = (n: number, unit: string) => `${n} ${t(n === 1 && unit === 'sheets' ? 'sheet' : unit)}`;
const num = (v: string) => { const n = parseFloat(v); return Number.isFinite(n) && n >= 0 ? n : 0; };

const STATE: Record<PurchaseOrder['state'], { label: string; tone: string }> = {
  draft: { label: 'Draft, not ordered', tone: 'muted' }, ordered: { label: 'Ordered', tone: 'warn' }, part: { label: 'Partly delivered', tone: 'warn' },
  received: { label: 'All delivered', tone: 'ok' }, cancelled: { label: 'Cancelled', tone: 'muted' },
};

/** What the job needs to buy, the orders placed with vendors, what came and what is owed. */
export function PurchasesPanel({ job, onJob }: { job: ClientJob; onJob: (job: ClientJob) => void }) {
  const [data, setData] = useState<Purchases | null>(null);
  const [ticked, setTicked] = useState<Set<string>>(new Set());
  const [form, setForm] = useState<{ id: number | null; draft: PurchaseDraft } | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  /** Orders change what is owed, so the job's own figures are read again after every change. */
  const run = async (work: () => Promise<Purchases>) => {
    setBusy(true); setError(null);
    try { setData(await work()); onJob(await getClientJob(job.id)); return true; }
    catch (err) { setError(friendlyError(err, t('That did not work. Try again.'))); return false; }
    finally { setBusy(false); }
  };
  const load = async () => {
    setBusy(true); setError(null);
    try { setData(await getPurchases(job.id)); }
    catch (err) { setError(friendlyError(err, t('Could not load the purchases.'))); }
    finally { setBusy(false); }
  };

  // Payments and rooms are changed elsewhere on the page, and both change what is shown here.
  const outside = JSON.stringify([job.data.rooms, job.money.entries.map(e => e.id)]);
  const seen = useRef(outside);
  useEffect(() => {
    if (seen.current === outside) return;
    seen.current = outside;
    if (!data) return;
    let live = true;
    getPurchases(job.id).then(d => { if (live) setData(d); }).catch(() => { /* opening the section again reads it */ });
    return () => { live = false; };
  }, [outside, data, job.id]);

  const left = data?.need.filter(r => r.left > 0) ?? [];
  const chosen = left.filter(r => ticked.has(r.key));
  const start = () => setForm({
    id: null,
    draft: {
      vendor: '', phone: '', note: '', expected: '', extra: 0,
      lines: chosen.length
        ? chosen.map(r => ({ group: r.group, item: r.item, detail: r.detail, unit: r.unit, quantity: r.left, rate: r.rate ?? 0 }))
        : [{ group: 'Other', item: '', detail: '', unit: 'nos', quantity: 0, rate: 0 }],
    },
  });

  return (
    // Read each time it is opened: the plans may have changed since.
    <details className="more card" onToggle={e => { if (e.currentTarget.open) void load(); }}>
      <summary><ShoppingCart size={18} /> {t('Purchases')}{job.money.profit.owed > 0 ? ` · ${tf('{amount} owed to vendors', { amount: money(job.money.profit.owed) })}` : ''}</summary>
      <div className="stack" style={{ marginTop: 8 }}>
        {error && <div className="notice notice-danger" role="alert">{error}</div>}
        {!data && busy && <LoaderCircle size={24} className="spinner" />}
        {data && (
          <>
            <strong>{t('What this job needs')}</strong>
            {data.notes.map(n => <p key={n} className="small muted">{n}</p>)}
            {data.need.length === 0 && <p className="small muted">{t('Add carpentry to a room and its material shows here. You can still order anything by hand.')}</p>}
            {data.need.length > 0 && (
              <div>
                {data.need.map(r => (
                  <label key={r.key} className="need-row">
                    <input
                      type="checkbox" disabled={r.left === 0} checked={r.left > 0 && ticked.has(r.key)}
                      onChange={e => setTicked(s => { const next = new Set(s); if (e.target.checked) next.add(r.key); else next.delete(r.key); return next; })}
                    />
                    <span>
                      <strong>{r.item}</strong>{r.detail && <span className="small muted"> {r.detail}</span>}
                      {r.unsure && <span className="small" style={{ color: 'var(--warn)' }}> · {t('suggested, check it')}</span>}
                    </span>
                    <span className="num small">
                      {amount(r.quantity, r.unit)}
                      {r.left === 0
                        ? <strong className="tone-ok"> · {r.over > 0 ? tf('{n} extra', { n: r.over }) : t('in orders')}</strong>
                        : r.ordered > 0 && <strong className="tone-warn"> · {tf('{n} left', { n: r.left })}</strong>}
                    </span>
                  </label>
                ))}
              </div>
            )}
            {data.unmatched.length > 0 && (
              <div className="notice notice-warn" role="status">
                {tf('In your orders, but the plan does not ask for it now: {list}. A name, size or design may have changed.', { list: data.unmatched.join('; ') })}
              </div>
            )}
            {!form && (
              <div className="row">
                {left.length > 0 && (
                  <button type="button" className="btn btn-ghost" onClick={() => setTicked(new Set(chosen.length === left.length ? [] : left.map(r => r.key)))}>
                    {t(chosen.length === left.length ? 'Tick none' : 'Tick all')}
                  </button>
                )}
                <button type="button" className="btn btn-primary" onClick={start}>
                  <Plus size={18} /> {chosen.length ? tf('Order {count} ticked', { count: chosen.length }) : t('Order something else')}
                </button>
              </div>
            )}
            {form && (
              <OrderForm
                key={form.id ?? 'new'} initial={form.draft} editing={form.id !== null} vendors={data.vendors} busy={busy} onCancel={() => setForm(null)}
                onSave={async draft => {
                  const ok = await run(() => (form.id === null ? addPurchase(job.id, draft) : editPurchase(job.id, form.id, draft)));
                  if (ok) { setForm(null); setTicked(new Set()); }
                }}
              />
            )}

            {data.orders.length > 0 && <strong>{t('Orders')}</strong>}
            {data.orders.map(order => (
              <OrderCard
                // A saved delivery starts the boxes again from what is stored.
                key={`${order.id}-${order.lines.map(l => l.received).join()}`} order={order} busy={busy}
                onEdit={() => setForm({ id: order.id, draft: order })}
                onPlace={() => run(() => placePurchase(job.id, order.id))}
                onCancel={() => run(() => cancelPurchase(job.id, order.id))}
                onDelete={() => run(() => deletePurchase(job.id, order.id))}
                onReceived={amounts => run(() => setPurchaseReceived(job.id, order.id, amounts))}
                onPay={entry => run(async () => { await addJobPayment(job.id, { ...entry, purchase_id: order.id }); return getPurchases(job.id); })}
              />
            ))}
          </>
        )}
      </div>
    </details>
  );
}

function OrderForm({ initial, editing, vendors, busy, onSave, onCancel }: {
  initial: PurchaseDraft; editing: boolean; vendors: Purchases['vendors']; busy: boolean; onSave: (draft: PurchaseDraft) => Promise<void>; onCancel: () => void;
}) {
  const [draft, setDraft] = useState<PurchaseDraft>({
    vendor: initial.vendor, phone: initial.phone, note: initial.note, expected: initial.expected, extra: initial.extra,
    lines: initial.lines.map(({ group, item, detail, unit, quantity, rate }) => ({ group, item, detail, unit, quantity, rate })),
  });
  const set = (patch: Partial<PurchaseDraft>) => setDraft(d => ({ ...d, ...patch }));
  const setLine = (i: number, patch: Partial<PurchaseDraft['lines'][number]>) => set({ lines: draft.lines.map((l, n) => (n === i ? { ...l, ...patch } : l)) });
  const total = draft.lines.reduce((sum, l) => sum + l.quantity * l.rate, 0) + draft.extra;
  return (
    <form className="version-row" onSubmit={e => { e.preventDefault(); void onSave(draft); }}>
      <div className="quote-grid">
        <div className="field">
          <label htmlFor="po-vendor">{t('Buying from')}</label>
          <input
            id="po-vendor" className="input" list="po-vendors" maxLength={120} required value={draft.vendor}
            onChange={e => {
              const known = vendors.find(v => v.name === e.target.value);
              set({ vendor: e.target.value, ...(known && !draft.phone ? { phone: known.phone } : {}) });
            }}
          />
          <datalist id="po-vendors">{vendors.map(v => <option key={v.name} value={v.name} />)}</datalist>
        </div>
        <div className="field"><label htmlFor="po-phone">{t('Phone')}</label><input id="po-phone" className="input" type="tel" maxLength={40} value={draft.phone} onChange={e => set({ phone: e.target.value })} /></div>
        <div className="field"><label htmlFor="po-date">{t('Needed by')}</label><input id="po-date" className="input" type="date" value={draft.expected} onChange={e => set({ expected: e.target.value })} /></div>
      </div>
      {draft.lines.map((line, i) => (
        <div key={i} className="job-line">
          {line.group === 'Other'
            ? <input className="input" aria-label={t('What to buy')} placeholder={t('Example: Fevicol 50 kg')} maxLength={120} value={line.item} onChange={e => setLine(i, { item: e.target.value })} />
            : <span className="job-line-name"><span><strong>{line.item}</strong> <span className="small muted">{line.detail}</span></span></span>}
          <button type="button" className="btn btn-ghost" aria-label={`${t('Remove')} ${line.item || i + 1}`} onClick={() => set({ lines: draft.lines.filter((_, n) => n !== i) })}><X size={18} /></button>
          <div className="job-line-fields">
            <div className="field"><label className="small">{line.group === 'Other' ? t('Quantity') : `${t('Quantity')} (${t(line.unit)})`}
              <input className="input num" type="number" inputMode="decimal" min={0} step="any" value={line.quantity || ''} onChange={e => setLine(i, { quantity: num(e.target.value) })} /></label></div>
            {line.group === 'Other' && (
              <div className="field"><label className="small">{t('Unit')}<input className="input" maxLength={12} value={line.unit} onChange={e => setLine(i, { unit: e.target.value })} /></label></div>
            )}
            <div className="field"><label className="small">{t('Rate each, if agreed')}
              <input className="input num" type="number" inputMode="decimal" min={0} step="any" value={line.rate || ''} onChange={e => setLine(i, { rate: num(e.target.value) })} /></label></div>
          </div>
        </div>
      ))}
      <button type="button" className="btn btn-ghost" style={{ justifySelf: 'start' }} onClick={() => set({ lines: [...draft.lines, { group: 'Other', item: '', detail: '', unit: 'nos', quantity: 0, rate: 0 }] })}><Plus size={18} /> {t('Add another item')}</button>
      <div className="quote-grid">
        <div className="field"><label htmlFor="po-extra">{t('Tax and transport (₹)')}</label><input id="po-extra" className="input num" type="number" inputMode="decimal" min={0} step="any" value={draft.extra || ''} onChange={e => set({ extra: num(e.target.value) })} /></div>
        <div className="field"><label htmlFor="po-note">{t('Note (optional)')}</label><input id="po-note" className="input" maxLength={300} value={draft.note} placeholder={t('Example: Call before delivery')} onChange={e => set({ note: e.target.value })} /></div>
      </div>
      <strong className="num">{tf('Order total: {amount}', { amount: money(Math.round(total * 100) / 100) })}</strong>
      <div className="row">
        <button type="submit" className="btn btn-primary" disabled={busy}>{t(editing ? 'Save the changes' : 'Save as a draft')}</button>
        <button type="button" className="btn btn-ghost" onClick={onCancel}>{t('Cancel')}</button>
      </div>
    </form>
  );
}

function OrderCard({ order, busy, onEdit, onPlace, onCancel, onDelete, onReceived, onPay }: {
  order: PurchaseOrder; busy: boolean; onEdit: () => void; onPlace: () => Promise<boolean>; onCancel: () => Promise<boolean>; onDelete: () => Promise<boolean>;
  onReceived: (amounts: number[]) => Promise<boolean>; onPay: (entry: Parameters<typeof addJobPayment>[1]) => Promise<boolean>;
}) {
  const [received, setReceived] = useState(order.lines.map(l => l.received));
  const [paying, setPaying] = useState(false);
  const [note, setNote] = useState<string | null>(null);
  const placed = order.status === 'ordered';
  const changed = received.some((r, i) => r !== order.lines[i].received);
  const state = STATE[order.state];
  const copy = async () => {
    try { await navigator.clipboard.writeText(order.message); setNote(t('Copied. Paste it to your vendor.')); }
    catch { setNote(order.message); }
  };
  return (
    <div className="version-row">
      <div className="row" style={{ justifyContent: 'space-between' }}>
        <span><strong>{order.vendor}</strong> <span className="small muted">{order.name}</span></span>
        <strong className={`small tone-${state.tone}`}>{t(state.label)}</strong>
      </div>
      {order.lines.map((line, i) => (
        <div key={i} className="deliver-row">
          <span>{line.item}{line.detail && <span className="small muted"> {line.detail}</span>}</span>
          {placed ? (
            <label className="small deliver-box">
              <input
                className="input num" type="number" inputMode="decimal" min={0} step="any" aria-label={tf('{item}: how much came', { item: line.item })} value={received[i] || ''} placeholder="0"
                onChange={e => setReceived(all => all.map((r, n) => (n === i ? num(e.target.value) : r)))}
              />
              <span className={received[i] > line.quantity ? 'tone-warn' : ''}>{tf('of {n}', { n: line.quantity })} {t(line.unit)}</span>
            </label>
          ) : <span className="num small">{order.status === 'cancelled' ? tf('{came} of {n} came', { came: line.received, n: line.quantity }) : amount(line.quantity, line.unit)}</span>}
        </div>
      ))}
      <p className="small num">
        {tf('Order {value}', { value: money(order.value) })}
        {order.paid > 0 && ` · ${tf('paid {amount}', { amount: money(order.paid) })}`}
        {order.owed > 0 && <strong className="tone-warn"> · {tf('owed {amount}', { amount: money(order.owed) })}</strong>}
        {order.overpaid > 0 && <strong className="tone-danger"> · {tf('paid {amount} too much', { amount: money(order.overpaid) })}</strong>}
      </p>
      {order.value === 0 && order.status !== 'cancelled' && <p className="small muted">{t('No rates yet, so this order is not in your costs.')}</p>}
      {note && <p className="small" role="status" style={{ whiteSpace: 'pre-line' }}>{note}</p>}
      <div className="row">
        {order.status !== 'cancelled' && <button type="button" className="btn" onClick={() => void copy()}><ClipboardCopy size={16} /> {t('Copy the order')}</button>}
        {order.status === 'draft' && (
          <>
            <button type="button" className="btn btn-primary" disabled={busy} onClick={() => { if (window.confirm(tf('Mark this order as placed with {vendor}? Its items and rates are fixed after that. Boardline does not send it for you.', { vendor: order.vendor }))) void onPlace(); }}>{t('I have ordered this')}</button>
            <button type="button" className="linklike" disabled={busy} onClick={onEdit}>{t('Edit')}</button>
            <button type="button" className="linklike" disabled={busy} onClick={() => { if (window.confirm(t('Delete this draft?'))) void onDelete(); }}>{t('Delete')}</button>
          </>
        )}
        {placed && changed && <button type="button" className="btn btn-primary" disabled={busy} onClick={() => void onReceived(received)}>{t('Save the delivery')}</button>}
        {placed && !changed && order.state !== 'received' && <button type="button" className="btn" disabled={busy} onClick={() => void onReceived(order.lines.map(l => Math.max(l.quantity, l.received)))}>{t('Everything came')}</button>}
        {order.status !== 'draft' && order.owed > 0 && <button type="button" className="btn" aria-pressed={paying} onClick={() => setPaying(p => !p)}>{t('Record a payment')}</button>}
        {placed && order.state !== 'received' && (
          <button type="button" className="linklike" disabled={busy} onClick={() => { if (window.confirm(t('Cancel what has not come? What already came stays counted and still has to be paid for.'))) void onCancel(); }}>{t('Cancel the rest')}</button>
        )}
      </div>
      {paying && <EntryForm direction="out" suggested={order.owed} fixedParty={order.vendor} busy={busy} onAdd={async entry => { if (await onPay(entry)) setPaying(false); }} />}
    </div>
  );
}
