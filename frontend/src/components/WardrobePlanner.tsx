import { useState } from 'react';
import { ChevronRight, CircleCheck, Info, LoaderCircle, Shirt, Sparkles, TriangleAlert } from 'lucide-react';
import { friendlyError, planWardrobe, readWardrobeBrief } from '../api';
import { t, tf } from '../i18n';
import type { DesignInput, WardrobeBrief, WardrobePlan } from '../types';
import Counter from './Counter';

interface Props {
  design: DesignInput;
  aiEnabled: boolean;
  onPlan: (design: DesignInput) => void;
}

const QUESTIONS: Record<string, string> = {
  width: 'How wide can it be?',
  height: 'How high can it be?',
  long: 'How many long clothes, like gowns and long kurtas?',
  short: 'How many shirts, trousers and jackets on hangers?',
  sarees: 'How many sarees on hangers?',
};
const FOLDED: { value: WardrobeBrief['folded']; label: string }[] = [
  { value: 'none', label: 'None' }, { value: 'some', label: 'Some' }, { value: 'lots', label: 'Lots' },
];

/** The wardrobe skill: the client's clothes in, a wardrobe to adjust out. */
export default function WardrobePlanner({ design, aiEnabled, onPlan }: Props) {
  const [brief, setBrief] = useState<WardrobeBrief>({ long: 0, short: 0, sarees: 0, folded: 'some', drawers: 2 });
  const [words, setWords] = useState('');
  const [ask, setAsk] = useState<string[]>([]);
  const [busy, setBusy] = useState<'read' | 'plan' | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [plan, setPlan] = useState<WardrobePlan | null>(null);

  const set = (change: Partial<WardrobeBrief>) => {
    setBrief({ ...brief, ...change });
    setAsk(ask.filter(field => !(field in change)));
  };
  const pieces = (field: 'long' | 'short' | 'sarees', label: string) => (
    <label className="mm-field">
      <span className="field-label">{label}</span>
      <input className="input num" type="number" inputMode="numeric" min={0} max={500} value={brief[field] || ''} placeholder="0"
        onChange={e => { const n = parseInt(e.target.value, 10); set({ [field]: Number.isFinite(n) && n > 0 ? n : 0 }); }} />
    </label>
  );

  const read = async () => {
    setBusy('read');
    setError(null);
    try {
      const found = await readWardrobeBrief(words.trim());
      const { width, height, depth, ...clothes } = found.brief;
      setBrief({ ...brief, ...clothes });
      setAsk(found.ask);
      if (width || height || depth) {
        onPlan({ ...design, width: width ?? design.width, height: height ?? design.height, depth: depth ?? design.depth });
      }
    } catch (err) {
      setError(friendlyError(err, t('We could not read that. Fill in the numbers below instead.')));
    } finally {
      setBusy(null);
    }
  };

  const make = async () => {
    setBusy('plan');
    setError(null);
    try {
      const made = await planWardrobe({ ...brief, width: design.width, height: design.height, depth: design.depth, thickness: design.thickness });
      setPlan(made);
      onPlan(made.design);
    } catch (err) {
      setPlan(null);
      setError(friendlyError(err, t('We could not plan this wardrobe. Check the sizes.')));
    } finally {
      setBusy(null);
    }
  };

  const shortOf = plan ? plan.short_of.long + plan.short_of.short : 0;
  return (
    <details className="card planner">
      <summary><Shirt size={18} /> <strong>{t('Plan it from the clothes')}</strong><ChevronRight size={18} className="planner-chevron" /></summary>
      <div className="stack">
        <p className="small muted">{t('Say what has to fit. We set the sections, rails, shelves and drawers, and you can change anything after.')}</p>

        {aiEnabled && (
          <div className="field">
            <label htmlFor="client-words">{t('What did your client say?')}</label>
            <textarea id="client-words" className="textarea" value={words} maxLength={3000} onChange={e => setWords(e.target.value)}
              placeholder={t('Example: 7 feet wide and 8 feet high. She has 20 sarees and 6 long gowns, he has 30 shirts. 3 drawers.')} />
            <button type="button" className="btn" style={{ alignSelf: 'flex-start' }} disabled={!!busy || words.trim().length < 5} onClick={() => void read()}>
              {busy === 'read' ? <LoaderCircle size={18} className="spinner" /> : <Sparkles size={18} />} {t('Fill in from these words')}
            </button>
          </div>
        )}
        {ask.length > 0 && (
          <div className="notice notice-info" role="status">
            <Info size={18} />
            <div><strong>{t('Ask your client:')}</strong><ul>{ask.map(field => <li key={field}>{t(QUESTIONS[field] ?? field)}</li>)}</ul></div>
          </div>
        )}

        <div className="section-fields">
          {pieces('long', t('Long clothes'))}
          {pieces('short', t('Shirts and trousers'))}
          {pieces('sarees', t('Sarees on hangers'))}
          <Counter label={t('Drawers')} value={brief.drawers} max={12} onChange={drawers => set({ drawers })} />
        </div>
        <div className="field">
          <span className="field-label" id="folded-label">{t('Folded clothes')}</span>
          <div className="chips" role="group" aria-labelledby="folded-label">
            {FOLDED.map(f => (
              <button key={f.value} type="button" className="chip" aria-pressed={brief.folded === f.value} onClick={() => set({ folded: f.value })}>{t(f.label)}</button>
            ))}
          </div>
        </div>
        <p className="small muted">{tf('Planned inside {w} × {h} × {d} mm. Change the size above first if you need to.', { w: design.width, h: design.height, d: design.depth })}</p>

        {error && <div className="notice notice-danger" role="alert"><TriangleAlert size={18} /><div>{error}</div></div>}
        <button type="button" className="btn btn-primary" style={{ alignSelf: 'flex-start' }} disabled={!!busy} onClick={() => void make()}>
          {busy === 'plan' ? <LoaderCircle size={18} className="spinner" /> : <Shirt size={18} />} {t('Plan this wardrobe')}
        </button>

        {plan && (
          <div className={`notice ${shortOf ? 'notice-warn' : 'notice-ok'}`} role="status">
            {shortOf ? <TriangleAlert size={18} /> : <CircleCheck size={18} />}
            <div>
              <strong>{tf('When planned, the rails hold about {long} long and {short} short pieces.', { long: plan.holds.long, short: plan.holds.short })}</strong>
              {shortOf > 0 && <div>{tf('{n} pieces do not fit. Make it wider, or fold some of them.', { n: shortOf })}</div>}
              <details>
                <summary>{t('Why it is planned this way')}</summary>
                <ul>{plan.used_rules.map(r => <li key={r.id}>{t(r.says)}: <span className="num">{r.value} {r.unit}</span>. {t(r.why)} <span className="muted">({r.source}{r.confirmed ? '' : `; ${t('not confirmed yet')}`})</span></li>)}</ul>
              </details>
            </div>
          </div>
        )}
      </div>
    </details>
  );
}
