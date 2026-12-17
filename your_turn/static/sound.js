import { t } from "./language.js";

async function loadPrompts(context, language) {
  const base = new URL(`./audio/${language}`, import.meta.url);
  const [recording, index] = await Promise.all([fetch(base + ".wav"), fetch(base + ".json")]);
  if (!recording.ok || !index.ok) throw new Error("Audio unavailable");
  const buffer = await context.decodeAudioData(await recording.arrayBuffer());
  const offsets = await index.json();
  if (![15, 16].includes(offsets.length) || offsets[0] !== 0 ||
      offsets.some((n, i) => !Number.isFinite(n) || (i && n <= offsets[i - 1])) ||
      Math.abs(offsets.at(-1) - buffer.duration) > 0.002) {
    throw new Error("Invalid audio timing");
  }
  return { buffer, offsets };
}

// A quiet ascending cue gives listeners a moment to focus before the first word.
function chime(context, at) {
  for (const [delay, hz] of [[0, 523.25], [0.16, 659.25]]) {
    const start = at + delay;
    const note = context.createOscillator();
    const gain = context.createGain();
    note.frequency.value = hz;
    gain.gain.setValueAtTime(0, start);
    gain.gain.linearRampToValueAtTime(0.052, start + 0.018);
    gain.gain.exponentialRampToValueAtTime(0.0001, start + 0.4);
    note.connect(gain).connect(context.destination);
    note.start(start);
    note.stop(start + 0.41);
  }
}

// Both the preview and live display use this exact sequence. The cue and
// inter-phrase pauses are scheduled on the same clock as the recordings.
export function schedule(context, { buffer, offsets }, call, at) {
  chime(context, at);
  let next = at + 0.57;
  let last;
  function play(index, pause) {
    const clip = context.createBufferSource();
    clip.buffer = buffer;
    clip.connect(context.destination);
    const duration = offsets[index + 1] - offsets[index];
    clip.start(next, offsets[index], duration);
    next += duration + pause;
    last = clip;
  }
  function digits(number) {
    for (const digit of String(number)) play(Number(digit) + 1, 0.07);
  }
  play(0, 0.12);
  digits(call.number);
  next += 0.25;
  if (call.counter <= 2) {
    play(10 + call.counter, 0);
  } else {
    play(13, 0.07);
    digits(call.counter);
    if (offsets.length === 16) play(14, 0);
  }
  return { last, nextAt: next + 0.5 };
}

function player(onError) {
  // Create and resume from the user's click for browser autoplay policies.
  const context = new AudioContext();
  let nextAt = 0;
  const ready = Promise.all([loadPrompts(context, document.documentElement.lang), context.resume()]);
  let active = true;
  function fail() {
    if (active) onError();
  }
  ready.catch(fail);
  return {
    stop() {
      active = false;
      context.close().catch(() => {});
    },
    async speak(call, finished) {
      try {
        const [prompts] = await ready;
        if (!active) return;
        const queued = schedule(context, prompts, call, Math.max(nextAt, context.currentTime + 0.05));
        nextAt = queued.nextAt;
        if (finished) queued.last.onended = () => { if (active) finished(); };
      } catch {
        fail();
      }
    },
  };
}

export function setupSound() {
  const button = document.querySelector("#sound");
  const status = document.querySelector("#sound-status");
  let speaker;
  function display(error = false) {
    button.querySelector("span").textContent = t(speaker ? "Mute sound" : "Enable sound");
    button.classList.toggle("primary", Boolean(speaker));
    status.textContent = error || !window.AudioContext ? t("Sound unavailable. Please follow the display.")
      : speaker ? t("New calls will be spoken aloud.") : "";
  }
  function stop(error = false) {
    speaker?.stop();
    speaker = null;
    display(error);
  }
  function enable() {
    try {
      speaker = player(() => stop(true));
      display();
    } catch {
      stop(true);
    }
  }
  button.disabled = !window.AudioContext;
  button.addEventListener("click", () => speaker ? stop() : enable());
  document.addEventListener("languagechange", () => {
    const restart = Boolean(speaker);
    stop();
    if (restart) enable();
  });
  window.addEventListener("pagehide", () => stop());
  display();
  return call => speaker?.speak(call);
}

export function setupPreview(form) {
  const button = form.querySelector("button");
  const status = form.querySelector("[role=status]");
  const fields = form.querySelector("fieldset");
  let speaker;
  function display(error = false) {
    fields.disabled = Boolean(speaker);
    form.classList.toggle("playing", Boolean(speaker));
    button.querySelector("span").textContent = t(speaker ? "Stop" : "Play sample");
    status.textContent = error || !window.AudioContext ? t("Sound unavailable. Please follow the display.") : "";
  }
  function stop(error = false) {
    speaker?.stop();
    speaker = null;
    display(error);
  }
  form.addEventListener("submit", event => {
    event.preventDefault();
    if (speaker) return stop();
    const number = Number(form.elements.ticket.value);
    const counter = Number(form.elements.counter.value);
    try {
      speaker = player(() => stop(true));
      display();
      speaker.speak({ number, counter }, () => stop());
    } catch {
      stop(true);
    }
  });
  button.disabled = !window.AudioContext;
  document.addEventListener("languagechange", () => stop());
  window.addEventListener("pagehide", () => stop());
  display();
}
