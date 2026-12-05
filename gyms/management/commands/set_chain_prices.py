"""
Fill in monthly prices for gyms that belong to a known chain (see gyms/pricing.py).

Usage:
    python manage.py set_chain_prices             # fill in missing prices
    python manage.py set_chain_prices --dry-run   # just show what would change
    python manage.py set_chain_prices --overwrite # also replace prices already set

By default only gyms with no price are touched, so prices entered by hand
(or in the sample data) are never overwritten.
"""
from collections import Counter

from django.core.management.base import BaseCommand
from django.db import transaction

from gyms.models import Gym
from gyms.pricing import chain_price


class Command(BaseCommand):
    help = "Set monthly prices for chain gyms (FLYEfit, Energie, Snap Fitness, ...) using their published prices."

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="Show what would change without saving.")
        parser.add_argument("--overwrite", action="store_true", help="Also replace prices that are already set.")

    def handle(self, *args, **options):
        gyms = Gym.objects.all() if options["overwrite"] else Gym.objects.filter(monthly_price__isnull=True)

        updated = []
        per_chain = Counter()
        for gym in gyms:
            match = chain_price(gym.name)
            if match is None:
                continue
            price, source = match
            if gym.monthly_price == price:
                continue
            gym.monthly_price = price
            updated.append(gym)
            per_chain[source] += 1
            self.stdout.write(f"  {gym.name}: EUR {price}")

        if options["dry_run"]:
            self.stdout.write(self.style.WARNING(f"Dry run: {len(updated)} gyms would get a price."))
            return

        with transaction.atomic():
            Gym.objects.bulk_update(updated, ["monthly_price"])

        for source, count in per_chain.items():
            self.stdout.write(f"{count:>4} gyms  <- {source}")
        self.stdout.write(self.style.SUCCESS(f"Set prices for {len(updated)} gyms."))
