// Incoming-message notification sound: plays /public/note.mp3.
//
// Autoplay policy: audio created outside a user gesture starts blocked, so we
// arm() a one-time listener that "primes" the element on the first click/keypress
// (muted play+pause); afterwards a later notification can play with no gesture.

const SAMPLE_URL = '/note.mp3';

let armed = false;
let el: HTMLAudioElement | null = null;
let lastPlay = 0; // debounce duplicate near-simultaneous triggers

/** Preload the sample and unlock playback on the first user gesture. */
export function armNotificationSound(): void {
  if (armed || typeof window === 'undefined' || typeof Audio === 'undefined') return;
  armed = true;

  el = new Audio(SAMPLE_URL);
  el.preload = 'auto';

  const unlock = () => {
    // Prime within the gesture so a later programmatic play() is allowed.
    if (el) {
      el.muted = true;
      el.play().then(() => { el!.pause(); el!.currentTime = 0; el!.muted = false; }).catch(() => {});
    }
    window.removeEventListener('pointerdown', unlock);
    window.removeEventListener('keydown', unlock);
  };
  window.addEventListener('pointerdown', unlock);
  window.addEventListener('keydown', unlock);
}

export function playNotificationSound(): void {
  if (!el) return;
  const now = Date.now();
  if (now - lastPlay < 1500) return; // one sound per message, even if delivered twice
  lastPlay = now;
  el.currentTime = 0;
  el.muted = false;
  el.play().catch(() => {}); // blocked/interrupted → stay silent (no second sound)
}
