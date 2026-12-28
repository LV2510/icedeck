export type PairError =
  | { kind: 'badCode'; message: string }
  | { kind: 'locked'; message: string; retryAfter: number }
  | { kind: 'other'; message: string };

export type PairResult = { ok: true } | { ok: false; error: PairError };

/** Maps a failed POST /api/pair to what the pairing screen shows. Status 0 means no answer. */
export function pairError(status: number, code: string, retryAfter?: unknown): PairError {
  if (status === 429 || code === 'locked') {
    const seconds = typeof retryAfter === 'number' && retryAfter > 0 ? Math.ceil(retryAfter) : 60;
    return { kind: 'locked', message: 'Too many wrong codes.', retryAfter: seconds };
  }
  if (code === 'bad_code') {
    return { kind: 'badCode', message: 'That code is wrong or has expired. Check the PC and try again.' };
  }
  if (status === 0) {
    return { kind: 'other', message: 'Can’t reach the PC. Check that IceDeck is running on it.' };
  }
  if (status === 400) {
    return { kind: 'other', message: 'The PC did not accept that. Check the device name and try again.' };
  }
  if (status === 403) {
    return { kind: 'other', message: 'The PC refused this connection.' };
  }
  return { kind: 'other', message: 'Pairing failed. Try again.' };
}
