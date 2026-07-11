// A short two-tone "ding" for incoming-message popups, synthesized via the
// Web Audio API so no binary asset (or CSP/host allowance) is needed.
//
// Autoplay policy: an AudioContext created outside a user gesture starts
// 'suspended', and resume() only works from (or after) a real gesture. So we
// arm() a one-time listener that resumes the context on the first click/keypress;
// after that it stays running and a later notification can play with no gesture.

let ctx: AudioContext | null = null;
let armed = false;

function getCtx(): AudioContext | null {
  if (typeof window === 'undefined') return null;
  const Ctor =
    window.AudioContext ||
    (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
  if (!Ctor) return null;
  ctx = ctx ?? new Ctor();
  return ctx;
}

/** Unlock audio on the first user gesture. Safe to call repeatedly. */
export function armNotificationSound(): void {
  if (armed || typeof window === 'undefined') return;
  armed = true;
  const unlock = () => {
    const c = getCtx();
    if (c && c.state === 'suspended') void c.resume();
    window.removeEventListener('pointerdown', unlock);
    window.removeEventListener('keydown', unlock);
  };
  window.addEventListener('pointerdown', unlock);
  window.addEventListener('keydown', unlock);
}

export function playNotificationSound(): void {
  const c = getCtx();
  if (!c) return;
  try {
    if (c.state === 'suspended') void c.resume(); // best effort if already unlocked

    const now = c.currentTime;
    const osc = c.createOscillator();
    const gain = c.createGain();
    osc.connect(gain);
    gain.connect(c.destination);

    osc.type = 'sine';
    osc.frequency.setValueAtTime(880, now);            // A5
    osc.frequency.setValueAtTime(1174.66, now + 0.09); // D6
    gain.gain.setValueAtTime(0.0001, now);
    gain.gain.exponentialRampToValueAtTime(0.25, now + 0.02);
    gain.gain.exponentialRampToValueAtTime(0.0001, now + 0.32);

    osc.start(now);
    osc.stop(now + 0.34);
  } catch {
    /* audio unavailable — silent, non-fatal */
  }
}
