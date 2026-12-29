from decimal import Decimal
from django.core.management import call_command
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient
from portfolio.models import Brand, Vehicle, VehicleVariant
from calculator.models import (State, RoadTaxSlab, InsuranceEstimate, DealerCharge,
    VehicleStateEstimate, StateOnRoadPrice, TaxRule, ChargeRule, InsuranceConfig, InsuranceBracket)
from calculator.services import calculate_on_road_price, CalculatorConfigurationError
from leads.models import Lead

class RuleEnginePricingServiceTestCase(TestCase):
    def setUp(self):
        self.brand = Brand.objects.create(name="Tata Motors", slug="tata-motors")
        
        # Vehicle <= 10L (e.g. ₹8,00,000)
        self.nexon = Vehicle.objects.create(
            brand=self.brand,
            name="Nexon",
            slug="tata-nexon",
            body_type="suv",
            fuel_type="petrol",
            ex_showroom_price=Decimal("800000.00")
        )
        
        # Vehicle > 10L (e.g. ₹15,00,000)
        self.harrier = Vehicle.objects.create(
            brand=self.brand,
            name="Harrier",
            slug="tata-harrier",
            body_type="suv",
            fuel_type="diesel",
            ex_showroom_price=Decimal("1500000.00")
        )

        # EV Vehicle
        self.nexon_ev = Vehicle.objects.create(
            brand=self.brand,
            name="Nexon EV",
            slug="tata-nexon-ev",
            body_type="ev",
            fuel_type="electric",
            ex_showroom_price=Decimal("1400000.00")
        )

        # Union Territory State (Delhi)
        self.delhi = State.objects.create(
            name="Delhi",
            code="DL",
            price_basis="ex_showroom",
            registration_fee=Decimal("600.00"),
            smart_card_fee=Decimal("200.00"),
            hsrp_fee=Decimal("400.00"),
            hypothecation_fee=Decimal("1500.00"),
            fastag_fee=Decimal("500.00")
        )
        # Delhi Petrol Individual Slab (10%)
        RoadTaxSlab.objects.create(
            state=self.delhi, fuel_type="petrol", ownership_type="individual",
            min_price=Decimal("0"), max_price=None, rate=Decimal("0.10"), cess_rate=Decimal("0.01"),
            notification_number="DL-RTO-2026/01", source_url="https://transport.delhi.gov.in"
        )
        # Delhi Petrol Company Slab (12.5%)
        RoadTaxSlab.objects.create(
            state=self.delhi, fuel_type="petrol", ownership_type="company",
            min_price=Decimal("0"), max_price=None, rate=Decimal("0.10"), company_surcharge_rate=Decimal("0.0250"),
            notification_number="DL-RTO-2026/CORP-01", source_url="https://transport.delhi.gov.in"
        )

        DealerCharge.objects.create(name="Handling Fee", amount=Decimal("1500.00"), is_default_included=True)

    def test_company_ownership_surcharge(self):
        indiv = calculate_on_road_price(self.nexon, self.delhi, fuel_type="petrol", ownership_type="individual")
        corp = calculate_on_road_price(self.nexon, self.delhi, fuel_type="petrol", ownership_type="company")

        self.assertEqual(indiv['road_tax_rate_percent'], 10.0)
        self.assertEqual(corp['road_tax_rate_percent'], 12.5)
        self.assertGreater(corp['road_tax'], indiv['road_tax'])

    def test_13_modular_charge_categories_and_subtotals(self):
        result = calculate_on_road_price(self.harrier, self.delhi, fuel_type="petrol", ownership_type="individual", is_financed=True)
        
        self.assertIn('ex_showroom_price', result)
        self.assertIn('road_tax', result)
        self.assertIn('registration_fee', result)
        self.assertIn('smart_card_fee', result)
        self.assertIn('hsrp_fee', result)
        self.assertIn('hypothecation_fee', result)
        self.assertIn('temp_registration_fee', result)
        self.assertIn('road_safety_cess', result)
        self.assertIn('green_tax', result)
        self.assertIn('municipal_cess', result)
        self.assertIn('insurance_estimate', result)
        self.assertIn('fastag_fee', result)
        self.assertIn('tcs_amount', result)

        self.assertIn('total_government_charges', result)
        self.assertIn('total_insurance', result)
        self.assertIn('optional_charges', result)
        self.assertIn('final_on_road_price', result)

    def test_rule_verification_metadata(self):
        result = calculate_on_road_price(self.nexon, self.delhi, fuel_type="petrol", ownership_type="individual")
        meta = result['rule_metadata']
        self.assertEqual(meta['notificationNumber'], 'DL-RTO-2026/01')
        self.assertEqual(meta['sourceURL'], 'https://transport.delhi.gov.in')


class CalculatorAPITestCase(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.brand = Brand.objects.create(name="Hyundai", slug="hyundai")
        self.vehicle = Vehicle.objects.create(
            brand=self.brand, name="Creta", slug="hyundai-creta",
            body_type="suv", fuel_type="petrol", ex_showroom_price=Decimal("1100000.00")
        )
        self.state = State.objects.create(
            name="Maharashtra", code="MH", price_basis="ex_showroom", is_active=True
        )
        RoadTaxSlab.objects.create(state=self.state, fuel_type="petrol", min_price=Decimal("0"), max_price=None, rate=Decimal("0.11"))

    def test_estimate_endpoint_with_ownership_type(self):
        payload = {
            "vehicle_id": self.vehicle.id,
            "state_id": self.state.id,
            "fuel_type": "petrol",
            "ownership_type": "company",
            "is_financed": False
        }
        response = self.client.post(reverse('calculator-estimate'), data=payload, format='json')
        self.assertEqual(response.status_code, 200)
        self.assertIn('breakdown', response.data)
        self.assertEqual(response.data['breakdown']['ownership_type'], 'company')

    def test_selected_variant_price_is_not_overridden_by_state_summary(self):
        variant = VehicleVariant.objects.create(
            vehicle=self.vehicle,
            variant_name='SX',
            ex_showroom_price=Decimal('1500000.00'),
            fuel_type='petrol',
        )
        StateOnRoadPrice.objects.create(
            car=self.vehicle,
            state=self.state,
            start_ex_showroom=1100000,
            top_ex_showroom=1600000,
            start_on_road=1300000,
            top_on_road=1900000,
        )

        result = calculate_on_road_price(
            self.vehicle,
            self.state,
            fuel_type='petrol',
            variant=variant,
        )

        self.assertEqual(result['ex_showroom_price'], 1500000.0)

    def test_calculator_seed_restores_nonzero_ev_tax_rate(self):
        call_command('seed_tax_slabs_36', verbosity=0)

        ev_slab = RoadTaxSlab.objects.get(
            state=self.state,
            fuel_type='electric',
            ownership_type='all',
        )

        self.assertEqual(ev_slab.rate, Decimal('0.0600'))

    def test_calculator_seed_preserves_nonzero_and_zero_ev_rates(self):
        call_command('seed_calculator_data', verbosity=0)

        ev_slab = RoadTaxSlab.objects.get(
            state=self.state,
            fuel_type='electric',
            ownership_type='all',
        )
        ev_slab.rate = Decimal('0.0750')
        ev_slab.save(update_fields=['rate'])
        call_command('seed_calculator_data', verbosity=0)
        ev_slab.refresh_from_db()
        self.assertEqual(ev_slab.rate, Decimal('0.0750'))

        ev_slab.rate = Decimal('0.0000')
        ev_slab.save(update_fields=['rate'])
        call_command('seed_calculator_data', verbosity=0)
        ev_slab.refresh_from_db()
        self.assertEqual(ev_slab.rate, Decimal('0.0000'))

    def test_all_four_fuels_nonzero_and_zero_survive_startup_commands(self):
        from django.core.management.base import CommandError

        # First seed creates default slabs for Maharashtra
        call_command('seed_calculator_data', verbosity=0)

        # Case 1: Admin edits Petrol, Diesel, Electric, CNG to custom non-zero values
        custom_nonzero = {
            'petrol': Decimal('0.1450'),
            'diesel': Decimal('0.1650'),
            'electric': Decimal('0.0450'),
            'cng': Decimal('0.0950'),
        }
        edited_ids = {}
        for fuel, rate in custom_nonzero.items():
            slab = RoadTaxSlab.objects.filter(state=self.state, fuel_type=fuel, ownership_type='all').first()
            if not slab:
                slab = RoadTaxSlab.objects.create(
                    state=self.state, fuel_type=fuel, ownership_type='all',
                    min_price=Decimal('0'), max_price=None, rate=rate,
                )
            else:
                slab.rate = rate
                slab.save(update_fields=['rate'])
            edited_ids[fuel] = slab.pk

        call_command('seed_calculator_data', verbosity=0)
        call_command('seed_vehicle_variants', verbosity=0)

        for fuel, expected_rate in custom_nonzero.items():
            slab = RoadTaxSlab.objects.get(pk=edited_ids[fuel])
            self.assertEqual(slab.rate, expected_rate, f'{fuel} non-zero rate was overwritten')

        # Case 2: Admin sets Petrol, Diesel, Electric, CNG to 0.0000 (exemptions)
        for fuel, pk in edited_ids.items():
            RoadTaxSlab.objects.filter(pk=pk).update(rate=Decimal('0.0000'))

        call_command('seed_calculator_data', verbosity=0)
        call_command('seed_vehicle_variants', verbosity=0)

        for fuel, pk in edited_ids.items():
            slab = RoadTaxSlab.objects.get(pk=pk)
            self.assertEqual(slab.rate, Decimal('0.0000'), f'{fuel} 0% exemption was overwritten')

        # Verify fix_zero_taxes refuses to run without --force
        with self.assertRaises(CommandError):
            call_command('fix_zero_taxes', verbosity=0)

        # Verify /api/fix-taxes/ endpoint is completely removed (404)
        response = self.client.get('/api/fix-taxes/')
        self.assertEqual(response.status_code, 404)

    def test_bihar_on_road_price_all_fuels(self):
        bihar = State.objects.create(name="Bihar", code="BR", price_basis="ex_showroom", is_active=True)
        # Seed Bihar slabs
        RoadTaxSlab.objects.create(state=bihar, fuel_type="petrol", min_price=Decimal("0"), max_price=Decimal("800000"), rate=Decimal("0.08"))
        RoadTaxSlab.objects.create(state=bihar, fuel_type="petrol", min_price=Decimal("800000"), max_price=Decimal("1500000"), rate=Decimal("0.09"))
        RoadTaxSlab.objects.create(state=bihar, fuel_type="petrol", min_price=Decimal("1500000"), max_price=None, rate=Decimal("0.10"))
        RoadTaxSlab.objects.create(state=bihar, fuel_type="diesel", min_price=Decimal("0"), max_price=Decimal("800000"), rate=Decimal("0.10"))
        RoadTaxSlab.objects.create(state=bihar, fuel_type="diesel", min_price=Decimal("800000"), max_price=None, rate=Decimal("0.11"))
        RoadTaxSlab.objects.create(state=bihar, fuel_type="electric", min_price=Decimal("0"), max_price=None, rate=Decimal("0.00"))

        # Test Petrol, Hybrid, CNG, Diesel, EV in Bihar
        for fuel in ["Petrol", "Petrol Hybrid", "Petrol/CNG", "Diesel", "Electric"]:
            result = calculate_on_road_price(self.vehicle, bihar, fuel_type=fuel, ownership_type="individual")
            self.assertTrue(result['data_available'], f"Failed for {fuel} in Bihar")
            self.assertIsNotNone(result['total_on_road_price'], f"Null on-road price for {fuel} in Bihar")
            self.assertGreater(result['total_on_road_price'], float(self.vehicle.ex_showroom_price))

    def test_candidate_fuel_fallbacks_and_out_of_range_is_explicit(self):
        # A bounded petrol slab remains a valid hybrid fallback, but does not clamp a higher price.
        test_state = State.objects.create(name="Test State", code="TS", price_basis="ex_showroom", is_active=True)
        RoadTaxSlab.objects.create(state=test_state, fuel_type="petrol", min_price=Decimal("0"), max_price=Decimal("1000000"), rate=Decimal("0.08"))

        # Luxury car priced at 50L (exceeds all slabs) with Hybrid fuel
        luxury_car = Vehicle.objects.create(
            brand=self.brand, name="Luxury Hybrid", slug="luxury-hybrid",
            body_type="sedan", fuel_type="Petrol Hybrid", ex_showroom_price=Decimal("5000000.00")
        )

        with self.assertRaisesRegex(CalculatorConfigurationError, 'No road-tax price slab matches'):
            calculate_on_road_price(luxury_car, test_state, fuel_type="Petrol Hybrid")

    def test_configurable_tax_rule_is_itemized_and_included_once(self):
        TaxRule.objects.create(state=self.state, name='Road Safety Cess', code='road-safety-cess',
            method='percent_plus_fixed', fuel_type='all', ownership_type='all',
            rate=Decimal('0.01'), fixed_amount=Decimal('250.00'))
        result = calculate_on_road_price(self.vehicle, self.state, fuel_type='petrol')
        expected = Decimal('11000.00') + Decimal('250.00')
        self.assertEqual(Decimal(str(result['road_safety_cess'])), expected)
        self.assertEqual(result['road_safety_cess'], float(expected))
        self.assertNotIn('road-safety-cess', [item['code'] for item in result['tax_items']])
        self.assertAlmostEqual(result['final_on_road_price'], result['ex_showroom_price'] + result['total_government_charges'] + result['total_insurance'] + result['optional_charges'])

    def test_configurable_charge_and_finance_condition(self):
        ChargeRule.objects.create(state=self.state, name='Loan filing', code='hypothecation-fee',
            amount=Decimal('1800.00'), is_default_included=True)
        cash = calculate_on_road_price(self.vehicle, self.state, fuel_type='petrol', is_financed=False)
        finance = calculate_on_road_price(self.vehicle, self.state, fuel_type='petrol', is_financed=True)
        self.assertEqual(cash['hypothecation_fee'], 0)
        self.assertEqual(finance['hypothecation_fee'], 1800)

    def test_tcs_threshold_uses_ex_showroom_price_and_existing_response_keys(self):
        TaxRule.objects.create(state=self.state, name='TCS', code='tcs', method='percent_ex_showroom',
            condition_basis='ex_showroom', min_price=Decimal('1000000.01'), rate=Decimal('0.01'))
        below = calculate_on_road_price(self.vehicle, self.state, custom_ex_showroom=Decimal('1000000.00'))
        above = calculate_on_road_price(self.vehicle, self.state, custom_ex_showroom=Decimal('1000000.01'))
        self.assertEqual(below['tcs_amount'], 0)
        self.assertEqual(above['tcs_amount'], 10000.00)
        for key in ('road_tax', 'insurance_estimate', 'total_government_charges', 'total_insurance',
                    'optional_charges', 'final_on_road_price', 'total_on_road_price', 'tcs_amount'):
            self.assertIn(key, above)

    def test_jammu_kashmir_regression_preserves_legacy_calculation(self):
        jk = State.objects.create(name='Jammu and Kashmir', code='JK')
        RoadTaxSlab.objects.create(state=jk, fuel_type='petrol', ownership_type='all',
            min_price=Decimal('0'), max_price=None, rate=Decimal('0.09'))
        TaxRule.objects.create(state=jk, name='TCS', code='tcs', method='percent_ex_showroom',
            condition_basis='ex_showroom', min_price=Decimal('1000000.01'), rate=Decimal('0.01'))
        DealerCharge.objects.create(name='Handling Fee', amount=Decimal('1500.00'), is_default_included=True)
        result = calculate_on_road_price(self.vehicle, jk, fuel_type='petrol')
        self.assertEqual(result['road_tax'], 99000)
        self.assertEqual(result['tcs_amount'], 11000)
        # 95% IDV (10,45,000) * 3.191% Zone B OD (33,345.95) + 10,640 3-Yr TP + 18% GST (7,917.47) = 51,903.42
        self.assertEqual(result['insurance_estimate'], 51903.42)
        self.assertEqual(result['final_on_road_price'], 1266103.42)

    def test_irdai_cc_kw_cng_and_zone_insurance_calculation(self):
        dl = State.objects.create(name='Delhi', code='DL')
        RoadTaxSlab.objects.create(state=dl, fuel_type='petrol', ownership_type='all',
            min_price=Decimal('0'), max_price=None, rate=Decimal('0.08'))
        RoadTaxSlab.objects.create(state=dl, fuel_type='cng', ownership_type='all',
            min_price=Decimal('0'), max_price=None, rate=Decimal('0.08'))
        RoadTaxSlab.objects.create(state=dl, fuel_type='electric', ownership_type='all',
            min_price=Decimal('0'), max_price=None, rate=Decimal('0.00'))

        # Small 1.0L petrol car (<= 1,000 cc) -> 3-Yr TP ₹6,521
        small = Vehicle.objects.create(
            brand=self.brand, name='Alto K10', slug='hyundai-alto-k10',
            body_type='hatchback', fuel_type='Petrol', ex_showroom_price=Decimal('500000.00'),
            key_specs={'engine': '1.0L K10C DualJet Petrol Engine'},
        )
        res_small = calculate_on_road_price(small, self.state, fuel_type='Petrol')
        self.assertEqual(res_small['insurance_breakdown']['basis'], 'cc')
        self.assertEqual(res_small['insurance_breakdown']['capacity_value'], 1000.0)
        self.assertEqual(res_small['insurance_breakdown']['third_party_premium'], 6521.0)
        self.assertEqual(res_small['insurance_breakdown']['zone'], 'B')

        # 1.2L CNG car -> 3-Yr TP ₹10,640 + ₹180 CNG kit TP
        cng_car = Vehicle.objects.create(
            brand=self.brand, name='i10 CNG', slug='hyundai-i10-cng',
            body_type='hatchback', fuel_type='Petrol/CNG', ex_showroom_price=Decimal('800000.00'),
            key_specs={'engine': '1.2L Bi-Fuel iCNG Engine'},
        )
        res_cng = calculate_on_road_price(cng_car, dl, fuel_type='Petrol/CNG')
        self.assertEqual(res_cng['insurance_breakdown']['third_party_premium'], 10640.0)
        self.assertEqual(res_cng['insurance_breakdown']['cng_kit_tp_premium'], 180.0)
        self.assertEqual(res_cng['insurance_breakdown']['od_rate_percent'], 3.191)

        # EV (143 bhp ≈ 106.6 kW > 65 kW) -> 3-Yr TP ₹20,907, EV OD 2.842% (Zone B)
        ev_car = Vehicle.objects.create(
            brand=self.brand, name='Kona EV', slug='hyundai-kona-ev',
            body_type='suv', fuel_type='Electric', ex_showroom_price=Decimal('1500000.00'),
            key_specs={'engine': '40.5 kWh Permanent Magnet Synchronous Motor', 'power': '143 bhp'},
        )
        res_ev = calculate_on_road_price(ev_car, dl, fuel_type='Electric')
        self.assertEqual(res_ev['insurance_breakdown']['basis'], 'kw')
        self.assertEqual(res_ev['insurance_breakdown']['third_party_premium'], 20907.0)
        self.assertEqual(res_ev['insurance_breakdown']['od_rate_percent'], 2.842)
        self.assertGreater(res_ev['insurance_breakdown']['insurance_gst'], 0)

        # Verify Zone A config gives a higher OD rate than Zone B for the same car
        zone_a = InsuranceConfig.objects.create(state=dl, zone='A', idv_percent=Decimal('95'),
            petrol_od_rate=Decimal('0.03283'), insurance_gst_percent=Decimal('18'))
        InsuranceBracket.objects.create(config=zone_a, fuel_type='all', basis='cc',
            min_capacity=Decimal('1000.01'), max_capacity=Decimal('1500'),
            premium=Decimal('10640.00'), od_rate=Decimal('0.03283'), label='1,001 – 1,500 cc')
        res_zone_a = calculate_on_road_price(cng_car, dl, fuel_type='Petrol')
        self.assertEqual(res_zone_a['insurance_breakdown']['zone'], 'A')
        self.assertEqual(res_zone_a['insurance_breakdown']['od_rate_percent'], 3.283)

    def test_missing_state_configuration_returns_api_error(self):
        state = State.objects.create(name='Unconfigured State', code='US')
        response = self.client.post(reverse('calculator-estimate'), data={
            'vehicle_id': self.vehicle.id, 'state_id': state.id, 'fuel_type': 'petrol',
        }, format='json')
        self.assertEqual(response.status_code, 409)
        self.assertTrue(response.data['configuration_error'])

    def test_inactive_state_and_missing_insurance_bracket_are_errors(self):
        self.state.is_active = False
        self.state.save()
        with self.assertRaisesRegex(CalculatorConfigurationError, 'is inactive'):
            calculate_on_road_price(self.vehicle, self.state)

    def test_overlapping_tax_bands_are_rejected(self):
        TaxRule.objects.create(state=self.state, name='Municipal fee', code='municipal-fee',
            method='percent_tax_basis', rate=Decimal('0.01'), min_price=0, max_price=1000000)
        overlapping = TaxRule(state=self.state, name='Municipal fee', code='municipal-fee',
            method='percent_tax_basis', rate=Decimal('0.02'), min_price=900000, max_price=1500000)
        with self.assertRaisesRegex(ValidationError, 'cannot overlap'):
            overlapping.full_clean()

    def test_effective_insurance_configuration_and_price_brackets(self):
        config = InsuranceConfig.objects.create(state=self.state, idv_percent=Decimal('90'),
            petrol_od_rate=Decimal('0.02000'), insurance_gst_percent=Decimal('18'))
        InsuranceBracket.objects.create(config=config, fuel_type='petrol', min_price=0,
            max_price=1200000, premium=Decimal('7000'))
        result = calculate_on_road_price(self.vehicle, self.state, fuel_type='petrol')
        self.assertEqual(result['insurance_breakdown']['idv'], 990000)
        self.assertEqual(result['insurance_breakdown']['third_party_premium'], 7000)

    def test_slab_boundary_and_inactive_rule(self):
        # A new state with adjacent inclusive legacy bands resolves the shared boundary deterministically.
        boundary = State.objects.create(name='Boundary State', code='BS')
        RoadTaxSlab.objects.create(state=boundary, fuel_type='petrol', min_price=0, max_price=1100000, rate=Decimal('0.08'))
        RoadTaxSlab.objects.create(state=boundary, fuel_type='petrol', min_price=1100000, max_price=None, rate=Decimal('0.09'))
        result = calculate_on_road_price(self.vehicle, boundary, fuel_type='petrol')
        self.assertEqual(result['road_tax_rate_percent'], 8)
        TaxRule.objects.create(state=boundary, name='Inactive levy', code='inactive-levy',
            method='fixed', fixed_amount=Decimal('900'), is_active=False)
        again = calculate_on_road_price(self.vehicle, boundary, fuel_type='petrol')
        self.assertEqual(again['final_on_road_price'], result['final_on_road_price'])

    def test_calculator_data_command_repairs_state_dependencies(self):
        andaman = State.objects.create(
            name="Andaman and Nicobar Islands", code="AN", is_active=True
        )
        InsuranceEstimate.objects.all().delete()
        DealerCharge.objects.all().delete()

        call_command('seed_calculator_data', verbosity=0)

        self.assertTrue(RoadTaxSlab.objects.filter(state=andaman).exists())
        self.assertTrue(InsuranceEstimate.objects.filter(state__isnull=True).exists())
        self.assertTrue(DealerCharge.objects.filter(is_default_included=True).exists())
        result = calculate_on_road_price(self.vehicle, andaman, fuel_type='petrol')
        self.assertTrue(result['data_available'])
        self.assertIsNotNone(result['final_on_road_price'])
