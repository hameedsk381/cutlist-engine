import { useState } from 'react';
import { Plus, X } from 'lucide-react';
import { t, tf } from '../i18n';
import { addJobPayment, deleteJobPayment, friendlyError, setReachedStages } from '../api';
import type { ClientJob, PaymentEntry, PaymentStage } from '../types';

const money = (v: number) => new Intl.NumberFormat('en-IN', {
  style: 'currency', currency: 'INR', minimumFractionDigits: Number.isInteger(v) ? 0 : 2, maximumFractionDigits: 2,
}).format(v);
const today = () => { const d = new Date(); return new Date(d.getTime() - d.getTimezoneOffset() * 60_000).toISOString().slice(0, 10); };
const niceDate = (iso: string) => new Date(`${iso}T00:00:00`).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' });

const METHODS: { value: PaymentEntry['method']; label: string }[] = [
  { value: 'upi', label: 'UPI' }, { value: 'bank', label: 'Bank transfer' }, { value: 'cash', label: 'Cash' },
  { value: 'cheque', label: 'Cheque' }, { value: 'other', label: 'Other' },
];
const STATE: Record<string, { label: string; tone: string }> = {
  paid: { label: 'Paid', tone: 'ok' }, due: { label: 'Due now', tone: 'warn' }, part: { label: 'Part paid', tone: 'muted' }, later: { label: 'Later', tone: 'muted' },
};

/** The payment stages the client agrees to with the quote. */
export function StagesEditor({ stages, onChange }: { stages: PaymentStage[]; onChange: (stages: PaymentStage[]) => void }) {
  const total = Math.round(stages.reduce((sum, s) => sum + s.percent, 0) * 100) / 100;
  const set = (i: number, patch: Partial<PaymentStage>) => onChange(stages.map((s, n) => (n === i ? { ...s, ...patch } : s)));
  return (
    <div className="stack" style={{ gap: 8 }}>
      <strong>{t('Payment stages')}</strong>
      <p className="small muted">{t('When your client pays, as shares of the total with tax. They see and approve these with the quote.')}</p>
      {stages.map((s, i) => (
        <div key={i} className="stage-row">
          <input className="input" aria-label={t('Name of the stage')} placeholder={t('Example: Advance')} maxLength={80} value={s.label} onChange={e => set(i, { label: e.target.value })} />
          <div className="input-row">
            <input className="input num" type="number" inputMode="decimal" min={0} max={100} step="any" aria-label={`${t('Percent')}: ${s.label || i + 1}`} value={s.percent || ''} onChange={e => set(i, { percent: Math.max(0, parseFloat(e.target.value) || 0) })} />
            <span className="input-affix">%</span>
          </div>
          <button type="button" className="btn btn-ghost" aria-label={`${t('Remove')} ${s.label || i + 1}`} onClick={() => onChange(stages.filter((_, n) => n !== i))}><X size={18} /></button>
        </div>
      ))}
      {stages.length > 0 && total !== 100 && (
        <p className="small" style={{ color: 'var(--warn)' }}>{tf('These add up to {total}%. Make them 100% before you save.', { total })}</p>
      )}
      <div className="row">
        <button type="button" className="btn btn-ghost" onClick={() => onChange([...stages, { label: '', percent: Math.max(0, Math.round((100 - total) * 100) / 100) }])}><Plus size={18} /> {t('Add a stage')}</button>
        {stages.length === 0 && (
          <button type="button" className="btn btn-ghost" onClick={() => onChange([{ label: t('Advance'), percent: 50 }, { label: t('When carpentry reaches the site'), percent: 40 }, { label: t('At handover'), percent: 10 }])}>
            {t('Start with 50 / 40 / 10')}
          </button>
        )}
      </div>
    </div>
  );
}

/** What was agreed, received, spent and is due, with a simple record of money in and out. */
export function MoneyPanel({ job, onJob }: { job: ClientJob; onJob: (job: ClientJob) => void }) {
  const [adding, setAdding] = useState<PaymentEntry['direction'] | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const { money: m } = job;
  const { profit } = m;

  const run = async (work: () => Promise<ClientJob>) => {
    setBusy(true); setError(null);
    try { onJob(await work()); return true; }
    catch (err) { setError(friendlyError(err, t('That did not work. Try again.'))); return false; }
    finally { setBusy(false); }
  };
  const reach = (label: string, on: boolean) => {
    const now = m.stages.filter(s => s.reached).map(s => s.label);
    void run(() => setReachedStages(job.id, on ? [...now, label] : now.filter(l => l !== label)));
  };

  return (
    <section className="card stack">
      <h2>{t('Payments')}</h2>
      {error && <div className="notice notice-danger" role="alert">{error}</div>}
      {m.agreed === null
        ? <p className="small muted">{t('Once your client approves a version, what they owe at each stage shows here. You can record payments before that too.')}</p>
        : (
          <>
            <div className="money-tiles">
              <div><span className="small muted">{t('Agreed, with tax')}</span><strong className="num">{money(m.agreed)}</strong></div>
              <div><span className="small muted">{t('Received')}</span><strong className="num">{money(m.received)}</strong></div>
              <div className={m.due > 0 ? 'tone-warn' : ''}><span className="small muted">{t('Due now')}</span><strong className="num">{money(m.due)}</strong></div>
              <div><span className="small muted">{t('Still to come')}</span><strong className="num">{money(m.balance ?? 0)}</strong></div>
            </div>
            {m.extra > 0 && <div className="notice notice-warn" role="status">{tf('Your client has paid {amount} more than was agreed.', { amount: money(m.extra) })}</div>}
            <p className="small muted">{t('Tick a stage when the work reaches it. Its money is then due, and your client sees that on their link.')}</p>
            <div>
              {m.stages.map(s => (
                <label key={s.label} className="stage-check">
                  <input type="checkbox" checked={s.reached} disabled={busy} onChange={e => reach(s.label, e.target.checked)} />
                  <span>{s.label}{s.paid > 0 && s.state !== 'paid' && <span className="small muted"> · {tf('{amount} received', { amount: money(s.paid) })}</span>}</span>
                  <span className="num">{money(s.amount)}</span>
                  <strong className={`small tone-${STATE[s.state].tone}`}>{t(STATE[s.state].label)}</strong>
                </label>
              ))}
            </div>
          </>
        )}

      <div className="row">
        <button type="button" className="btn" aria-pressed={adding === 'in'} onClick={() => setAdding(adding === 'in' ? null : 'in')}><Plus size={18} /> {t('Money received')}</button>
        <button type="button" className="btn" aria-pressed={adding === 'out'} onClick={() => setAdding(adding === 'out' ? null : 'out')}><Plus size={18} /> {t('Money spent')}</button>
      </div>
      {adding && (
        <EntryForm
          key={adding} direction={adding} busy={busy} suggested={adding === 'in' ? m.due : 0}
          onAdd={async entry => { if (await run(() => addJobPayment(job.id, entry))) setAdding(null); }}
        />
      )}

      {m.entries.length > 0 && (
        <div>
          {m.entries.map(entry => (
            <div key={entry.id} className="entry-row">
              <span>
                <strong>{entry.direction === 'in' ? entry.party || t('From the client') : entry.party}</strong>
                <span className="small muted"> · {niceDate(entry.date)} · {t(METHODS.find(x => x.value === entry.method)?.label ?? 'Other')}{entry.note && ` · ${entry.note}`}</span>
              </span>
              <span className={`num tone-${entry.direction === 'in' ? 'ok' : 'danger'}`}>{entry.direction === 'in' ? '+' : '−'}{money(entry.amount)}</span>
              <button
                type="button" className="btn btn-ghost" disabled={busy} aria-label={`${t('Remove')} ${money(entry.amount)}`}
                onClick={() => { if (window.confirm(tf('Remove this record of {amount}? Do this only if it was typed by mistake.', { amount: money(entry.amount) }))) void run(() => deleteJobPayment(job.id, entry.id)); }}
              ><X size={16} /></button>
            </div>
          ))}
        </div>
      )}

      <div className="stack" style={{ gap: 4, borderTop: '1px solid var(--border)', paddingTop: 12 }}>
        <strong>{t('What you keep')}</strong>
        <p className="small muted">{t('Only you see this. Your client never does.')}</p>
        <table className="cut quote-lines"><tbody>
          {profit.before_tax !== null && <tr><td>{t('Agreed price before tax')}</td><td className="num">{money(profit.before_tax)}</td></tr>}
          <tr><td>{t('Your planned cost')}</td><td className="num">{money(profit.planned_cost)}</td></tr>
          <tr><td>{t('Spent so far')}</td><td className="num">{money(profit.spent)}</td></tr>
          {profit.owed > 0 && <tr><td>{t('Ordered and still to pay')}</td><td className="num">{money(profit.owed)}</td></tr>}
          <tr><td>{t('Cash in hand from this job')}</td><td className="num">{money(profit.in_hand)}</td></tr>
          {profit.expected !== null && (
            <tr className="quote-total" style={profit.expected < 0 ? { color: 'var(--destructive)' } : undefined}>
              <td><strong>{t(profit.expected < 0 ? 'Loss at this point' : 'Profit you can expect')}</strong></td><td className="num"><strong>{money(profit.expected)}</strong></td>
            </tr>
          )}
        </tbody></table>
        {profit.over_plan > 0 && <p className="small" style={{ color: 'var(--destructive)' }}>{tf('You have spent or ordered {amount} more than you planned.', { amount: money(profit.over_plan) })}</p>}
        {job.priced.uncosted > 0 && <p className="small" style={{ color: 'var(--warn)' }}>{tf('Lines with no planned cost: {count}. Expect to keep less than this.', { count: job.priced.uncosted })}</p>}
        {!!profit.tax && <p className="small muted">{tf('{amount} of the agreed price is tax, which is not yours to keep. Record spending as you paid it, with its tax.', { amount: money(profit.tax) })}</p>}
      </div>
    </section>
  );
}

/** One payment in or out. `fixedParty` is a vendor already known from their order. */
export function EntryForm({ direction, suggested, busy, onAdd, fixedParty }: {
  direction: PaymentEntry['direction']; suggested: number; busy: boolean; fixedParty?: string; onAdd: (entry: Omit<PaymentEntry, 'id'>) => Promise<void>;
}) {
  const [amount, setAmount] = useState(suggested ? String(suggested) : '');
  const [date, setDate] = useState(today);
  const [method, setMethod] = useState<PaymentEntry['method']>('upi');
  const [party, setParty] = useState(fixedParty ?? '');
  const [note, setNote] = useState('');
  const spent = direction === 'out';
  return (
    <form className="version-row" onSubmit={e => { e.preventDefault(); void onAdd({ direction, amount: parseFloat(amount), date, method, party, note }); }}>
      <div className="quote-grid">
        <div className="field"><label htmlFor="pay-amount">{t('Amount (₹)')}</label><input id="pay-amount" className="input num" type="number" inputMode="decimal" min="0.01" step="0.01" required value={amount} onChange={e => setAmount(e.target.value)} /></div>
        <div className="field"><label htmlFor="pay-date">{t('Date')}</label><input id="pay-date" className="input" type="date" required max={today()} value={date} onChange={e => setDate(e.target.value)} /></div>
        <div className="field">
          <label htmlFor="pay-method">{t('How it was paid')}</label>
          <select id="pay-method" className="input" value={method} onChange={e => setMethod(e.target.value as PaymentEntry['method'])}>
            {METHODS.map(x => <option key={x.value} value={x.value}>{t(x.label)}</option>)}
          </select>
        </div>
        {spent && !fixedParty && <div className="field"><label htmlFor="pay-party">{t('Paid to')}</label><input id="pay-party" className="input" maxLength={120} required value={party} placeholder={t('Example: Ravi, plywood')} onChange={e => setParty(e.target.value)} /></div>}
        <div className="field"><label htmlFor="pay-note">{t('Note (optional)')}</label><input id="pay-note" className="input" maxLength={200} value={note} placeholder={t('Example: UPI reference')} onChange={e => setNote(e.target.value)} /></div>
      </div>
      <button type="submit" className="btn btn-primary" disabled={busy} style={{ justifySelf: 'start', marginTop: 8 }}>{t(spent ? 'Record what you spent' : 'Record what you received')}</button>
    </form>
  );
}
