import { Camera, CircleCheck, Hammer, IndianRupee, LayoutGrid, LogIn, Receipt, ShoppingCart } from 'lucide-react';
import { t } from '../i18n';

interface Props {
  onOpenApp: () => void;
}

const STEPS = [
  { title: 'Bring your design', body: 'Export your 3D model from SketchUp, or just describe the unit and its sizes.' },
  { title: 'Quote the whole job', body: 'CutList works out the carpentry. You add ceilings, painting and your fee, room by room.' },
  { title: 'Run it from one page', body: 'Approval, payments, orders, site photos and the plan for your carpenter stay together.' },
];

const FEATURES = [
  {
    icon: Receipt, title: 'One quote for the whole home',
    body: 'Carpentry from your 3D model and all other work, with your logo, GST and terms. Send a link or a PDF.',
  },
  {
    icon: CircleCheck, title: 'A clear yes from your client',
    body: 'They approve a fixed version on their phone. Anything added later shows up as a priced extra to approve.',
  },
  {
    icon: IndianRupee, title: 'Know who owes you',
    body: 'Set payment stages, record what comes in and goes out, and see what each job really leaves you.',
  },
  {
    icon: ShoppingCart, title: 'Order the right material',
    body: "Boards, laminate, tape and hardware counted from your design. Check a vendor's quantities before you pay.",
  },
  {
    icon: Hammer, title: 'Hand over without confusion',
    body: 'Your carpenter gets a link with the cutting plan, part sizes and labels, and no prices. Old printouts are easy to spot.',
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
        <span className="brand-mark landing-mark" aria-hidden="true"><LayoutGrid size={34} /></span>
        <h1>{t('Quote, approve and run your interior jobs in one place')}</h1>
        <p className="lead">
          {t('For freelance interior designers and small firms. Turn your 3D design into a full quote, get it approved, and take it through to handover.')}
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
              <span className="landing-step-no num" aria-hidden="true">{i + 1}</span>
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
