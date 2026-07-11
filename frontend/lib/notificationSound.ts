// Incoming-message notification sound.
//
// Fidelity: if a real sample is dropped at /public/note.mp3 (e.g. Apple's
// "Note" tone), it's preloaded and used exactly. Otherwise we fall back to a
// synthesized two-note marimba that evokes it — no binary asset required.
//
// Autoplay policy: audio created outside a user gesture starts blocked, so we
// arm() a one-time listener that unlocks on the first click/keypress; after
// that a later notification can play with no gesture of its own.

const SAMPLE_URL = '/note.mp3';

let ctx: AudioContext | null = null;
let armed = false;
let sampleEl: HTMLAudioElement | null = null;
let sampleReady = false;

function getCtx(): AudioContext | null {
  if (typeof window === 'undefined') return null;
  const Ctor =
    window.AudioContext ||
    (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
  if (!Ctor) return null;
  ctx = ctx ?? new Ctor();
  return ctx;
}

/** Unlock audio + preload the optional sample on the first user gesture. */
export function armNotificationSound(): void {
  if (armed || typeof window === 'undefined') return;
  armed = true;

  if (typeof Audio !== 'undefined') {
    sampleEl = new Audio(SAMPLE_URL);
    sampleEl.preload = 'auto';
    sampleEl.addEventListener('canplaythrough', () => { sampleReady = true; }, { once: true });
    // missing file → 'error' fires, sampleReady stays false, synth is used.
  }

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
  if (sampleReady && sampleEl) {
    sampleEl.currentTime = 0;
    sampleEl.play().catch(() => synthNote()); // blocked → synth fallback
    return;
  }
  synthNote();
}

// One plucked marimba note: triangle fundamental + softer octave harmonic for
// the "wooden" timbre, fast attack, short percussive decay.
function marimbaNote(c: AudioContext, freq: number, start: number): void {
  const dur = 0.5;
  const gain = c.createGain();
  gain.connect(c.destination);
  gain.gain.setValueAtTime(0.0001, start);
  gain.gain.exponentialRampToValueAtTime(0.3, start + 0.006);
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

// Evocation of the iOS "Note" default text tone — a soft two-note marimba.
function synthNote(): void {
  const c = getCtx();
  if (!c) return;
  try {
    if (c.state === 'suspended') void c.resume();
    const t0 = c.currentTime + 0.01;
    marimbaNote(c, 783.99, t0);         // G5
    marimbaNote(c, 1174.66, t0 + 0.13); // D6
  } catch {
    /* audio unavailable — silent, non-fatal */
  }
}
