import { useCallback, useEffect, useState } from 'react';
import { ChevronLeft, ChevronRight, FileDown, Hammer, LoaderCircle, Plus, Trash2, TriangleAlert, X } from 'lucide-react';
import { t, tf } from '../i18n';
import {
  createClientJob, deleteClientJob, downloadJobPdf, friendlyError, getClientJob, listClientJobs, saveClientJob,
  shareClientJob, unshareClientJob,
} from '../api';
import type { ClientJob, ClientJobData, ClientJobSummary, JobItem, JobRoom, JobUnit, PricedLine, SaaSProject } from '../types';
import { ClientLink } from './ClientLink';
import { ApprovalPanel } from './ApprovalPanel';
import { MoneyPanel, StagesEditor } from './MoneyPanel';
import { PurchasesPanel } from './PurchasesPanel';
import { SitePanel } from './SitePanel';
import { VERSION_STATUS } from '../format';

interface Props {
  projects: SaaSProject[];
  /** The job to open straight away, for coming back from one of its units. */
  openId: number | null;
  onOpenIdChange: (id: number | null) => void;
  onOpenProject: (project: SaaSProject) => void;
  /** Make a cutting plan that will join this room. */
  onNewPlan: (room: { job: number; index: number; name: string }) => void;
}

const money = (v: number) => new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', maximumFractionDigits: 0 }).format(v);
const num = (v: string) => { const n = parseFloat(v); return Number.isFinite(n) && n >= 0 ? n : 0; };

const UNITS: { value: JobItem['unit']; label: string }[] = [
  { value: 'sqft', label: 'sq ft' }, { value: 'rft', label: 'running ft' }, { value: 'nos', label: 'nos' }, { value: 'lump', label: 'lump sum' },
];
/** Common work, so a line starts with the right unit. Rates are always the designer's own. */
const WORK: { label: string; unit: JobItem['unit'] }[] = [
  { label: 'False ceiling', unit: 'sqft' }, { label: 'Painting', unit: 'sqft' }, { label: 'Electrical points', unit: 'nos' },
  { label: 'Countertop', unit: 'sqft' }, { label: 'Wall tiles', unit: 'sqft' }, { label: 'Civil work', unit: 'lump' },
  { label: 'Plumbing', unit: 'lump' }, { label: 'Lights and fittings', unit: 'nos' }, { label: 'Furniture', unit: 'nos' }, { label: 'Curtains', unit: 'nos' },
];
const ROOMS = ['Living room', 'Kitchen', 'Master bedroom', 'Bedroom', 'Bathroom', 'Study', 'Pooja room', 'Balcony'];
const EMPTY: ClientJobData = {
  client: '', phone: '', address: '', note: '', rooms: [], fee: { mode: 'none', value: 0, area: 0 }, discount: 0, show_rates: true, stages: [],
};
const PROBLEM: Record<string, string> = {
  no_quote: 'No quote saved on this unit yet', not_ready: 'Its cutting plan is not ready', deleted: 'Project deleted', currency: 'Not priced in rupees',
};

export default function JobsView({ projects, openId, onOpenIdChange, onOpenProject, onNewPlan }: Props) {
  const [jobs, setJobs] = useState<ClientJobSummary[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [name, setName] = useState('');

  const refresh = useCallback(() => listClientJobs()
    .then(list => { setJobs(list); setError(null); })
    .catch(err => setError(friendlyError(err, t('Could not load your jobs.')))), []);
  useEffect(() => {
    if (openId !== null) return;
    const id = window.setTimeout(() => void refresh(), 0);
    return () => window.clearTimeout(id);
  }, [openId, refresh]);

  if (openId !== null) {
    return <JobEditor key={openId} id={openId} projects={projects} onBack={() => onOpenIdChange(null)} onOpenProject={onOpenProject} onNewPlan={onNewPlan} />;
  }

  const create = async () => {
    setBusy(true); setError(null);
    try { const job = await createClientJob(name.trim(), EMPTY); setName(''); onOpenIdChange(job.id); }
    catch (err) { setError(friendlyError(err, t('Could not create the job.'))); }
    finally { setBusy(false); }
  };
  const remove = async (job: ClientJobSummary) => {
    if (!window.confirm(tf('Delete the job "{name}"? Its quote, client link, approvals, orders, payment records and site photos are removed for good. Your cutting projects are kept.', { name: job.name }))) return;
    try { await deleteClientJob(job.id); await refresh(); } catch (err) { setError(friendlyError(err, t('Could not delete the job.'))); }
  };

  return (
    <div className="stack">
      <p className="muted">{t('One job for each client: every room, the carpentry from your cutting plans, all other work, and one quote.')}</p>
      {error && <div className="notice notice-danger" role="alert"><TriangleAlert size={20} /> {error}</div>}
      <form className="row" onSubmit={e => { e.preventDefault(); void create(); }}>
        <input className="input" style={{ flex: 1, minWidth: 200 }} aria-label={t('Name of the new job')} placeholder={t('Example: Rao residence, 3 BHK')} maxLength={120} value={name} onChange={e => setName(e.target.value)} />
        <button type="submit" className="btn btn-primary" disabled={busy || !name.trim()}><Plus size={18} /> {t('New client job')}</button>
      </form>
      {!!jobs?.some(j => j.due > 0) && (
        <div className="notice notice-warn" role="status">
          <strong>{tf('Due from your clients now: {amount}', { amount: money(jobs.reduce((sum, j) => sum + j.due, 0)) })}</strong>
        </div>
      )}
      {jobs === null && !error && <LoaderCircle size={28} className="spinner" />}
      {jobs?.length === 0 && (
        <section className="card">
          <h2>{t('How it works')}</h2>
          <ol className="first-steps">
            <li><strong>{t('Name the job')}</strong> {t('after your client or their home, in the box above.')}</li>
            <li><strong>{t('Add the rooms')}</strong> {t('and what goes in them. Carpentry comes from your SketchUp model or a description. Add ceilings, painting and the rest as quantities and rates.')}</li>
            <li><strong>{t('Send the quote')}</strong> {t('with your logo and GST. Your client approves it on their phone.')}</li>
            <li><strong>{t('Run the job')}</strong> {t('from the same page: payments, material orders, site photos and the plan for your carpenter.')}</li>
          </ol>
          <p className="small muted">{t('Add your studio name and logo below first, so they are on everything you send.')}</p>
        </section>
      )}
      {!!jobs?.length && <div className="row-list">{jobs.map(job => (
        <section key={job.id} className="card card-flat project-row">
          <div className="row">
            <div>
              <strong>{job.name}</strong>
              <p className="muted small">{[job.client, tf('{count} rooms', { count: job.rooms })].filter(Boolean).join(' · ')}</p>
            </div>
            <div className="spacer" />
            {job.status && <span className={`small tone-${VERSION_STATUS[job.status].tone}`}><strong>{t(VERSION_STATUS[job.status].label)}</strong></span>}
            {job.due > 0 && <span className="small tone-warn"><strong>{tf('{amount} due', { amount: money(job.due) })}</strong></span>}
            {job.missing > 0
              ? <span className="small" style={{ color: 'var(--warn)' }}>{tf('{count} without a price', { count: job.missing })}</span>
              : job.total !== null && <strong className="num">{money(job.total)}</strong>}
            <button type="button" className="btn" onClick={() => onOpenIdChange(job.id)}>{t('Open job')}</button>
            <button type="button" className="btn btn-ghost btn-icon" aria-label={`${t('Delete job')}: ${job.name}`} onClick={() => void remove(job)}><Trash2 size={16} /></button>
          </div>
        </section>
      ))}</div>}
    </div>
  );
}

interface EditorProps {
  id: number;
  projects: SaaSProject[];
  onBack: () => void;
  onOpenProject: (project: SaaSProject) => void;
  onNewPlan: Props['onNewPlan'];
}

function JobEditor({ id, projects, onBack, onOpenProject, onNewPlan }: EditorProps) {
  const [job, setJob] = useState<ClientJob | null>(null);
  /** Unsaved typing. Null while it matches what is saved. */
  const [edits, setEdits] = useState<{ name: string; data: ClientJobData } | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let live = true;
    getClientJob(id)
      .then(j => { if (live) setJob(j); })
      .catch(err => { if (live) setError(friendlyError(err, t('Could not load this job.'))); });
    return () => { live = false; };
  }, [id]);
  // Closing the tab with unsaved work asks first.
  useEffect(() => {
    if (!edits) return;
    const ask = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener('beforeunload', ask);
    return () => window.removeEventListener('beforeunload', ask);
  }, [edits]);

  const leave = (go: () => void) => { if (!edits || window.confirm(t('You have changes that are not saved. Leave without saving?'))) go(); };
  const back = (
    <button type="button" className="btn btn-ghost back" onClick={() => leave(onBack)}><ChevronLeft size={20} /> {t('Client jobs')}</button>
  );
  if (!job) {
    return <div className="stack">{back}{error ? <div className="notice notice-danger" role="alert">{error}</div> : <LoaderCircle size={28} className="spinner" />}</div>;
  }

  const name = edits?.name ?? job.name;
  const data = edits?.data ?? job.data;
  const { priced } = job;
  const change = (patch: Partial<ClientJobData>) => setEdits({ name, data: { ...data, ...patch } });
  const setRoom = (index: number, patch: Partial<JobRoom>) => change({ rooms: data.rooms.map((r, i) => (i === index ? { ...r, ...patch } : r)) });
  const save = async () => {
    setBusy(true); setError(null);
    try { const saved = await saveClientJob(id, name, data); setJob(saved); setEdits(null); return saved; }
    catch (err) { setError(friendlyError(err, t('Could not save the job. Check the amounts and try again.'))); return null; }
    finally { setBusy(false); }
  };
  /** Save first, so nothing typed is lost while the plan is being made. */
  const newPlan = async (index: number) => {
    const current = edits ? await save() : job;
    const room = current?.data.rooms[index];
    if (room) onNewPlan({ job: id, index, name: room.name });
  };
  const pdf = async () => {
    setBusy(true); setError(null);
    try { await downloadJobPdf(id, job.name); } catch (err) { setError(friendlyError(err, t('Could not make the PDF. Try again.'))); } finally { setBusy(false); }
  };
  const complete = priced.total !== null && !priced.empty;

  return (
    <div className="stack">
      {back}
      <section className="card">
        <div className="quote-grid">
          <div className="field"><label htmlFor="job-name">{t('Name of the job')}</label><input id="job-name" className="input" maxLength={120} value={name} onChange={e => setEdits({ name: e.target.value, data })} /></div>
          <div className="field"><label htmlFor="job-client">{t('Client name')}</label><input id="job-client" className="input" maxLength={120} value={data.client} onChange={e => change({ client: e.target.value })} /></div>
          <div className="field"><label htmlFor="job-phone">{t('Phone')}</label><input id="job-phone" className="input" type="tel" maxLength={40} value={data.phone} onChange={e => change({ phone: e.target.value })} /></div>
          <div className="field"><label htmlFor="job-address">{t('Site address')}</label><input id="job-address" className="input" maxLength={200} value={data.address} onChange={e => change({ address: e.target.value })} /></div>
        </div>
      </section>

      {data.rooms.map((room, index) => (
        <RoomCard
          key={index} room={room} projects={projects}
          // Prices belong to the saved job; while a room is being edited they no longer line up.
          priced={edits ? undefined : priced.rooms[index]}
          onChange={patch => setRoom(index, patch)}
          onRemove={() => { if ((!room.units.length && !room.items.length) || window.confirm(tf('Remove {room} and everything in it?', { room: room.name }))) change({ rooms: data.rooms.filter((_, i) => i !== index) }); }}
          onOpenProject={p => leave(() => onOpenProject(p))}
          onNewPlan={() => void newPlan(index)} busy={busy}
        />
      ))}

      <section className="card stack" style={{ gap: 8 }}>
        <strong>{t('Add a room')}</strong>
        <div className="chips">
          {ROOMS.map(r => (
            <button key={r} type="button" className="chip" onClick={() => change({ rooms: [...data.rooms, { name: t(r), units: [], items: [] }] })}><Plus size={14} /> {t(r)}</button>
          ))}
          <button type="button" className="chip" onClick={() => change({ rooms: [...data.rooms, { name: '', units: [], items: [] }] })}><Plus size={14} /> {t('Other room')}</button>
        </div>
      </section>

      <section className="card stack">
        <h2>{t('Fee, payment stages and note')}</h2>
        <div className="quote-grid">
          <div className="field">
            <label htmlFor="job-fee">{t('Your design fee')}</label>
            <select id="job-fee" className="input" value={data.fee.mode} onChange={e => change({ fee: { ...data.fee, mode: e.target.value as ClientJobData['fee']['mode'] } })}>
              <option value="none">{t('No separate fee')}</option>
              <option value="percent">{t('Percent of the work')}</option>
              <option value="sqft">{t('Rate per sq ft of floor')}</option>
              <option value="fixed">{t('Fixed amount')}</option>
            </select>
          </div>
          {data.fee.mode !== 'none' && (
            <NumberField id="job-fee-value" label={t(data.fee.mode === 'percent' ? 'Percent' : data.fee.mode === 'sqft' ? 'Rate per sq ft' : 'Amount')} value={data.fee.value} onChange={value => change({ fee: { ...data.fee, value } })} />
          )}
          {data.fee.mode === 'sqft' && <NumberField id="job-fee-area" label={t('Floor area (sq ft)')} value={data.fee.area} onChange={area => change({ fee: { ...data.fee, area } })} />}
          <NumberField id="job-discount" label={t('Discount (₹)')} value={data.discount} onChange={discount => change({ discount })} />
        </div>
        <div className="field">
          <label htmlFor="job-note">{t('Note on the quote')}</label>
          <textarea id="job-note" className="input" rows={2} maxLength={1000} value={data.note} placeholder={t('Example: Appliances are not included')} onChange={e => change({ note: e.target.value })} />
        </div>
        <StagesEditor stages={data.stages ?? []} onChange={stages => change({ stages })} />
        <label className="grain-toggle">
          <input type="checkbox" checked={data.show_rates} onChange={e => change({ show_rates: e.target.checked })} /> {t('Show the client quantities and rates')}
        </label>
      </section>

      <section className="card stack">
        <h2>{t('Quote')}</h2>
        {error && <div className="notice notice-danger" role="alert">{error}</div>}
        {edits ? (
          <button type="button" className="btn btn-primary btn-block" disabled={busy} onClick={() => void save()}>
            {busy ? <LoaderCircle size={18} className="spinner" /> : <ChevronRight size={18} />} {t('Save and work out the total')}
          </button>
        ) : (
          <>
            {priced.warnings.map(w => <div key={w} className="notice notice-warn" role="status">{w}</div>)}
            {priced.missing.length > 0 && (
              <div className="notice notice-warn" role="status">
                {tf('No total yet: {list} has no price. Open it, save a quote there, then come back.', { list: priced.missing.join(', ') })}
              </div>
            )}
            {priced.empty && <p className="muted">{t('Add a room and some work to see the total.')}</p>}
            {!priced.empty && (
              <table className="cut quote-lines"><tbody>
                {priced.rooms.map((r, i) => <tr key={i}><td>{r.name}</td><td className="num">{money(r.subtotal)}</td></tr>)}
                {priced.fee > 0 && <tr><td>{t('Your design fee')}</td><td className="num">{money(priced.fee)}</td></tr>}
                {priced.discount > 0 && <tr><td>{t('Discount')}</td><td className="num">-{money(priced.discount)}</td></tr>}
                {priced.total !== null && <tr className="quote-total"><td><strong>{t('Total before tax')}</strong></td><td className="num"><strong>{money(priced.total)}</strong></td></tr>}
              </tbody></table>
            )}
            {complete && priced.profit !== null && (
              <div className="stack" style={{ gap: 4 }}>
                <p className="small">
                  <strong>{t('Only you see this:')}</strong> {tf('costs {cost}, left for you {profit}.', { cost: money(priced.cost), profit: money(priced.profit) })}
                </p>
                {priced.uncosted > 0 && <p className="small" style={{ color: 'var(--warn)' }}>{tf('Lines with no planned cost: {count}. Expect to keep less than this.', { count: priced.uncosted })}</p>}
              </div>
            )}
            {complete && (
              <button type="button" className="btn btn-primary" disabled={busy} onClick={() => void pdf()} style={{ alignSelf: 'flex-start' }}>
                <FileDown size={18} /> {t('Download PDF quote')}
              </button>
            )}
            {(complete || job.approval.versions.length > 0) && <ApprovalPanel job={job} onJob={setJob} />}
            <ClientLink
              description={job.approval.client_sees === null ? undefined : tf(job.approval.client_sees === job.approval.approved_number
                ? 'Your client sees version {n}, which they approved.'
                : 'Your client sees version {n}, which stays fixed, and can approve it or ask for a change.', { n: job.approval.client_sees })}
              url={job.share_url} warning={job.approval.client_sees !== null ? null : job.approval.versions.length > 0 ? t('You took the last version back, so the link shows no price.') : complete ? null : t('The quote is not complete, so the link shows no price.')}
              onMake={async () => (await shareClientJob(id)).share_url} onTurnOff={() => unshareClientJob(id)}
              onUrl={share_url => setJob(j => (j ? { ...j, share_url } : j))}
            />
          </>
        )}
      </section>

      <PurchasesPanel job={job} onJob={setJob} />
      <SitePanel job={{ id: job.id, name: job.name, address: job.data.address, rooms: job.data.rooms.map(r => r.name) }} />
      <MoneyPanel job={job} onJob={setJob} />
    </div>
  );
}

function NumberField({ id, label, value, onChange }: { id: string; label: string; value: number; onChange: (v: number) => void }) {
  return (
    <div className="field">
      <label htmlFor={id} className="small">{label}</label>
      <input id={id} className="input num" type="number" inputMode="decimal" min={0} step="any" value={value || ''} onChange={e => onChange(num(e.target.value))} />
    </div>
  );
}

interface RoomProps {
  room: JobRoom;
  priced?: { subtotal: number; lines: PricedLine[] };
  projects: SaaSProject[];
  onChange: (patch: Partial<JobRoom>) => void;
  onRemove: () => void;
  onOpenProject: (project: SaaSProject) => void;
  onNewPlan: () => void;
  busy: boolean;
}

function RoomCard({ room, priced, projects, onChange, onRemove, onOpenProject, onNewPlan, busy }: RoomProps) {
  const key = room.name || 'room';
  const finished = projects.filter(p => p.job?.status === 'done' && !p.job.gated);
  const setUnit = (i: number, patch: Partial<JobUnit>) => onChange({ units: room.units.map((u, n) => (n === i ? { ...u, ...patch } : u)) });
  const setItem = (i: number, patch: Partial<JobItem>) => onChange({ items: room.items.map((x, n) => (n === i ? { ...x, ...patch } : x)) });
  return (
    <section className="card stack">
      <div className="row" style={{ flexWrap: 'nowrap' }}>
        <input className="input" style={{ fontWeight: 600, flex: 1, minWidth: 0 }} aria-label={t('Room name')} placeholder={t('Room name')} maxLength={80} value={room.name} onChange={e => onChange({ name: e.target.value })} />
        {priced && <strong className="num">{money(priced.subtotal)}</strong>}
        <button type="button" className="btn btn-ghost" aria-label={`${t('Remove')} ${key}`} onClick={onRemove}><Trash2 size={18} /></button>
      </div>

      {room.units.map((unit, i) => {
        const project = projects.find(p => p.id === unit.project_id);
        const line = priced?.lines[i]; // units come before other work
        const label = unit.label || project?.name || t('Deleted project');
        return (
          <div key={`u${i}`} className="job-line">
            <span className="job-line-name"><Hammer size={16} /> <strong>{label}</strong></span>
            <button type="button" className="btn btn-ghost" aria-label={`${t('Remove')} ${label}`} onClick={() => onChange({ units: room.units.filter((_, n) => n !== i) })}><X size={18} /></button>
            <div className="job-line-fields">
              <div className="field">
                <label className="small">{t('Name on the quote')}
                  <input className="input" maxLength={80} value={unit.label} placeholder={project?.name} onChange={e => setUnit(i, { label: e.target.value })} />
                </label>
              </div>
              <div className="field">
                <label className="small">{t('How many')}
                  <input className="input num" type="number" inputMode="numeric" min={1} max={100} step={1} value={unit.quantity} onChange={e => setUnit(i, { quantity: Math.min(100, Math.max(1, Math.floor(num(e.target.value)) || 1)) })} />
                </label>
              </div>
            </div>
            <div className="row job-line-foot">
              {line && (line.amount !== null
                ? <span className="num">{money(line.amount)}</span>
                : <span className="small" style={{ color: 'var(--warn)' }}>{t(PROBLEM[line.state] || 'No price yet')}</span>)}
              {project && <button type="button" className="linklike" onClick={() => onOpenProject(project)}>{t('Open the cutting plan')}</button>}
            </div>
          </div>
        );
      })}

      {room.items.map((item, i) => (
        <div key={`i${i}`} className="job-line">
          <input className="input" aria-label={t('What the work is')} placeholder={t('What the work is')} maxLength={120} value={item.description} onChange={e => setItem(i, { description: e.target.value })} />
          <button type="button" className="btn btn-ghost" aria-label={`${t('Remove')} ${item.description || i + 1}`} onClick={() => onChange({ items: room.items.filter((_, n) => n !== i) })}><X size={18} /></button>
          <div className="job-line-fields">
            <div className="field">
              <label className="small">{t('Measured in')}
                <select className="input" value={item.unit} onChange={e => setItem(i, { unit: e.target.value as JobItem['unit'], quantity: e.target.value === 'lump' ? 1 : item.quantity })}>
                  {UNITS.map(u => <option key={u.value} value={u.value}>{t(u.label)}</option>)}
                </select>
              </label>
            </div>
            {item.unit !== 'lump' && <LabelledNumber label={t('Quantity')} value={item.quantity} onChange={quantity => setItem(i, { quantity })} />}
            <LabelledNumber label={t(item.unit === 'lump' ? 'Price to client' : 'Client rate')} value={item.rate} onChange={rate => setItem(i, { rate })} />
            <LabelledNumber label={t(item.unit === 'lump' ? 'Your cost' : 'Your cost rate')} value={item.cost ?? 0} onChange={cost => setItem(i, { cost: cost || null })} />
          </div>
          <span className="num job-line-foot">{money(Math.round((item.unit === 'lump' ? 1 : item.quantity) * item.rate))}</span>
        </div>
      ))}

      <div className="job-add">
        <button type="button" className="btn" disabled={busy} onClick={onNewPlan}><Hammer size={18} /> {t('New carpentry from a design')}</button>
        {finished.length > 0 && <select
          className="input" aria-label={tf('Add carpentry to {room}', { room: key })} value=""
          onChange={e => onChange({ units: [...room.units, { project_id: Number(e.target.value), quantity: 1, label: '' }] })}
        >
          <option value="" disabled>{t('+ Add carpentry from a cutting plan')}</option>
          {finished.map(p => <option key={p.id} value={p.id}>{p.name}</option>)}
        </select>}
        <select
          className="input" aria-label={tf('Add other work to {room}', { room: key })} value=""
          onChange={e => {
            const work = WORK[Number(e.target.value)];
            onChange({ items: [...room.items, { description: work ? t(work.label) : '', unit: work?.unit ?? 'lump', quantity: work && work.unit !== 'lump' ? 0 : 1, rate: 0, cost: null }] });
          }}
        >
          <option value="" disabled>{t('+ Add other work')}</option>
          {WORK.map((w, i) => <option key={w.label} value={i}>{t(w.label)}</option>)}
          <option value="-1">{t('Something else')}</option>
        </select>
      </div>
    </section>
  );
}

function LabelledNumber({ label, value, onChange }: { label: string; value: number; onChange: (v: number) => void }) {
  return (
    <div className="field">
      <label className="small">{label}
        <input className="input num" type="number" inputMode="decimal" min={0} step="any" value={value || ''} onChange={e => onChange(num(e.target.value))} />
      </label>
    </div>
  );
}
