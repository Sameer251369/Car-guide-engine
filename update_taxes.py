import sys
from decimal import Decimal

from calculator.models import RoadTaxSlab


def main():
    if "--force" not in sys.argv:
        raise SystemExit(
            "Refusing to overwrite existing RoadTaxSlab rates without --force. "
            "0.00% rates may be intentional exemptions configured in Django Admin."
        )

    slabs_to_update = RoadTaxSlab.objects.filter(rate=Decimal("0.00"))
    count = 0

    for slab in slabs_to_update:
        petrol_slab = RoadTaxSlab.objects.filter(
            state=slab.state, fuel_type="petrol"
        ).first()
        if petrol_slab:
            slab.rate = petrol_slab.rate
        else:
            slab.rate = Decimal("0.08")
        slab.save()
        count += 1

    print(f"Updated {count} tax slabs with 0.00 rate.")


if __name__ == "__main__":
    main()
