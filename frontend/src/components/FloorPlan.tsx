import { t, tf } from '../i18n';
import type { FloorPlanData } from '../types';

const LABELS: Record<string, string> = { sink: 'Sink', hob: 'Hob', fridge: 'Fridge', dishwasher: 'Dishwasher' };

/** The kitchen from above, with the back wall at the top. Wall units are dashed, as on a drawing. */
export default function FloorPlan({ plan, selected, onSelect }: { plan: FloorPlanData; selected: string | null; onSelect: (unit: string) => void }) {
  const edge = 260;
  const overhead = (role: string) => role.startsWith('wall');
  const items = [...plan.items].sort((a, b) => Number(overhead(a.role)) - Number(overhead(b.role)));
  return (
    <svg className="floor-plan" viewBox={`${-edge} ${-edge} ${plan.width + 2 * edge} ${plan.depth + 2 * edge}`} role="group" aria-label={t('The kitchen from above')}>
      {plan.walls.map(({ wall, length, box: [x, y, w, h] }) => {
        const upright = wall !== 'back';
        const [cx, cy] = upright ? [wall === 'left' ? -150 : plan.width + 150, y + h / 2] : [x + w / 2, -130];
        return (
          <g key={wall}>
            <rect className="fp-wall" x={x - (wall === 'left' ? 60 : 0)} y={y - (upright ? 0 : 60)} width={upright ? 60 : w} height={upright ? h : 60} />
            <text className="fp-size" x={cx} y={cy} transform={upright ? `rotate(-90 ${cx} ${cy})` : undefined}>{length}</text>
          </g>
        );
      })}
      {plan.window && <rect className="fp-window" x={plan.window[0] - (plan.window[2] ? 0 : 45)} y={plan.window[1] - (plan.window[3] ? 0 : 45)} width={plan.window[2] || 90} height={plan.window[3] || 30} />}
      {items.map(({ name, role, width, box: [x, y, w, h] }) => {
        const label = name || t(LABELS[role]);
        const body = (
          <>
            <rect className={`fp-unit ${overhead(role) ? 'fp-over' : name ? '' : 'fp-space'}`} x={x} y={y} width={w} height={h} />
            {!overhead(role) && <text className={name ? 'fp-name' : 'fp-what'} x={x + w / 2} y={y + h / 2 - (LABELS[role] && name ? 45 : 0)}>{label}</text>}
            {!overhead(role) && LABELS[role] && name && <text className="fp-what" x={x + w / 2} y={y + h / 2 + 75}>{t(LABELS[role])}</text>}
          </>
        );
        if (!name || overhead(role)) return <g key={`${role}${x}-${y}`} pointerEvents="none">{body}</g>;
        return (
          <g key={name} className="fp-pick" role="button" tabIndex={0} aria-pressed={selected === name}
            aria-label={tf('{unit}, {width} mm wide', { unit: LABELS[role] ? `${name} ${t(LABELS[role])}` : name, width })}
            onClick={() => onSelect(name)}
            onKeyDown={e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); onSelect(name); } }}>
            {body}
          </g>
        );
      })}
    </svg>
  );
}
