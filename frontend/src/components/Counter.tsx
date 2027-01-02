import { Minus, Plus } from 'lucide-react';
import { tf } from '../i18n';

/** A small whole number with minus and plus buttons. */
export default function Counter({ label, value, max, shown, onChange }: {
  label: string; value: number; max: number; shown?: string; onChange: (value: number) => void;
}) {
  return (
    <div className="counter" role="group" aria-label={label}>
      <span className="field-label">{label}</span>
      <div className="counter-box">
        <button type="button" className="icon-btn" aria-label={tf('Fewer: {what}', { what: label })} disabled={value <= 0} onClick={() => onChange(value - 1)}><Minus size={16} /></button>
        <output className="num">{shown ?? value}</output>
        <button type="button" className="icon-btn" aria-label={tf('More: {what}', { what: label })} disabled={value >= max} onClick={() => onChange(value + 1)}><Plus size={16} /></button>
      </div>
    </div>
  );
}
