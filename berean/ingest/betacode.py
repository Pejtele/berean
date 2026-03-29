"""
berean/ingest/betacode.py — Betacode-to-Unicode converters for CATSS data.

Two public functions:
  - hebrew_betacode_to_unicode(text)  : CCAT Hebrew Betacode → Unicode
  - greek_betacode_to_unicode(text)   : TLG Greek Betacode → Unicode

Hebrew CCAT Betacode
--------------------
Consonants are uppercase Latin letters and a few ASCII symbols.  The `/`
character is a prefix separator (e.g. B/R)$YT = ב + ראשׁית); it is simply
stripped.  Unrecognised characters (text-critical sigla, numerals, etc.) are
silently dropped.

Final forms (K→ך, M→ם, N→ן, P→ף, C→ץ) are applied when the character is the
last *consonant* in a whitespace-delimited token.  Final-form candidates that
are followed by more Betacode consonants within the same token stay in medial
form.

& and $ encode shin vs. sin by attaching the appropriate dot to U+05E9:
  &  →  שׁ  (U+05E9 U+05C1)
  $  →  שׂ  (U+05E9 U+05C2)

Greek TLG Betacode
------------------
Diacritics *precede* the vowel they modify in Betacode.  The algorithm
buffers any diacritics encountered before a base letter, then combines them
using Unicode combining characters before normalising to NFC precomposed
forms where available.

Combining characters used:
  U+0313  COMBINING COMMA ABOVE           → smooth breathing ( ) )
  U+0314  COMBINING REVERSED COMMA ABOVE  → rough breathing ( ( )
  U+0301  COMBINING ACUTE ACCENT          → acute ( / )
  U+0300  COMBINING GRAVE ACCENT          → grave ( \\ )
  U+0342  COMBINING GREEK PERISPOMENI     → circumflex ( = )
  U+0345  COMBINING GREEK YPOGEGRAMMENI   → iota subscript ( | )
  U+0308  COMBINING DIAERESIS             → diaeresis ( + )

The iota subscript marker `|` *follows* the vowel in Betacode; it is handled
after the base letter is emitted.

Final sigma: S at the end of a whitespace-delimited token → ς.  S elsewhere
→ σ.  J always → ς.

`*` marks the next letter as uppercase (capital).  Apostrophe `'` is
preserved as a literal apostrophe character.
"""

import unicodedata

# ---------------------------------------------------------------------------
# Special marker pass-through tokens
# ---------------------------------------------------------------------------

_SPECIAL_MARKERS = frozenset({"---", "--+", "^^^"})


# ---------------------------------------------------------------------------
# Hebrew CCAT Betacode
# ---------------------------------------------------------------------------

# Consonants without final forms
_HEB_SIMPLE: dict[str, str] = {
    ")": "\u05D0",  # א aleph
    "B": "\u05D1",  # ב bet
    "G": "\u05D2",  # ג gimel
    "D": "\u05D3",  # ד dalet
    "H": "\u05D4",  # ה he
    "W": "\u05D5",  # ו vav
    "Z": "\u05D6",  # ז zayin
    "X": "\u05D7",  # ח chet
    "+": "\u05D8",  # ט tet
    "Y": "\u05D9",  # י yod
    "L": "\u05DC",  # ל lamed
    "S": "\u05E1",  # ס samekh
    "(": "\u05E2",  # ע ayin
    "Q": "\u05E7",  # ק qof
    "R": "\u05E8",  # ר resh
    "T": "\u05EA",  # ת tav
}

# Consonants that have final forms: (medial, final)
_HEB_FINAL_PAIRS: dict[str, tuple[str, str]] = {
    "K": ("\u05DB", "\u05DA"),  # כ / ך kaf
    "M": ("\u05DE", "\u05DD"),  # מ / ם mem
    "N": ("\u05E0", "\u05DF"),  # נ / ן nun
    "P": ("\u05E4", "\u05E3"),  # פ / ף pe
    "C": ("\u05E6", "\u05E5"),  # צ / ץ tsade
}

# Characters that count as consonants for final-form detection.
# / is a separator and is stripped; & and $ produce two-char output.
_HEB_CONSONANT_BETACODE: frozenset[str] = frozenset(
    _HEB_SIMPLE.keys() | _HEB_FINAL_PAIRS.keys() | {"&", "$"}
)


def _convert_hebrew_word(word: str) -> str:
    """
    Convert a single whitespace-free Hebrew Betacode token to Unicode.

    Strategy:
    1. Determine which Betacode character is the *last consonant* in the token
       (ignoring / separators and any unrecognised characters).
    2. Walk the token left-to-right, mapping characters:
       - / → skip
       - & → שׁ (U+05E9 U+05C1)
       - $ → שׂ (U+05E9 U+05C2)
       - final-form consonant at last-consonant position → final Unicode form
       - final-form consonant elsewhere → medial Unicode form
       - simple consonant → direct mapping
       - anything else → skip (text-critical sigla, digits, etc.)
    """
    # Find the index of the last consonant character in the token
    last_consonant_idx: int = -1
    for i, ch in enumerate(word):
        if ch in _HEB_CONSONANT_BETACODE:
            last_consonant_idx = i

    result: list[str] = []
    for i, ch in enumerate(word):
        if ch == "/":
            continue  # prefix separator — strip
        if ch == "&":
            result.append("\u05E9\u05C1")  # shin + shin dot
        elif ch == "$":
            result.append("\u05E9\u05C2")  # shin + sin dot
        elif ch in _HEB_FINAL_PAIRS:
            medial, final = _HEB_FINAL_PAIRS[ch]
            if i == last_consonant_idx:
                result.append(final)
            else:
                result.append(medial)
        elif ch in _HEB_SIMPLE:
            result.append(_HEB_SIMPLE[ch])
        # else: unknown character → skip silently

    return "".join(result)


def hebrew_betacode_to_unicode(text: str) -> str:
    """
    Convert Hebrew CCAT Betacode text to Unicode.

    Special markers (---, --+, ^^^) and empty strings are returned unchanged.
    Multi-word input is processed word-by-word so that final forms are
    determined independently per whitespace-delimited token.
    """
    if not text or text in _SPECIAL_MARKERS:
        return text

    tokens = text.split(" ")
    converted = [_convert_hebrew_word(t) for t in tokens]
    return " ".join(converted)


# ---------------------------------------------------------------------------
# Greek TLG Betacode (CATSS variant)
# ---------------------------------------------------------------------------
#
# CATSS uses POST-position diacritics: diacritics appear AFTER the letter
# they modify, not before.  For example:
#   E)N  → ε with smooth breathing, ν  → ἐν
#   H=|  → η with circumflex + iota subscript → ῇ
#   O(   → ο with rough breathing → ὁ
#   O/   → ο with acute → ό
#
# This is different from standard TLG Betacode where diacritics precede the
# vowel.  The CATSS evidence (E)N, A)RXH=|, etc.) is unambiguous.
#
# Algorithm: emit each base letter immediately, then apply any following
# diacritics to the previously emitted letter by re-normalising.

# Base letter mapping (uppercase Betacode → lowercase Greek Unicode)
_GRK_BASE: dict[str, str] = {
    "A": "α",   # alpha
    "B": "β",   # beta
    "G": "γ",   # gamma
    "D": "δ",   # delta
    "E": "ε",   # epsilon
    "V": "ϝ",   # digamma (rare)
    "Z": "ζ",   # zeta
    "H": "η",   # eta
    "Q": "θ",   # theta
    "I": "ι",   # iota
    "K": "κ",   # kappa
    "L": "λ",   # lambda
    "M": "μ",   # mu
    "N": "ν",   # nu
    "C": "ξ",   # xi
    "O": "ο",   # omicron
    "P": "π",   # pi
    "R": "ρ",   # rho
    "T": "τ",   # tau
    "U": "υ",   # upsilon
    "F": "φ",   # phi
    "X": "χ",   # chi
    "Y": "ψ",   # psi
    "W": "ω",   # omega
}

# Combining mark codepoints for each Betacode diacritic symbol (post-position)
_GRK_COMBINING: dict[str, str] = {
    ")": "\u0313",  # smooth breathing (COMBINING COMMA ABOVE)
    "(": "\u0314",  # rough breathing  (COMBINING REVERSED COMMA ABOVE)
    "/": "\u0301",  # acute accent
    "\\": "\u0300", # grave accent
    "=": "\u0342",  # perispomeni (circumflex) (COMBINING GREEK PERISPOMENI)
    "+": "\u0308",  # diaeresis
}

# Sigma needs special treatment: S → σ (medial) or ς (final); J → ς always
_GRK_SIGMA_FINAL = "ς"
_GRK_SIGMA_MEDIAL = "σ"

# Set of all base-letter characters for final-sigma lookahead
_GRK_BASE_CHARS: frozenset[str] = frozenset(_GRK_BASE.keys()) | {"S", "J"}


def _is_last_base_letter(token: str, pos: int) -> bool:
    """
    Return True if the character at `pos` is the last base-letter character
    in `token` (diacritics and | following it do not count as base letters).
    """
    for ch in token[pos + 1:]:
        if ch in _GRK_BASE_CHARS:
            return False
    return True


def _apply_diacritic_to_last(parts: list[str], combining: str) -> None:
    """
    Add a combining diacritic to the most recently emitted letter cluster in
    `parts`, then re-normalise to NFC in place.

    If `parts` is empty (diacritic at start of token), the mark is silently
    discarded.
    """
    if not parts:
        return
    # Decompose the last cluster, append the new combining mark, recompose.
    last = unicodedata.normalize("NFD", parts[-1])
    recomposed = unicodedata.normalize("NFC", last + combining)
    parts[-1] = recomposed


def _convert_greek_word(token: str) -> str:
    """
    Convert a single whitespace-free Greek TLG Betacode token to Unicode.

    Parsing rules (CATSS post-position diacritics):
    - Base letters A-Z (except S, J) are emitted immediately as lowercase Greek.
    - Diacritics ) ( / \\ = + appear AFTER the letter they modify; they are
      applied to the most recently emitted letter.
    - | (iota subscript) also follows the vowel; applied as U+0345.
    - * marks the next letter as uppercase (rare in CATSS).
    - S at end-of-word → ς; S elsewhere → σ; J always → ς.
    - ' (apostrophe/elision) is emitted as a literal right-single-quote.
    - Unrecognised characters are skipped silently.
    """
    parts: list[str] = []
    next_upper: bool = False

    i = 0
    while i < len(token):
        ch = token[i]

        if ch == "*":
            next_upper = True
            i += 1
            continue

        if ch == "|":
            # Iota subscript — post-position, applies to the previous vowel
            _apply_diacritic_to_last(parts, "\u0345")
            i += 1
            continue

        if ch == "'":
            parts.append("\u2019")  # RIGHT SINGLE QUOTATION MARK (apostrophe)
            i += 1
            continue

        if ch in _GRK_COMBINING:
            # Post-position diacritic: apply to the previously emitted letter
            _apply_diacritic_to_last(parts, _GRK_COMBINING[ch])
            i += 1
            continue

        if ch == "S":
            base_char = _GRK_SIGMA_FINAL if _is_last_base_letter(token, i) else _GRK_SIGMA_MEDIAL
            if next_upper:
                base_char = base_char.upper()
                next_upper = False
            parts.append(base_char)
            i += 1
            continue

        if ch == "J":
            base_char = _GRK_SIGMA_FINAL
            if next_upper:
                base_char = base_char.upper()
                next_upper = False
            parts.append(base_char)
            i += 1
            continue

        if ch in _GRK_BASE:
            base_char = _GRK_BASE[ch]
            if next_upper:
                base_char = base_char.upper()
                next_upper = False
            parts.append(base_char)
            i += 1
            continue

        # Unknown character → skip silently
        i += 1

    return "".join(parts)


def greek_betacode_to_unicode(text: str) -> str:
    """
    Convert Greek TLG Betacode text to Unicode.

    Special markers (---, --+, ^^^) and empty strings are returned unchanged.
    Multi-word input is processed word-by-word so that final sigma detection
    is determined independently per whitespace-delimited token.
    """
    if not text or text in _SPECIAL_MARKERS:
        return text

    tokens = text.split(" ")
    converted = [_convert_greek_word(t) for t in tokens]
    return " ".join(converted)
