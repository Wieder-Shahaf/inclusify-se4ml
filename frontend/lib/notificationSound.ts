// A short two-tone "ding" for incoming-message popups, synthesized via the
// Web Audio API so no binary asset (or CSP/host allowance) is needed. Best
// effort: browsers may keep the AudioContext suspended until a user gesture —
// by the time a DM arrives the user has usually interacted, so resume() works.
let ctx: AudioContext | null = null;

export function playNotificationSound(): void {
  if (typeof window === 'undefined') return;
  try {
    const Ctor = window.AudioContext || (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
    if (!Ctor) return;
    ctx = ctx ?? new Ctor();
    if (ctx.state === 'suspended') void ctx.resume();

    const now = ctx.currentTime;
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.connect(gain);
    gain.connect(ctx.destination);

    osc.type = 'sine';
    osc.frequency.setValueAtTime(880, now);        // A5
    osc.frequency.setValueAtTime(1174.66, now + 0.09); // D6
    gain.gain.setValueAtTime(0.0001, now);
    gain.gain.exponentialRampToValueAtTime(0.22, now + 0.02);
    gain.gain.exponentialRampToValueAtTime(0.0001, now + 0.32);

    osc.start(now);
    osc.stop(now + 0.34);
  } catch {
    /* audio unavailable — silent, non-fatal */
  }
}
