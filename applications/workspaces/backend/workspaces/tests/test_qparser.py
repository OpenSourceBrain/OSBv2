import re

from django.db.models import Q
from django.test import TestCase

from workspaces import models
from workspaces.exceptions import BadRequest
from workspaces.helpers.filtering import filter_to_q
from workspaces.utils.qparser import like_to_regex, parse_q


class ParseQTest(TestCase):
    def test_single_equality(self):
        (f,) = parse_q("name=Work", models.Workspace)
        self.assertEqual((f.field, f.comparator, f.value), ("name", "=", "Work"))
        self.assertEqual(f.lookup, "name")

    def test_criteria_are_separated_by_plus(self):
        # `id__=1` leaves an empty comparator, which means equality.
        filters = parse_q("name__like=Work%+id__=1", models.Workspace)
        self.assertEqual([f.field for f in filters], ["name", "id"])
        self.assertEqual([f.comparator for f in filters], ["like", ""])
        self.assertEqual(filter_to_q(filters[1]), Q(id="1"))

    def test_related_field_bracket_syntax(self):
        (f,) = parse_q("tags[tag]=Tag", models.Workspace)
        self.assertEqual(f.lookup, "tags__tag")
        # The criterion is keyed by the related column, as the old query was.
        self.assertEqual(f.key, "tag")

    def test_related_field_underscore_syntax(self):
        (f,) = parse_q("tags__tag__like=neuro", models.Workspace)
        self.assertEqual(f.lookup, "tags__tag")
        self.assertEqual(f.comparator, "like")

    def test_booleans_are_coerced(self):
        for value in ("true", "TRUE", "1", "t"):
            (f,) = parse_q(f"publicable={value}", models.Workspace)
            self.assertIs(f.value, True, value)
        (f,) = parse_q("publicable=false", models.Workspace)
        self.assertIs(f.value, False)

    def test_negation_comparators(self):
        for comparator in ("!", "not"):
            (f,) = parse_q(f"name__{comparator}=x", models.Workspace)
            self.assertEqual(f.comparator, comparator)

    def test_unknown_field_is_rejected(self):
        with self.assertRaises(BadRequest):
            parse_q("nosuchfield=1", models.Workspace)

    def test_malformed_criterion_is_rejected(self):
        # The Flask app raised a ValueError here and answered 500.
        with self.assertRaises(BadRequest):
            parse_q("name", models.Workspace)


class LikeToRegexTest(TestCase):
    def test_plain_value_matches_as_substring(self):
        pattern = like_to_regex("Work")
        self.assertTrue(re.search(pattern, "My Workspace", re.I))
        self.assertFalse(re.search(pattern, "Nothing", re.I))

    def test_percent_is_a_wildcard(self):
        pattern = like_to_regex("My%Name")
        self.assertTrue(re.search(pattern, "My long Name", re.I))
        self.assertFalse(re.search(pattern, "Name then My", re.I))

    def test_underscore_matches_one_character(self):
        pattern = like_to_regex("a_c")
        self.assertTrue(re.search(pattern, "abc", re.I))
        self.assertFalse(re.search(pattern, "ac", re.I))

    def test_regex_metacharacters_are_escaped(self):
        pattern = like_to_regex("a.c")
        self.assertTrue(re.search(pattern, "a.c", re.I))
        self.assertFalse(re.search(pattern, "abc", re.I))
