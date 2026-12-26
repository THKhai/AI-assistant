import { Card, Grade } from '../../core/models';

/** Mirror of app/features/recall/sm2.py, only to label the grade buttons with the next interval. */
export const GRADES: { key: Grade; label: string; value: number }[] = [
  { key: 'again', label: 'Again', value: 1 },
  { key: 'hard', label: 'Hard', value: 3 },
  { key: 'good', label: 'Good', value: 4 },
  { key: 'easy', label: 'Easy', value: 5 },
];

export function nextInterval(c: Pick<Card, 'ease' | 'interval_days' | 'repetitions'>, grade: number): number {
  if (grade < 3) return 0;                       // 0 = again in 10 minutes
  const ease = Math.round(Math.max(1.3, c.ease + 0.1 - (5 - grade) * (0.08 + (5 - grade) * 0.02)) * 100) / 100;
  const reps = c.repetitions + 1;
  if (reps === 1) return grade === 5 ? 4 : 1;
  if (grade === 3) {                             // hard: half of good, at least 1 day past the last interval
    const good = reps === 2 ? 6 : Math.round(c.interval_days * c.ease);
    return Math.max(c.interval_days + 1, Math.round(good / 2));
  }
  return reps === 2 ? 6 : Math.round(c.interval_days * ease);
}

export const days = (n: number) => (n === 0 ? '10 min' : n === 1 ? '1 day' : `${n} days`);
