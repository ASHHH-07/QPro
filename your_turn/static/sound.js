import { t } from "./language.js";

// Each recording includes ticket and digit clips, two full directions,
// then the parts needed to announce any other counter number.
async function loadPrompts(context, language) {
  const base = new URL(`./audio/${language}`, import.meta.url);
  const [recording, index] = await Promise.all([fetch(base + ".wav"), fetch(base + ".json")]);
  if (!recording.ok || !index.ok) throw new Error("Audio unavailable");
  const buffer = await context.decodeAudioData(await recording.arrayBuffer());
  const offsets = await index.json();
  return { buffer, offsets };
}

export function setupSound() {
  const button = document.querySelector("#sound");
  const status = document.querySelector("#sound-status");
  let context, prompts, nextAt;
  let unavailable = !window.AudioContext;

  function display() {
    button.querySelector("span").textContent = t(context ? "Mute sound" : "Enable sound");
    button.classList.toggle("primary", Boolean(context));
    status.textContent = unavailable ? t("Sound unavailable. Please follow the display.")
      : context ? t("New calls will be spoken aloud.") : "";
  }

  function stop() {
    context?.close();
    context = null;
    display();
  }

  function failed(source) {
    if (source !== context) return;
    unavailable = true;
    stop();
  }

  function enable() {
    unavailable = false;
    try {
      // Create and resume during the operator's gesture for autoplay policies.
      const source = new AudioContext();
      context = source;
      nextAt = 0;
      prompts = Promise.all([
        loadPrompts(source, document.documentElement.lang),
        source.resume(),
      ]);
      prompts.catch(() => failed(source));
      display();
    } catch {
      failed(context);
    }
  }

  button.disabled = unavailable;
  button.addEventListener("click", () => context ? stop() : enable());
  document.addEventListener("languagechange", () => {
    const restart = Boolean(context);
    stop();
    if (restart) enable();
  });
  window.addEventListener("pagehide", stop);
  display();

  return async call => {
    if (!context) return;
    const source = context;
    try {
      const [{ buffer, offsets }] = await prompts;
      if (source !== context) return;
      const digits = number => Array.from(String(number), digit => Number(digit) + 1);
      const direction = call.counter <= 2 ? [10 + call.counter] : [13, ...digits(call.counter)];
      if (call.counter > 2 && offsets.length > 15) direction.push(14);
      // Queue simultaneous arrivals without overlapping announcements.
      nextAt = Math.max(nextAt, source.currentTime + 0.05);
      for (const index of [0, ...digits(call.number), ...direction]) {
        const clip = source.createBufferSource();
        clip.buffer = buffer;
        clip.connect(source.destination);
        const duration = offsets[index + 1] - offsets[index];
        clip.start(nextAt, offsets[index], duration);
        nextAt += duration + 0.12;
      }
      nextAt += 0.45;
    } catch {
      failed(source);
    }
  };
}
