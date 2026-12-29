from decimal import Decimal
from django.db import migrations


# Indian Motor Tariff (IMT) Zone A metro states:
# Delhi (New Delhi), Maharashtra (Mumbai & Pune), Karnataka (Bengaluru),
# Tamil Nadu (Chennai), Telangana (Hyderabad), Gujarat (Ahmedabad), West Bengal (Kolkata)
ZONE_A_STATE_CODES = ['DL', 'MH', 'KA', 'TN', 'TG', 'GJ', 'WB']

SOURCE_REF = (
    'IRDAI 3-Yr Motor TP Tariff (CC/kW) & Indian Motor Tariff (IMT) 1-Yr OD Benchmark '
    '(Zone A Metro / Zone B Rest of India, private car <5 yrs)'
)

# 1-Year Own Damage (% of IDV) and 3-Year Third-Party (INR, excl. 18% GST)
ZONE_BRACKETS = {
    'B': {
        'defaults': {
            'petrol_od_rate': Decimal('0.03191'),
            'diesel_od_rate': Decimal('0.03191'),
            'cng_od_rate': Decimal('0.03191'),
            'hybrid_od_rate': Decimal('0.03191'),
            'electric_od_rate': Decimal('0.02712'),
        },
        'ice_cc': [
            (Decimal('0'), Decimal('1000'), Decimal('6521.00'), Decimal('0.03039'), 'Up to 1,000 cc'),
            (Decimal('1000.01'), Decimal('1500'), Decimal('10640.00'), Decimal('0.03191'), '1,001 – 1,500 cc'),
            (Decimal('1500.01'), None, Decimal('24596.00'), Decimal('0.03343'), 'Above 1,500 cc'),
        ],
        'ev_kw': [
            (Decimal('0'), Decimal('30'), Decimal('5543.00'), Decimal('0.02583'), 'EV up to 30 kW'),
            (Decimal('30.01'), Decimal('65'), Decimal('9044.00'), Decimal('0.02712'), 'EV 30 – 65 kW'),
            (Decimal('65.01'), None, Decimal('20907.00'), Decimal('0.02842'), 'EV above 65 kW'),
        ],
        'ice_price': [
            (Decimal('0.00'), Decimal('700000.00'), Decimal('6521.00'), Decimal('0.03039'), 'Est. ≤1,000 cc (≤ ₹7L)'),
            (Decimal('700000.01'), Decimal('2000000.00'), Decimal('10640.00'), Decimal('0.03191'), 'Est. 1,001–1,500 cc (₹7L–₹20L)'),
            (Decimal('2000000.01'), None, Decimal('24596.00'), Decimal('0.03343'), 'Est. >1,500 cc (> ₹20L)'),
        ],
        'ev_price': [
            (Decimal('0.00'), Decimal('1000000.00'), Decimal('5543.00'), Decimal('0.02583'), 'Est. EV ≤30 kW (≤ ₹10L)'),
            (Decimal('1000000.01'), Decimal('2500000.00'), Decimal('9044.00'), Decimal('0.02712'), 'Est. EV 30–65 kW (₹10L–₹25L)'),
            (Decimal('2500000.01'), None, Decimal('20907.00'), Decimal('0.02842'), 'Est. EV >65 kW (> ₹25L)'),
        ],
    },
    'A': {
        'defaults': {
            'petrol_od_rate': Decimal('0.03283'),
            'diesel_od_rate': Decimal('0.03283'),
            'cng_od_rate': Decimal('0.03283'),
            'hybrid_od_rate': Decimal('0.03283'),
            'electric_od_rate': Decimal('0.02791'),
        },
        'ice_cc': [
            (Decimal('0'), Decimal('1000'), Decimal('6521.00'), Decimal('0.03127'), 'Up to 1,000 cc'),
            (Decimal('1000.01'), Decimal('1500'), Decimal('10640.00'), Decimal('0.03283'), '1,001 – 1,500 cc'),
            (Decimal('1500.01'), None, Decimal('24596.00'), Decimal('0.03440'), 'Above 1,500 cc'),
        ],
        'ev_kw': [
            (Decimal('0'), Decimal('30'), Decimal('5543.00'), Decimal('0.02658'), 'EV up to 30 kW'),
            (Decimal('30.01'), Decimal('65'), Decimal('9044.00'), Decimal('0.02791'), 'EV 30 – 65 kW'),
            (Decimal('65.01'), None, Decimal('20907.00'), Decimal('0.02924'), 'EV above 65 kW'),
        ],
        'ice_price': [
            (Decimal('0.00'), Decimal('700000.00'), Decimal('6521.00'), Decimal('0.03127'), 'Est. ≤1,000 cc (≤ ₹7L)'),
            (Decimal('700000.01'), Decimal('2000000.00'), Decimal('10640.00'), Decimal('0.03283'), 'Est. 1,001–1,500 cc (₹7L–₹20L)'),
            (Decimal('2000000.01'), None, Decimal('24596.00'), Decimal('0.03440'), 'Est. >1,500 cc (> ₹20L)'),
        ],
        'ev_price': [
            (Decimal('0.00'), Decimal('1000000.00'), Decimal('5543.00'), Decimal('0.02658'), 'Est. EV ≤30 kW (≤ ₹10L)'),
            (Decimal('1000000.01'), Decimal('2500000.00'), Decimal('9044.00'), Decimal('0.02791'), 'Est. EV 30–65 kW (₹10L–₹25L)'),
            (Decimal('2500000.01'), None, Decimal('20907.00'), Decimal('0.02924'), 'Est. EV >65 kW (> ₹25L)'),
        ],
    },
}


def _populate_brackets(InsuranceBracket, config, zone):
    data = ZONE_BRACKETS[zone]
    InsuranceBracket.objects.filter(config=config).delete()

    for low, high, premium, od_rate, label in data['ice_cc']:
        InsuranceBracket.objects.create(
            config=config, fuel_type='all', basis='cc',
            min_capacity=low, max_capacity=high,
            min_price=Decimal('0.00'), max_price=None,
            premium=premium, od_rate=od_rate, label=label,
        )
    for low, high, premium, od_rate, label in data['ev_kw']:
        InsuranceBracket.objects.create(
            config=config, fuel_type='electric', basis='kw',
            min_capacity=low, max_capacity=high,
            min_price=Decimal('0.00'), max_price=None,
            premium=premium, od_rate=od_rate, label=label,
        )
    for low, high, premium, od_rate, label in data['ice_price']:
        InsuranceBracket.objects.create(
            config=config, fuel_type='all', basis='price',
            min_capacity=None, max_capacity=None,
            min_price=low, max_price=high,
            premium=premium, od_rate=od_rate, label=label,
        )
    for low, high, premium, od_rate, label in data['ev_price']:
        InsuranceBracket.objects.create(
            config=config, fuel_type='electric', basis='price',
            min_capacity=None, max_capacity=None,
            min_price=low, max_price=high,
            premium=premium, od_rate=od_rate, label=label,
        )


def seed_irdai_slabs(apps, schema_editor):
    State = apps.get_model('calculator', 'State')
    InsuranceConfig = apps.get_model('calculator', 'InsuranceConfig')
    InsuranceBracket = apps.get_model('calculator', 'InsuranceBracket')

    # 1. National Default -> Zone B (Rest of India)
    zone_b_defaults = ZONE_BRACKETS['B']['defaults']
    national = InsuranceConfig.objects.filter(state__isnull=True, is_active=True).order_by('-effective_from').first()
    if national:
        national.zone = 'B'
        national.idv_percent = Decimal('95.000')
        national.insurance_gst_percent = Decimal('18.000')
        national.cng_tp_kit_3yr = Decimal('180.00')
        national.source_reference = SOURCE_REF
        for k, v in zone_b_defaults.items():
            setattr(national, k, v)
        national.save()
    else:
        national = InsuranceConfig.objects.create(
            state=None, zone='B', idv_percent=Decimal('95.000'),
            insurance_gst_percent=Decimal('18.000'), cng_tp_kit_3yr=Decimal('180.00'),
            is_active=True, effective_from='2026-01-01', source_reference=SOURCE_REF,
            **zone_b_defaults,
        )
    _populate_brackets(InsuranceBracket, national, 'B')

    # 2. Zone A Metro State Overrides (DL, MH, KA, TN, TG, GJ, WB)
    zone_a_defaults = ZONE_BRACKETS['A']['defaults']
    for state in State.objects.filter(code__in=ZONE_A_STATE_CODES):
        cfg, created = InsuranceConfig.objects.update_or_create(
            state=state,
            effective_from='2026-01-01',
            defaults={
                'zone': 'A',
                'idv_percent': Decimal('95.000'),
                'insurance_gst_percent': Decimal('18.000'),
                'cng_tp_kit_3yr': Decimal('180.00'),
                'is_active': True,
                'effective_to': None,
                'source_reference': SOURCE_REF,
                'notes': f'IMT Zone A benchmark applied for {state.name} ({state.code}) metro registration.',
                **zone_a_defaults,
            },
        )
        _populate_brackets(InsuranceBracket, cfg, 'A')


def reverse_seed(apps, schema_editor):
    # Safe no-op on rollback to avoid deleting user-edited rules.
    pass


class Migration(migrations.Migration):

    dependencies = [
        ('calculator', '0009_alter_insurancebracket_options_and_more'),
    ]

    operations = [
        migrations.RunPython(seed_irdai_slabs, reverse_seed),
    ]
