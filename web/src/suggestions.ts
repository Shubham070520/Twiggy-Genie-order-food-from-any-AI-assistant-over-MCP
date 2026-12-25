// Opening suggestions that suit the time of day in India, wherever the browser is.

export const USUAL = 'My usual, please';

const LATE = 'Jaldi se kuch halka khilao';
// Menus differ by city, so these name no dish.
const BY_HOUR: [from: number, ideas: string[]][] = [
  [0, ['Something light for late at night', LATE]],
  [5, ['Something for breakfast', 'A quick breakfast under ₹300']],
  [11, ['Something filling for lunch', 'A quick lunch under ₹400']],
  [16, ['An evening snack under ₹200', 'Kuch teekha khilao, 200 se kam']],
  [19, ['Something spicy for dinner under ₹300', 'Dinner for two']],
  [23, ['Something light for late at night', LATE]],
];

export function indianHour(now: Date): number {
  // India is always 5 hours 30 minutes ahead of UTC.
  return new Date(now.getTime() + 330 * 60_000).getUTCHours();
}

export function suggestions(now: Date): string[] {
  const hour = indianHour(now);
  const [, ideas] = [...BY_HOUR].reverse().find(([from]) => from <= hour)!;
  return [...ideas, 'Surprise me with a dessert'];
}
