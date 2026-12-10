// @ts-check
// Korean text rules shared by the screens: one way to write an as-of date, and particles chosen by the final
// consonant. Pure functions; components/info/format.ts re-exports them (home spec 2026-12-10 §6, §8).

const DASH = "—";
const KST_OFFSET_MINUTES = 9 * 60;

/**
 * @typedef {{ year: number, month: number, day: number | null, hour: number | null, minute: number | null }} AsOfParts
 */

const STAMP =
  /^(\d{4})-(\d{2})(?:-(\d{2})(?:[T ](\d{2}):(\d{2})(?::(\d{2})(?:\.\d+)?)?)?)?\s*(Z|[+-]\d{2}:?\d{2})?$/i;

/**
 * Reads "2026-11", "2026-12-08", "2026-12-09 15:55" or an ISO timestamp into Korean wall-clock parts.
 * A stamp with an offset ("Z", "+09:00") is moved to KST; one without is already KST. A stamp at exactly
 * midnight with no offset is a date that went through a datetime column, so it keeps no time.
 * @param {string | null | undefined} value
 * @returns {AsOfParts | null}
 */
export function asOfParts(value) {
  if (typeof value !== "string") return null;
  const match = STAMP.exec(value.trim());
  if (!match) return null;
  const [, y, mo, d, h, mi, s, zone] = match;
  const year = Number(y);
  const month = Number(mo);
  if (month < 1 || month > 12) return null;
  if (d === undefined) return zone ? null : { year, month, day: null, hour: null, minute: null };
  const day = Number(d);
  if (day < 1 || day > 31) return null;
  if (h === undefined) return zone ? null : { year, month, day, hour: null, minute: null };
  const hour = Number(h);
  const minute = Number(mi);
  if (hour > 23 || minute > 59) return null;
  if (!zone) {
    if (hour === 0 && minute === 0 && Number(s ?? 0) === 0) return { year, month, day, hour: null, minute: null };
    return { year, month, day, hour, minute };
  }
  let offset = 0;
  if (zone.toUpperCase() !== "Z") {
    const digits = zone.replace(":", "");
    offset = (digits[0] === "-" ? -1 : 1) * (Number(digits.slice(1, 3)) * 60 + Number(digits.slice(3, 5)));
  }
  const utc = Date.UTC(year, month - 1, day, hour, minute) - offset * 60_000;
  const kst = new Date(utc + KST_OFFSET_MINUTES * 60_000);
  return {
    year: kst.getUTCFullYear(),
    month: kst.getUTCMonth() + 1,
    day: kst.getUTCDate(),
    hour: kst.getUTCHours(),
    minute: kst.getUTCMinutes(),
  };
}

/** Whether the value is a whole month ("2026-11"), the shape of monthly releases. */
export const isMonthOnly = (/** @type {string | null | undefined} */ value) =>
  typeof value === "string" && /^\d{4}-\d{2}$/.test(value.trim());

const pad = (/** @type {number} */ n) => String(n).padStart(2, "0");

/**
 * The one as-of format on the home (spec §8): "12월 8일", "12월 9일 15:55", "11월" for a month. A value outside
 * the year of `relativeTo` keeps its year: "2025년 11월 3일". Without `relativeTo` the year is left out.
 * Missing or unreadable values read "—".
 * @param {string | null | undefined} value
 * @param {{ relativeTo?: string | null }} [options]
 * @returns {string}
 */
export function fmtAsOf(value, options = {}) {
  const parts = asOfParts(value);
  if (!parts) return DASH;
  const reference = asOfParts(options.relativeTo);
  const year = reference && reference.year !== parts.year ? `${parts.year}년 ` : "";
  if (parts.day === null) return `${year}${parts.month}월`;
  const time = parts.hour === null || parts.minute === null ? "" : ` ${pad(parts.hour)}:${pad(parts.minute)}`;
  return `${year}${parts.month}월 ${parts.day}일${time}`;
}

/** @typedef {"" | "c" | "l"} FinalSound "" open syllable, "c" closed, "l" closed by ㄹ */

// Final sounds of what is not a Hangul syllable, as Korean reads it: digits by index (영 일 이 삼 사 오 육 칠 팔 구)
// and Latin letters by their names (엘 엠 엔 end in a consonant, the rest in a vowel).
/** @type {FinalSound[]} */
const DIGIT_FINAL = ["c", "l", "", "c", "", "", "c", "l", "l", ""];
/** @type {Record<string, FinalSound>} */
const LETTER_FINAL = { l: "l", m: "c", n: "c" };

/** @param {string} word @returns {FinalSound} */
function finalSound(word) {
  // A parenthetical or closing punctuation does not take the particle: "삼성전자(우선주)" reads as 삼성전자.
  let text = word.trim();
  for (let previous = ""; previous !== text; ) {
    previous = text;
    text = text.replace(/\s*[([{][^()[\]{}]*[)\]}]\s*$/, "").replace(/["'”’»」』.,!?…·\s]+$/, "");
  }
  const last = text.at(-1);
  if (!last) return "";
  const code = last.charCodeAt(0) - 0xac00;
  if (code >= 0 && code <= 11171) {
    const jong = code % 28;
    return jong === 0 ? "" : jong === 8 ? "l" : "c";
  }
  if (/\d/.test(last)) return DIGIT_FINAL[Number(last)];
  return LETTER_FINAL[last.toLowerCase()] ?? "";
}

/**
 * The particle that fits after `word`, chosen by its final sound: josa("코스피", "은/는") → "는",
 * josa("코스닥", "은/는") → "은", josa("SK하이닉스", "이/가") → "가". Give the pair as "after a consonant/after a
 * vowel". "으로/로" takes "로" after ㄹ as well. Returns the particle only, so a parenthetical can sit between:
 * `${name}(+3.21%)${josa(name, "이/가")}`.
 * @param {string} word
 * @param {string} pair
 * @returns {string}
 */
export function josa(word, pair) {
  const [closed, open = closed] = pair.split("/");
  const final = finalSound(word);
  if (final === "") return open;
  if (final === "l" && closed === "으로") return open;
  return closed;
}
