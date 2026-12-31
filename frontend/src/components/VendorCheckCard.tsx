import { useEffect, useState } from 'react';
import { ClipboardCopy, LoaderCircle, Scale } from 'lucide-react';
import { t, tf } from '../i18n';
import { friendlyError, getVendorCheck, saveVendorCheck } from '../api';
import type { ProcessResult, VendorCheck, VendorCheckRow, VendorCheckSettings } from '../types';

interface Props {
  projectId: number;
  /** A new plan or a changed order list means a new comparison. */
  result: ProcessResult;
  orderVersion: number;
}

type Entry = { quantity: string; rate: string };
interface Draft { vendor: string; sheet_unit: 'sheets' | 'sqft'; lines: Record<string, Entry> }

const toDraft = (s: VendorCheckSettings): Draft => ({
  vendor: s.vendor,
  sheet_unit: s.sheet_unit,
  lines: Object.fromEntries(Object.entries(s.lines).map(([k, v]) => [k, { quantity: String(v.quantity), rate: v.rate === null ? '' : String(v.rate) }])),
});

const unitName = (unit: VendorCheckRow['unit']) => ({ sheets: t('sheets'), sqft: t('sq ft'), m: 'm', nos: t('nos') })[unit];
const amount = (value: number) => new Intl.NumberFormat('en-IN', { maximumFractionDigits: 2 }).format(value);

function verdict(row: VendorCheckRow, money: (v: number) => string): { tone: string; text: string } | null {
  const extra = `${amount(Math.abs(row.extra))} ${unitName(row.unit)}`;
  switch (row.status) {
    case 'match': return { tone: 'ok', text: t('In line with the plan.') };
    case 'fair': return { tone: 'ok', text: tf('{extra} more than the plan. A fair allowance.', { extra }) };
    case 'ask': return {
      tone: 'warn',
      text: tf('{extra} more than the plan. Ask what it is for.', { extra }) + (row.extra_cost ? ` ${tf('Worth {money} at their rate.', { money: money(row.extra_cost) })}` : ''),
    };
    case 'tight': return { tone: 'warn', text: tf('{extra} less than the plan. Possible only with a tighter layout.', { extra }) };
    case 'short': return { tone: 'danger', text: tf('{extra} less than the plan. Not enough for these parts.', { extra }) };
    case 'unsure': return { tone: 'muted', text: t('Different, but our number is only a suggestion. Set your own in the order list first.') };
    default: return null;
  }
}

export function VendorCheckCard({ projectId, result, orderVersion }: Props) {
  const [check, setCheck] = useState<VendorCheck | null>(null);
  /** Unsaved typing. Null while it matches what is saved, so a reload never wipes it. */
  const [edits, setEdits] = useState<Draft | null>(null);
  const [busy, setBusy] = useState(false);
  const [copied, setCopied] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let live = true;
    getVendorCheck(projectId)
      .then(c => { if (live) { setCheck(c); setCopied(false); setError(null); } })
      .catch(err => { if (live) setError(friendlyError(err, t('Could not load the vendor check.'))); });
    return () => { live = false; };
  }, [projectId, result, orderVersion]);

  const draft = edits ?? (check ? toDraft(check.settings) : null);
  const money = (v: number) => new Intl.NumberFormat('en-IN', { style: 'currency', currency: check?.currency || 'INR', maximumFractionDigits: 0 }).format(v);
  const patch = (p: Partial<Draft>) => { if (draft) { setCopied(false); setEdits({ ...draft, ...p }); } };
  const setLine = (key: string, p: Partial<Entry>) =>
    draft && patch({ lines: { ...draft.lines, [key]: { ...(draft.lines[key] || { quantity: '', rate: '' }), ...p } } });

  const save = async () => {
    if (!draft || !check) return;
    setBusy(true); setError(null);
    try {
      // Only lines the plan still has are sent, so old ones are cleared here.
      const lines = Object.fromEntries(check.rows.filter(r => draft.lines[r.key]?.quantity).map(r => {
        const { quantity, rate } = draft.lines[r.key];
        return [r.key, { quantity: Number(quantity), rate: rate ? Number(rate) : null }];
      }));
      setCheck(await saveVendorCheck(projectId, { vendor: draft.vendor, sheet_unit: draft.sheet_unit, lines }));
      setEdits(null);
    } catch (err) {
      setError(friendlyError(err, t('Could not save the vendor check.')));
    } finally {
      setBusy(false);
    }
  };
  const copy = async () => {
    if (!check) return;
    setError(null);
    try { await navigator.clipboard.writeText(check.message); setCopied(true); }
    catch { setError(t('Could not copy. Select the message and copy it yourself.')); }
  };

  const heading = check && check.checked > 0
    ? ` · ${check.questions ? tf('{count} to ask about', { count: check.questions }) : t('Looks fine')}` : '';

  return (
    <details className="more card">
      <summary><Scale size={18} /> {t("Check a vendor's quote")}{heading}</summary>
      <div className="stack" style={{ marginTop: 8 }}>
        <p className="small muted">{t('Type the quantities from a carpenter or vendor to compare them with this plan. Leave a line empty if they did not quote it.')}</p>
        {error && <div className="notice notice-danger" role="alert">{error}</div>}
        {check?.warnings.map(w => <div key={w} className="notice notice-warn" role="status">{w}</div>)}
        {!!check?.dropped && <div className="notice notice-warn" role="status">{t('Some numbers you typed are for lines that are no longer in the order list, so they are left out.')}</div>}

        {check && draft && (
          <>
            <div className="field">
              <label htmlFor="vc-vendor">{t('Vendor name')}</label>
              <input id="vc-vendor" className="input" maxLength={80} value={draft.vendor} onChange={e => patch({ vendor: e.target.value })} />
            </div>
            <div className="field">
              <span className="field-label" id="vc-unit">{t('They quote boards in')}</span>
              <div className="chips" role="group" aria-labelledby="vc-unit">
                {(['sheets', 'sqft'] as const).map(u => (
                  <button key={u} type="button" className="chip" aria-pressed={draft.sheet_unit === u} onClick={() => patch({ sheet_unit: u })}>{unitName(u)}</button>
                ))}
              </div>
            </div>

            <div className="band-list">
              {check.rows.map(row => {
                const entry = draft.lines[row.key] || { quantity: '', rate: '' };
                const isSheet = row.group === 'Board' || row.group === 'Laminate';
                const unit = unitName(isSheet ? draft.sheet_unit : row.unit);
                const result = edits ? null : verdict(row, money);
                return (
                  <div key={row.key} className="vendor-row">
                    <span className="vendor-name">
                      <strong>{row.name}</strong>
                      {/* After a change of unit the plan's number is right again once saved. */}
                      {(!isSheet || draft.sheet_unit === row.unit) && <span className="small muted num"> {tf('Plan: {amount}', { amount: `${amount(row.plan)} ${unitName(row.unit)}` })}</span>}
                    </span>
                    <div className="field">
                      <label htmlFor={`vq-${row.key}`} className="small">{tf('Their quantity ({unit})', { unit })}</label>
                      <input id={`vq-${row.key}`} className="input num" type="number" inputMode="decimal" min={0} step="any" value={entry.quantity} onChange={e => setLine(row.key, { quantity: e.target.value })} />
                    </div>
                    <div className="field">
                      <label htmlFor={`vr-${row.key}`} className="small">{t('Rate each, if given')}</label>
                      <input id={`vr-${row.key}`} className="input num" type="number" inputMode="decimal" min={0} step="any" value={entry.rate} onChange={e => setLine(row.key, { rate: e.target.value })} />
                    </div>
                    {result && <p className={`small vendor-verdict tone-${result.tone}`}>{result.text}</p>}
                  </div>
                );
              })}
            </div>
            {!check.rows.some(r => r.group === 'Laminate') && (
              <p className="small muted">{t('To check laminate too, choose it for each part in the order list first.')}</p>
            )}

            {edits ? (
              <button type="button" className="btn btn-primary btn-block" disabled={busy} onClick={() => void save()}>
                {busy ? <><LoaderCircle size={18} className="spinner" /> {t('Working…')}</> : t('Compare with the plan')}
              </button>
            ) : check.checked > 0 && (
              <>
                {check.extra_cost > 0 && (
                  <p><strong>{tf('Extra to ask about: {money}', { money: money(check.extra_cost) })}</strong>
                    {!check.extra_cost_complete && <span className="small muted"> {t('Lines without a rate are not included.')}</span>}
                  </p>
                )}
                {check.message ? (
                  <>
                    <div className="field">
                      <label htmlFor="vc-message">{t('Message to your vendor')}</label>
                      <textarea id="vc-message" className="input" readOnly rows={8} value={check.message} />
                    </div>
                    <button type="button" className="btn btn-primary" onClick={() => void copy()} style={{ alignSelf: 'flex-start' }}>
                      <ClipboardCopy size={18} /> {copied ? t('Copied') : t('Copy the message')}
                    </button>
                  </>
                ) : <div className="notice notice-ok" role="status">{t('Nothing to ask about in the lines you entered.')}</div>}
              </>
            )}
            <p className="small muted">{t('A gap is a question, not proof. The vendor may be quoting extra work or cutting by hand. One extra sheet, or 10%, is treated as fair. Rates are not judged.')}</p>
          </>
        )}
      </div>
    </details>
  );
}
