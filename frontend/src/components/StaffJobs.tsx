import { useEffect, useState } from 'react';
import { ChevronLeft, Hammer, LoaderCircle, MapPin, Phone, Plus, ShoppingCart, X } from 'lucide-react';
import { t, tf } from '../i18n';
import { addStaffOrder, friendlyError, getStaffJob, getStaffPurchases, listStaffJobs, setStaffReceived } from '../api';
import type { SaaSProject, StaffJob, StaffOrder, StaffPurchases } from '../types';
import { SitePanel } from './SitePanel';

const num = (v: string) => { const n = parseFloat(v); return Number.isFinite(n) && n >= 0 ? n : 0; };
const UNIT: Record<string, string> = { sqft: 'sq ft', rft: 'running ft', nos: 'nos', lump: '' };
const STATE: Record<StaffOrder['state'], string> = {
  draft: 'Draft, not ordered', ordered: 'Ordered', part: 'Partly delivered', received: 'All delivered', cancelled: 'Cancelled',
};

interface Props {
  projects: SaaSProject[];
  openId: number | null;
  onOpenIdChange: (id: number | null) => void;
  onOpenProject: (project: SaaSProject) => void;
}

/** Client jobs for staff: the work, deliveries and the site. The server sends no amounts at all. */
export default function StaffJobs({ projects, openId, onOpenIdChange, onOpenProject }: Props) {
  const [jobs, setJobs] = useState<StaffJob[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    if (openId !== null) return;
    let live = true;
    listStaffJobs()
      .then(list => { if (live) { setJobs(list); setError(null); } })
      .catch(err => { if (live) setError(friendlyError(err, t('Could not load your jobs.'))); });
    return () => { live = false; };
  }, [openId]);
  if (openId !== null) return <Job key={openId} id={openId} projects={projects} onBack={() => onOpenIdChange(null)} onOpenProject={onOpenProject} />;
  return (
    <div className="stack">
      {error && <div className="notice notice-danger" role="alert">{error}</div>}
      {jobs === null && !error && <LoaderCircle size={28} className="spinner" />}
      {jobs?.length === 0 && <p className="muted">{t('No client jobs yet. The owner adds them.')}</p>}
      {!!jobs?.length && <div className="row-list">{jobs.map(job => (
        <section key={job.id} className="card card-flat project-row">
          <div className="row">
            <div><strong style={{ display: 'block' }}>{job.name}</strong><p className="muted small">{[job.client, tf('{count} rooms', { count: job.rooms.length })].filter(Boolean).join(' · ')}</p></div>
            <div className="spacer" />
            <button type="button" className="btn" onClick={() => onOpenIdChange(job.id)}>{t('Open job')}</button>
          </div>
        </section>
      ))}</div>}
    </div>
  );
}

function Job({ id, projects, onBack, onOpenProject }: { id: number; projects: SaaSProject[]; onBack: () => void; onOpenProject: (project: SaaSProject) => void }) {
  const [job, setJob] = useState<StaffJob | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    let live = true;
    getStaffJob(id).then(j => { if (live) setJob(j); }).catch(err => { if (live) setError(friendlyError(err, t('Could not load this job.'))); });
    return () => { live = false; };
  }, [id]);
  return (
    <div className="stack">
      <button type="button" className="btn btn-ghost back" onClick={onBack}><ChevronLeft size={20} /> {t('Client jobs')}</button>
      {error && <div className="notice notice-danger" role="alert">{error}</div>}
      {!job && !error && <LoaderCircle size={28} className="spinner" />}
      {job && (
        <>
          <section className="card stack" style={{ gap: 6 }}>
            <h2>{job.name}</h2>
            {job.client && <p>{job.client}</p>}
            {job.phone && <p><Phone size={16} /> <a href={`tel:${job.phone.replace(/[^\d+]/g, '')}`}>{job.phone}</a></p>}
            {job.address && <p><MapPin size={16} /> {job.address}</p>}
          </section>
          <SitePanel job={{ id: job.id, name: job.name, address: job.address, rooms: job.rooms.map(r => r.name) }} staff />
          <Deliveries id={job.id} />
          {job.rooms.map((room, i) => (
            <section key={i} className="card stack" style={{ gap: 6 }}>
              <h2>{room.name}</h2>
              {room.units.map((u, n) => {
                const project = projects.find(p => p.id === u.project_id);
                return (
                  <p key={`u${n}`}><Hammer size={16} /> <strong>{u.label}</strong>{u.quantity > 1 && ` × ${u.quantity}`}{' '}
                    {project?.job?.status === 'done' && <button type="button" className="linklike" onClick={() => onOpenProject(project)}>{t('Open the cutting plan')}</button>}
                  </p>
                );
              })}
              {room.items.map((item, n) => <p key={`i${n}`}>{item.description}{item.unit !== 'lump' && <span className="muted num"> · {item.quantity} {t(UNIT[item.unit])}</span>}</p>)}
              {!room.units.length && !room.items.length && <p className="small muted">{t('Nothing here yet.')}</p>}
            </section>
          ))}
        </>
      )}
    </div>
  );
}

/** What the job needs and what has come. Staff can ask for material; the owner adds rates and orders it. */
function Deliveries({ id }: { id: number }) {
  const [data, setData] = useState<StaffPurchases | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [asking, setAsking] = useState(false);
  const run = async (work: () => Promise<StaffPurchases>) => {
    setBusy(true); setError(null);
    try { setData(await work()); return true; }
    catch (err) { setError(friendlyError(err, t('That did not work. Try again.'))); return false; }
    finally { setBusy(false); }
  };
  return (
    <details className="more card" onToggle={e => { if (e.currentTarget.open) void run(() => getStaffPurchases(id)); }}>
      <summary><ShoppingCart size={18} /> {t('Material and deliveries')}</summary>
      <div className="stack" style={{ marginTop: 8 }}>
        {error && <div className="notice notice-danger" role="alert">{error}</div>}
        {!data && busy && <LoaderCircle size={22} className="spinner" />}
        {data && (
          <>
            {data.orders.map(order => (
              <StaffOrderCard key={`${order.id}-${order.lines.map(l => l.received).join()}`} order={order} busy={busy} onReceived={amounts => run(() => setStaffReceived(id, order.id, amounts))} />
            ))}
            {data.orders.length === 0 && <p className="small muted">{t('Nothing has been ordered yet.')}</p>}
            {data.need.length > 0 && (
              <>
                <strong>{t('What this job needs')}</strong>
                <div>
                  {data.need.map(r => (
                    <div key={r.key} className="deliver-row">
                      <span><strong>{r.item}</strong> <span className="small muted">{r.detail}</span></span>
                      <span className="num small">{r.quantity} {t(r.unit)}{r.left > 0 && r.ordered > 0 && <strong className="tone-warn"> · {tf('{n} left', { n: r.left })}</strong>}{r.left === 0 && <strong className="tone-ok"> · {t('in orders')}</strong>}</span>
                    </div>
                  ))}
                </div>
              </>
            )}
            {asking
              ? <AskForm busy={busy} vendors={data.vendors} onCancel={() => setAsking(false)} onAsk={async (vendor, lines) => { if (await run(() => addStaffOrder(id, vendor, lines))) setAsking(false); }} />
              : <button type="button" className="btn" style={{ alignSelf: 'flex-start' }} onClick={() => setAsking(true)}><Plus size={18} /> {t('Ask for material')}</button>}
          </>
        )}
      </div>
    </details>
  );
}

function StaffOrderCard({ order, busy, onReceived }: { order: StaffOrder; busy: boolean; onReceived: (amounts: number[]) => Promise<boolean> }) {
  const [received, setReceived] = useState(order.lines.map(l => l.received));
  const placed = order.status === 'ordered';
  const changed = received.some((r, i) => r !== order.lines[i].received);
  return (
    <div className="version-row">
      <div className="row" style={{ justifyContent: 'space-between' }}><strong>{order.vendor}</strong><strong className="small">{t(STATE[order.state])}</strong></div>
      {order.lines.map((line, i) => (
        <div key={i} className="deliver-row">
          <span>{line.item} <span className="small muted">{line.detail}</span></span>
          {placed
            ? <label className="small deliver-box"><input className="input num" type="number" inputMode="decimal" min={0} step="any" aria-label={tf('{item}: how much came', { item: line.item })} value={received[i] || ''} placeholder="0" onChange={e => setReceived(all => all.map((r, n) => (n === i ? num(e.target.value) : r)))} /> {tf('of {n}', { n: line.quantity })} {t(line.unit)}</label>
            : <span className="num small">{line.quantity} {t(line.unit)}</span>}
        </div>
      ))}
      {order.note && <p className="small muted">{order.note}</p>}
      {placed && changed && <button type="button" className="btn btn-primary" disabled={busy} style={{ justifySelf: 'start' }} onClick={() => void onReceived(received)}>{t('Save the delivery')}</button>}
      {placed && !changed && order.state !== 'received' && <button type="button" className="btn" disabled={busy} style={{ justifySelf: 'start' }} onClick={() => void onReceived(order.lines.map(l => Math.max(l.quantity, l.received)))}>{t('Everything came')}</button>}
    </div>
  );
}

type AskLine = { item: string; quantity: number; unit: string };

function AskForm({ vendors, busy, onAsk, onCancel }: { vendors: StaffPurchases['vendors']; busy: boolean; onAsk: (vendor: string, lines: AskLine[]) => Promise<void>; onCancel: () => void }) {
  const [vendor, setVendor] = useState('');
  const [lines, setLines] = useState<AskLine[]>([{ item: '', quantity: 1, unit: 'nos' }]);
  const set = (i: number, patch: Partial<AskLine>) => setLines(all => all.map((l, n) => (n === i ? { ...l, ...patch } : l)));
  return (
    <form className="version-row" onSubmit={e => { e.preventDefault(); void onAsk(vendor.trim() || t('Any vendor'), lines); }}>
      <p className="small muted">{t('This makes a draft. The owner adds rates and places the order.')}</p>
      {lines.map((line, i) => (
        <div key={i} className="ask-row">
          <input className="input" aria-label={t('What to buy')} placeholder={t('Example: Fevicol 50 kg')} required maxLength={120} value={line.item} onChange={e => set(i, { item: e.target.value })} />
          <input className="input num" type="number" inputMode="decimal" min="0.01" step="any" required aria-label={t('Quantity')} value={line.quantity || ''} onChange={e => set(i, { quantity: num(e.target.value) })} />
          <input className="input" aria-label={t('Unit')} maxLength={12} value={line.unit} onChange={e => set(i, { unit: e.target.value })} />
          <button type="button" className="btn btn-ghost" disabled={lines.length === 1} aria-label={`${t('Remove')} ${line.item || i + 1}`} onClick={() => setLines(all => all.filter((_, n) => n !== i))}><X size={18} /></button>
        </div>
      ))}
      <button type="button" className="btn btn-ghost" style={{ justifySelf: 'start' }} onClick={() => setLines(all => [...all, { item: '', quantity: 1, unit: 'nos' }])}><Plus size={18} /> {t('Add another item')}</button>
      <div className="field">
        <label htmlFor="ask-vendor">{t('From whom, if you know')}</label>
        <input id="ask-vendor" className="input" list="ask-vendors" maxLength={120} value={vendor} onChange={e => setVendor(e.target.value)} />
        <datalist id="ask-vendors">{vendors.map(v => <option key={v.name} value={v.name} />)}</datalist>
      </div>
      <div className="row">
        <button type="submit" className="btn btn-primary" disabled={busy}>{t('Send to the owner')}</button>
        <button type="button" className="btn btn-ghost" onClick={onCancel}>{t('Cancel')}</button>
      </div>
    </form>
  );
}
