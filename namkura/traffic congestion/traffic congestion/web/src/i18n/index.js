import en from "./en.json";
import ta from "./ta.json";

const DICTIONARIES = { en, ta };

export function createTranslator(lang) {
  const dict = DICTIONARIES[lang] || DICTIONARIES.en;

  return function t(key, vars = {}) {
    const parts = key.split(".");
    let cur = dict;
    for (const part of parts) {
      if (cur && Object.prototype.hasOwnProperty.call(cur, part)) {
        cur = cur[part];
      } else {
        cur = null;
        break;
      }
    }
    if (typeof cur !== "string") {
      // Fallback to English
      let fb = DICTIONARIES.en;
      for (const part of parts) {
        if (fb && Object.prototype.hasOwnProperty.call(fb, part)) {
          fb = fb[part];
        } else {
          return key;
        }
      }
      cur = typeof fb === "string" ? fb : key;
    }

    return cur.replace(/\{\{(\w+)\}\}/g, (_, k) =>
      Object.prototype.hasOwnProperty.call(vars, k) ? String(vars[k]) : ""
    );
  };
}

export function formatHourLabel(hour, lang) {
  const h = ((Number(hour) % 24) + 24) % 24;
  const hh = String(h).padStart(2, "0") + ":00";
  if (lang === "ta") {
    if (h < 5) return `அதிகாலை ${hh}`;
    if (h < 12) return `காலை ${hh}`;
    if (h < 16) return `மதியம் ${hh}`;
    if (h < 20) return `மாலை ${hh}`;
    return `இரவு ${hh}`;
  }
  const suffix = h >= 12 ? "PM" : "AM";
  const h12 = h % 12 === 0 ? 12 : h % 12;
  return `${h12}:00 ${suffix}`;
}
