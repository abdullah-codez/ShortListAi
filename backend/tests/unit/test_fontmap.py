"""Mapping PDF fonts to bundled families, with every substitution reported (M2-T5)."""

import pytest

from shortlist.replica.fontmap import family_name, guess_class, map_font


@pytest.mark.parametrize(
    ("pdf_font", "family"),
    [("ABCDEF+LMRoman10-Regular", "latin-modern-roman"), ("CMR10", "latin-modern-roman"),
     ("Carlito-Bold", "carlito")],
)  # fmt: skip
def test_an_exact_match_is_not_a_substitution(pdf_font: str, family: str) -> None:
    choice = map_font(pdf_font)
    assert choice.ref.family == family
    assert choice.ref.match == "exact"
    assert choice.substitution is None


@pytest.mark.parametrize(
    ("pdf_font", "family"),
    [("ArialMT", "liberation-sans"), ("Arial-BoldMT", "liberation-sans"),
     ("TimesNewRomanPSMT", "liberation-serif"), ("Calibri", "carlito")],
)  # fmt: skip
def test_a_metric_match_is_reported_as_one(pdf_font: str, family: str) -> None:
    choice = map_font(pdf_font)
    assert choice.ref.family == family
    assert choice.ref.match == "metric"
    assert choice.substitution is not None
    assert choice.substitution.match == "metric"
    assert choice.substitution.original == family_name(pdf_font)  # the family, not the style


@pytest.mark.parametrize(
    ("pdf_font", "family"),
    [("Montserrat-Regular", "liberation-sans"), ("Garamond", "liberation-serif"),
     ("Consolas", "liberation-sans"), ("SomethingUnknown", "liberation-sans"),
     ("CourierNewPSMT", "liberation-sans"), ("XCharter-Roman", "liberation-serif"),
     ("Lato-Regular", "liberation-sans"), ("Cambria", "liberation-serif")],
)  # fmt: skip
def test_an_unknown_font_gets_the_closest_of_its_class_and_is_flagged(
    pdf_font: str, family: str
) -> None:
    choice = map_font(pdf_font)
    assert choice.ref.family == family
    assert choice.ref.match == "closest"
    assert choice.substitution is not None
    assert choice.substitution.match == "closest"


def test_a_weight_or_width_variant_the_bundle_cannot_draw_is_closest_not_metric() -> None:
    narrow = map_font("Arial-Narrow")
    assert narrow.ref.family == "liberation-sans"
    assert narrow.ref.match == "closest"
    assert narrow.substitution is not None
    assert "narrow" in narrow.substitution.reason
    light = map_font("Calibri-Light")
    assert light.ref.match == "closest"
    assert map_font("Calibri-Bold").ref.match == "metric"  # Bold is a style, not a variant


def test_the_subset_tag_is_dropped_and_the_original_name_kept() -> None:
    choice = map_font("QWERTY+Arial-BoldMT")
    assert choice.ref.original_name == "Arial-BoldMT"


@pytest.mark.parametrize(
    ("name", "kind"),
    [("CourierNew", "mono"), ("Helvetica-Neue", "sans"), ("Georgia", "serif"),
     ("Mystery", "sans")],
)  # fmt: skip
def test_class_guesses(name: str, kind: str) -> None:
    assert guess_class(name) == kind


@pytest.mark.parametrize(
    ("name", "kind"),
    [("NotoSerif-Regular", "serif"), ("SourceSerifPro-Regular", "serif"),
     ("NotoSans-Regular", "sans"), ("SlabType", "serif"), ("DejaVuSansMono", "mono")],
)  # fmt: skip
def test_an_explicit_serif_or_sans_word_beats_a_family_guess(name: str, kind: str) -> None:
    assert guess_class(name) == kind


@pytest.mark.parametrize("name", ["Lato-SemiBold", "Lato-ExtraBold", "Lato-Medium", "Lato-Book"])
def test_weights_the_bundle_has_no_face_for_are_not_passed_off_as_exact(name: str) -> None:
    choice = map_font(name)
    assert choice.ref.match == "closest"
    assert choice.substitution is not None


def test_only_the_four_fonts_are_ever_chosen() -> None:
    from shortlist.replica.fontmap import ACTIVE_FAMILIES

    names = ["CMR10", "Arial", "Times", "Calibri", "Georgia", "Courier", "Lato", "XCharter",
             "Cambria", "Roboto-Light", "Mystery", "SourceSansPro-Regular"]  # fmt: skip
    for name in names:
        assert map_font(name).ref.family in ACTIVE_FAMILIES, name
