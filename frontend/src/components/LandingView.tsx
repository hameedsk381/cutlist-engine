import { useEffect } from 'react';
import { Building2, Layers } from 'lucide-react';
import { t } from '../i18n';

interface Props {
  onOpenApp: () => void;
}

const FEATURES = [
  {
    title: 'Boards and quotes',
    body: 'Carpentry cost comes from the boards in your model, shown per sq ft of front too.',
  },
  {
    title: 'Vendor board check',
    body: 'Compare boards, laminate, tape and hardware from your supplier against the model before you pay.',
  },
  {
    title: 'Client quote approval',
    body: 'Send one branded quote with your logo, GST and terms. Clients approve extras on their phone.',
  },
  {
    title: 'Client payment stages',
    body: 'Record incoming stages and outgoing purchases to see what each interior job leaves you.',
  },
  {
    title: 'Carpenter plan link',
    body: 'Your carpenter gets a link with cut sizes, grain arrows and labels. Amounts stay hidden.',
  },
  {
    title: 'Site snags and photos',
    body: 'Keep tasks, snags and site photos inside each job, and choose which ones clients see.',
  },
];

const FAQS = [
  {
    q: 'Supported 3D model files',
    a: 'OBJ, DAE, GLB, STL and DXF exports from SketchUp, Fusion, Rhino or Blender. You can also type cabinet sizes directly.',
  },
  {
    q: 'CNC DXF and G-code files',
    a: 'Yes. Every cutting plan generates layered DXF files and kerf-compensated RS-274 G-code for GRBL, Mach3, LinuxCNC, Fanuc, Haas and Acorn.',
  },
  {
    q: 'Boardline scope and limits',
    a: 'It works with boards and panels only. It does not handle room layouts, freehand 3D modelling or photoreal rendering.',
  },
  {
    q: 'Carpenter plan privacy',
    a: 'No. Carpenter links and staff sign-ins show sheet layouts, cut sizes and part labels with no prices anywhere.',
  },
];

const WORKFLOW_SPEC = JSON.stringify({
  layout: 'lanes',
  alt: 'A 3D cabinet model enters Boardline and outputs a client quote, material order, carpenter plan and CNC files.',
  input: { label: '3D model', icon: 'ui:box', sub: 'OBJ / DAE / DXF' },
  core: { label: 'Boardline', icon: 'text:B' },
  lanes: [
    { label: 'Client quote', icon: 'ui:receipt', done: true, sub: 'GST & phone link' },
    { label: 'Material order', icon: 'ui:shopping-cart', done: true, sub: 'Boards & tape' },
    { label: 'Carpenter plan', icon: 'ui:scissors', done: true, sub: 'No prices shown' },
    { label: 'CNC files', icon: 'ui:cpu', done: true, sub: 'DXF & G-code' },
  ],
  ground: 'dots',
});

const Arrow = () => (
  <svg className="m-arrow" viewBox="0 0 12 12" aria-hidden="true">
    <path className="m-arrow__stem" d="M1 6h8" />
    <path className="m-arrow__head" d="M4.5 2.5 8 6l-3.5 3.5" />
  </svg>
);

export default function LandingView({ onOpenApp }: Props) {
  // The kit's scripts wire up the page that is there when they load, once per page load, so App comes
  // back here with a full load (goHome) and this waits for the page to be drawn.
  useEffect(() => {
    const raf = requestAnimationFrame(() => {
      const script = document.createElement('script');
      script.type = 'module';
      script.src = '/landing.js';
      document.head.appendChild(script);
    });
    return () => cancelAnimationFrame(raf);
  }, []);

  const openAuth = (e: React.MouseEvent<HTMLAnchorElement | HTMLButtonElement>) => {
    e.preventDefault();
    onOpenApp();
  };

  return (
    <div>
      <header className="nav">
        <div className="wrap nav__bar">
          <a className="skip-link" href="#top">{t('Skip to content')}</a>
          <a className="nav__logo" href="#top">
            <span className="mark mark--initial" aria-hidden="true">B</span>
            Boardline
          </a>
          <nav className="nav__links" aria-label={t('Main')}>
            <div className="nav__item">
              <a className="nav__link" href="#product">
                {t('Product')}{' '}
                <svg className="chev" viewBox="0 0 12 12" aria-hidden="true">
                  <path d="M3 4.5l3 3 3-3" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" />
                </svg>
              </a>
              <div className="nav__menu">
                <div className="wrap grid">
                  <div className="menu-col span-3">
                    <p className="t-label">{t('Planning')}</p>
                    <a href="#product">{t('Cutting plans')}<span>{t('Grain-aware sheet nesting')}</span></a>
                    <a href="#workflow">{t('File imports')}<span>{t('OBJ, DAE, GLB, STL, DXF')}</span></a>
                    <a href="#workflow">{t('CNC exports')}<span>{t('Layered DXF and G-code')}</span></a>
                  </div>
                  <div className="menu-col span-3">
                    <p className="t-label">{t('Client jobs')}</p>
                    <a href="#features">{t('Quotes and GST')}<span>{t('Room totals from boards')}</span></a>
                    <a href="#features">{t('Vendor checks')}<span>{t('Verify supplier quantities')}</span></a>
                    <a href="#features">{t('Carpenter links')}<span>{t('Cut sizes without prices')}</span></a>
                  </div>
                  <a className="menu-card span-3 start-10" href="#pricing">
                    <div className="panel" style={{ padding: '20px', display: 'grid', alignContent: 'center', gap: '6px' }}>
                      <span className="t-label" style={{ color: 'var(--p-accent)' }}>{t('Free plan')}</span>
                      <strong style={{ fontSize: '28px', fontWeight: 500, letterSpacing: '-0.03em' }}>₹0 / mo</strong>
                    </div>
                    <span className="t-card">{t('50 cutting plans a month')}</span>
                    <span className="t-small muted">{t('Quotes, approvals and payments included.')}</span>
                  </a>
                </div>
              </div>
            </div>
            <div className="nav__item"><a className="nav__link" href="#workflow">{t('Workflow')}</a></div>
            <div className="nav__item"><a className="nav__link" href="#features">{t('Features')}</a></div>
            <div className="nav__item"><a className="nav__link" href="#pricing">{t('Pricing')}</a></div>
          </nav>
          <div className="nav__actions">
            <a className="nav__link" href="#pricing" onClick={openAuth}>{t('Sign in')}</a>
            <a className="btn btn--primary" href="#pricing" onClick={openAuth}>{t('Create a free account')}</a>
          </div>
          <button className="nav__toggle" type="button" aria-expanded="false" aria-label={t('Menu')}>
            <svg width="18" height="18" viewBox="0 0 18 18" aria-hidden="true">
              <path d="M2 5h14M2 13h14" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" />
            </svg>
          </button>
        </div>
      </header>

      <main id="top">
        {/* Screen 1: Dealt hero (triptych) */}
        <section className="hero hero--triptych" data-enter aria-labelledby="hero-h">
          <div className="wrap">
            <div className="hero-text grid hero__grid">
              <div className="span-3">
                <h1 id="hero-h">{t('Interior quotes from 3D models')}</h1>
                <p className="hero__lead">
                  {t('Turn cabinets into client quotes, material orders and cutting plans for India. Free tier includes 50 plans a month.')}
                </p>
              </div>

              <div
                className="ly-collage span-6 start-4"
                role="img"
                aria-label={t('Boardline outputs: sheet layout, client GST quote, vendor check, carpenter link and CNC files from one 3D model')}
              >
                {/* Set 1: Cutting sheet + client quote + board count */}
                <div className="ly-collage__set is-on">
                  <div className="ly-piece cl-sheet" style={{ left: '4%', top: '6%', width: '58%' }}>
                    <div className="cl-sheet__head">
                      <strong>{t('Sheet 01 · 18 mm BWR')}</strong>
                      <span>2440 × 1220</span>
                    </div>
                    <div className="cl-board">
                      <div className="cl-cut cl-cut--wide"><b>Side panel ×2</b><small>2100×600</small></div>
                      <div className="cl-cut cl-cut--active"><b>Top</b><small>864×600</small></div>
                      <div className="cl-cut"><b>Shelf A</b><small>864×540</small></div>
                      <div className="cl-cut cl-cut--wide"><b>Shutter L / R</b><small>2094×447</small></div>
                    </div>
                    <div className="cl-sheet__meta">
                      <span>{t('Yield')} <b>88.4%</b></span>
                      <span>{t('Kerf')} <b>3 mm</b></span>
                    </div>
                  </div>

                  <div className="ly-piece cl-quote cl-quote--clear-pause" style={{ left: '40%', bottom: '4%', width: '56%' }}>
                    <div className="cl-quote__top">
                      <strong>{t('Kitchen quote')}</strong>
                      <span>GST 18%</span>
                    </div>
                    <div className="cl-quote__row"><span>{t('Carcass boards (14)')}</span><b>₹36,400</b></div>
                    <div className="cl-quote__row"><span>{t('Laminate + edge tape')}</span><b>₹18,200</b></div>
                    <div className="cl-quote__row"><span>{t('Hardware & hinges')}</span><b>₹11,500</b></div>
                    <div className="cl-quote__total"><span>{t('Total')}</span><b>₹77,998</b></div>
                  </div>

                  <div className="ly-piece cl-chip" style={{ left: '65%', top: '12%', width: '31%' }}>
                    <span className="cl-chip__lbl">{t('Vendor check')}</span>
                    <span className="cl-chip__val">14 / 14</span>
                    <span className="cl-chip__ok">{t('Matches model')}</span>
                  </div>
                </div>

                {/* Set 2: Material order + carpenter link */}
                <div className="ly-collage__set" aria-hidden="true">
                  <div className="ly-piece cl-quote" style={{ left: '6%', top: '8%', width: '56%' }}>
                    <div className="cl-quote__top">
                      <strong>{t('Material order')}</strong>
                      <span>{t('Bedroom')}</span>
                    </div>
                    <div className="cl-quote__row"><span>18 mm Plywood</span><b>9 {t('sheets')}</b></div>
                    <div className="cl-quote__row"><span>6 mm Back ply</span><b>3 {t('sheets')}</b></div>
                    <div className="cl-quote__row"><span>2 mm Edge tape</span><b>64 m</b></div>
                    <div className="cl-quote__row"><span>Soft-close hinges</span><b>16 pcs</b></div>
                  </div>

                  <div className="ly-piece cl-sheet" style={{ left: '38%', bottom: '4%', width: '58%' }}>
                    <div className="cl-sheet__head">
                      <strong>{t('Carpenter link')}</strong>
                      <span>{t('No prices')}</span>
                    </div>
                    <div className="cl-board">
                      <div className="cl-cut cl-cut--active"><b>W-01</b><small>2100×560</small></div>
                      <div className="cl-cut cl-cut--wide"><b>W-02 Loft</b><small>1764×560</small></div>
                      <div className="cl-cut cl-cut--wide"><b>W-03 Door</b><small>2094×436</small></div>
                      <div className="cl-cut"><b>W-04</b><small>560×450</small></div>
                    </div>
                    <div className="cl-sheet__meta cl-sheet__meta--clear-pause">
                      <span>{t('Labels')} <b>A4 2-up</b></span>
                      <span>{t('Grain')} <b>{t('Locked')}</b></span>
                    </div>
                  </div>
                </div>

                {/* Set 3: CNC export + offcut shelf */}
                <div className="ly-collage__set" aria-hidden="true">
                  <div className="ly-piece cl-quote" style={{ left: '5%', top: '10%', width: '56%' }}>
                    <div className="cl-quote__top">
                      <strong>{t('CNC outputs')}</strong>
                      <span>RS-274</span>
                    </div>
                    <div className="cl-quote__row"><span>sheet_01_bwr.dxf</span><b>{t('Layered')}</b></div>
                    <div className="cl-quote__row"><span>sheet_01_bwr.nc</span><b>{t('Kerf comp.')}</b></div>
                    <div className="cl-quote__row"><span>cutlist.csv</span><b>42 {t('parts')}</b></div>
                    <div className="cl-quote__row"><span>labels.html</span><b>A4 2-up</b></div>
                  </div>

                  <div className="ly-piece cl-chip" style={{ left: '46%', bottom: '4%', width: '50%' }}>
                    <span className="cl-chip__lbl">{t('Offcut shelf')}</span>
                    <span className="cl-chip__val">1220 × 610 mm</span>
                    <span className="cl-chip__ok">{t('Nested first on next job')}</span>
                    <span className="cl-chip__lbl">{t('Saved as free stock · 18 mm BWR')}</span>
                  </div>
                </div>
              </div>

              <div className="span-3 start-10 hero__cta">
                <a className="btn btn--primary" href="#pricing" onClick={openAuth}>
                  {t('Create a free account')}
                  <Arrow />
                </a>
              </div>
            </div>
          </div>
        </section>

        {/* Screen 2: Product big (app-frame) */}
        <section className="section" id="product" aria-labelledby="product-h">
          <div className="wrap">
            <div className="section-head">
              <h2 id="product-h">
                {t('Boardline workspace for cabinet jobs.')}{' '}
                <span className="muted">{t('Sheets, quotes and approvals stay in sync.')}</span>
              </h2>
            </div>

            <div className="cl-app" data-visual="app-frame" role="img" aria-label={t('Boardline workspace showing sheet nesting for a kitchen cabinet beside part sizes and cost totals')}>
              <aside className="cl-app__side" aria-hidden="true">
                <div className="cl-app__brand">
                  <span className="mark mark--initial">B</span>
                  Boardline
                </div>
                <div className="cl-app__nav is-on"><span>{t('Cutting plans')}</span><b>12</b></div>
                <div className="cl-app__nav"><span>{t('Client jobs')}</span><b>5</b></div>
                <div className="cl-app__nav"><span>{t('Vendor check')}</span><b>2</b></div>
                <div className="cl-app__nav"><span>{t('Offcut shelf')}</span><b>7</b></div>
                <div className="cl-app__nav"><span>{t('Site photos')}</span><b>24</b></div>
              </aside>

              <div className="cl-app__main">
                <div className="cl-app__bar">
                  <div className="cl-app__title">
                    <strong>{t('Base unit · Kitchen wall A')}</strong>
                    <span>2440 × 1220 mm · 18 mm BWR · 3 mm kerf</span>
                  </div>
                  <div className="cl-app__tags">
                    <span className="cl-tag cl-tag--accent">{t('Ready')}</span>
                    <span className="cl-tag">{t('DXF + G-code')}</span>
                  </div>
                </div>

                <div className="cl-app__body">
                  <div className="cl-nest">
                    <div className="cl-nest__part cl-nest__part--tall"><strong>Side panel A</strong><small>2100 × 600</small></div>
                    <div className="cl-nest__part cl-nest__part--focus"><strong>Shutter L</strong><small>714 × 446</small></div>
                    <div className="cl-nest__part"><strong>Top rail</strong><small>864 × 100</small></div>
                    <div className="cl-nest__part cl-nest__part--wide"><strong>Base shelf</strong><small>864 × 560 · Grain X</small></div>
                    <div className="cl-nest__part"><strong>Side panel B</strong><small>2100 × 600</small></div>
                    <div className="cl-nest__part"><strong>Bottom</strong><small>864 × 600</small></div>
                    <div className="cl-nest__waste"><span>Offcut 620×410</span></div>
                  </div>

                  <div className="cl-table">
                    <div className="cl-table__row cl-table__row--head"><strong>{t('Summary')}</strong><span>{t('Value')}</span></div>
                    <div className="cl-table__row"><strong>{t('Full sheets to buy')}</strong><span>6 sheets</span></div>
                    <div className="cl-table__row"><strong>{t('Used from offcut shelf')}</strong><span>1 piece</span></div>
                    <div className="cl-table__row"><strong>{t('2 mm edge tape')}</strong><span>42.5 m</span></div>
                    <div className="cl-table__row"><strong>{t('Board yield')}</strong><span>88.4%</span></div>
                    <div className="cl-table__row"><strong>{t('Carpenter link')}</strong><span>{t('Prices hidden')}</span></div>
                  </div>
                </div>

                <div className="cl-app__foot">
                  <span>{t('Exports')}: <b>cutlist.csv · sheet_layout.html · labels.html · dxf · nc</b></span>
                  <span>{t('Offcuts saved automatically')}</span>
                </div>
              </div>
            </div>
          </div>
        </section>

        {/* Screen 3: Dealt moment 1 (letters-assemble) */}
        <section className="section" id="statement" data-moment="letters-assemble" aria-labelledby="statement-h">
          <div className="wrap">
            <h2 id="statement-h" className="mo-la__type">{t('Boardline boards and cut lists')}</h2>
            <p className="mo-la__sub">
              {t('Stop pricing carpentry from a square-foot thumb rule. Boardline counts every board, laminate sheet and metre of tape from your model, then adds your rooms, ceilings, painting and fee.')}
            </p>
            <div className="cl-statement-list">
              <span>{t('18 mm & 6 mm boards')}</span>
              <span>{t('Laminate sheets')}</span>
              <span>{t('Edge tape lengths')}</span>
              <span>{t('Hardware counts')}</span>
              <span>{t('GST totals')}</span>
            </div>
          </div>
        </section>

        {/* Screen 4: Workflow diagram card (split text left) */}
        <section className="section" id="workflow" aria-labelledby="workflow-h">
          <div className="wrap">
            <div className="grid grid--top">
              <div className="span-5">
                <h2 id="workflow-h">{t('One 3D model, four Boardline outputs')}</h2>
                <p className="t-lead" style={{ marginTop: '16px', color: 'var(--ink)' }}>
                  {t('Design cabinets by size inside Boardline or upload exports from the tool you already use. Every part flows into your quote, supplier list, carpenter link and CNC files.')}
                </p>
                <div className="cl-formats" aria-label={t('Supported 3D tools and exports')}>
                  <span className="cl-format"><img src="/assets/icons/sketchup.svg" alt="SketchUp" />SketchUp</span>
                  <span className="cl-format"><img src="/assets/icons/blender.svg" alt="Blender" />Blender</span>
                  <span className="cl-format"><img src="/assets/icons/rhinoceros.svg" alt="Rhino" />Rhino</span>
                  <span className="cl-format"><img src="/assets/icons/xlsx.svg" alt="CSV" />CSV / DXF</span>
                </div>
              </div>
              <div className="span-6 start-7">
                <div className="panel" data-visual="diagram" style={{ borderRadius: 'var(--r-lg)', border: '1px solid var(--line)' }}>
                  <div className="dg" data-diagram={WORKFLOW_SPEC} />
                </div>
              </div>
            </div>
          </div>
        </section>

        {/* Screen 5: Dealt moment 2 (line-carries-colour on inverse ground) */}
        <section
          className="section ground-inverse"
          id="features"
          data-moment="line-carries-colour"
          data-moment-opts='{"from": "base"}'
          aria-labelledby="features-h"
        >
          <div className="wrap">
            <div className="section-head">
              <h2 id="features-h">{t('Quotes, orders and site work')}</h2>
              <p style={{ marginTop: '12px', color: 'var(--ink)', maxWidth: '52ch' }}>
                {t('Everything between the approved 3D model and the finished site stays in one client record, with role-based views for your staff and carpenter.')}
              </p>
            </div>
            <div className="cl-feature-list">
              {FEATURES.map((f) => (
                <article key={f.title} className="cl-feature-item">
                  <h3>{t(f.title)}</h3>
                  <p>{t(f.body)}</p>
                </article>
              ))}
            </div>
          </div>
        </section>

        {/* Screen 6: Calm pricing + FAQ */}
        <section className="section" id="pricing" aria-labelledby="pricing-h">
          <div className="wrap">
            <div className="section-head">
              <h2 id="pricing-h">{t('Boardline plans and questions')}</h2>
            </div>

            <div className="cl-plans">
              <article className="cl-plan cl-plan--featured">
                <div className="cl-plan__top">
                  <div className="cl-plan__head">
                    <span className="cl-plan__icon-wrap" aria-hidden="true"><Layers size={20} /></span>
                    <h3>{t('Free')}</h3>
                  </div>
                  <span className="cl-plan__price num">₹0</span>
                </div>
                <p>{t('Client jobs, quotes, phone approvals, payments, vendor checks and 50 cutting plans a month. No card required.')}</p>
              </article>
              <article className="cl-plan">
                <div className="cl-plan__top">
                  <div className="cl-plan__head">
                    <span className="cl-plan__icon-wrap" aria-hidden="true"><Building2 size={20} /></span>
                    <h3>{t('For busy studios')}</h3>
                  </div>
                  <span className="cl-plan__price">{t('Coming soon')}</span>
                </div>
                <p>{t('Higher monthly cutting-plan limits for teams running multiple residential and commercial sites at once.')}</p>
              </article>
            </div>

            <div className="cl-faq">
              {FAQS.map((item) => (
                <div key={item.q} className="cl-faq__item">
                  <h3>{t(item.q)}</h3>
                  <p>{t(item.a)}</p>
                </div>
              ))}
            </div>
          </div>
        </section>
      </main>

      {/* Screen 7: Dealt close-word + footer-statement */}
      <footer className="footer closing footer--statement" id="contact" aria-labelledby="close-h">
        <div className="wrap">
          <div className="closing__cta close--word">
            <div className="section-head--split">
              <div>
                <h2 id="close-h">{t('Create a free account')}</h2>
                <p className="t-lead">{t('50 cutting plans a month at ₹0. Available in English and Hindi.')}</p>
              </div>
              <a className="btn btn--primary" href="#pricing" onClick={openAuth}>
                {t('Create a free account')}
                <Arrow />
              </a>
            </div>
            <p className="close__word" aria-hidden="true">Boardline</p>
          </div>

          <div className="closing__links">
            <div className="grid">
              <div className="span-4 stack-4">
                <a className="nav__logo" href="#top">
                  <span className="mark mark--initial" aria-hidden="true">B</span>
                  Boardline
                </a>
                <p className="footer__lede">{t('Interior quotes, material orders and cutting plans from 3D models.')}</p>
              </div>
              <div className="span-2 footer__col">
                <h3>{t('Product')}</h3>
                <ul>
                  <li><a href="#product">{t('Workspace')}</a></li>
                  <li><a href="#workflow">{t('Workflow')}</a></li>
                  <li><a href="#features">{t('Features')}</a></li>
                </ul>
              </div>
              <div className="span-2 footer__col">
                <h3>{t('Exports')}</h3>
                <ul>
                  <li><a href="#workflow">{t('Cut list CSV')}</a></li>
                  <li><a href="#workflow">{t('A4 labels')}</a></li>
                  <li><a href="#workflow">{t('DXF & G-code')}</a></li>
                </ul>
              </div>
              <div className="span-2 footer__col">
                <h3>{t('Account')}</h3>
                <ul>
                  <li><a href="#pricing">{t('Pricing')}</a></li>
                  <li><a href="#pricing" onClick={openAuth}>{t('Sign in')}</a></li>
                  <li><a href="#pricing" onClick={openAuth}>{t('Create account')}</a></li>
                </ul>
              </div>
              <div className="span-2 footer__col">
                <h3>{t('Legal')}</h3>
                <ul>
                  <li><a href="/privacy.html">{t('Privacy')}</a></li>
                  <li><a href="/terms.html">{t('Terms')}</a></li>
                </ul>
              </div>
            </div>
            <div className="footer__legal">
              <span>© 2027 Boardline &nbsp; <a href="/privacy.html">{t('Privacy')}</a> &nbsp; <a href="/terms.html">{t('Terms')}</a></span>
              <span className="credits">{t('Product names and logos are trademarks of their owners.')}</span>
            </div>
          </div>
        </div>
      </footer>
    </div>
  );
}
