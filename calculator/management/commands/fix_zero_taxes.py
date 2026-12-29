from decimal import Decimal

from django.core.management.base import BaseCommand, CommandError

from calculator.models import RoadTaxSlab


class Command(BaseCommand):
    help = (
        "One-off repair tool: overwrite 0.00% electric/CNG/hybrid tax slabs with the petrol rate "
        "(or 8% fallback). Refuses to run without --force so intentional 0% exemptions are protected."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--force",
            action="store_true",
            help="Explicitly allow overwriting existing 0.00%% RoadTaxSlab rates.",
        )

    def handle(self, *args, **options):
        if not options.get("force"):
            raise CommandError(
                "Refusing to overwrite existing RoadTaxSlab rates without --force. "
                "0.00% rates may be intentional exemptions configured in Django Admin."
            )

        slabs_to_update = list(
            RoadTaxSlab.objects.filter(
                fuel_type__in=["electric", "cng", "hybrid"],
                rate=Decimal("0.0000"),
            )
        )

        petrol_slabs = list(RoadTaxSlab.objects.filter(fuel_type="petrol"))

        count = 0
        slabs_to_save = []

        for slab in slabs_to_update:
            exact_match = next(
                (
                    p
                    for p in petrol_slabs
                    if p.state_id == slab.state_id
                    and p.min_price == slab.min_price
                    and p.max_price == slab.max_price
                ),
                None,
            )

            if exact_match and exact_match.rate > 0:
                slab.rate = exact_match.rate
            else:
                fallbacks = [
                    p
                    for p in petrol_slabs
                    if p.state_id == slab.state_id and p.min_price <= slab.min_price
                ]
                if fallbacks:
                    best_fallback = max(fallbacks, key=lambda p: p.min_price)
                    slab.rate = (
                        best_fallback.rate if best_fallback.rate > 0 else Decimal("0.08")
                    )
                else:
                    slab.rate = Decimal("0.08")

            slabs_to_save.append(slab)
            count += 1

        if slabs_to_save:
            RoadTaxSlab.objects.bulk_update(slabs_to_save, ["rate"])

        self.stdout.write(
            self.style.SUCCESS(f"Successfully updated {count} tax slabs in bulk.")
        )
