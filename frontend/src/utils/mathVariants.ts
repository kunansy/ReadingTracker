interface Alphabet {
  /** The code points of the styled A, a, 0, Α and α. */
  upper?: number;
  lower?: number;
  digit?: number;
  greekUpper?: number;
  greekLower?: number;
  /** The letters Unicode had before the alphabet was added. */
  exceptions?: Readonly<Record<string, string>>;
}

const ALPHABETS: Readonly<Record<string, Alphabet>> = {
  bold: {
    upper: 0x1d400,
    lower: 0x1d41a,
    digit: 0x1d7ce,
    greekUpper: 0x1d6a8,
    greekLower: 0x1d6c2,
  },
  italic: {
    upper: 0x1d434,
    lower: 0x1d44e,
    greekUpper: 0x1d6e2,
    greekLower: 0x1d6fc,
    exceptions: { h: "ℎ" },
  },
  "bold-italic": { upper: 0x1d468, lower: 0x1d482, greekUpper: 0x1d71c, greekLower: 0x1d736 },
  script: {
    upper: 0x1d49c,
    lower: 0x1d4b6,
    exceptions: {
      B: "ℬ",
      E: "ℰ",
      F: "ℱ",
      H: "ℋ",
      I: "ℐ",
      L: "ℒ",
      M: "ℳ",
      R: "ℛ",
      e: "ℯ",
      g: "ℊ",
      o: "ℴ",
    },
  },
  fraktur: {
    upper: 0x1d504,
    lower: 0x1d51e,
    exceptions: { C: "ℭ", H: "ℌ", I: "ℑ", R: "ℜ", Z: "ℨ" },
  },
  "double-struck": {
    upper: 0x1d538,
    lower: 0x1d552,
    digit: 0x1d7d8,
    exceptions: { C: "ℂ", H: "ℍ", N: "ℕ", P: "ℙ", Q: "ℚ", R: "ℝ", Z: "ℤ" },
  },
  "sans-serif": { upper: 0x1d5a0, lower: 0x1d5ba, digit: 0x1d7e2 },
  "sans-serif-italic": { upper: 0x1d608, lower: 0x1d622 },
  monospace: { upper: 0x1d670, lower: 0x1d68a, digit: 0x1d7f6 },
};

const RANGES: readonly [
  first: string,
  last: string,
  start: Exclude<keyof Alphabet, "exceptions">,
][] = [
  ["A", "Z", "upper"],
  ["a", "z", "lower"],
  ["0", "9", "digit"],
  ["Α", "Ω", "greekUpper"],
  ["α", "ω", "greekLower"],
];

function styleLetter(letter: string, alphabet: Alphabet): string | undefined {
  const exception = alphabet.exceptions?.[letter];
  if (exception !== undefined) {
    return exception;
  }
  for (const [first, last, key] of RANGES) {
    const start = alphabet[key];
    if (start !== undefined && letter >= first && letter <= last) {
      return String.fromCodePoint(start + letter.charCodeAt(0) - first.charCodeAt(0));
    }
  }
  return undefined;
}

/** The text in the characters of the alphabet; undefined when it lacks one of them. */
function styleLetters(text: string, alphabet: Alphabet): string | undefined {
  const letters = Array.from(text, (letter) => styleLetter(letter, alphabet));
  return letters.includes(undefined) ? undefined : letters.join("");
}

/**
 * Chromium ignores `mathvariant`, so that ℝ would look like R. A variable or a number gets the
 * Unicode characters of its style, a text keeps its letters and gets a class.
 */
export function styleToken(token: Element): void {
  const variant = token.getAttribute("mathvariant");
  // "normal" is the one variant the browsers know.
  if (variant === null || variant === "normal") {
    return;
  }
  token.removeAttribute("mathvariant");
  const alphabet = token.localName === "mtext" ? undefined : ALPHABETS[variant];
  const styled = alphabet && styleLetters(token.textContent, alphabet);
  if (styled === undefined) {
    token.setAttribute("class", `formula__${variant}`);
  } else {
    token.textContent = styled;
  }
}
