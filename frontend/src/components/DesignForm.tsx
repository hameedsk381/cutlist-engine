import { Scissors } from 'lucide-react';
import { DESIGN_KINDS, newCutout, startDesign } from '../design';
import { t } from '../i18n';
import Counter from './Counter';
import KitchenForm from './KitchenForm';
import WardrobePlanner from './WardrobePlanner';
import { CutoutsEditor, SectionsEditor } from './DesignExtras';
import { AdviceCard, BoardsList, DesignPicture, StageProblems, useStage } from './DesignStage';
import type { Design, DesignInput, SheetSize } from '../types';

interface Props<D> {
  value: D;
  sheet: SheetSize;
  /** Shows the box that reads a client's own words. */
  aiEnabled?: boolean;
  onChange: (value: Design) => void;
  /** Called with the key of a design once the server has worked out its boards, or null when it cannot be built. */
  onChecked: (key: string | null) => void;
}

export default function DesignForm(props: Props<Design>) {
  const { value, onChange } = props;
  return (
    <section className="stack" aria-label={t('Design a unit')}>
      <div className="chips" role="group" aria-label={t('What are you designing?')}>
        {DESIGN_KINDS.map(({ kind, label }) => (
          <button key={kind} type="button" className="chip" aria-pressed={value.kind === kind}
            onClick={() => { if (value.kind !== kind) onChange(startDesign(kind, value.thickness)); }}>
            {t(label)}
          </button>
        ))}
      </div>
      {value.kind === 'kitchen' ? <KitchenForm {...props} value={value} /> : <UnitForm {...props} value={value} />}
    </section>
  );
}

function UnitForm({ value, sheet, aiEnabled = false, onChange, onChecked }: Props<DesignInput>) {
  const stage = useStage(value, sheet, onChecked);
  const { preview, error } = stage;

  const set = (change: Partial<DesignInput>) => onChange({ ...value, ...change });
  const size = (field: 'width' | 'height' | 'depth' | 'plinth', label: string) => (
    <div className="field">
      <label htmlFor={`design-${field}`}>{label}</label>
      <div className="input-row">
        <input
          id={`design-${field}`} className="input num" type="number" inputMode="numeric" min={0} step={10}
          value={field === 'plinth' ? value.plinth : value[field] || ''}
          onChange={e => { const n = parseFloat(e.target.value); set({ [field]: Number.isFinite(n) ? n : 0 }); }}
        />
        <span className="input-affix">mm</span>
      </div>
    </div>
  );
  const sections = value.sections ?? [];
  const cutouts = value.cutouts ?? [];
  const arranged = sections.length > 0;
  return (
    <>
      <div className="design-layout">
      <DesignPicture stage={stage} action={part => cutouts.length < 20 && (
        <button type="button" className="btn" onClick={() => set({ cutouts: [...cutouts, newCutout(part)] })}><Scissors size={16} /> {t('Cut a hole')}</button>
      )} />

      <div className="design-fields">
        {size('width', t('Width'))}
        {size('height', t('Height'))}
        {size('depth', t('Depth'))}
        {size('plinth', t('Skirting'))}
        <Counter label={t('Shutters')} value={value.shutters} max={12} onChange={shutters => set({ shutters })} />
        {!arranged && <>
        <Counter label={t('Drawers')} value={value.drawers} max={12} onChange={drawers => set({ drawers })} />
        <Counter label={t('Shelves')} value={value.shelves} max={40} onChange={shelves => set({ shelves })} />
        {/* 0 is "auto"; the server counts the uprights between sections, which is one fewer. */}
        <Counter label={t('Sections')} value={value.partitions === null ? 0 : value.partitions + 1} max={11}
          shown={value.partitions === null ? t('Auto') : undefined}
          onChange={n => set({ partitions: n === 0 ? null : n - 1 })} />
        </>}
      </div>
      </div>

      <StageProblems stage={stage} sheet={sheet} />

      {value.kind === 'wardrobe' && <WardrobePlanner design={value} aiEnabled={aiEnabled} onPlan={onChange} />}

      {!error && preview?.advice && <AdviceCard advice={preview.advice} clear={t('Nothing to change in the rails, shelves and shutters.')} />}

      {preview && (
        <section className="card stack" aria-label={t('Sections')}>
          <div className="design-head">
            <h2>{t('Sections')}</h2>
            {arranged
              ? <button type="button" className="btn btn-ghost" onClick={() => set({ sections: [] })}>{t('Arrange them for me')}</button>
              : <button type="button" className="btn" onClick={() => set({ sections: preview.sections.map(x => ({ width: null, drawers: x.drawers, shelves: x.shelves, heights: null, rails: [] })) })}>{t('Arrange each section')}</button>}
          </div>
          {arranged
            ? <SectionsEditor sections={sections} built={preview.sections} onChange={next => set({ sections: next })} />
            : <p className="small muted">{t('Give each section its own width, drawers and shelf heights.')}</p>}
        </section>
      )}

      {preview && (
        <section className="card stack" aria-label={t('Cutouts')}>
          <h2>{t('Cutouts')}</h2>
          {cutouts.length === 0 && <p className="small muted">{t('Holes and notches for a sink, hob, pipe or socket.')}</p>}
          <CutoutsEditor cutouts={cutouts} parts={preview.parts} onChange={next => set({ cutouts: next })} onFocus={stage.show} />
        </section>
      )}

      {preview?.notes.some(n => n.startsWith('Shelves were left out')) && <p className="small muted">{t('The drawers fill this unit, so no shelves are added.')}</p>}

      <BoardsList stage={stage} />
    </>
  );
}
