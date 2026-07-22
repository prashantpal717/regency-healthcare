/**
 * voiceBookingParse — pure transcript→intent helpers for the voice booking flow.
 *
 * Web Speech transcripts are noisy and accent-dependent, so every parser here
 * is deliberately forgiving and always allowed to return `null` — the flow
 * falls back to on-screen taps whenever a parse is uncertain. Kept pure (no
 * React, no I/O) so they can be unit-tested and reused across en/hi.
 *
 * @module
 */

/** Lower-case + collapse whitespace for tolerant matching. */
function norm(text: string): string {
  return text.toLowerCase().replace(/\s+/g, " ").trim();
}

// Spoken-number words → digit, English + Hindi (Devanagari and common
// romanisations). Covers the phone-capture path where recognisers sometimes
// return words instead of numerals.
const DIGIT_WORDS: Record<string, string> = {
  zero: "0", oh: "0", o: "0", "शून्य": "0", "जीरो": "0",
  one: "1", "एक": "1",
  two: "2", to: "2", too: "2", "दो": "2",
  three: "3", "तीन": "3",
  four: "4", for: "4", "चार": "4",
  five: "5", "पांच": "5", "पाँच": "5",
  six: "6", "छह": "6", "छः": "6",
  seven: "7", "सात": "7",
  eight: "8", "आठ": "8",
  nine: "9", "नौ": "9",
};

// Devanagari digits → ASCII.
const DEVANAGARI_DIGITS: Record<string, string> = {
  "०": "0", "१": "1", "२": "2", "३": "3", "४": "4",
  "५": "5", "६": "6", "७": "7", "८": "8", "९": "9",
};

/**
 * Extract a digit string from a spoken phone number.
 *
 * Handles bare numerals ("9140470194"), space-separated numerals, Devanagari
 * digits, and number words in English/Hindi. Returns only the digits found,
 * capped at 15 (E.164 max) — the caller validates length.
 */
export function parsePhoneDigits(transcript: string): string {
  let out = "";
  for (const raw of norm(transcript).split(/[\s,-]+/)) {
    if (!raw) continue;
    const asDevanagari = [...raw].map((ch) => DEVANAGARI_DIGITS[ch] ?? ch).join("");
    const digitsOnly = asDevanagari.replace(/\D/g, "");
    if (digitsOnly) {
      out += digitsOnly;
    } else if (DIGIT_WORDS[raw] !== undefined) {
      out += DIGIT_WORDS[raw];
    }
  }
  return out.slice(0, 15);
}

/** Space out digits so TTS reads "9 1 4 0…" rather than "nine billion…". */
export function spacedDigits(digits: string): string {
  return digits.split("").join(" ");
}

// Common STT mishears of Regency's cities — the Kanpur≈Kapoor trap called out
// in prior call audits, plus Lucknow/Gorakhpur romanisation drift.
const CITY_ALIASES: Record<string, string[]> = {
  kanpur: ["kanpur", "kapoor", "kanpoor", "canpur", "कानपुर"],
  lucknow: ["lucknow", "lakhnau", "lakhnow", "luknow", "लखनऊ"],
  gorakhpur: ["gorakhpur", "gorakpur", "गोरखपुर"],
};

/**
 * Match a spoken city against the available options.
 *
 * @param transcript raw recogniser text
 * @param cities the exact city strings offered on screen (from /api/hospitals)
 * @returns one of `cities`, or null when nothing matches confidently
 */
export function parseCity(transcript: string, cities: string[]): string | null {
  const t = norm(transcript);
  for (const city of cities) {
    const key = city.toLowerCase();
    if (t.includes(key)) return city;
    const aliases = CITY_ALIASES[key];
    if (aliases?.some((a) => t.includes(a))) return city;
  }
  return null;
}

/**
 * Word-boundary match for Latin terms + substring match for Devanagari.
 *
 * JS `\b` is ASCII-only, so a Hindi term wrapped in `\b…\b` never matches —
 * which silently broke every Hindi keyword. This splits the two: Latin
 * alternatives use a real word boundary (won't match inside a bigger word),
 * Devanagari terms use `includes` (safe as whole words in short utterances).
 */
function hasTerm(t: string, latin: string[], deva: string[] = []): boolean {
  if (latin.length && new RegExp(`\\b(${latin.join("|")})\\b`).test(t)) return true;
  return deva.some((d) => t.includes(d));
}

/** Detect consultation mode from speech; null when ambiguous. */
export function parseMode(transcript: string): "opd" | "teleconsult" | null {
  const t = norm(transcript);
  if (hasTerm(t, ["video", "online", "tele", "phone", "home"], ["वीडियो", "ऑनलाइन", "घर"])) return "teleconsult";
  if (hasTerm(t, ["person", "opd", "hospital", "visit", "token", "clinic"], ["अस्पताल", "टोकन", "मिलना"])) return "opd";
  return null;
}

// Explicit ordinals only. Bare cardinals ("one"/"two") are intentionally
// excluded — they collide with clock times and phrases like "the evening one".
const ORDINAL_LATIN: Array<[RegExp, number]> = [
  [/\b(first|1st)\b/, 0],
  [/\b(second|2nd)\b/, 1],
  [/\b(third|3rd)\b/, 2],
  [/\b(fourth|4th)\b/, 3],
  [/\b(fifth|5th)\b/, 4],
];
const ORDINAL_DEVA: Array<[string[], number]> = [
  [["पहला", "पहली", "पहले"], 0],
  [["दूसरा", "दूसरी", "दूसरे"], 1],
  [["तीसरा", "तीसरी", "तीसरे"], 2],
  [["चौथा", "चौथी"], 3],
  [["पांचवा", "पाँचवां"], 4],
];
function matchOrdinal(t: string): number | null {
  for (const [re, idx] of ORDINAL_LATIN) if (re.test(t)) return idx;
  for (const [words, idx] of ORDINAL_DEVA) if (words.some((w) => t.includes(w))) return idx;
  return null;
}

// Spoken cardinal → number, for clock times said as words ("ten thirty").
const NUM_WORD: Record<string, number> = {
  zero: 0, oh: 0, one: 1, two: 2, three: 3, four: 4, five: 5, six: 6, seven: 7,
  eight: 8, nine: 9, ten: 10, eleven: 11, twelve: 12, thirteen: 13, fourteen: 14,
  fifteen: 15, sixteen: 16, seventeen: 17, eighteen: 18, nineteen: 19, twenty: 20,
  thirty: 30, forty: 40, fifty: 50,
};

/** Numbers spoken in a phrase, digits or words: "ten thirty" → [10, 30]. */
function spokenNumbers(t: string): number[] {
  const out: number[] = [];
  for (const tok of t.split(/[\s:.]+/)) {
    if (!tok) continue;
    if (/^\d+$/.test(tok)) {
      if (tok.length === 4) out.push(+tok.slice(0, 2), +tok.slice(2));
      else if (tok.length === 3) out.push(+tok.slice(0, 1), +tok.slice(1));
      else out.push(+tok);
    } else if (tok in NUM_WORD) {
      out.push(NUM_WORD[tok]);
    }
  }
  return out;
}

// ── Cross-script name matching (Hindi STT ⇄ Latin roster names) ─────────────
// The voice flow runs STT in hi-IN when Hindi is chosen, so a spoken doctor /
// member name returns in Devanagari ("दीपक") while the roster stores Latin
// ("Deepak"). A plain substring match can never bridge the two scripts. We
// instead compare a CONSONANT SKELETON — transliterate Devanagari consonants to
// Latin, drop every vowel, collapse doubles — which stays stable across scripts
// AND across vowel-spelling drift ("Deepak"↔"दीपक", "Pandey"↔"पांडे",
// "Reddy"↔"रेड्डी"). Only consonants are mapped; vowel signs / matras are
// skipped since they are stripped anyway.
const DEVA_CONSONANT: Record<string, string> = {
  "क": "k", "ख": "kh", "ग": "g", "घ": "gh", "ङ": "ng",
  "च": "ch", "छ": "chh", "ज": "j", "झ": "jh", "ञ": "ny",
  "ट": "t", "ठ": "th", "ड": "d", "ढ": "dh", "ण": "n",
  "त": "t", "थ": "th", "द": "d", "ध": "dh", "न": "n",
  "प": "p", "फ": "ph", "ब": "b", "भ": "bh", "म": "m",
  "य": "y", "र": "r", "ल": "l", "व": "v",
  "श": "sh", "ष": "sh", "स": "s", "ह": "h",
  "ड़": "r", "ढ़": "rh", "क़": "k", "ख़": "kh", "ग़": "g", "ज़": "z", "फ़": "f",
  "ं": "n", "ँ": "n",
};

/** Consonant-only phonetic key for one token, script-agnostic. */
function consonantSkeleton(token: string): string {
  let out = "";
  for (const ch of token) {
    if (DEVA_CONSONANT[ch] !== undefined) out += DEVA_CONSONANT[ch];
    else if (/[a-zA-Z]/.test(ch)) out += ch.toLowerCase();
  }
  return out.replace(/[aeiou]/g, "").replace(/(.)\1+/g, "$1");
}

/**
 * Resolve a spoken doctor / member choice to an index into `names`.
 *
 * Matches on consonant skeletons so a Hindi-spoken (Devanagari) name resolves
 * against the Latin roster name, then falls back to ordinals ("the first
 * one"). Returns null when neither is confident so the caller shows the taps.
 */
export function parseDoctorIndex(transcript: string, names: string[]): number | null {
  const t = norm(transcript);
  // Skeletons of every spoken word (len ≥ 2 avoids trivial single-consonant hits).
  const spoken = t.split(/\s+/).map(consonantSkeleton).filter((s) => s.length >= 2);
  const prefixMatch = (a: string, b: string) => a.startsWith(b) || b.startsWith(a);
  const byName = names.findIndex((n) => {
    const nameKeys = n
      .replace(/^(dr\.?|डॉ\.?|डॉक्टर)\s+/i, "")
      .split(/\s+/)
      .map(consonantSkeleton)
      .filter((s) => s.length >= 2);
    return nameKeys.some((nk) => spoken.some((sk) => prefixMatch(sk, nk)));
  });
  if (byName >= 0) return byName;
  const ord = matchOrdinal(t);
  return ord !== null && ord < names.length ? ord : null;
}

/**
 * Resolve a spoken time/slot choice to an index into `labels`.
 *
 * `labels` are the on-screen option strings — a Teleconsult slot's start time
 * ("10:30"), or an OPD session's "weekday date time". Matching runs in
 * priority order and is deliberately forgiving:
 *   1. ordinal ("the first one", "दूसरा")
 *   2. "earliest" / "jaldi"
 *   3. an explicit clock time (24h or 12h, colon optional: "1030", "10:30")
 *   4. weekday name (OPD sessions)
 *   5. an unambiguous hour-only match ("the ten o'clock one")
 *   6. period of day (morning / afternoon / evening) → first slot in that band
 * Returns null when nothing matches confidently so the caller shows the taps.
 */
export function parseSlotIndex(transcript: string, labels: string[]): number | null {
  if (labels.length === 0) return null;
  const t = norm(transcript);

  const ord = matchOrdinal(t);
  if (ord !== null && ord < labels.length) return ord;
  if (hasTerm(t, ["earliest", "soonest"]) || /\bfirst available\b/.test(t)
      || t.includes("sabse pehle") || t.includes("jaldi")) return 0;

  const hourMin = (label: string): { h: number; m: string } | null => {
    const hm = label.match(/(\d{1,2}):(\d{2})/);
    return hm ? { h: parseInt(hm[1], 10), m: hm[2] } : null;
  };
  // Numbers spoken as digits OR words ("ten thirty" / "10 30" / "1030").
  const nums = spokenNumbers(t);

  // 3 — explicit clock-time match (hour + minute), 24h + 12h variants.
  if (nums.length >= 2) {
    const spoken = `${nums[0]}${String(nums[1]).padStart(2, "0")}`;
    for (let i = 0; i < labels.length; i++) {
      const parsed = hourMin(labels[i]);
      if (!parsed) continue;
      const { h, m } = parsed;
      const variants = [`${h}${m}`, `${h % 12 || 12}${m}`, `${String(h).padStart(2, "0")}${m}`];
      if (variants.includes(spoken)) return i;
    }
  }

  // 4 — weekday name.
  const weekdays = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"];
  const spokenDay = weekdays.find((d) => t.includes(d));
  if (spokenDay) {
    const idx = labels.findIndex((l) => l.toLowerCase().includes(spokenDay));
    if (idx >= 0) return idx;
  }

  // 5 — hour-only ("the two o'clock one") — only when it resolves to one slot.
  if (nums.length === 1) {
    const hr = nums[0];
    const matches = labels
      .map((l, i) => ({ i, hm: hourMin(l) }))
      .filter(({ hm }) => hm && (hm.h === hr || hm.h % 12 === hr % 12))
      .map(({ i }) => i);
    if (matches.length === 1) return matches[0];
  }

  // 6 — period of day → first slot in the band.
  const band: [number, number] | null =
    hasTerm(t, ["morning"], ["सुबह"]) || t.includes("subah") ? [0, 11]
      : hasTerm(t, ["afternoon", "noon"], ["दोपहर"]) || t.includes("dopahar") ? [12, 16]
      : hasTerm(t, ["evening"], ["शाम"]) || t.includes("shaam") || t.includes("sham") ? [16, 23]
      : null;
  if (band) {
    const idx = labels.findIndex((l) => {
      const hm = hourMin(l);
      return hm !== null && hm.h >= band[0] && hm.h <= band[1];
    });
    if (idx >= 0) return idx;
  }

  return null;
}

/** Affirmative detection for the final confirm step (en + hi). */
export function parseYes(transcript: string): boolean {
  return hasTerm(
    norm(transcript),
    ["yes", "yeah", "yep", "correct", "confirm", "right", "ok", "okay", "sure", "haan", "ha", "sahi", "theek", "pakka"],
    ["हाँ", "हां", "सही", "ठीक", "पक्का"],
  );
}

/** Language switch heard mid-flow — lets the user say "Hindi"/"English". */
export function parseLanguage(transcript: string): "en" | "hi" | null {
  const t = norm(transcript);
  if (hasTerm(t, ["hindi"], ["हिंदी", "हिन्दी"])) return "hi";
  if (hasTerm(t, ["english"], ["अंग्रेजी", "अंग्रेज़ी", "इंग्लिश"])) return "en";
  return null;
}
