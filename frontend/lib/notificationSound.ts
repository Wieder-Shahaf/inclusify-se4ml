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
let sampleFailed = false; // true only if the file 404s (from the 'error' event)
let lastPlay = 0;         // debounce: collapse duplicate near-simultaneous triggers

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
    // If the file is missing (404) it errors — only then do we fall back to
    // the synth. We do NOT gate on 'canplaythrough' (Safari fires it late/never),
    // so the full sample plays as soon as it's requested.
    sampleEl.addEventListener('error', () => { sampleFailed = true; });
  }

  const unlock = () => {
    const c = getCtx();
    if (c && c.state === 'suspended') void c.resume();
    // Prime the media element within the gesture so a later programmatic
    // play() is allowed (some browsers require the element to be touched once).
    if (sampleEl && !sampleFailed) {
      sampleEl.muted = true;
      sampleEl.play().then(() => { sampleEl!.pause(); sampleEl!.currentTime = 0; sampleEl!.muted = false; }).catch(() => {});
    }
    window.removeEventListener('pointerdown', unlock);
    window.removeEventListener('keydown', unlock);
  };
  window.addEventListener('pointerdown', unlock);
  window.addEventListener('keydown', unlock);
}

export function playNotificationSound(): void {
  // Debounce: a duplicate delivery of the same notification must not restart
  // the sample mid-play (which then rejects and would layer the synth on top).
  const now = Date.now();
  if (now - lastPlay < 1500) return;
  lastPlay = now;

  // Prefer the real sample. A rejected play() (autoplay block / interrupted)
  // does NOT trigger the synth — only a genuinely missing file does, via the
  // 'error' event above — so the two tones can never overlap.
  if (sampleEl && !sampleFailed) {
    sampleEl.currentTime = 0;
    sampleEl.muted = false;
    sampleEl.play().catch(() => {});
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
