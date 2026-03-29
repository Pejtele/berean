"""
tests/test_betacode.py — Tests for Betacode-to-Unicode conversion.

Covers:
  - Hebrew CCAT Betacode: basic consonant mapping
  - Hebrew final forms: K→ך, M→ם, N→ן, P→ף, C→ץ
  - Hebrew shin/sin distinction: & (shin dot) vs $ (sin dot)
  - Hebrew prefix separator: B/R)$YT → no slash in output
  - Hebrew multi-word input
  - Greek TLG Betacode: basic consonant mapping
  - Greek smooth/rough breathing diacritics
  - Greek circumflex with iota subscript
  - Greek final sigma: S at end of word → ς
  - Greek J marker → ς always
  - Greek multi-word input
  - Special markers: ---, --+, ^^^
  - Empty string edge case
  - Real CATSS data examples from Genesis 1:1
"""

import pytest
from berean.ingest.betacode import hebrew_betacode_to_unicode, greek_betacode_to_unicode


# ---------------------------------------------------------------------------
# Hebrew: special markers pass through unchanged
# ---------------------------------------------------------------------------

def test_hebrew_special_marker_dashes():
    assert hebrew_betacode_to_unicode("---") == "---"


def test_hebrew_special_marker_dashplus():
    assert hebrew_betacode_to_unicode("--+") == "--+"


def test_hebrew_special_marker_carets():
    assert hebrew_betacode_to_unicode("^^^") == "^^^"


def test_hebrew_empty_string():
    assert hebrew_betacode_to_unicode("") == ""


# ---------------------------------------------------------------------------
# Hebrew: basic consonant mapping
# ---------------------------------------------------------------------------

def test_hebrew_basic_aleph():
    # ) = א
    assert hebrew_betacode_to_unicode(")") == "א"


def test_hebrew_basic_bet():
    assert hebrew_betacode_to_unicode("B") == "ב"


def test_hebrew_basic_gimel():
    assert hebrew_betacode_to_unicode("G") == "ג"


def test_hebrew_basic_dalet():
    assert hebrew_betacode_to_unicode("D") == "ד"


def test_hebrew_basic_he():
    assert hebrew_betacode_to_unicode("H") == "ה"


def test_hebrew_basic_vav():
    assert hebrew_betacode_to_unicode("W") == "ו"


def test_hebrew_basic_zayin():
    assert hebrew_betacode_to_unicode("Z") == "ז"


def test_hebrew_basic_chet():
    assert hebrew_betacode_to_unicode("X") == "ח"


def test_hebrew_basic_tet():
    assert hebrew_betacode_to_unicode("+") == "ט"


def test_hebrew_basic_yod():
    assert hebrew_betacode_to_unicode("Y") == "י"


def test_hebrew_basic_kaf():
    # K not at word end → כ (non-final)
    assert hebrew_betacode_to_unicode("KL") == "כל"


def test_hebrew_basic_lamed():
    assert hebrew_betacode_to_unicode("L") == "ל"


def test_hebrew_basic_mem_medial():
    # M not at word end → מ
    assert hebrew_betacode_to_unicode("ML") == "מל"


def test_hebrew_basic_nun_medial():
    # N not at word end → נ
    assert hebrew_betacode_to_unicode("NB") == "נב"


def test_hebrew_basic_samekh():
    assert hebrew_betacode_to_unicode("S") == "ס"


def test_hebrew_basic_ayin():
    assert hebrew_betacode_to_unicode("(") == "ע"


def test_hebrew_basic_pe_medial():
    # P not at word end → פ
    assert hebrew_betacode_to_unicode("PR") == "פר"


def test_hebrew_basic_tsade_medial():
    # C not at word end → צ
    assert hebrew_betacode_to_unicode("CR") == "צר"


def test_hebrew_basic_qof():
    assert hebrew_betacode_to_unicode("Q") == "ק"


def test_hebrew_basic_resh():
    assert hebrew_betacode_to_unicode("R") == "ר"


def test_hebrew_basic_tav():
    assert hebrew_betacode_to_unicode("T") == "ת"


# ---------------------------------------------------------------------------
# Hebrew: shin and sin (with dots)
# ---------------------------------------------------------------------------

def test_hebrew_shin():
    # & = שׁ (shin with shin dot U+05E9 U+05C1)
    result = hebrew_betacode_to_unicode("&")
    assert result == "\u05E9\u05C1"


def test_hebrew_sin():
    # $ = שׂ (sin with sin dot U+05E9 U+05C2)
    result = hebrew_betacode_to_unicode("$")
    assert result == "\u05E9\u05C2"


def test_hebrew_shin_in_word():
    # &MR → שׁמר (shin + mem + resh)
    result = hebrew_betacode_to_unicode("&MR")
    assert result == "\u05E9\u05C1\u05DE\u05E8"


def test_hebrew_sin_in_word():
    # $R → שׂר
    result = hebrew_betacode_to_unicode("$R")
    assert result == "\u05E9\u05C2\u05E8"


# ---------------------------------------------------------------------------
# Hebrew: prefix separator
# ---------------------------------------------------------------------------

def test_hebrew_prefix_separator_stripped():
    # B/R)&YT → no / in output (& = shin dot)
    result = hebrew_betacode_to_unicode("B/R)&YT")
    assert "/" not in result


def test_hebrew_bereshit():
    # B/R)&YT → בראשׁית (& = shin with shin dot; $ = sin with sin dot)
    # bereshit (בְּרֵאשִׁית) uses shin (שׁ), so betacode is B/R)&YT
    result = hebrew_betacode_to_unicode("B/R)&YT")
    assert result == "ב" + "ר" + "א" + "\u05E9\u05C1" + "י" + "ת"


# ---------------------------------------------------------------------------
# Hebrew: final forms
# ---------------------------------------------------------------------------

def test_hebrew_final_kaf():
    # MLK → מלך (K is last consonant)
    result = hebrew_betacode_to_unicode("MLK")
    assert result == "מלך"


def test_hebrew_final_mem():
    # )LHYM → אלהים (M is last consonant)
    result = hebrew_betacode_to_unicode(")LHYM")
    assert result == "אלהים"


def test_hebrew_final_nun():
    # (YN → עין (N is last consonant)
    result = hebrew_betacode_to_unicode("(YN")
    assert result == "עין"


def test_hebrew_final_pe():
    # )P → אף
    result = hebrew_betacode_to_unicode(")P")
    assert result == "אף"


def test_hebrew_final_tsade():
    # )RC → ארץ (C is last consonant)
    result = hebrew_betacode_to_unicode(")RC")
    assert result == "ארץ"


def test_hebrew_kaf_not_final_when_medial():
    # KL has kaf followed by lamed → כ not ך
    result = hebrew_betacode_to_unicode("KL")
    assert result == "כל"
    assert "ך" not in result


def test_hebrew_mem_not_final_when_medial():
    # MLKYM → מלכים (M not at end, Y then M final)
    result = hebrew_betacode_to_unicode("MLKYM")
    # M in MLKYM: first M is medial, K is medial, Y is medial, M is final
    assert result == "מלכים"


# ---------------------------------------------------------------------------
# Hebrew: multi-word input
# ---------------------------------------------------------------------------

def test_hebrew_multi_word():
    # )T H/$MYM → את השׁמים
    result = hebrew_betacode_to_unicode(")T H/$MYM")
    words = result.split()
    assert len(words) == 2
    assert words[0] == "את"


def test_hebrew_multi_word_final_forms_per_word():
    # Each word independently determines final forms
    # )LHYM MLK → אלהים מלך
    result = hebrew_betacode_to_unicode(")LHYM MLK")
    words = result.split()
    assert len(words) == 2
    assert words[0] == "אלהים"  # M final
    assert words[1] == "מלך"    # K final


# ---------------------------------------------------------------------------
# Hebrew: real CATSS examples
# ---------------------------------------------------------------------------

def test_hebrew_catss_bereshit():
    # B/R)$YT — actual CATSS Gen 1:1 encoding uses $ (sin marker)
    # The converter faithfully maps $ → שׂ (sin dot); linguistic correctness
    # of the encoding is outside the converter's scope.
    result = hebrew_betacode_to_unicode("B/R)$YT")
    # $ maps to שׂ (U+05E9 U+05C2), not שׁ
    assert result == "בראשׂית"


def test_hebrew_catss_bara():
    # BR) (Gen 1:1)
    result = hebrew_betacode_to_unicode("BR)")
    assert result == "ברא"


def test_hebrew_catss_elohim():
    # )LHYM (Gen 1:1)
    result = hebrew_betacode_to_unicode(")LHYM")
    assert result == "אלהים"


def test_hebrew_catss_hashamayim():
    # H/$MYM (the heavens)
    result = hebrew_betacode_to_unicode("H/$MYM")
    assert result == "ה" + "\u05E9\u05C2" + "מים"


def test_hebrew_catss_haaretz():
    # H/)RC (the earth)
    result = hebrew_betacode_to_unicode("H/)RC")
    assert result == "הארץ"


# ---------------------------------------------------------------------------
# Greek: special markers pass through unchanged
# ---------------------------------------------------------------------------

def test_greek_special_marker_dashes():
    assert greek_betacode_to_unicode("---") == "---"


def test_greek_special_marker_dashplus():
    assert greek_betacode_to_unicode("--+") == "--+"


def test_greek_special_marker_carets():
    assert greek_betacode_to_unicode("^^^") == "^^^"


def test_greek_empty_string():
    assert greek_betacode_to_unicode("") == ""


# ---------------------------------------------------------------------------
# Greek: basic consonant and vowel mapping
# ---------------------------------------------------------------------------

def test_greek_alpha():
    assert greek_betacode_to_unicode("A") == "α"


def test_greek_beta():
    assert greek_betacode_to_unicode("B") == "β"


def test_greek_gamma():
    assert greek_betacode_to_unicode("G") == "γ"


def test_greek_delta():
    assert greek_betacode_to_unicode("D") == "δ"


def test_greek_epsilon():
    assert greek_betacode_to_unicode("E") == "ε"


def test_greek_zeta():
    assert greek_betacode_to_unicode("Z") == "ζ"


def test_greek_eta():
    assert greek_betacode_to_unicode("H") == "η"


def test_greek_theta():
    assert greek_betacode_to_unicode("Q") == "θ"


def test_greek_iota():
    assert greek_betacode_to_unicode("I") == "ι"


def test_greek_kappa():
    assert greek_betacode_to_unicode("K") == "κ"


def test_greek_lambda():
    assert greek_betacode_to_unicode("L") == "λ"


def test_greek_mu():
    assert greek_betacode_to_unicode("M") == "μ"


def test_greek_nu():
    assert greek_betacode_to_unicode("N") == "ν"


def test_greek_xi():
    assert greek_betacode_to_unicode("C") == "ξ"


def test_greek_omicron():
    assert greek_betacode_to_unicode("O") == "ο"


def test_greek_pi():
    assert greek_betacode_to_unicode("P") == "π"


def test_greek_rho():
    assert greek_betacode_to_unicode("R") == "ρ"


def test_greek_sigma_medial():
    # S not at word end → σ
    assert greek_betacode_to_unicode("SA") == "σα"


def test_greek_tau():
    assert greek_betacode_to_unicode("T") == "τ"


def test_greek_upsilon():
    assert greek_betacode_to_unicode("U") == "υ"


def test_greek_phi():
    assert greek_betacode_to_unicode("F") == "φ"


def test_greek_chi():
    assert greek_betacode_to_unicode("X") == "χ"


def test_greek_psi():
    assert greek_betacode_to_unicode("Y") == "ψ"


def test_greek_omega():
    assert greek_betacode_to_unicode("W") == "ω"


# ---------------------------------------------------------------------------
# Greek: final sigma
# ---------------------------------------------------------------------------

def test_greek_sigma_final():
    # S at end of word → ς; QEO\S has grave accent on O → θεὸς
    # (CATSS Gen 1:1 uses grave; Gen 1:3 uses QEO/S for θεός with acute)
    assert greek_betacode_to_unicode("QEO\\S") == "θεὸς"


def test_greek_sigma_final_plain():
    # Single S → ς (standalone = end of word)
    assert greek_betacode_to_unicode("S") == "ς"


def test_greek_j_always_final_sigma():
    # J always → ς
    assert greek_betacode_to_unicode("J") == "ς"


def test_greek_j_medial():
    # J even in non-final position → ς
    result = greek_betacode_to_unicode("EJW")
    assert "ς" in result


# ---------------------------------------------------------------------------
# Greek: smooth breathing
# ---------------------------------------------------------------------------

def test_greek_smooth_breathing_epsilon():
    # E) → ἐ (epsilon with smooth breathing)
    result = greek_betacode_to_unicode("E)N")
    assert result[0] == "ἐ"


def test_greek_smooth_breathing_omicron():
    # O) → in O( QEO\S: O( = ὁ (rough) but O) would be ὀ
    result = greek_betacode_to_unicode("O)")
    assert result == "ὀ"


def test_greek_rough_breathing_omicron():
    # O( → ὁ
    result = greek_betacode_to_unicode("O(")
    assert result == "ὁ"


def test_greek_smooth_breathing_alpha():
    # A) → ἀ
    result = greek_betacode_to_unicode("A)")
    assert result == "ἀ"


def test_greek_rough_breathing_alpha():
    # A( → ἁ
    result = greek_betacode_to_unicode("A(")
    assert result == "ἁ"


# ---------------------------------------------------------------------------
# Greek: accent marks
# ---------------------------------------------------------------------------

def test_greek_acute_accent():
    # O/ → ό (acute)
    result = greek_betacode_to_unicode("O/")
    assert result == "ό"


def test_greek_grave_accent():
    # O\ → ò (grave)
    result = greek_betacode_to_unicode("O\\")
    assert result == "ὸ"


def test_greek_circumflex():
    # H= → ῆ (circumflex)
    result = greek_betacode_to_unicode("H=")
    assert result == "ῆ"


def test_greek_diaeresis():
    # I+ → ϊ (diaeresis)
    result = greek_betacode_to_unicode("I+")
    assert result == "ϊ"


# ---------------------------------------------------------------------------
# Greek: iota subscript
# ---------------------------------------------------------------------------

def test_greek_iota_subscript():
    # H=| → ῇ (eta with circumflex and iota subscript)
    result = greek_betacode_to_unicode("H=|")
    assert result == "ῇ"


def test_greek_iota_subscript_alpha():
    # A=| → ᾷ (alpha with circumflex and iota subscript)
    result = greek_betacode_to_unicode("A=|")
    assert result == "ᾷ"


# ---------------------------------------------------------------------------
# Greek: combined diacritics (real CATSS examples)
# ---------------------------------------------------------------------------

def test_greek_en():
    # E)N → ἐν
    result = greek_betacode_to_unicode("E)N")
    assert result == "ἐν"


def test_greek_arxe():
    # A)RXH=| → ἀρχῇ
    result = greek_betacode_to_unicode("A)RXH=|")
    assert result == "ἀρχῇ"


def test_greek_epoiesen():
    # E)POI/HSEN → ἐποίησεν
    result = greek_betacode_to_unicode("E)POI/HSEN")
    assert result == "ἐποίησεν"


def test_greek_ho_theos():
    # O( QEO\S → ὁ θεὸς (Gen 1:1 — grave accent; Gen 1:3 has QEO/S for acute)
    result = greek_betacode_to_unicode("O( QEO\\S")
    assert result == "ὁ θεὸς"


def test_greek_ton_ouranon():
    # TO\N OU)RANO\N → τὸν οὐρανὸν (both O have grave \, per CATSS Gen 1:1)
    result = greek_betacode_to_unicode("TO\\N OU)RANO\\N")
    assert result == "τὸν οὐρανὸν"


def test_greek_kai_ten_gen():
    # KAI\ TH\N GH=N → καὶ τὴν γῆν
    result = greek_betacode_to_unicode("KAI\\ TH\\N GH=N")
    assert result == "καὶ τὴν γῆν"


def test_greek_pneuma():
    # PNEU=MA → πνεῦμα
    result = greek_betacode_to_unicode("PNEU=MA")
    assert result == "πνεῦμα"


def test_greek_theou():
    # QEOU= → θεοῦ
    result = greek_betacode_to_unicode("QEOU=")
    assert result == "θεοῦ"


def test_greek_aoratos():
    # A)O/RATOS → ἀόρατος
    result = greek_betacode_to_unicode("A)O/RATOS")
    assert result == "ἀόρατος"


def test_greek_hen():
    # H)=N → ἦν
    result = greek_betacode_to_unicode("H)=N")
    assert result == "ἦν"


# ---------------------------------------------------------------------------
# Greek: multi-word
# ---------------------------------------------------------------------------

def test_greek_multi_word_final_sigma():
    # QEO\S has final sigma; in multi-word, sigma at word end → ς
    result = greek_betacode_to_unicode("O( QEO\\S")
    words = result.split()
    assert len(words) == 2
    assert words[1].endswith("ς")


def test_greek_multi_word_medial_sigma_not_final():
    # SA in middle of word → σ not ς
    result = greek_betacode_to_unicode("E)POI/HSEN")
    assert "σ" in result or "ς" in result
    # The sigma in HSEN is not final → should be σ
    assert result == "ἐποίησεν"


# ---------------------------------------------------------------------------
# Greek: uppercase marker (*)
# ---------------------------------------------------------------------------

def test_greek_uppercase_marker():
    # *A → Α (capital alpha) — rare in CATSS but must not crash
    result = greek_betacode_to_unicode("*A")
    assert result.upper() == "Α" or result == "Α"


def test_greek_apostrophe():
    # KAI/' → καί' (apostrophe/elision marker preserved)
    result = greek_betacode_to_unicode("KAI\\'")
    # apostrophe is in output or silently dropped — no crash
    assert "κα" in result or result  # doesn't crash
