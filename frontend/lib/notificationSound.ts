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

// One plucked marimba note: triangle fundamental + a softer octave harmonic
// for the "wooden" timbre, with a fast attack and short percussive decay.
function marimbaNote(c: AudioContext, freq: number, start: number): void {
  const dur = 0.42;
  const gain = c.createGain();
  gain.connect(c.destination);
  gain.gain.setValueAtTime(0.0001, start);
  gain.gain.exponentialRampToValueAtTime(0.32, start + 0.006);
  gain.gain.exponentialRampToValueAtTime(0.0001, start + dur);

  const fundamental = c.createOscillator();
  fundamental.type = 'triangle';
  fundamental.frequency.value = freq;
  fundamental.connect(gain);

  const harmonic = c.createOscillator();
  harmonic.type = 'sine';
  harmonic.frequency.value = freq * 2;
  const hGain = c.createGain();
  hGain.gain.value = 0.28;
  harmonic.connect(hGain);
  hGain.connect(gain);

  fundamental.start(start);
  harmonic.start(start);
  fundamental.stop(start + dur);
  harmonic.stop(start + dur);
}

// The iconic iPhone "Tri-tone" text tone — three quick marimba notes.
// (Synthesized evocation; not Apple's copyrighted sample.)
export function playNotificationSound(): void {
  const c = getCtx();
  if (!c) return;
  try {
    if (c.state === 'suspended') void c.resume(); // best effort if already unlocked
    const t0 = c.currentTime + 0.01;
    marimbaNote(c, 1108.73, t0);         // C#6
    marimbaNote(c, 1479.98, t0 + 0.17);  // F#6
    marimbaNote(c, 1108.73, t0 + 0.34);  // C#6
  } catch {
    /* audio unavailable — silent, non-fatal */
  }
}
