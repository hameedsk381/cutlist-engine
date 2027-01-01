import { useEffect, useState } from 'react';
import { Camera, ClipboardCopy, Eye, EyeOff, HardHat, LoaderCircle, Plus, Trash2, X } from 'lucide-react';
import { t, tf } from '../i18n';
import {
  addSiteItem, deleteSiteItem, deleteSitePhoto, friendlyError, getSite, saveSiteItem, saveSitePhoto, sitePhotoUrl, uploadSitePhoto,
} from '../api';
import type { SiteItem, SitePhoto, SiteView } from '../types';

const niceDate = (iso: string) => new Date(`${iso}T00:00:00`).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' });
const EMPTY: Omit<SiteItem, 'id' | 'done_on' | 'late'> = { kind: 'task', title: '', room: '', who: '', due: '', done: false, shared: false };

/** Tasks, snags and photos from the site. All private until marked to show the client, which staff cannot do. */
export function SitePanel({ job, staff = false }: { job: { id: number; name: string; address: string; rooms: string[] }; staff?: boolean }) {
  const [site, setSite] = useState<SiteView | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [adding, setAdding] = useState<typeof EMPTY | null>(null);
  const [open, setOpen] = useState<SitePhoto | null>(null);
  const [room, setRoom] = useState('');
  const [share, setShare] = useState(false);
  const [showDone, setShowDone] = useState(false);
  const rooms = [...new Set(job.rooms.filter(Boolean))];

  const run = async (work: () => Promise<SiteView>, label = t('Working…')) => {
    setBusy(label); setError(null); setNotice(null);
    try { setSite(await work()); return true; }
    catch (err) { setError(friendlyError(err, t('That did not work. Try again.'))); return false; }
    finally { setBusy(null); }
  };
  const upload = async (files: File[]) => {
    // One at a time: a phone on site is often on a weak connection, and each one that arrives is kept.
    for (const [i, file] of files.entries()) {
      const ok = await run(() => uploadSitePhoto(job.id, file, { room, shared: share }), tf('Sending photo {n} of {total}…', { n: i + 1, total: files.length }));
      if (!ok) { setNotice(tf('{done} of {total} photos were sent. Send the rest again.', { done: i, total: files.length })); return; }
    }
  };
  const change = (item: SiteItem, patch: Partial<SiteItem>) => void run(() => saveSiteItem(job.id, item.id, { ...item, ...patch }));

  const openItems = site?.items.filter(i => !i.done) ?? [];
  const doneItems = site?.items.filter(i => i.done) ?? [];
  const copyList = async () => {
    const people = [...new Set(openItems.map(i => i.who))].sort((a, b) => Number(!a) - Number(!b) || a.localeCompare(b));
    const text = [
      tf('To do at {job}', { job: job.address || job.name }),
      ...people.flatMap(who => ['', who || t('Anyone'), ...openItems.filter(i => i.who === who).map(i =>
        `- ${i.room ? `${i.room}: ` : ''}${i.title}${i.due ? ` (${tf('by {date}', { date: niceDate(i.due) })})` : ''}`)]),
    ].join('\n');
    try { await navigator.clipboard.writeText(text); setNotice(t('Copied. Paste it to your team.')); }
    catch { setNotice(text); }
  };

  const row = (item: SiteItem) => (
    <div key={item.id} className="site-row">
      <input type="checkbox" checked={item.done} disabled={!!busy} aria-label={`${t('Done')}: ${item.title}`} onChange={e => change(item, { done: e.target.checked })} />
      <span>
        <strong style={item.done ? { textDecoration: 'line-through', fontWeight: 500 } : undefined}>{item.title}</strong>
        <span className="small muted"> {[item.kind === 'snag' ? t('Snag') : '', item.room, item.who].filter(Boolean).join(' · ')}</span>
        {item.done && item.done_on && <span className="small tone-ok"> · {tf('done {date}', { date: niceDate(item.done_on) })}</span>}
        {!item.done && item.due && <span className={`small ${item.late ? 'tone-danger' : 'muted'}`}> · {tf(item.late ? 'late, was due {date}' : 'by {date}', { date: niceDate(item.due) })}</span>}
      </span>
      {!staff && <button type="button" className="btn btn-ghost" disabled={!!busy} aria-pressed={item.shared} title={t(item.shared ? 'Your client sees this' : 'Only you see this')} aria-label={`${t('Show to client')}: ${item.title}`} onClick={() => change(item, { shared: !item.shared })}>
        {item.shared ? <Eye size={18} className="tone-ok" /> : <EyeOff size={18} />}
      </button>}
      {!staff && <button type="button" className="btn btn-ghost" disabled={!!busy} aria-label={`${t('Remove')} ${item.title}`} onClick={() => { if (window.confirm(tf('Remove "{title}"?', { title: item.title }))) void run(() => deleteSiteItem(job.id, item.id)); }}><X size={18} /></button>}
    </div>
  );

  return (
    <details className="more card" onToggle={e => { if (e.target === e.currentTarget && e.currentTarget.open) void run(() => getSite(job.id)); }}>
      <summary><HardHat size={18} /> {t('On site')}{site && openItems.length > 0 ? ` · ${tf('{count} to do', { count: openItems.length })}` : ''}</summary>
      <div className="stack" style={{ marginTop: 8 }}>
        <p className="small muted">{staff ? t('Tasks, snags and photos for this job.') : t('Tasks, snags and photos. Only you see them until you press the eye to show one to your client.')}</p>
        {error && <div className="notice notice-danger" role="alert">{error}</div>}
        {notice && <div className="notice notice-info" role="status" style={{ whiteSpace: 'pre-line' }}>{notice}</div>}
        {busy && <p className="small muted" role="status"><LoaderCircle size={14} className="spinner" /> {busy}</p>}
        <datalist id="site-rooms">{rooms.map(r => <option key={r} value={r} />)}</datalist>

        {site && (
          <>
            <strong>{t('Tasks and snags')}</strong>
            {openItems.length === 0 && <p className="small muted">{t('Nothing left to do.')}</p>}
            <div>{openItems.map(row)}</div>
            {doneItems.length > 0 && (
              <>
                <button type="button" className="linklike" style={{ alignSelf: 'flex-start' }} onClick={() => setShowDone(s => !s)}>{tf(showDone ? 'Hide {count} done' : 'Show {count} done', { count: doneItems.length })}</button>
                {showDone && <div>{doneItems.map(row)}</div>}
              </>
            )}
            {adding ? (
              <form className="version-row" onSubmit={e => { e.preventDefault(); void run(() => addSiteItem(job.id, adding)).then(ok => { if (ok) setAdding({ ...EMPTY, kind: adding.kind, room: adding.room, who: adding.who }); }); }}>
                <div className="chips" role="group" aria-label={t('What kind')}>
                  {(['task', 'snag'] as const).map(kind => <button key={kind} type="button" className="chip" aria-pressed={adding.kind === kind} onClick={() => setAdding({ ...adding, kind })}>{t(kind === 'task' ? 'Task' : 'Snag')}</button>)}
                </div>
                <div className="field"><label htmlFor="site-title">{t('What has to be done')}</label><input id="site-title" className="input" maxLength={200} required value={adding.title} placeholder={t(adding.kind === 'task' ? 'Example: Fix the false ceiling frame' : 'Example: Shutter rubs at the top')} onChange={e => setAdding({ ...adding, title: e.target.value })} /></div>
                <div className="quote-grid">
                  <div className="field"><label htmlFor="site-room">{t('Room')}</label><input id="site-room" className="input" list="site-rooms" maxLength={80} value={adding.room} onChange={e => setAdding({ ...adding, room: e.target.value })} /></div>
                  <div className="field"><label htmlFor="site-who">{t('Who does it')}</label><input id="site-who" className="input" maxLength={80} value={adding.who} placeholder={t('Example: Ravi')} onChange={e => setAdding({ ...adding, who: e.target.value })} /></div>
                  <div className="field"><label htmlFor="site-due">{t('By when')}</label><input id="site-due" className="input" type="date" value={adding.due} onChange={e => setAdding({ ...adding, due: e.target.value })} /></div>
                </div>
                {!staff && <label className="grain-toggle"><input type="checkbox" checked={adding.shared} onChange={e => setAdding({ ...adding, shared: e.target.checked })} /> {t('Show to client')}</label>}
                <div className="row">
                  <button type="submit" className="btn btn-primary" disabled={!!busy}>{t('Add')}</button>
                  <button type="button" className="btn btn-ghost" onClick={() => setAdding(null)}>{t('Finish')}</button>
                </div>
              </form>
            ) : (
              <div className="row">
                <button type="button" className="btn" onClick={() => setAdding(EMPTY)}><Plus size={18} /> {t('Add a task or snag')}</button>
                {openItems.length > 0 && <button type="button" className="btn btn-ghost" onClick={() => void copyList()}><ClipboardCopy size={18} /> {t('Copy the list for your team')}</button>}
              </div>
            )}

            <strong>{t('Photos')}</strong>
            <div className="quote-grid">
              <div className="field"><label htmlFor="photo-room">{t('Room for the next photos')}</label><input id="photo-room" className="input" list="site-rooms" maxLength={80} value={room} onChange={e => setRoom(e.target.value)} /></div>
              {!staff && <label className="grain-toggle" style={{ alignSelf: 'end' }}><input type="checkbox" checked={share} onChange={e => setShare(e.target.checked)} /> {t('Show them to the client')}</label>}
            </div>
            <label className={`btn btn-primary photo-pick ${busy ? 'is-busy' : ''}`}>
              <Camera size={18} /> {t('Add photos')}
              <input
                // Naming the types also makes an iPhone send JPEG instead of its own format.
                type="file" accept="image/jpeg,image/png,image/webp" multiple disabled={!!busy}
                onChange={e => { const files = [...(e.target.files ?? [])]; e.target.value = ''; if (files.length) void upload(files); }}
              />
            </label>
            <p className="small muted">{tf('Photos are made smaller, and the location hidden in them is removed. {used} of {limit} MB used.', { used: site.used_mb, limit: site.limit_mb })}</p>
            <div className="photo-grid">
              {site.photos.map(p => (
                <figure key={p.id}>
                  <button type="button" className="photo-open" aria-label={`${t('Open photo')}: ${p.caption || p.room || niceDate(p.day)}`} onClick={() => setOpen(p)}><Photo job={job.id} id={p.id} size="small" /></button>
                  <figcaption className="small">
                    <span>{p.room || p.caption || niceDate(p.day)}</span>
                    {!staff && <button type="button" className="btn btn-ghost" disabled={!!busy} aria-pressed={p.shared} title={t(p.shared ? 'Your client sees this' : 'Only you see this')} aria-label={`${t('Show to client')}: ${p.room || niceDate(p.day)}`} onClick={() => void run(() => saveSitePhoto(job.id, p.id, { shared: !p.shared }))}>
                      {p.shared ? <Eye size={18} className="tone-ok" /> : <EyeOff size={18} />}
                    </button>}
                  </figcaption>
                </figure>
              ))}
            </div>
          </>
        )}
      </div>
      {open && (
        <PhotoView
          key={open.id} job={job.id} photo={open} busy={!!busy} canDelete={!staff} onClose={() => setOpen(null)}
          onSave={async patch => { if (await run(() => saveSitePhoto(job.id, open.id, patch))) setOpen(null); }}
          onDelete={async () => { if (window.confirm(t('Delete this photo for good?')) && await run(() => deleteSitePhoto(job.id, open.id))) setOpen(null); }}
        />
      )}
    </details>
  );
}

/** A photo needs the sign-in to be read, so it is fetched and shown from memory. */
function Photo({ job, id, size }: { job: number; id: number; size: 'small' | 'full' }) {
  const [url, setUrl] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let made: string | null = null;
    let live = true;
    sitePhotoUrl(job, id, size)
      .then(u => { if (live) { made = u; setUrl(u); } else URL.revokeObjectURL(u); })
      .catch(() => { if (live) setFailed(true); });
    return () => { live = false; if (made) URL.revokeObjectURL(made); };
  }, [job, id, size]);
  if (failed) return <span className="photo-blank small">{t('Could not load')}</span>;
  return url ? <img src={url} alt="" /> : <span className="photo-blank"><LoaderCircle size={20} className="spinner" /></span>;
}

function PhotoView({ job, photo, busy, canDelete, onClose, onSave, onDelete }: {
  job: number; photo: SitePhoto; busy: boolean; canDelete: boolean; onClose: () => void; onSave: (patch: Partial<SitePhoto>) => Promise<void>; onDelete: () => Promise<void>;
}) {
  const [caption, setCaption] = useState(photo.caption);
  const [room, setRoom] = useState(photo.room);
  useEffect(() => {
    const close = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose(); };
    window.addEventListener('keydown', close);
    return () => window.removeEventListener('keydown', close);
  }, [onClose]);
  return (
    <div className="photo-view" role="dialog" aria-modal="true" aria-label={t('Photo')}>
      <div className="photo-sheet">
        <div className="row" style={{ justifyContent: 'space-between' }}>
          <strong>{niceDate(photo.day)}</strong>
          <button type="button" className="btn btn-ghost" autoFocus aria-label={t('Close')} onClick={onClose}><X size={20} /></button>
        </div>
        <Photo job={job} id={photo.id} size="full" />
        <div className="quote-grid">
          <div className="field"><label htmlFor="pv-room">{t('Room')}</label><input id="pv-room" className="input" list="site-rooms" maxLength={80} value={room} onChange={e => setRoom(e.target.value)} /></div>
          <div className="field"><label htmlFor="pv-caption">{t('Caption')}</label><input id="pv-caption" className="input" maxLength={200} value={caption} onChange={e => setCaption(e.target.value)} /></div>
        </div>
        <div className="row">
          <button type="button" className="btn btn-primary" disabled={busy || (caption === photo.caption && room === photo.room)} onClick={() => void onSave({ caption, room })}>{t('Save the changes')}</button>
          {canDelete && <button type="button" className="btn btn-ghost" disabled={busy} onClick={() => void onDelete()}><Trash2 size={18} /> {t('Delete photo')}</button>}
        </div>
      </div>
    </div>
  );
}
