import { useState } from 'react';
import { FileDown, LoaderCircle, Send } from 'lucide-react';
import { t, tf } from '../i18n';
import { downloadJobPdf, friendlyError, sendQuoteVersion, withdrawQuoteVersion } from '../api';
import { VERSION_STATUS } from '../format';
import type { ClientJob } from '../types';

const money = (v: number) => new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', maximumFractionDigits: 0 }).format(v);

/** Fixed versions of the quote: send one, see what the client decided, and what has changed since. */
export function ApprovalPanel({ job, onJob }: { job: ClientJob; onJob: (job: ClientJob) => void }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const { versions, client_sees, changed, since_approved, approved_number } = job.approval;
  const next = (versions[0]?.number ?? 0) + 1;
  const shown = versions.find(v => v.number === client_sees);
  const canSend = changed === true || (changed === false && shown?.status === 'expired');

  const run = async (work: () => Promise<void>) => {
    setBusy(true); setError(null);
    try { await work(); } catch (err) { setError(friendlyError(err, t('That did not work. Try again.'))); } finally { setBusy(false); }
  };
  const send = () => {
    const open = shown && shown.status !== 'approved';
    const question = open
      ? tf('Send version {n}? It replaces version {old}, which the client will no longer be able to approve.', { n: next, old: shown.number })
      : tf('Send version {n} for approval? Its price and terms are fixed from now on.', { n: next });
    if (window.confirm(question)) void run(async () => onJob(await sendQuoteVersion(job.id)));
  };

  return (
    <div className="stack" style={{ gap: 10, borderTop: '1px solid var(--border)', paddingTop: 12 }}>
      <strong>{t('Client approval')}</strong>
      {versions.length === 0 && (
        <p className="small muted">{t('Send a fixed version for your client to approve on their link. Until you do, the link shows the price as you edit it.')}</p>
      )}
      {error && <div className="notice notice-danger" role="alert">{error}</div>}

      {changed === true && shown && (
        <div className="notice notice-warn" role="status">
          {tf('You have changed the job since version {n}. Your client still sees version {n}.', { n: shown.number })}
        </div>
      )}
      {changed === true && since_approved && (since_approved.rows.length > 0 || since_approved.by !== 0) && (
        <table className="cut quote-lines"><tbody>
          {since_approved.rows.map((r, i) => (
            <tr key={i}>
              <td><strong>{t(r.kind === 'added' ? 'New' : r.kind === 'removed' ? 'Removed' : 'Changed')}</strong> · {r.room}: {r.label.replace(' at INR ', ' at ₹')}</td>
              <td className="num">{r.now - r.was > 0 ? '+' : ''}{money(r.now - r.was)}</td>
            </tr>
          ))}
          <tr className="quote-total">
            <td><strong>{tf('Change since version {n}, with tax', { n: approved_number ?? '' })}</strong></td>
            <td className="num"><strong>{since_approved.by > 0 ? '+' : ''}{money(since_approved.by)}</strong></td>
          </tr>
        </tbody></table>
      )}
      {canSend && (
        <button type="button" className="btn btn-primary" disabled={busy} onClick={send} style={{ alignSelf: 'flex-start' }}>
          {busy ? <LoaderCircle size={18} className="spinner" /> : <Send size={18} />} {tf('Send version {n} for approval', { n: next })}
        </button>
      )}

      {versions.map(v => {
        const status = VERSION_STATUS[v.status];
        return (
          <div key={v.number} className="version-row">
            <div className="row" style={{ justifyContent: 'space-between' }}>
              <span><strong>{tf('Version {n}', { n: v.number })}</strong> · <span className="num">{money(v.grand)}</span></span>
              <span className={`small tone-${status.tone}`}><strong>{t(status.label)}</strong></span>
            </div>
            <p className="small muted">
              {tf('Sent {when}', { when: v.sent })}
              {v.decided && ` · ${v.status === 'approved' ? tf('Approved by {who}, {when}', { who: v.by ?? '', when: v.decided }) : tf('Answered by {who}, {when}', { who: v.by ?? '', when: v.decided })}`}
            </p>
            {v.message && <p className="small" style={{ whiteSpace: 'pre-line' }}>“{v.message}”</p>}
            <div className="row">
              <button type="button" className="linklike" disabled={busy} onClick={() => void run(() => downloadJobPdf(job.id, job.name, v.number))}><FileDown size={14} /> {t('PDF')}</button>
              {(v.status === 'sent' || v.status === 'changes' || v.status === 'expired') && (
                <button
                  type="button" className="linklike" disabled={busy}
                  onClick={() => { if (window.confirm(tf('Take back version {n}? Your client will not be able to approve it.', { n: v.number }))) void run(async () => onJob(await withdrawQuoteVersion(job.id, v.number))); }}
                >{t('Take it back')}</button>
              )}
            </div>
          </div>
        );
      })}
    </div>
  );
}
