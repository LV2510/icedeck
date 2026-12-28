const DAYS = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
const two = (n: number) => String(n).padStart(2, '0');

export const clockText = (d: Date): string => `${two(d.getHours())}:${two(d.getMinutes())}`;
export const dateText = (d: Date): string => `${DAYS[d.getDay()]} ${d.getDate()} ${MONTHS[d.getMonth()]}`;

/** "16" for 16.0, "31.9" for 31.9. */
export const size = (n: number): string => String(Math.round(n * 10) / 10);
/** One decimal below 100, none above, so the value keeps its width. */
export const rate = (n: number): string => (n < 99.95 ? n.toFixed(1) : String(Math.round(n)));
