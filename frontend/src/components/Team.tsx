import { useEffect, useState } from 'react';
import { ClipboardCopy, LayoutGrid, LoaderCircle, UserPlus, Users, X } from 'lucide-react';
import { t, tf } from '../i18n';
import {
  changeTeamRole, friendlyError, getTeam, inviteToTeam, joinTeam, readInvite, removeFromTeam, withdrawInvite,
} from '../api';
import type { SaaSUser, Team, TeamInviteInfo, TeamRole } from '../types';

const ROLE: Record<TeamRole, string> = { partner: 'Partner', staff: 'Staff' };

/** The owner's list of people who share the firm's work. */
export function TeamCard() {
  const [team, setTeam] = useState<Team | null>(null);
  const [email, setEmail] = useState('');
  const [role, setRole] = useState<TeamRole>('staff');
  const [busy, setBusy] = useState(false);
  const [copied, setCopied] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);

  const run = async (work: () => Promise<Team>) => {
    setBusy(true); setError(null); setCopied(null);
    try { setTeam(await work()); return true; }
    catch (err) { setError(friendlyError(err, t('That did not work. Try again.'))); return false; }
    finally { setBusy(false); }
  };
  const copy = async (id: number, link: string) => {
    const full = `${window.location.origin}${link}`;
    try { await navigator.clipboard.writeText(full); setCopied(id); } catch { window.prompt(t('Copy this link:'), full); }
  };

  return (
    <details className="more card" onToggle={e => { if (e.currentTarget.open && !team) void run(getTeam); }}>
      <summary><Users size={18} /> {t('Your team')}{team && team.members.length > 0 ? ` · ${team.members.length}` : ''}</summary>
      <div className="stack" style={{ marginTop: 8 }}>
        <p className="small muted">{t('Give each person their own sign-in. Everyone works on the same clients and cutting plans.')}</p>
        <ul className="small" style={{ margin: 0, paddingLeft: 20 }}>
          <li><strong>{t('Partner')}</strong>: {t('sees everything you see, including prices, costs and profit.')}</li>
          <li><strong>{t('Staff')}</strong>: {t('works on cutting plans, deliveries, site tasks and photos, and sees no prices or payments.')}</li>
        </ul>
        {error && <div className="notice notice-danger" role="alert">{error}</div>}
        {!team && busy && <LoaderCircle size={22} className="spinner" />}
        {team && (
          <>
            {team.members.map(m => (
              <div key={m.id} className="team-row">
                <span className="team-email">{m.email}</span>
                <select className="input" aria-label={tf('Role of {email}', { email: m.email })} value={m.role} disabled={busy} onChange={e => void run(() => changeTeamRole(m.id, e.target.value as TeamRole))}>
                  <option value="staff">{t('Staff')}</option><option value="partner">{t('Partner')}</option>
                </select>
                <button type="button" className="btn btn-ghost" disabled={busy} aria-label={`${t('Remove')} ${m.email}`} onClick={() => { if (window.confirm(tf('Remove {email}? They lose access at once. The work they did stays with you.', { email: m.email }))) void run(() => removeFromTeam(m.id)); }}><X size={18} /></button>
              </div>
            ))}
            {team.invites.map(i => (
              <div key={`i${i.id}`} className="team-row">
                <span className="team-email">{i.email}<br /><span className="small muted">{tf('Invited as {role}', { role: t(ROLE[i.role]) })}</span></span>
                <button type="button" className="btn" onClick={() => void copy(i.id, i.link)}><ClipboardCopy size={16} /> {copied === i.id ? t('Copied') : t('Copy the link')}</button>
                <button type="button" className="btn btn-ghost" disabled={busy} aria-label={`${t('Take back the invitation')}: ${i.email}`} onClick={() => void run(() => withdrawInvite(i.id))}><X size={18} /></button>
              </div>
            ))}
            {team.members.length + team.invites.length < team.limit ? (
              <form className="quote-grid" onSubmit={e => { e.preventDefault(); void run(() => inviteToTeam(email.trim(), role)).then(ok => { if (ok) setEmail(''); }); }}>
                <div className="field"><label htmlFor="team-email">{t('Their email')}</label><input id="team-email" className="input" type="email" required value={email} onChange={e => setEmail(e.target.value)} /></div>
                <div className="field">
                  <label htmlFor="team-role">{t('They join as')}</label>
                  <select id="team-role" className="input" value={role} onChange={e => setRole(e.target.value as TeamRole)}>
                    <option value="staff">{t('Staff')}</option><option value="partner">{t('Partner')}</option>
                  </select>
                </div>
                <button type="submit" className="btn btn-primary" disabled={busy} style={{ alignSelf: 'end' }}><UserPlus size={18} /> {t('Invite')}</button>
              </form>
            ) : <p className="small muted">{tf('A team can have {n} people besides you.', { n: team.limit })}</p>}
            <p className="small muted">{team.sends_email
              ? t('We email them a link that works once, for 7 days. You can also copy it and send it yourself. They must join with the email you typed.')
              : t('Press Invite, then copy the link and send it to them yourself. It works once, for 7 days, and only for the email you typed.')}</p>
          </>
        )}
      </div>
    </details>
  );
}

/** What a person sees when they open an invitation link. */
export function JoinView({ token, onJoined, onLeave }: { token: string; onJoined: (user: SaaSUser) => void; onLeave: () => void }) {
  const [info, setInfo] = useState<TeamInviteInfo | null>(null);
  const [password, setPassword] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    let live = true;
    readInvite(token)
      .then(i => { if (live) setInfo(i); })
      .catch(err => { if (live) setError(friendlyError(err, t('This invitation has expired or was already used. Ask for a new one.'))); });
    return () => { live = false; };
  }, [token]);
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true); setError(null);
    try { onJoined(await joinTeam(token, password)); }
    catch (err) { setError(friendlyError(err, t('That did not work. Try again.'))); }
    finally { setBusy(false); }
  };
  return (
    <main className="page page-auth">
      <div className="auth-hero"><span className="brand-mark auth-mark" aria-hidden="true"><LayoutGrid size={28} /></span></div>
      <section className="card stack">
        {info ? (
          <>
            <h1>{tf('Join {firm}', { firm: info.firm })}</h1>
            <p className="muted">{tf('You are joining as {role} with {email}.', { role: t(ROLE[info.role]), email: info.email })}</p>
            <form className="stack" onSubmit={e => void submit(e)}>
              <input type="email" value={info.email} readOnly hidden autoComplete="username" />
              <div className="field">
                <label htmlFor="join-password">{t(info.has_account ? 'The password of your Boardline account' : 'Choose a password')}</label>
                <input
                  id="join-password" className="input" type="password" required minLength={info.has_account ? 1 : 8} value={password}
                  autoComplete={info.has_account ? 'current-password' : 'new-password'} placeholder={info.has_account ? '' : t('At least 8 characters')}
                  onChange={e => setPassword(e.target.value)}
                />
              </div>
              {error && <div className="notice notice-danger" role="alert">{error}</div>}
              <button type="submit" className="btn btn-primary btn-lg btn-block" disabled={busy}>{busy ? <LoaderCircle size={20} className="spinner" /> : <UserPlus size={20} />} {t('Join the team')}</button>
            </form>
            <p className="muted small" style={{ textAlign: 'center' }}>
              {t('By joining you agree to the')} <a href="/terms.html" target="_blank" rel="noopener">{t('Terms')}</a> {t('and')} <a href="/privacy.html" target="_blank" rel="noopener">{t('Privacy Policy')}</a>.
            </p>
          </>
        ) : error ? <div className="notice notice-danger" role="alert">{error}</div> : <LoaderCircle size={28} className="spinner" />}
        <button type="button" className="linklike" onClick={onLeave}>{t('Go to Boardline')}</button>
      </section>
    </main>
  );
}
