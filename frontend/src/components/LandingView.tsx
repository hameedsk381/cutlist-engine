import { Camera, CircleCheck, Hammer, IndianRupee, LogIn, Receipt, ShoppingCart } from 'lucide-react';
import { t } from '../i18n';

interface Props {
  onOpenApp: () => void;
}

const STEPS = [
  { title: 'Design it here, or bring your 3D model', body: 'Set the sizes and see the unit in 3D, or upload the model you made in SketchUp.' },
  { title: 'Quote from real boards', body: 'CutList counts the boards and prices them at your rates. You add ceilings, painting and your fee, room by room.' },
  { title: 'Run it from one page', body: 'Approval, payments, orders, site photos and the plan for your carpenter stay together.' },
];

const FEATURES = [
  {
    icon: Receipt, title: 'Quote without guessing',
    body: 'Your carpentry cost comes from the boards in your model, not a thumb rule. See it per sq ft of front too.',
  },
  {
    icon: ShoppingCart, title: "Don't overpay for material",
    body: "Know the boards, laminate, tape and hardware the job needs. Check your vendor's quantities against that before you pay.",
  },
  {
    icon: CircleCheck, title: 'Look like a bigger firm',
    body: 'One quote for the whole home, with your logo, GST and terms. Your client approves it on their phone, and any extras too.',
  },
  {
    icon: IndianRupee, title: 'Know who owes you',
    body: 'Set payment stages, record what comes in and goes out, and see what each job really leaves you.',
  },
  {
    icon: Hammer, title: 'Hand over without confusion',
    body: 'Your carpenter gets a link with the cutting plan, part sizes and labels. Neither they nor your staff see prices.',
  },
  {
    icon: Camera, title: 'Show the work on site',
    body: 'Keep tasks, snags and photos for each job, and choose which ones your client sees.',
  },
];

export default function LandingView({ onOpenApp }: Props) {
  return (
    <main className="landing">
      <section className="landing-hero">
        <h1>{t('Your 3D design already knows what the furniture costs')}</h1>
        <p className="lead">
          {t('For freelance interior designers and small firms. Turn your design into a client quote, a material order and a cutting plan. Then run approval, payments and site work from the same place.')}
        </p>
        <div className="row" style={{ justifyContent: 'center', marginTop: 24 }}>
          <button type="button" className="btn btn-primary btn-lg" onClick={onOpenApp}>
            {t('Start free — no card needed')}
          </button>
        </div>
      </section>

      <section aria-labelledby="landing-steps">
        <h2 id="landing-steps" className="landing-title">{t('How it works')}</h2>
        <ol className="landing-steps">
          {STEPS.map(({ title, body }, i) => (
            <li key={title}>
              <span className="landing-step-no num" aria-hidden="true">{String(i + 1).padStart(2, '0')}</span>
              <div><strong>{t(title)}</strong><p className="muted">{t(body)}</p></div>
            </li>
          ))}
        </ol>
      </section>

      <section className="landing-features">
        {FEATURES.map(({ icon: Icon, title, body }) => (
          <article key={title} className="card card-flat landing-feature">
            <span className="landing-feature-icon" aria-hidden="true"><Icon size={22} /></span>
            <h2>{t(title)}</h2>
            <p className="muted">{t(body)}</p>
          </article>
        ))}
      </section>

      <section className="landing-pricing">
        <div className="card" style={{ textAlign: 'center', padding: '36px 24px' }}>
          <h2>{t('Simple pricing')}</h2>
          <div className="landing-plans" style={{ marginTop: 20 }}>
            <div className="landing-plan landing-plan-pro">
              <h3>{t('Free')}</h3>
              <p className="num">₹0</p>
              <p className="muted small">{t('Client jobs, quotes, approvals and payments')}<br />{t('50 cutting plans a month')}</p>
            </div>
            <div className="landing-plan">
              <h3>{t('For busy studios')}</h3>
              <p className="num">{t('Coming soon')}</p>
              <p className="muted small">{t('More cutting plans every month')}</p>
            </div>
          </div>
          <button type="button" className="btn btn-primary btn-lg" style={{ marginTop: 20 }} onClick={onOpenApp}>
            <LogIn size={20} /> {t('Create your free account')}
          </button>
          <p className="muted small" style={{ marginTop: 14 }}>
            {t('Working with a CNC workshop? Each cutting plan also gives DXF and G-code files.')}
          </p>
        </div>
      </section>
    </main>
  );
}
