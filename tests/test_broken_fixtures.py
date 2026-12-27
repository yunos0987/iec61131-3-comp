"""Each broken fixture is validated through the command line entry point
(python -I -B compat.py validate <tree> --format json) and must produce
exactly one finding: the expected reason code in the expected file."""

import os
import unittest

from tests import helpers

CASES = helpers.load(os.path.join(helpers.FIXTURES, "broken", "cases.json"))["cases"]


class BrokenFixtureTest(unittest.TestCase):
    def _case(self, name):
        case = CASES[name]
        tree = helpers.materialize(case.get("base", "valid"), case.get("outside_tests", False))
        try:
            helpers.apply_ops(tree, case["ops"])
            code, out, err = helpers.run_cli_json("validate", tree)
            # a local Python other than the pinned one adds one warning line; besides the notes the case names
            # (each at least once), nothing else may appear
            lines = helpers.stderr_without_unicode_warning(err).splitlines()
            noted = [ln.split("\t", 1)[0][len("note: "):] for ln in lines if ln.startswith("note: ")]
            self.assertEqual(sorted(set(noted)), sorted(case.get("notes", [])), err)
            self.assertEqual([ln for ln in lines if not ln.startswith("note: ")], [], err)
            self.assertEqual(code, 1, out)
            got = [(f["code"], f["file"]) for f in out["findings"]]
            self.assertEqual(got, [(case["expect"], case["file"])], name)
        finally:
            helpers.cleanup(tree)

    def test_every_case_has_a_test(self):
        names = {n[len("test_"):].replace("_", "-") for n in dir(self) if n.startswith("test_")}
        missing = sorted(n for n in CASES if n not in names)
        self.assertEqual(missing, [])

    def test_valid_corpus_passes(self):
        tree = helpers.materialize("valid")
        try:
            code, out, _ = helpers.run_cli_json("validate", tree)
            self.assertEqual((code, out["findings"]), (0, []))
        finally:
            helpers.cleanup(tree)

    def test_duplicate_key(self):
        self._case("duplicate-key")

    def test_nan(self):
        self._case("nan")

    def test_infinity(self):
        self._case("infinity")

    def test_lone_surrogate(self):
        self._case("lone-surrogate")

    def test_bom(self):
        self._case("bom")

    def test_not_utf8(self):
        self._case("not-utf8")

    def test_too_deep(self):
        self._case("too-deep")

    def test_too_large(self):
        self._case("too-large")

    def test_number_too_long(self):
        self._case("number-too-long")

    def test_syntax(self):
        self._case("syntax")

    def test_proto_key(self):
        self._case("proto-key")

    def test_constructor_ref(self):
        self._case("constructor-ref")

    def test_display_name_bidi(self):
        self._case("display-name-bidi")

    def test_display_name_zero_width(self):
        self._case("display-name-zero-width")

    def test_display_name_host_like(self):
        self._case("display-name-host-like")

    def test_display_title_bidi(self):
        self._case("display-title-bidi")

    def test_display_title_zero_width(self):
        self._case("display-title-zero-width")

    def test_display_title_host_like_is_accepted(self):
        # a title takes a host-like word now (display type title, "host_like": false); a name does not
        # (test_display_name_host_like)
        self._accepted([{"op": "set", "file": "items/alpha.json", "pointer": "/items/0/title_en",
                         "value": "Demo item at evil.example.net"}])

    def test_display_text_bidi(self):
        self._case("display-text-bidi")

    def test_display_text_zero_width(self):
        self._case("display-text-zero-width")

    def test_display_text_host_like(self):
        self._case("display-text-host-like")

    def test_display_token_bidi(self):
        self._case("display-token-bidi")

    def test_display_token_zero_width(self):
        self._case("display-token-zero-width")

    def test_display_token_host_like(self):
        self._case("display-token-host-like")

    def test_url_userinfo(self):
        self._case("url-userinfo")

    def test_url_port(self):
        self._case("url-port")

    def test_url_backslash(self):
        self._case("url-backslash")

    def test_url_non_ascii(self):
        self._case("url-non-ascii")

    def test_url_encoded_slash(self):
        self._case("url-encoded-slash")

    def test_url_not_canonical_host_case(self):
        self._case("url-not-canonical-host-case")

    def test_url_not_canonical_dot_segment(self):
        self._case("url-not-canonical-dot-segment")

    def _accepted(self, ops):
        """Inputs that the validator refused once and accepts now (an address on a host or path that is not
        listed is stored and shown as text; version_tested needs no registered version)."""
        tree = helpers.materialize("valid")
        try:
            helpers.apply_ops(tree, ops)
            code, out, _ = helpers.run_cli_json("validate", tree)
            self.assertEqual((code, out["findings"]), (0, []))
        finally:
            helpers.cleanup(tree)

    def test_url_host_not_listed_is_accepted(self):
        self._accepted([{"op": "set", "file": "support/demo-alpha/alpha.json", "pointer": "/sources/s1/url",
                         "value": "https://docs.demo-beta.example/plc/ch1.html"}])

    def test_url_path_prefix_is_accepted(self):
        self._accepted([{"op": "set", "file": "support/demo-alpha/alpha.json", "pointer": "/sources/s1/url",
                         "value": "https://docs.demo-alpha.example/forum/ch1.html"}])

    def test_url_http(self):
        self._case("url-http")

    def test_url_product_host_not_listed_is_accepted(self):
        self._accepted([{"op": "set", "file": "products/demo-alpha.json", "pointer": "/url",
                         "value": "https://www.demo-alpha.example/"}])

    def test_unknown_schema_keyword(self):
        self._case("unknown-schema-keyword")

    def test_untyped_string(self):
        self._case("untyped-string")

    def test_free_map_without_key_pattern(self):
        self._case("free-map-without-key-pattern")

    def test_variant_overlap(self):
        self._case("variant-overlap")

    def test_variant_overlap_all_and_listed(self):
        self._case("variant-overlap-all-and-listed")

    def test_aspect_missing(self):
        self._case("aspect-missing")

    def test_behavior_with_rows(self):
        self._case("behavior-with-rows")

    def test_feature_two_rows_not_mirror(self):
        self._case("feature-two-rows-not-mirror")

    def test_yes_with_alt_name(self):
        self._case("yes-with-alt-name")

    def test_partial_without_notes(self):
        self._case("partial-without-notes")

    def test_version_not_in_product(self):
        self._case("version-not-in-product")

    def test_version_tested_not_in_product_is_accepted(self):
        self._accepted([{"op": "set", "file": "support/demo-alpha/alpha.json",
                         "pointer": "/sources/s2/version_tested", "value": "V9"}])

    def test_version_dates_not_monotonic(self):
        self._case("version-dates-not-monotonic")

    def test_demo_product_outside_tests(self):
        self._case("demo-product-outside-tests")

    def test_unknown_item(self):
        self._case("unknown-item")

    def test_unknown_source_ref(self):
        self._case("unknown-source-ref")

    def test_manual_without_url(self):
        self._case("manual-without-url")

    def test_value_not_in_choices(self):
        self._case("value-not-in-choices")

    def test_restriction_no_without_notes(self):
        self._case("restriction-no-without-notes")

    def test_restriction_on_behavior(self):
        self._case("restriction-on-behavior")

    def test_conforming_on_feature(self):
        self._case("conforming-on-feature")

    def test_conforming_not_a_choice(self):
        self._case("conforming-not-a-choice")

    def test_conforming_basis(self):
        self._case("conforming-basis")

    # "$" of a Python
    # pattern also matches before a final newline; patterns are applied with fullmatch.
    def test_trailing_newline_source_key(self):
        self._case("trailing-newline-source-key")

    def test_trailing_newline_statement_key(self):
        self._case("trailing-newline-statement-key")

    def test_trailing_newline_version_date(self):
        self._case("trailing-newline-version-date")

    def test_trailing_newline_version_id(self):
        self._case("trailing-newline-version-id")

    def test_trailing_newline_page_id(self):
        self._case("trailing-newline-page-id")

    def test_trailing_newline_item_id(self):
        self._case("trailing-newline-item-id")

    def test_trailing_newline_row_id(self):
        self._case("trailing-newline-row-id")


if __name__ == "__main__":
    unittest.main()
