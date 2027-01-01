import { useEffect, useState } from 'react';
import { ClipboardCopy, ExternalLink, Hammer, LoaderCircle } from 'lucide-react';
import { t, tf } from '../i18n';
import { createWorkshopLink, deleteWorkshopLink, friendlyError, getWorkshopLink, saveWorkshopNote } from '../api';
import type { ProcessResult, WorkshopLink } from '../types';

interface Props {
  projectId: number;
  /** A new plan or a changed order list can mean a new version. */
  result: ProcessResult;
  orderVersion: number;
  /** Staff can make and send the link, but not turn it off. */
  canTurnOff: boolean;
}

/** A link for the carpenter: the plan and its files, with no prices. Separate from the client's link. */
export function WorkshopCard({ projectId, result, orderVersion, canTurnOff }: Props) {
  const [link, setLink] = useState<WorkshopLink | null>(null);
  /** Unsaved typing in the note. Null while it matches what is saved. */
  const [note, setNote] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [copied, setCopied] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let live = true;
    getWorkshopLink(projectId)
      .then(l => { if (live) setLink(l); })
      .catch(err => { if (live) setError(friendlyError(err, t('Could not load the workshop link.'))); });
    return () => { live = false; };
  }, [projectId, result, orderVersion]);

  const run = async (work: () => Promise<WorkshopLink>) => {
    setBusy(true); setError(null); setCopied(false);
    try { setLink(await work()); return true; }
    catch (err) { setError(friendlyError(err, t('That did not work. Try again.'))); return false; }
    finally { setBusy(false); }
  };
  const address = link?.url ? `${window.location.origin}${link.url}` : '';
  const copy = async () => {
    setError(null);
    try { await navigator.clipboard.writeText(address); setCopied(true); }
    catch { setError(t('Could not copy. Select the link and copy it yourself.')); }
  };
  const turnOff = () => {
    if (window.confirm(t('Turn this link off? The workshop will not be able to open it any more, and a new link will have a different address.'))) {
      void run(() => deleteWorkshopLink(projectId));
    }
  };

  return (
    <details className="more card">
      <summary><Hammer size={18} /> {t('Link for the workshop')}{link?.version && link.url ? ` · ${tf('version {n}', { n: link.version })}` : ''}</summary>
      <div className="stack" style={{ marginTop: 8 }}>
        <p className="small muted">{t('Your carpenter sees the sheets, cutting order, parts, labels and machine files. No prices, costs or client name. It opens without signing in, in English or Hindi.')}</p>
        {error && <div className="notice notice-danger" role="alert">{error}</div>}
        {!!link?.part_of_homes.length && (
          <div className="notice notice-warn" role="status">
            {tf('This unit is part of {homes}. Send the workshop that link instead, because the sheets are different.', { homes: link.part_of_homes.join(', ') })}
          </div>
        )}
        {link && !link.url && (
          <button type="button" className="btn btn-primary" disabled={busy} onClick={() => void run(() => createWorkshopLink(projectId))} style={{ alignSelf: 'flex-start' }}>
            {busy ? <LoaderCircle size={18} className="spinner" /> : <Hammer size={18} />} {t('Make the link')}
          </button>
        )}
        {link?.url && (
          <>
            <div className="field">
              <label htmlFor="ws-link">{t('Workshop link')}</label>
              <input id="ws-link" className="input" readOnly value={address} onFocus={e => e.target.select()} />
            </div>
            <div className="row">
              <button type="button" className="btn btn-primary" onClick={() => void copy()}><ClipboardCopy size={18} /> {copied ? t('Copied') : t('Copy the link')}</button>
              <a className="btn" href={link.url} target="_blank" rel="noreferrer"><ExternalLink size={18} /> {t('See what they see')}</a>
            </div>
            {link.version && (
              <p className="small muted">
                {tf('They see version {n} from {date}. The link always shows your current plan, and the version goes up when the cutting changes, so they can tell an old printout.', { n: link.version, date: link.date ?? '' })}
              </p>
            )}
            <div className="field">
              <label htmlFor="ws-note">{t('Note for the workshop')}</label>
              <textarea id="ws-note" className="input" rows={3} maxLength={1000} value={note ?? link.note} placeholder={t('Example: Match the grain across both shutters')} onChange={e => setNote(e.target.value)} />
            </div>
            <div className="row">
              {note !== null && note !== link.note && (
                <button type="button" className="btn btn-primary" disabled={busy} onClick={() => void run(() => saveWorkshopNote(projectId, note)).then(ok => { if (ok) setNote(null); })}>{t('Save the note')}</button>
              )}
              {canTurnOff && <button type="button" className="btn btn-ghost" disabled={busy} onClick={turnOff}>{t('Turn the link off')}</button>}
            </div>
            <p className="small muted">{t('Anyone with this link can open it. Do not put prices in the note or in the project name.')}</p>
          </>
        )}
      </div>
    </details>
  );
}
