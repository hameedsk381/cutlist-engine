import { useState } from 'react';
import { House, LoaderCircle, Pencil, RotateCcw } from 'lucide-react';
import { t, tf } from '../i18n';
import type { HomeInfo, HomeUnitInput, SaaSProject } from '../types';

interface FormProps {
  projects: SaaSProject[];
  /** The units of a home being edited. Omit to make a new home. */
  initial?: HomeUnitInput[];
  busy: boolean;
  onSubmit: (name: string, units: HomeUnitInput[]) => void;
  onCancel: () => void;
}

/** Pick finished projects, how many of each, and what to call them on the labels. */
export function HomeForm({ projects, initial, busy, onSubmit, onCancel }: FormProps) {
  const [name, setName] = useState('');
  const [chosen, setChosen] = useState<Record<number, { quantity: number; name: string }>>(
    () => Object.fromEntries((initial || []).map(u => [u.project_id, { quantity: u.quantity, name: u.name }])),
  );
  const usable = projects.filter(p => !p.is_home && p.job?.status === 'done' && !p.job.gated);
  const units = usable.filter(p => chosen[p.id]).map(p => ({ project_id: p.id, ...chosen[p.id] }));
  const count = units.reduce((n, u) => n + u.quantity, 0);
  const set = (id: number, patch: Partial<{ quantity: number; name: string }>) =>
    setChosen(c => ({ ...c, [id]: { ...c[id], ...patch } }));
  const toggle = (p: SaaSProject) => setChosen(c => {
    if (!c[p.id]) return { ...c, [p.id]: { quantity: 1, name: p.name.replace(/:/g, ' ').slice(0, 40).trim() } };
    const next = { ...c };
    delete next[p.id];
    return next;
  });

  return (
    <form className="stack" onSubmit={e => { e.preventDefault(); if (units.length) onSubmit(name, units); }}>
      <p className="small muted">{t('Pick the finished projects that belong to one home. Their parts are planned together on shared sheets, with one order list and one quote.')}</p>
      {!initial && (
        <div className="field">
          <label htmlFor="home-name">{t('Name of the home')}</label>
          <input id="home-name" className="input" maxLength={120} value={name} placeholder={t('Example: Rao residence, 3 BHK')} onChange={e => setName(e.target.value)} />
        </div>
      )}
      {usable.length === 0 && <p>{t('You need at least one finished project first.')}</p>}
      <div className="band-list">
        {usable.map(p => {
          const unit = chosen[p.id];
          return (
            <div key={p.id} className="home-unit">
              <label className="grain-toggle">
                <input type="checkbox" checked={!!unit} onChange={() => toggle(p)} /> <strong>{p.name}</strong>
              </label>
              {unit && (
                <div className="home-unit-fields">
                  <div className="field">
                    <label className="small" htmlFor={`hu-name-${p.id}`}>{t('Name on the labels')}</label>
                    <input id={`hu-name-${p.id}`} className="input" maxLength={40} value={unit.name} onChange={e => set(p.id, { name: e.target.value })} />
                  </div>
                  <div className="field">
                    <label className="small" htmlFor={`hu-qty-${p.id}`}>{t('How many')}</label>
                    <input
                      id={`hu-qty-${p.id}`} className="input num" type="number" inputMode="numeric" min={1} max={20} step={1} value={unit.quantity}
                      onChange={e => set(p.id, { quantity: Math.min(20, Math.max(1, Math.floor(Number(e.target.value) || 1))) })}
                    />
                  </div>
                </div>
              )}
            </div>
          );
        })}
      </div>
      <div className="row">
        <button type="submit" className="btn btn-primary" disabled={busy || !units.length}>
          {busy ? <LoaderCircle size={18} className="spinner" /> : <House size={18} />}
          {initial ? t('Plan the home again') : tf('Plan {count} units together', { count })}
        </button>
        <button type="button" className="btn btn-ghost" onClick={onCancel}>{t('Cancel')}</button>
      </div>
    </form>
  );
}

interface CardProps {
  home: HomeInfo;
  projects: SaaSProject[];
  busy: boolean;
  onChange: (units: HomeUnitInput[]) => void;
}

const STATES: Record<string, string> = {
  changed: 'Changed since this plan',
  not_ready: 'Its own plan is not ready',
  deleted: 'Project deleted',
};

/** On a home's plan page: its units, what planning together saves, and whether the plan is out of date. */
export function HomeCard({ home, projects, busy, onChange }: CardProps) {
  const [editing, setEditing] = useState(false);
  const units = home.units.map(({ project_id, name, quantity }) => ({ project_id, name, quantity }));
  const saved = home.sheets_apart !== null && home.sheets_together !== null ? home.sheets_apart - home.sheets_together : 0;
  const gone = home.units.some(u => u.state === 'deleted');
  const waiting = home.units.some(u => u.state === 'not_ready');

  return (
    <section className="card">
      <h2 className="row" style={{ gap: 8 }}><House size={20} /> {t('Units in this home')}</h2>
      <div className="stack" style={{ marginTop: 8 }}>
        {editing ? (
          <HomeForm projects={projects} initial={units} busy={busy} onSubmit={(_, next) => onChange(next)} onCancel={() => setEditing(false)} />
        ) : (
          <>
            <ul className="home-list">
              {home.units.map(u => (
                <li key={u.project_id}>
                  <span><strong>{u.name}</strong>{u.quantity > 1 && ` × ${u.quantity}`}</span>
                  {u.state !== 'ok' && <span className="small" style={{ color: 'var(--warn)' }}>{t(STATES[u.state])}</span>}
                </li>
              ))}
            </ul>
            {saved > 0 && (
              <div className="notice notice-ok" role="status">
                {tf('Planned together: {together} sheets instead of {apart}. That saves {saved}.', { together: home.sheets_together!, apart: home.sheets_apart!, saved })}
              </div>
            )}
            <p className="small muted">{t("Give the workshop this plan only. The units' own plans use different sheets, so cutting from both would waste board.")}</p>
            {home.notes.map(n => <p key={n} className="small" style={{ color: 'var(--warn)' }}>{n}</p>)}
            {!home.up_to_date && !gone && !waiting && (
              <div className="notice notice-warn" role="status">{t('A unit has changed, so this plan is out of date. Plan it again before you order or cut.')}</div>
            )}
            {gone && <p className="small muted">{t('This plan still works, but it cannot be made again until you remove the deleted unit.')}</p>}
            <div className="row">
              {!home.up_to_date && !gone && !waiting && (
                <button type="button" className="btn btn-primary" disabled={busy} onClick={() => onChange(units)}>
                  <RotateCcw size={18} /> {t('Plan the home again')}
                </button>
              )}
              <button type="button" className="btn" disabled={busy} onClick={() => setEditing(true)}><Pencil size={18} /> {t('Change the units')}</button>
            </div>
          </>
        )}
      </div>
    </section>
  );
}
