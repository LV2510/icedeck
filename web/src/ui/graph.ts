import { HISTORY_LENGTH } from '../protocol/parse';
import type { Sample } from '../protocol/types';

export interface Shape {
  line: string;
  area: string;
  end: { x: number; y: number } | null;
}

const f = (n: number) => n.toFixed(1);

/**
 * SVG paths for a history ring. The newest sample sits at `width`; a ring that is
 * not full yet grows in from the right, and missing samples leave a gap.
 */
export function shape(
  ring: readonly Sample[], width: number, floor: number, y: (v: number) => number, slots = HISTORY_LENGTH,
): Shape {
  const values = ring.slice(-slots);
  const x = (i: number) => width - ((values.length - 1 - i) * width) / (slots - 1);
  let line = '';
  let area = '';
  let start = -1;
  values.forEach((v, i) => {
    if (v === null) return;
    if (start < 0) {
      start = i;
      line += 'M';
      area += 'M';
    } else {
      line += 'L';
      area += 'L';
    }
    const point = `${f(x(i))} ${f(y(v))}`;
    line += point;
    area += point;
    const next = values[i + 1];
    if (next === undefined || next === null) {
      if (start === i) line += 'h0'; // a lone sample still shows as a dot
      area += `V${floor}H${f(x(start))}Z`;
      start = -1;
    }
  });
  const last = values.at(-1) ?? null;
  return { line, area, end: last === null ? null : { x: width, y: y(last) } };
}

/** Smallest "nice" axis maximum that fits the data and has a round half. */
export function niceMax(values: readonly Sample[], least: number): number {
  const peak = Math.max(least, ...values.map((v) => v ?? 0));
  const unit = 10 ** Math.floor(Math.log10(peak));
  const factor = [1, 2, 4, 6, 8, 10].find((n) => n * unit >= peak - 1e-9)!;
  return factor * unit;
}
