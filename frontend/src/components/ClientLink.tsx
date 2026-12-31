import { useState } from 'react';
import { ClipboardCopy, ExternalLink, LoaderCircle } from 'lucide-react';
import { t } from '../i18n';
import { friendlyError } from '../api';

interface Props {
  url: string | null;
  /** Shown when the client would find no price behind the link. */
  warning: string | null;
  /** What is behind the link, when it is not simply today's quote. */
  description?: string;
  onMake: () => Promise<string>;
  onTurnOff: () => Promise<void>;
  onUrl: (url: string | null) => void;
}

/** The client's own link: make it, copy it, look at it, turn it off. */
export function ClientLink({ url, warning, description, onMake, onTurnOff, onUrl }: Props) {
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
      <p className="small muted">{description ?? t('Shows your studio details, what the job covers and the price, always up to date. It opens without signing in.')}</p>
      {warning && <p className="small" style={{ color: 'var(--warn)' }}>{warning}</p>}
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
                  void run(async () => { await onTurnOff(); onUrl(null); });
                }
              }}
            >{t('Turn the link off')}</button>
          </div>
        </>
      ) : (
        <button type="button" className="btn" disabled={busy} style={{ alignSelf: 'flex-start' }} onClick={() => void run(async () => onUrl(await onMake()))}>
          {busy ? <LoaderCircle size={18} className="spinner" /> : <ExternalLink size={18} />} {t('Make the link')}
        </button>
      )}
    </div>
  );
}
