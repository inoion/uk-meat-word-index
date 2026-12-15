"""Classifier rules, tested on hand-written synthetic strings only (no scraped text).

Run: ./run.sh test
"""
import json
import unittest

from umwi.classify import classify_row, flavour_term, meat_detail, plant_signal
from umwi.terms import TERMS, match_terms


def row(name, ingredients, category="Food Cupboard", labels=(), brand=None, status="ok", flags=()):
    """A synthetic product row in the shape classify_row expects."""
    return dict(page_name=name, ingredients_text=ingredients, category_path=category, labels=json.dumps(list(labels)),
                brand=brand, ingredients_status=status, flags=json.dumps(list(flags)))


class TermMatching(unittest.TestCase):
    def test_31_terms(self):
        self.assertEqual(len(TERMS), 31)
        self.assertNotIn("fillet", TERMS)

    def test_gooseberry_is_not_goose(self):
        self.assertEqual(match_terms("Test Gooseberry Fool 2 x 100g"), [])
        self.assertEqual(match_terms("Test Roast Goose 3kg"), ["goose"])

    def test_chopped_is_not_chop(self):
        self.assertEqual(match_terms("Test Chopped Tomatoes 400g"), [])
        self.assertEqual(match_terms("Test Pork Loin Chops x4"), ["pork", "loin", "chop"])

    def test_sirloin_is_not_loin(self):
        self.assertEqual(match_terms("Test Beef Sirloin Steak 250g"), ["beef", "sirloin", "steak"])


class FlavourTerms(unittest.TestCase):
    def test_smoked_paprika_is_not_smoke_flavouring(self):
        self.assertIsNone(flavour_term("Tomatoes, Onion, Smoked Paprika, Salt"))
        self.assertIsNotNone(flavour_term("Tomatoes, Onion, Smoke Flavouring, Salt"))
        c = classify_row(row("Test Chicken Style Sauce", "Tomatoes, Onion, Smoked Paprika, Salt"))
        self.assertEqual(c["grp"], "B2")

    def test_plural_flavours(self):
        self.assertIsNotNone(flavour_term("Potatoes, Sunflower Oil, Salt, Natural Flavours"))
        c = classify_row(row("Test Beef Flavour Crisps", "Potatoes, Sunflower Oil, Salt, Natural Flavours"))
        self.assertEqual(c["grp"], "B1")


class MeatDetail(unittest.TestCase):
    def test_trace_meat_under_1_percent(self):
        self.assertEqual(meat_detail("Wheat Flour, Salt, Chicken Fat (0.5%), Onion Powder")[0], True)
        self.assertEqual(meat_detail("Chicken Breast (35%), Water, Salt")[0], False)
        c = classify_row(row("Test Chicken Noodles", "Wheat Flour, Salt, Chicken Fat (0.5%), Onion Powder"))
        self.assertEqual(c["grp"], "C")
        self.assertIn("trace_meat", c["flags"])

    def test_meat_derived_only(self):
        c = classify_row(row("Test Chicken Stock Cubes", "Salt, Chicken Fat, Chicken Extract, Onion Powder"))
        self.assertEqual((c["grp"], c["subtype"]), ("C", "meat_derived_only"))
        c = classify_row(row("Test Chicken Pie", "Chicken Breast (30%), Wheat Flour, Water"))
        self.assertEqual((c["grp"], c["subtype"]), ("C", None))


class PlantBased(unittest.TestCase):
    def test_vegan_claim_does_not_override_meat_ingredient(self):
        c = classify_row(row("Test Vegan Chicken Pieces", "Chicken (20%), Water, Soya Protein"))
        self.assertEqual(c["grp"], "C")
        self.assertIn("A_signal_overridden_by_meat", c["flags"])
        c = classify_row(row("Test Vegan Chicken Pieces", "Water, Soya Protein, Flavouring"))
        self.assertEqual(c["grp"], "A")

    def test_A_needs_explicit_claim_not_vegetarian_shelf(self):
        shelf = "Food Cupboard > Vegetarian & Vegan > Crisps & Snacks"
        self.assertIsNone(plant_signal("Test Smoky Bacon Crisps", None, "Suitable for vegetarians", shelf))
        c = classify_row(row("Test Smoky Bacon Crisps", "Potatoes, Sunflower Oil, Salt, Yeast Extract, Smoke Flavouring",
                             category=shelf, labels=["Suitable for vegetarians"]))
        self.assertEqual(c["grp"], "B1")
        c = classify_row(row("Test Plant-Based Chicken Pieces", "Water, Pea Protein, Salt", category=shelf))
        self.assertEqual(c["grp"], "A")


class OutOfScope(unittest.TestCase):
    def test_goat_milk(self):
        c = classify_row(row("Test Goats Milk 1L", "Goats' Milk", category="Fresh Food > Milk"))
        self.assertEqual((c["grp"], c["subtype"]), ("X", "goats_dairy"))

    def test_steak_cut_chips(self):
        c = classify_row(row("Test Steak Cut Chips 1kg", "Potatoes, Sunflower Oil", category="Frozen > Chips"))
        self.assertEqual((c["grp"], c["subtype"]), ("X", "steak_cut_potato"))

    def test_fish_steak(self):
        c = classify_row(row("Test Tuna Steaks x2", "Tuna (Fish) (100%)", category="Fresh Food > Fish"))
        self.assertEqual((c["grp"], c["subtype"]), ("F", "fish_out_of_scope"))


if __name__ == "__main__":
    unittest.main()
