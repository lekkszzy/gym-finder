"""
Fill in monthly prices and websites for gyms that belong to a known chain (see gyms/pricing.py).

Usage:
    python manage.py set_chain_prices             # fill in missing prices and websites
    python manage.py set_chain_prices --dry-run   # just show what would change
    python manage.py set_chain_prices --overwrite # also replace prices already set

By default only empty fields are filled, so prices entered by hand (or in the
sample data) and websites that came from OpenStreetMap are never overwritten.
"""
from collections import Counter

from django.core.management.base import BaseCommand
from django.db import transaction

from gyms.models import Gym
from gyms.pricing import find_chain


class Command(BaseCommand):
    help = "Set monthly prices and websites for chain gyms (FLYEfit, Energie, Snap Fitness, ...)."

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="Show what would change without saving.")
        parser.add_argument("--overwrite", action="store_true", help="Also replace prices that are already set.")

    def handle(self, *args, **options):
        updated = []
        prices_set = Counter()
        websites_set = 0

        for gym in Gym.objects.all():
            chain = find_chain(gym.name)
            if chain is None:
                continue

            changes = []
            can_set_price = options["overwrite"] or gym.monthly_price is None
            if can_set_price and gym.monthly_price != chain["price"]:
                gym.monthly_price = chain["price"]
                prices_set[chain["source"]] += 1
                changes.append(f"price EUR {chain['price']}")
            if not gym.website:
                gym.website = chain["website"]
                websites_set += 1
                changes.append("website")

            if changes:
                updated.append(gym)
                self.stdout.write(f"  {gym.name}: {', '.join(changes)}")

        if options["dry_run"]:
            self.stdout.write(self.style.WARNING(f"Dry run: {len(updated)} gyms would be updated."))
            return

        with transaction.atomic():
            Gym.objects.bulk_update(updated, ["monthly_price", "website"])

        for source, count in prices_set.items():
            self.stdout.write(f"{count:>4} prices  <- {source}")
        self.stdout.write(f"{websites_set:>4} websites added")
        self.stdout.write(self.style.SUCCESS(f"Updated {len(updated)} gyms."))
