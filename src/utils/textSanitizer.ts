/**
 * Pure Unicode & HTML-entity display text sanitizer for the Ondine Mini App.
 *
 * Eliminates tofu boxes (□) on Android/iOS Telegram WebViews caused by:
 * - Private Use Area characters (U+E000–U+F8FF, Supplementary PUA)
 * - Unicode replacement characters (\uFFFD), lone UTF-16 surrogates, control chars
 * - Unescaped HTML entities from upstream APIs (&amp;, &#39;, &quot;, &#x27;, etc.)
 * - Exotic Telegram fancy-font lookalike alphabets (Tai Viet, Cherokee, Canadian
 *   Aboriginal Syllabics, Mathematical Bold/Script/Fraktur, Circled/Squared letters)
 *   that lack glyphs on many mobile WebViews
 *
 * Preserves native Devanagari, Bengali, standard Latin/punctuation, and regular emojis.
 */

const EXOTIC_LOOKALIKE_MAP: Record<string, string> = {
  // Small Caps
  'ᴀ': 'A', 'ʙ': 'B', 'ᴄ': 'C', 'ᴅ': 'D', 'ᴇ': 'E', 'ғ': 'F', 'ꜰ': 'F',
  'ɢ': 'G', 'ʜ': 'H', 'ɪ': 'I', 'ᴊ': 'J', 'ᴋ': 'K', 'ʟ': 'L', 'ᴍ': 'M',
  'ɴ': 'N', 'ᴏ': 'O', 'ᴘ': 'P', 'ǫ': 'Q', 'ꞯ': 'Q', 'ʀ': 'R', 'ꜱ': 'S',
  'ᴛ': 'T', 'ᴜ': 'U', 'ᴠ': 'V', 'ᴡ': 'W', 'ʏ': 'Y', 'ᴢ': 'Z',
  // Tai Viet & companion stylish letters (very common in Telegram names; often □ on Android)
  'ꪖ': 'a', 'ꪉ': 'g', 'ꪊ': 'u', 'ꪋ': 'c', 'ꪌ': 'c', 'ꪍ': 'c', 'ꪎ': 's',
  'ꪏ': 's', 'ꪐ': 'n', 'ꪑ': 'm', 'ꪒ': 'd', 'ꪓ': 'd', 'ꪔ': 't', 'ꪕ': 't',
  'ꪗ': 'y', 'ꪘ': 'n', 'ꪙ': 'n', 'ꪚ': 'b', 'ꪛ': 'b', 'ꪜ': 'v', 'ꪝ': 'v',
  'ꪞ': 'f', 'ꪟ': 'f', 'ꪠ': 'p', 'ꪡ': 'p', 'ꪢ': 'm', 'ꪣ': 'm', 'ꪤ': 'y',
  'ꪥ': 'y', 'ꪦ': 'r', 'ꪧ': 'r', 'ꪨ': 'l', 'ꪩ': 'l', 'ꪪ': 'w', 'ꪫ': 'v',
  'ꪬ': 'h', 'ꪭ': 'h', 'ꪮ': 'o', 'ꪯ': 'o', 'ꪰ': 'a', 'ꪱ': 'i', 'ꪲ': 'i',
  'ꪳ': 'u', 'ꪴ': 'u', 'ꪵ': 'e', 'ꪶ': 'l', 'ꪷ': 'o', 'ꪸ': 'i', 'ꪹ': 'r',
  'ꪺ': 'u', 'ꪻ': 't', 'ꪼ': 'a', 'ꪽ': 'n', 'ꪾ': 'a', '꪿': '', 'ꫀ': 'e',
  'ꪀ': 'n', '꫁': '', 'ꫂ': '', 'ꫛ': 'k', 'ꫜ': 'n', 'ꫝ': 'h', '꫞': '', '꫟': '',
  'ᦔ': 'd', 'ᠻ': 'f', 'ᧁ': 'g', '᭙': 'w', '᥊': 'x', 'ᥴ': 'c', '꠹': 'j',
  'ƙ': 'k', 'క': 's', 'ƺ': 'z', 'ꪇ': 'q', 'ꪂ': 'k', 'ꪃ': 'k',
  // Cherokee lookalike alphabet
  'Ꭺ': 'A', 'Ᏼ': 'B', 'Ꮯ': 'C', 'Ꭰ': 'D', 'Ꭼ': 'E', 'Ꮐ': 'G', 'Ꮋ': 'H',
  'Ꭵ': 'i', 'Ꮰ': 'J', 'Ꮶ': 'K', 'Ꮮ': 'L', 'Ꮇ': 'M', 'Ꮑ': 'N', 'Ꮻ': 'O',
  'Ꮲ': 'P', 'Ꮔ': 'Q', 'Ꭱ': 'R', 'Ꮪ': 'S', 'Ꭲ': 'T', 'Ꮜ': 'U', 'Ꮩ': 'V',
  'Ꮤ': 'W', 'Ꮭ': 'L', 'Ꭹ': 'Y', 'Ꮓ': 'Z',
  // Canadian Aboriginal Syllabics lookalikes
  'ᗩ': 'A', 'ᗷ': 'B', 'ᑕ': 'C', 'ᗪ': 'D', 'ᗴ': 'E', 'ᖴ': 'F', 'ᘜ': 'G',
  'ᕼ': 'H', 'ᒍ': 'J', 'ᛕ': 'K', 'ᒪ': 'L', 'ᗰ': 'M', 'ᑎ': 'N', 'ᑭ': 'P',
  'ᑫ': 'Q', 'ᖇ': 'R', 'Տ': 'S', 'ᑌ': 'U', 'ᐯ': 'V', 'ᗯ': 'W', '᙭': 'X',
  'ᘔ': 'Z', 'ᕮ': 'E', 'ᕷ': 'V', 'ᕽ': 'X', 'ᖯ': 'b',
  // Script/Blackboard exceptions that NFKC may leave intact
  'ℬ': 'B', 'ℰ': 'E', 'ℱ': 'F', 'ℋ': 'H', 'ℐ': 'I', 'ℒ': 'L', 'ℳ': 'M',
  'ℛ': 'R', 'ℯ': 'e', 'ℊ': 'g', 'ℴ': 'o', 'ℓ': 'l', 'ℎ': 'h', 'ℂ': 'C',
  'ℍ': 'H', 'ℕ': 'N', 'ℙ': 'P', 'ℚ': 'Q', 'ℝ': 'R', 'ℤ': 'Z', 'ℭ': 'C',
  'ℌ': 'H', 'ℑ': 'I', 'ℜ': 'R', 'ℨ': 'Z',
  // Ornamental brackets that often fail on older WebViews
  '꧁': '', '꧂': '', '𓆩': '', '𓆪': '', 'ᥫ': '', '᭡': '', '༄': '', '࿐': '',
  '۝': '', '۞': '',
};

for (let i = 0; i < 26; i += 1) {
  const up = String.fromCharCode(65 + i);
  const lo = String.fromCharCode(97 + i);
  EXOTIC_LOOKALIKE_MAP[String.fromCodePoint(0x24b6 + i)] = up; // Ⓐ-Ⓩ
  EXOTIC_LOOKALIKE_MAP[String.fromCodePoint(0x24d0 + i)] = lo; // ⓐ-ⓩ
  EXOTIC_LOOKALIKE_MAP[String.fromCodePoint(0x1f130 + i)] = up; // 🄰-🅉
  EXOTIC_LOOKALIKE_MAP[String.fromCodePoint(0x1f150 + i)] = up; // 🅐-🅩
  EXOTIC_LOOKALIKE_MAP[String.fromCodePoint(0x1f170 + i)] = up; // 🅰-🆉
}

const NAMED_HTML_ENTITIES: Record<string, string> = {
  amp: '&',
  lt: '<',
  gt: '>',
  quot: '"',
  apos: "'",
  nbsp: ' ',
  ndash: '-',
  mdash: '—',
  hellip: '…',
  rsquo: "'",
  lsquo: "'",
  rdquo: '"',
  ldquo: '"',
};

export function decodeHtmlEntities(input: string): string {
  if (!input || !input.includes('&')) return input;
  return input.replace(/&(#x[0-9a-fA-F]+|#\d+|[a-zA-Z]+);/g, (full, entity: string) => {
    if (entity.startsWith('#x') || entity.startsWith('#X')) {
      const cp = Number.parseInt(entity.slice(2), 16);
      if (Number.isFinite(cp) && cp > 0 && cp <= 0x10ffff && !(cp >= 0xd800 && cp <= 0xdfff)) {
        return String.fromCodePoint(cp);
      }
      return '';
    }
    if (entity.startsWith('#')) {
      const cp = Number.parseInt(entity.slice(1), 10);
      if (Number.isFinite(cp) && cp > 0 && cp <= 0x10ffff && !(cp >= 0xd800 && cp <= 0xdfff)) {
        return String.fromCodePoint(cp);
      }
      return '';
    }
    return NAMED_HTML_ENTITIES[entity.toLowerCase()] ?? full;
  });
}

function isMathematicalAlphanumeric(cp: number): boolean {
  return cp >= 0x1d400 && cp <= 0x1d7ff;
}

function isBoxProneCodePoint(cp: number): boolean {
  // Control chars, C1 controls, replacement char, Private Use Areas (BMP + planes 15/16)
  if (cp <= 0x1f || (cp >= 0x7f && cp <= 0x9f)) return true;
  if (cp === 0xfffd || cp === 0xfeff) return true;
  if (cp >= 0xe000 && cp <= 0xf8ff) return true;
  if (cp >= 0xf0000 && cp <= 0x10ffff) return true;
  // Bidi override / invisible isolate controls
  if ((cp >= 0x202a && cp <= 0x202e) || (cp >= 0x2066 && cp <= 0x2069)) return true;
  // Unpaired UTF-16 surrogates
  if (cp >= 0xd800 && cp <= 0xdfff) return true;
  return false;
}

/**
 * Cleans track titles, artist names, Telegram display names, and group names
 * so mobile WebViews never show □ (tofu) boxes or raw HTML entities.
 */
export function sanitizeDisplayText(
  raw: string | null | undefined,
  fallback = ''
): string {
  if (raw === null || raw === undefined) return fallback;
  let text = String(raw);
  if (!text) return fallback;

  // Strip raw HTML tags if any leaked from Telegram formatted text
  if (text.includes('<') && text.includes('>')) {
    text = text.replace(/<\/?[a-zA-Z][^>]*>/g, '');
  }

  text = decodeHtmlEntities(text);

  const out: string[] = [];
  for (const ch of text) {
    const cp = ch.codePointAt(0);
    if (cp === undefined || isBoxProneCodePoint(cp)) {
      continue;
    }

    const mapped = EXOTIC_LOOKALIKE_MAP[ch];
    if (mapped !== undefined) {
      out.push(mapped);
      continue;
    }

    // Mathematical Bold/Italic/Script/Fraktur/Monospace -> standard ASCII via NFKC
    if (isMathematicalAlphanumeric(cp) || (cp >= 0xff01 && cp <= 0xff5e)) {
      out.push(ch.normalize('NFKC'));
      continue;
    }

    out.push(ch);
  }

  const cleaned = out.join('').replace(/\s+/g, ' ').trim();
  return cleaned || fallback;
}
