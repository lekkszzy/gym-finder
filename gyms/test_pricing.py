from decimal import Decimal
from io import StringIO

from django.contrib.gis.geos import Point
from django.core.management import call_command
from django.test import TestCase

from gyms.models import Gym
from gyms.pricing import chain_price


class ChainPriceTests(TestCase):
    def test_matches_chain_names_in_different_spellings(self):
        self.assertEqual(chain_price("FLYEfit Drumcondra")[0], Decimal("35.00"))
        self.assertEqual(chain_price("Flye Fit Swords")[0], Decimal("35.00"))
        self.assertEqual(chain_price("énergie Fitness Drimnagh")[0], Decimal("35.99"))
        self.assertEqual(chain_price("Energie Fitness Clarehall")[0], Decimal("35.99"))

    def test_independent_gym_has_no_chain_price(self):
        self.assertIsNone(chain_price("1escape Health Club"))
        self.assertIsNone(chain_price(""))


class SetChainPricesCommandTests(TestCase):
    def setUp(self):
        here = Point(-6.26, 53.35, srid=4326)
        self.flye = Gym.objects.create(name="FLYEfit Jervis", location=here)
        self.indie = Gym.objects.create(name="Local Boxing Club", location=here)
        self.priced = Gym.objects.create(name="FLYEfit Sandyford", location=here, monthly_price=Decimal("20.00"))

    def run_command(self, *args):
        call_command("set_chain_prices", *args, stdout=StringIO())
        for gym in (self.flye, self.indie, self.priced):
            gym.refresh_from_db()

    def test_fills_missing_chain_prices_only(self):
        self.run_command()
        self.assertEqual(self.flye.monthly_price, Decimal("35.00"))
        self.assertIsNone(self.indie.monthly_price)
        self.assertEqual(self.priced.monthly_price, Decimal("20.00"))   # existing price kept

    def test_overwrite_replaces_existing_prices(self):
        self.run_command("--overwrite")
        self.assertEqual(self.priced.monthly_price, Decimal("35.00"))

    def test_dry_run_saves_nothing(self):
        self.run_command("--dry-run")
        self.assertIsNone(self.flye.monthly_price)
        self.assertEqual(self.flye.website, "")

    def test_adds_chain_website_but_keeps_existing_ones(self):
        self.priced.website = "https://example.com/sandyford"
        self.priced.save()
        self.run_command()
        self.assertEqual(self.flye.website, "https://www.flyefit.ie/")
        self.assertEqual(self.priced.website, "https://example.com/sandyford")
        self.assertEqual(self.indie.website, "")
