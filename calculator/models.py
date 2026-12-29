from django.db import models
from portfolio.models import Vehicle

class State(models.Model):
    PRICE_BASIS_CHOICES = [
        ('ex_showroom', 'Ex-Showroom Price'),
        ('pre_gst', 'Pre-GST Price (Gujarat, Chandigarh, Jharkhand basis)'),
    ]

    name = models.CharField(max_length=100, unique=True)
    code = models.CharField(max_length=10, unique=True, help_text="e.g. DL, MH, KA, GJ, CH")
    price_basis = models.CharField(max_length=20, choices=PRICE_BASIS_CHOICES, default='ex_showroom')
    pre_gst_factor = models.DecimalField(max_digits=5, decimal_places=4, default=0.7200, help_text="Pre-GST price factor if applicable (e.g. 0.72 = 72% of ex-showroom)")
    registration_fee = models.DecimalField(max_digits=10, decimal_places=2, default=600.00)
    smart_card_fee = models.DecimalField(max_digits=10, decimal_places=2, default=200.00)
    hsrp_fee = models.DecimalField(max_digits=10, decimal_places=2, default=400.00)
    hypothecation_fee = models.DecimalField(max_digits=10, decimal_places=2, default=1500.00, help_text="Charged if vehicle is financed")
    fastag_fee = models.DecimalField(max_digits=10, decimal_places=2, default=500.00)
    misc_fee = models.DecimalField(max_digits=10, decimal_places=2, default=1000.00, help_text="Fixed misc charges baked into spreadsheet OTR")
    data_source_note = models.TextField(blank=True, default="Estimated 2026 road-tax basis; see PDF methodology.", help_text="Surface in UI calculator disclaimer")
    tax_configuration_notes = models.TextField(blank=True, default="")
    source_reference = models.CharField(max_length=300, blank=True, default="")
    updated_at = models.DateTimeField(auto_now=True)
    is_active = models.BooleanField(default=True)

    objects = models.Manager()

    class Meta:
        ordering = ['name']
        verbose_name = 'State Configuration'
        verbose_name_plural = 'State Configurations'

    def __str__(self):
        return f"{self.name} ({self.code})"


class VehicleStateEstimate(models.Model):
    vehicle = models.ForeignKey(Vehicle, on_delete=models.CASCADE, related_name='state_estimates')
    state = models.ForeignKey(State, on_delete=models.CASCADE, related_name='vehicle_estimates')
    start_otr = models.DecimalField(max_digits=12, decimal_places=2, help_text="Precomputed starting variant OTR price")
    top_otr = models.DecimalField(max_digits=12, decimal_places=2, help_text="Precomputed top variant OTR price")
    imported_at = models.DateTimeField(auto_now=True)

    objects = models.Manager()

    class Meta:
        ordering = ['vehicle', 'state']
        unique_together = ('vehicle', 'state')

    def __str__(self):
        start_val = int(self.start_otr) if self.start_otr else 0
        top_val = int(self.top_otr) if self.top_otr else 0
        return f"{self.vehicle.brand.name} {self.vehicle.name} in {self.state.name} (₹{start_val:,.0f} - ₹{top_val:,.0f})"


class StateOnRoadPrice(models.Model):
    car = models.ForeignKey(Vehicle, on_delete=models.CASCADE, related_name="state_prices")
    state = models.ForeignKey(State, on_delete=models.CASCADE, related_name="car_prices")
    start_ex_showroom = models.BigIntegerField(null=True, blank=True)   # paise-free INR, null = TBA
    top_ex_showroom = models.BigIntegerField(null=True, blank=True)
    start_on_road = models.BigIntegerField(null=True, blank=True)
    top_on_road = models.BigIntegerField(null=True, blank=True)

    objects = models.Manager()

    class Meta:
        unique_together = ("car", "state")

    def __str__(self):
        return f"{self.car.brand.name} {self.car.name} in {self.state.name} (Ex: {self.start_ex_showroom} | OTR: {self.start_on_road})"


class RoadTaxSlab(models.Model):
    FUEL_CHOICES = [
        ('all', 'All Fuel Types'),
        ('petrol', 'Petrol'),
        ('diesel', 'Diesel'),
        ('cng', 'CNG'),
        ('electric', 'Electric / EV'),
        ('hybrid', 'Hybrid'),
    ]

    OWNERSHIP_CHOICES = [
        ('all', 'All Ownership Types'),
        ('individual', 'Individual Ownership'),
        ('company', 'Company / Corporate Ownership'),
    ]

    state = models.ForeignKey(State, on_delete=models.CASCADE, related_name='tax_slabs')
    fuel_type = models.CharField(max_length=20, choices=FUEL_CHOICES, default='all')
    ownership_type = models.CharField(max_length=20, choices=OWNERSHIP_CHOICES, default='all')
    min_price = models.DecimalField(max_digits=12, decimal_places=2, default=0.00)
    max_price = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True, help_text="Leave blank for no upper bound")
    rate = models.DecimalField(max_digits=5, decimal_places=4, help_text="Rate as decimal e.g. 0.13 = 13%, 0.00 = 0% EV rate")
    company_surcharge_rate = models.DecimalField(max_digits=5, decimal_places=4, default=0.0000, help_text="Additional tax rate for company registration e.g. 0.04 = +4%")
    cess_rate = models.DecimalField(max_digits=5, decimal_places=4, default=0.0000, help_text="Additional road safety/transport cess rate as decimal e.g. 0.01 = 1%")
    flat_cess = models.DecimalField(max_digits=10, decimal_places=2, default=0.00, help_text="Flat cess amount in INR e.g. 500.00")
    green_tax_flat = models.DecimalField(max_digits=10, decimal_places=2, default=0.00, help_text="Green tax / environmental levy in INR")
    municipal_cess_rate = models.DecimalField(max_digits=5, decimal_places=4, default=0.0000, help_text="City municipal / infrastructure cess rate")
    temp_registration_fee = models.DecimalField(max_digits=10, decimal_places=2, default=0.00, help_text="Temporary inter-state RTO registration fee")
    effective_from = models.DateField(default='2026-01-01', help_text="Rule effective start date")
    effective_to = models.DateField(null=True, blank=True, help_text="Rule effective expiry date")
    notification_number = models.CharField(max_length=150, default='GSR-2026/RTO-STD', help_text="Official RTO gazette notification ID")
    source_url = models.URLField(max_length=500, default='https://morth.nic.in', help_text="Official RTO notification portal URL")
    last_verified = models.DateField(default='2026-08-01', help_text="Last verification date against RTO gazette")
    notes = models.TextField(blank=True, default="", help_text="Slab-specific RTO notification notes")
    is_active = models.BooleanField(default=True)

    objects = models.Manager()

    class Meta:
        ordering = ['state', 'min_price']
        verbose_name = 'Road Tax Rule'
        verbose_name_plural = 'Road Tax Rules'

    def clean(self):
        from django.core.exceptions import ValidationError
        if self.max_price is not None and self.max_price < self.min_price:
            raise ValidationError({'max_price': 'Maximum price must be greater than or equal to minimum price.'})
        if self.effective_to and self.effective_to < self.effective_from:
            raise ValidationError({'effective_to': 'End date must not precede start date.'})
        qs = RoadTaxSlab.objects.filter(
            state=self.state, fuel_type=self.fuel_type, ownership_type=self.ownership_type,
            is_active=True,
        ).exclude(pk=self.pk)
        for other in qs:
            self_end = self.max_price
            other_end = other.max_price
            if (self_end is None or other.min_price < self_end) and (other_end is None or self.min_price < other_end):
                raise ValidationError('Active price slabs for the same fuel and ownership cannot overlap.')

    def __str__(self):
        max_str = f"₹{int(self.max_price):,.0f}" if self.max_price else "Above"
        min_str = f"₹{int(self.min_price):,.0f}" if self.min_price else "₹0"
        rate_str = float(self.rate * 100) if self.rate else 0.0
        return f"{self.state.code} | {self.fuel_type} ({self.ownership_type}) | {min_str} - {max_str} : {rate_str}%"




class InsuranceEstimate(models.Model):
    state = models.ForeignKey(State, on_delete=models.CASCADE, null=True, blank=True, related_name='insurance_estimates', help_text="Leave blank for national fallback default")
    rate_percent = models.DecimalField(max_digits=5, decimal_places=2, default=3.50, help_text="Percentage of ex-showroom price (e.g. 3.50 = 3.5%)")

    objects = models.Manager()

    def __str__(self):
        state_str = self.state.name if self.state else "Global Fallback"
        return f"Insurance Estimate ({state_str}): {self.rate_percent}%"


class DealerCharge(models.Model):
    name = models.CharField(max_length=150, default="Dealer Handling & Logistics")
    amount = models.DecimalField(max_digits=10, decimal_places=2, default=1500.00)
    is_default_included = models.BooleanField(default=True)

    objects = models.Manager()

    def __str__(self):
        amt_str = int(self.amount) if self.amount else 0
        return f"{self.name}: ₹{amt_str:,.0f}"


class TaxRule(models.Model):
    """State-specific extensible tax or cess rule. Rates are decimals (0.05 = 5%)."""
    METHOD_CHOICES = [
        ('percent_ex_showroom', 'Percentage of ex-showroom'),
        ('percent_pre_gst', 'Percentage of pre-GST price'),
        ('percent_tax_basis', 'Percentage of state tax basis'),
        ('fixed', 'Fixed amount'),
        ('percent_plus_fixed', 'Percentage plus fixed amount'),
    ]
    BASIS_CHOICES = [('tax_basis', 'State tax basis'), ('ex_showroom', 'Ex-showroom price'), ('pre_gst', 'Pre-GST price')]
    FUEL_CHOICES = RoadTaxSlab.FUEL_CHOICES
    OWNERSHIP_CHOICES = RoadTaxSlab.OWNERSHIP_CHOICES

    state = models.ForeignKey(State, on_delete=models.CASCADE, related_name='tax_rules')
    name = models.CharField(max_length=120, help_text='Shown in the itemized calculator breakdown')
    code = models.SlugField(max_length=80, help_text='Stable identifier, e.g. road-safety-cess')
    method = models.CharField(max_length=32, choices=METHOD_CHOICES, default='fixed')
    condition_basis = models.CharField(max_length=20, choices=BASIS_CHOICES, default='tax_basis')
    fuel_type = models.CharField(max_length=20, choices=FUEL_CHOICES, default='all')
    ownership_type = models.CharField(max_length=20, choices=OWNERSHIP_CHOICES, default='all')
    min_price = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    max_price = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    rate = models.DecimalField(max_digits=8, decimal_places=5, default=0)
    fixed_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    minimum_amount = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    maximum_amount = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    allow_zero = models.BooleanField(default=False, help_text='Enable only when zero is an intentional exemption.')
    is_active = models.BooleanField(default=True)
    is_mandatory = models.BooleanField(default=True)
    effective_from = models.DateField(default='2026-01-01')
    effective_to = models.DateField(null=True, blank=True)
    source_reference = models.CharField(max_length=300, blank=True, default='')
    notes = models.TextField(blank=True, default='')

    class Meta:
        ordering = ('state', 'code', 'min_price')
        verbose_name = 'Additional Tax / Cess / TCS Rule'
        verbose_name_plural = 'Additional Taxes, Cess & TCS Rules'

    def clean(self):
        from django.core.exceptions import ValidationError
        if self.max_price is not None and self.max_price < self.min_price:
            raise ValidationError({'max_price': 'Maximum price must be greater than or equal to minimum price.'})
        if self.effective_to and self.effective_to < self.effective_from:
            raise ValidationError({'effective_to': 'End date must not precede start date.'})
        if self.method in ('percent_ex_showroom', 'percent_pre_gst', 'percent_tax_basis', 'percent_plus_fixed') and self.rate < 0:
            raise ValidationError({'rate': 'Rate cannot be negative.'})
        if self.method in ('fixed', 'percent_plus_fixed') and self.fixed_amount < 0:
            raise ValidationError({'fixed_amount': 'Amount cannot be negative.'})
        if self.method == 'fixed' and self.fixed_amount == 0 and not self.allow_zero:
            raise ValidationError({'fixed_amount': 'Enter an amount or mark this as an intentional zero exemption.'})
        if self.method in ('percent_ex_showroom', 'percent_pre_gst', 'percent_tax_basis') and self.rate == 0 and not self.allow_zero:
            raise ValidationError({'rate': 'Enter a rate or mark this as an intentional zero exemption.'})
        if self.method == 'percent_plus_fixed' and self.rate == 0 and self.fixed_amount == 0 and not self.allow_zero:
            raise ValidationError('Enter a rate or amount, or mark this as an intentional zero exemption.')
        if self.is_active:
            qs = TaxRule.objects.filter(state=self.state, code=self.code, fuel_type=self.fuel_type,
                ownership_type=self.ownership_type, is_active=True).exclude(pk=self.pk)
            for other in qs:
                prices_overlap = (self.max_price is None or other.min_price < self.max_price) and (other.max_price is None or self.min_price < other.max_price)
                dates_overlap = (self.effective_to is None or other.effective_from <= self.effective_to) and (other.effective_to is None or self.effective_from <= other.effective_to)
                if prices_overlap and dates_overlap:
                    raise ValidationError('Active price bands for the same tax, fuel, ownership and dates cannot overlap.')

    def __str__(self):
        return f'{self.state.code} · {self.name} ({self.min_price}+)'


class ChargeRule(models.Model):
    """Configurable RTO/dealer charge; state may be blank for a national rule."""
    METHOD_CHOICES = [('fixed', 'Fixed amount'), ('percent_ex_showroom', 'Percentage of ex-showroom'), ('percent_tax_basis', 'Percentage of tax basis')]
    BASIS_CHOICES = [('tax_basis', 'State tax basis'), ('ex_showroom', 'Ex-showroom price'), ('pre_gst', 'Pre-GST price')]
    state = models.ForeignKey(State, on_delete=models.CASCADE, null=True, blank=True, related_name='charge_rules')
    name = models.CharField(max_length=120)
    code = models.SlugField(max_length=80)
    method = models.CharField(max_length=32, choices=METHOD_CHOICES, default='fixed')
    condition_basis = models.CharField(max_length=20, choices=BASIS_CHOICES, default='tax_basis')
    amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    rate = models.DecimalField(max_digits=8, decimal_places=5, default=0)
    fuel_type = models.CharField(max_length=20, choices=RoadTaxSlab.FUEL_CHOICES, default='all')
    ownership_type = models.CharField(max_length=20, choices=RoadTaxSlab.OWNERSHIP_CHOICES, default='all')
    min_price = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    max_price = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    is_active = models.BooleanField(default=True)
    is_mandatory = models.BooleanField(default=False)
    is_default_included = models.BooleanField(default=True)
    description = models.TextField(blank=True, default='')
    effective_from = models.DateField(default='2026-01-01')
    effective_to = models.DateField(null=True, blank=True)
    source_reference = models.CharField(max_length=300, blank=True, default='')

    class Meta:
        ordering = ('state__name', 'code', 'min_price')
        verbose_name = 'Fixed / Dealer Charge'
        verbose_name_plural = 'Fixed & Dealer Charges'

    def clean(self):
        from django.core.exceptions import ValidationError
        if self.max_price is not None and self.max_price < self.min_price:
            raise ValidationError({'max_price': 'Maximum price must be greater than or equal to minimum price.'})
        if self.effective_to and self.effective_to < self.effective_from:
            raise ValidationError({'effective_to': 'End date must not precede start date.'})
        if self.is_active and self.is_default_included and self.method == 'fixed' and self.amount == 0:
            raise ValidationError({'amount': 'Enter a fixed amount for an enabled charge.'})
        if self.is_active and self.is_default_included and self.method != 'fixed' and self.rate == 0:
            raise ValidationError({'rate': 'Enter a rate for an enabled percentage charge.'})
        if self.is_active and self.state_id:
            qs = ChargeRule.objects.filter(state=self.state, code=self.code, fuel_type=self.fuel_type,
                ownership_type=self.ownership_type, is_active=True).exclude(pk=self.pk)
            for other in qs:
                if (self.max_price is None or other.min_price < self.max_price) and (other.max_price is None or self.min_price < other.max_price):
                    raise ValidationError('Active price bands for the same charge, fuel and ownership cannot overlap.')

    def __str__(self):
        return f'{self.state.code if self.state_id else "National"} · {self.name}'


class InsuranceConfig(models.Model):
    ZONE_CHOICES = [
        ('A', 'Zone A (Metro)'),
        ('B', 'Zone B (Rest of India)'),
    ]

    state = models.ForeignKey(State, on_delete=models.CASCADE, null=True, blank=True, related_name='insurance_configs')
    zone = models.CharField(max_length=10, choices=ZONE_CHOICES, default='B', help_text='Indian Motor Tariff registration zone')
    idv_percent = models.DecimalField(max_digits=6, decimal_places=3, default=95)
    petrol_od_rate = models.DecimalField(max_digits=7, decimal_places=5, default='0.03191')
    diesel_od_rate = models.DecimalField(max_digits=7, decimal_places=5, default='0.03191')
    cng_od_rate = models.DecimalField(max_digits=7, decimal_places=5, default='0.03191')
    hybrid_od_rate = models.DecimalField(max_digits=7, decimal_places=5, default='0.03191')
    electric_od_rate = models.DecimalField(max_digits=7, decimal_places=5, default='0.02712')
    cng_tp_kit_3yr = models.DecimalField(max_digits=10, decimal_places=2, default='180.00', help_text='3-year bi-fuel CNG TP kit endorsement (₹60/yr × 3)')
    insurance_gst_percent = models.DecimalField(max_digits=6, decimal_places=3, default=18)
    is_active = models.BooleanField(default=True)
    effective_from = models.DateField(default='2026-01-01')
    effective_to = models.DateField(null=True, blank=True)
    source_reference = models.CharField(max_length=300, blank=True, default='IRDAI Motor TP Tariff & IMT OD Benchmark (Zone A/B, <5 yrs)')
    notes = models.TextField(blank=True, default='')

    class Meta:
        verbose_name = 'Insurance Rule'
        verbose_name_plural = 'Insurance Rules'

    def __str__(self):
        return f'Insurance · {self.state.code if self.state_id else "National default"} (Zone {self.zone})'


class InsuranceBracket(models.Model):
    FUEL_CHOICES = [('all', 'All combustion fuels'), ('petrol', 'Petrol'), ('diesel', 'Diesel'), ('cng', 'CNG'), ('hybrid', 'Hybrid'), ('electric', 'Electric / EV')]
    BASIS_CHOICES = [
        ('cc', 'Engine Capacity (cc)'),
        ('kw', 'EV Motor Power (kW)'),
        ('price', 'Ex-Showroom Price (INR)'),
    ]
    config = models.ForeignKey(InsuranceConfig, on_delete=models.CASCADE, related_name='third_party_brackets')
    fuel_type = models.CharField(max_length=20, choices=FUEL_CHOICES, default='all')
    basis = models.CharField(max_length=12, choices=BASIS_CHOICES, default='price')
    min_capacity = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True, help_text='Minimum cc (ICE) or kW (EV)')
    max_capacity = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True, help_text='Maximum cc (ICE) or kW (EV); blank = no upper bound')
    min_price = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    max_price = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    premium = models.DecimalField(max_digits=12, decimal_places=2, help_text='3-year statutory TP premium (INR, excl. GST)')
    od_rate = models.DecimalField(max_digits=7, decimal_places=5, null=True, blank=True, help_text='IMT 1-Yr OD rate decimal for this slab (e.g. 0.03283 = 3.283%)')
    label = models.CharField(max_length=120, blank=True, default='', help_text='Human-readable slab label e.g. 1,001 – 1,500 cc')

    class Meta:
        ordering = ('config', 'fuel_type', 'basis', 'min_capacity', 'min_price')

    def clean(self):
        from django.core.exceptions import ValidationError
        if self.basis == 'price':
            if self.max_price is not None and self.max_price < self.min_price:
                raise ValidationError({'max_price': 'Maximum price must be greater than or equal to minimum price.'})
        else:
            if self.min_capacity is None:
                raise ValidationError({'min_capacity': 'Minimum capacity is required for cc/kW brackets.'})
            if self.max_capacity is not None and self.max_capacity < self.min_capacity:
                raise ValidationError({'max_capacity': 'Maximum capacity must be greater than or equal to minimum capacity.'})
        if self.premium < 0:
            raise ValidationError({'premium': 'Premium cannot be negative.'})
        qs = InsuranceBracket.objects.filter(config=self.config, fuel_type=self.fuel_type, basis=self.basis).exclude(pk=self.pk)
        for other in qs:
            if self.basis == 'price':
                if (self.max_price is None or other.min_price < self.max_price) and (other.max_price is None or self.min_price < other.max_price):
                    raise ValidationError('Insurance brackets for the same fuel cannot overlap.')
            else:
                if other.min_capacity is not None and (self.max_capacity is None or other.min_capacity < self.max_capacity) and (other.max_capacity is None or self.min_capacity < other.max_capacity):
                    raise ValidationError('Insurance brackets for the same fuel and capacity basis cannot overlap.')

    def __str__(self):
        if self.basis in ('cc', 'kw'):
            unit = 'cc' if self.basis == 'cc' else 'kW'
            high = f'{self.max_capacity}{unit}' if self.max_capacity is not None else 'Above'
            return f'{self.fuel_type} ({self.min_capacity}{unit} - {high}): ₹{self.premium}'
        return f'{self.fuel_type}: ₹{self.premium} from ₹{self.min_price}'
