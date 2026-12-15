const dictionaries = new Map([["en", {}]]);
let messages = {};

const picker = document.querySelector("#language");
const scope = location.pathname === "/login" ? "/staff" : location.pathname;
const preference = "qpro-language:" + scope;
const title = document.title.split(" · ")[0];

export function t(key, values = {}) {
  const text = messages[key] ?? key;
  return text.replace(/\{(\w+)\}/g, (_, name) => values[name]);
}

export function translate(root) {
  for (const element of root.querySelectorAll("[data-t]")) {
    element.dataset.t ||= element.textContent;
    element.textContent = t(element.dataset.t);
  }
  for (const element of root.querySelectorAll("[aria-label], [alt]:not([alt=''])")) {
    const attr = element.hasAttribute("alt") ? "alt" : "aria-label";
    element.dataset.label ||= element.getAttribute(attr);
    element.setAttribute(attr, t(element.dataset.label));
  }
}

export function categoryLabel(category) {
  return ["Normal", "Homeo"].includes(category) ? t(category) : category;
}

export async function setupLanguage() {
  const codes = Array.from(picker.options, option => option.value).filter(Boolean);
  const detected = () => Array.from(navigator.languages || [navigator.language],
    locale => locale.toLowerCase().split("-")[0]).find(code => codes.includes(code)) || "en";
  let choice;
  try {
    const legacy = "your-turn-language:" + scope;
    const saved = localStorage.getItem(preference) ?? localStorage.getItem(legacy);
    if (codes.includes(saved)) choice = saved;
    if (localStorage.getItem(legacy) !== null) {
      if (choice) localStorage.setItem(preference, choice);
      localStorage.removeItem(legacy);
    }
  } catch {
    // Session-only selection still works when storage is blocked.
  }
  let revision = 0;
  async function apply() {
    const current = ++revision;
    let code = choice || detected();
    if (!dictionaries.has(code)) {
      try {
        const response = await fetch(new URL("./locales/" + code + ".json", import.meta.url));
        if (!response.ok) throw new Error("Language unavailable");
        const labels = await response.json();
        if (code === "hi" && document.querySelector(".console")) {
          const extra = await fetch(new URL("./admin-hi.json", import.meta.url));
          if (extra.ok) Object.assign(labels, await extra.json());
        }
        dictionaries.set(code, labels);
      } catch {
        code = document.documentElement.lang;
      }
    }
    if (current !== revision) return;
    messages = dictionaries.get(code);
    picker.value = code;
    document.documentElement.lang = code;
    document.documentElement.dir = code === "ar" ? "rtl" : "ltr";
    document.title = t(title) + " · QPro";
    translate(document);
    document.dispatchEvent(new Event("languagechange"));
  }
  picker.addEventListener("change", () => {
    choice = picker.value;
    apply();
    try {
      if (choice) localStorage.setItem(preference, choice);
      else localStorage.removeItem(preference);
    } catch {
      // The page remains usable without remembering a preference.
    }
  });
  window.addEventListener("languagechange", () => { if (!choice) apply(); });
  await apply();
}
