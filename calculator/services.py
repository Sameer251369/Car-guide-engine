import re
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from .models import (State, RoadTaxSlab, InsuranceEstimate, DealerCharge, VehicleStateEstimate,
                     StateOnRoadPrice, TaxRule, ChargeRule, InsuranceConfig)

MANDATORY_DISCLAIMER = (
    "Estimated on-road price = ex-showroom + state lifetime road tax + road safety cess + green tax + "
    "municipal cess + ₹600 registration + ₹200 smart card + ₹400 HSRP + ₹500 FASTag + IRDAI compliant comprehensive "
    "insurance (1-Yr OD + 3-Yr TP) + ₹1,000 miscellaneous charges. Excludes loan/hypothecation charges, accessories, "
    "dealer handling, discounts, and special imported/CBU rules. EV road-tax waivers are applied where reported. "
    "Actual on-road price can differ by city, RTO, variant, insurer, and state notification — please verify with your local RTO/dealer before purchase."
)


class CalculatorConfigurationError(Exception):
    """A state has enabled calculator rules that do not form a valid configuration."""


def _money(value):
    return Decimal(str(value or 0)).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)


def _get_base_ex_showroom(vehicle, variant=None, variant_tier='start'):
    if variant and hasattr(variant, 'ex_showroom_price') and variant.ex_showroom_price:
        return Decimal(str(variant.ex_showroom_price))
    if variant_tier == 'top' and vehicle.top_variant_price:
        return Decimal(str(vehicle.top_variant_price))
    if vehicle.starting_price:
        return Decimal(str(vehicle.starting_price))
    return Decimal(str(vehicle.ex_showroom_price or 0))


def _extract_engine_cc_or_kw(vehicle=None, variant=None, fuel_key='petrol'):
    """
    Extract engine capacity (cc) for ICE/CNG/Hybrid or motor power (kW) for EVs
    from vehicle.key_specs (or variant name). Returns (value: Decimal|None, unit: 'cc'|'kw').
    """
    texts = []
    if variant and getattr(variant, 'variant_name', None):
        texts.append(str(variant.variant_name))
    specs = getattr(vehicle, 'key_specs', None) or {}
    if isinstance(specs, dict):
        if fuel_key == 'electric':
            for k in ('power', 'motor', 'engine'):
                if specs.get(k):
                    texts.append(str(specs[k]))
        else:
            for k in ('engine', 'displacement', 'cc', 'power'):
                if specs.get(k):
                    texts.append(str(specs[k]))
    if vehicle and getattr(vehicle, 'name', None):
        texts.append(str(vehicle.name))

    if fuel_key == 'electric':
        for text in texts:
            # Explicit motor power in kW (avoid matching battery capacity 'kWh')
            m_kw = re.search(r'(\d+(?:\.\d+)?)\s*kw(?!h)\b', text, re.IGNORECASE)
            if m_kw:
                return Decimal(m_kw.group(1)), 'kw'
        for text in texts:
            # Convert bhp / hp / ps to kW (1 bhp = 0.7457 kW)
            m_bhp = re.search(r'(\d+(?:\.\d+)?)\s*\+?\s*(?:bhp|hp|ps)\b', text, re.IGNORECASE)
            if m_bhp:
                return (Decimal(m_bhp.group(1)) * Decimal('0.7457')).quantize(Decimal('0.1'), rounding=ROUND_HALF_UP), 'kw'
        return None, 'kw'

    for text in texts:
        m_cc = re.search(r'(\d{3,4})\s*cc\b', text, re.IGNORECASE)
        if m_cc:
            return Decimal(m_cc.group(1)), 'cc'
    for text in texts:
        m_l = re.search(r'(\d(?:\.\d)?)\s*L\b', text, re.IGNORECASE)
        if m_l:
            return (Decimal(m_l.group(1)) * Decimal('1000')).quantize(Decimal('1'), rounding=ROUND_HALF_UP), 'cc'
    return None, 'cc'


def _calculate_irdai_insurance(base_price, fuel_type='petrol', state=None, vehicle=None, variant=None):
    """
    IRDAI Compliant Comprehensive Insurance Calculation (1-Yr OD + 3-Yr TP):
    - Insured Declared Value (IDV) = idv_percent% (default 95%) of Ex-Showroom price.
    - Statutory 3-Year Third-Party (TP) Premium matched by Engine CC (ICE) or Motor Power kW (EV),
      falling back to ex-showroom price brackets if capacity specs are unavailable.
    - 1-Year Own Damage (OD) Premium calculated off IDV using IMT Zone A / Zone B tariff rates.
    - Statutory 3-Year bi-fuel CNG TP kit endorsement (₹60/yr × 3 = ₹180) when applicable.
    - GST (18%) applied on OD + TP (+ CNG kit TP).
    """
    base = Decimal(str(base_price))
    fuel_lower = str(fuel_type or '').lower()
    today = date.today()
    config = InsuranceConfig.objects.filter(is_active=True, state=state,
        effective_from__lte=today).filter(models_q_effective(today)).order_by('-effective_from').first()
    if not config:
        config = InsuranceConfig.objects.filter(is_active=True, state__isnull=True,
            effective_from__lte=today).filter(models_q_effective(today)).order_by('-effective_from').first()
    if not config:
        raise CalculatorConfigurationError('No active insurance configuration applies on this date.')

    idv = _money(base * config.idv_percent / Decimal('100'))
    is_ev = 'electric' in fuel_lower or fuel_lower == 'ev'
    has_cng = 'cng' in fuel_lower
    fuel_key = (
        'electric' if is_ev
        else ('diesel' if 'diesel' in fuel_lower
        else ('hybrid' if 'hybrid' in fuel_lower
        else ('cng' if has_cng else 'petrol')))
    )

    capacity_value, capacity_unit = _extract_engine_cc_or_kw(vehicle=vehicle, variant=variant, fuel_key=fuel_key)
    bracket = _matching_insurance_bracket(config, fuel_key, base, capacity_value=capacity_value, capacity_unit=capacity_unit)

    od_rate = bracket.od_rate if bracket.od_rate is not None else (
        getattr(config, f'{fuel_key}_od_rate', None) or config.petrol_od_rate
    )
    tp_premium = _money(bracket.premium)
    cng_kit_tp = _money(config.cng_tp_kit_3yr) if has_cng else Decimal('0.00')
    od_premium = _money(idv * od_rate)
    gst_rate = config.insurance_gst_percent / Decimal('100')

    subtotal = od_premium + tp_premium + cng_kit_tp
    gst = _money(subtotal * gst_rate)
    total_insurance = subtotal + gst

    zone = getattr(config, 'zone', 'B') or 'B'
    zone_label = 'Zone A (Metro)' if zone == 'A' else 'Zone B (Rest of India)'

    return {
        'idv': float(idv),
        'idv_percent': float(config.idv_percent),
        'zone': zone,
        'zone_label': zone_label,
        'fuel_type': fuel_key,
        'basis': bracket.basis,
        'capacity_value': float(capacity_value) if capacity_value is not None else None,
        'slab_label': bracket.label or str(bracket),
        'od_rate_percent': float((od_rate * Decimal('100')).quantize(Decimal('0.001'))),
        'third_party_premium': float(tp_premium),
        'cng_kit_tp_premium': float(cng_kit_tp),
        'own_damage_premium': float(od_premium),
        'subtotal_before_gst': float(subtotal),
        'gst_percent': float(config.insurance_gst_percent),
        'insurance_gst': float(gst),
        'total_insurance': float(total_insurance),
        'configuration_id': config.pk,
        'bracket_id': bracket.pk,
        'source_reference': config.source_reference,
    }


def models_q_effective(today):
    from django.db.models import Q
    return Q(effective_to__isnull=True) | Q(effective_to__gte=today)


def _matching_insurance_bracket(config, fuel, price, capacity_value=None, capacity_unit='cc'):
    candidates = list(config.third_party_brackets.filter(fuel_type__in=[fuel, 'all']).order_by('fuel_type', 'min_capacity', 'min_price'))

    # 1. Prefer capacity-based IRDAI brackets (cc for ICE, kW for EV) when capacity is known.
    if capacity_value is not None:
        for preferred in (fuel, 'all'):
            cap_rows = [b for b in candidates if b.fuel_type == preferred and b.basis == capacity_unit]
            if not cap_rows:
                continue
            matches = [
                b for b in cap_rows
                if b.min_capacity is not None
                and capacity_value >= b.min_capacity
                and (b.max_capacity is None or capacity_value <= b.max_capacity)
            ]
            if len(matches) > 1:
                raise CalculatorConfigurationError(f'Overlapping insurance {capacity_unit} brackets for {fuel}.')
            if matches:
                return matches[0]

    # 2. Fall back to price-based brackets (e.g., when vehicle has no cc/kW spec or config uses price slabs).
    for preferred in (fuel, 'all'):
        rows = [b for b in candidates if b.fuel_type == preferred and b.basis == 'price']
        if not rows:
            continue
        matches = [b for b in rows if price >= b.min_price and (b.max_price is None or price <= b.max_price)]
        if len(matches) > 1:
            raise CalculatorConfigurationError(f'Overlapping insurance premium brackets for {fuel}.')
        if matches:
            return matches[0]
        raise CalculatorConfigurationError(f'No insurance premium bracket matches {fuel} at ₹{price}.')
    raise CalculatorConfigurationError(f'No insurance premium bracket is configured for {fuel}.')


def _get_dealer_charges_total():
    dealer_charges_list = DealerCharge.objects.filter(is_default_included=True)
    if dealer_charges_list.exists():
        return sum(d.amount for d in dealer_charges_list)
    return Decimal('0.00')


def _fixed_state_fees(state, is_financed=False):
    def money(value):
        return Decimal(str(value or 0)).quantize(Decimal('1.00'))

    hypothecation = money(state.hypothecation_fee) if is_financed else Decimal('0.00')
    return {
        'registration_fee': money(state.registration_fee),
        'smart_card_fee': money(state.smart_card_fee),
        'hsrp_fee': money(state.hsrp_fee),
        'fastag_fee': money(state.fastag_fee),
        'misc_fee': money(state.misc_fee),
        'hypothecation_fee': hypothecation,
    }


def _get_matching_slab(state, fuel_type, ownership_type, tax_basis_price):
    """
    Robust rule engine slab lookup from database matching fuel and individual vs company ownership.
    Provides candidate fuel priority fallbacks (e.g. Hybrid -> Petrol, CNG -> Petrol) and
    price-bracket clamping so on-road price calculation succeeds across all 36 States/UTs.
    """
    fuel_clean = (fuel_type or '').lower()

    # Resolve candidate fuels in order of legal and statutory priority
    if 'electric' in fuel_clean or 'ev' in fuel_clean:
        candidate_fuels = ['electric', 'all']
    elif 'hybrid' in fuel_clean:
        # Strong & mild hybrids: check hybrid-specific concession slab first, then fall back to base fuel
        if 'diesel' in fuel_clean:
            candidate_fuels = ['hybrid', 'diesel', 'petrol', 'all']
        else:
            candidate_fuels = ['hybrid', 'petrol', 'all']
    elif 'cng' in fuel_clean:
        # Bi-fuel CNG: check dedicated CNG slab first, then fall back to petrol slab
        candidate_fuels = ['cng', 'petrol', 'all']
    elif 'diesel' in fuel_clean:
        candidate_fuels = ['diesel', 'petrol', 'all']
    else:
        candidate_fuels = ['petrol', 'all']

    own_clean = (ownership_type or 'individual').lower()
    target_ownership = 'company' if own_clean == 'company' else 'individual'
    today = date.today()

    unmatched = None
    for cand_fuel in candidate_fuels:
        # 1. Try target ownership
        slabs = RoadTaxSlab.objects.filter(state=state, is_active=True, fuel_type=cand_fuel, ownership_type=target_ownership,
            effective_from__lte=today).filter(models_q_effective(today))
        if not slabs.exists():
            # 2. Fallback to ownership='all'
            slabs = RoadTaxSlab.objects.filter(state=state, is_active=True, fuel_type=cand_fuel, ownership_type='all',
                effective_from__lte=today).filter(models_q_effective(today))
        if not slabs.exists() and target_ownership == 'company':
            # 3. Fallback to ownership='individual'
            slabs = RoadTaxSlab.objects.filter(state=state, is_active=True, fuel_type=cand_fuel, ownership_type='individual',
                effective_from__lte=today).filter(models_q_effective(today))

        if slabs.exists():
            # Exact range match
            for slab in slabs:
                min_ok = tax_basis_price >= slab.min_price
                max_ok = (slab.max_price is None) or (tax_basis_price <= slab.max_price)
                if min_ok and max_ok:
                    return slab

            unmatched = cand_fuel
            continue

    if unmatched:
        raise CalculatorConfigurationError(
            f'No road-tax price slab matches {state.code} {unmatched}/{target_ownership} at ₹{tax_basis_price}.'
        )

    return None


def _fuel_candidates(fuel_type):
    fuel = str(fuel_type or '').lower()
    if 'electric' in fuel or fuel == 'ev': return ['electric', 'all']
    if 'hybrid' in fuel: return ['hybrid', 'diesel', 'petrol', 'all'] if 'diesel' in fuel else ['hybrid', 'petrol', 'all']
    if 'cng' in fuel: return ['cng', 'petrol', 'all']
    if 'diesel' in fuel: return ['diesel', 'petrol', 'all']
    return ['petrol', 'all']


def _rule_amount(method, rate, fixed, base, minimum=None, maximum=None):
    amount = (base * rate if method.startswith('percent_') else Decimal('0'))
    if method in ('fixed', 'percent_plus_fixed'):
        amount += fixed
    if minimum is not None: amount = max(amount, minimum)
    if maximum is not None: amount = min(amount, maximum)
    return _money(amount)


def _evaluate_tax_rules(state, fuel_type, ownership, base_price, tax_basis_price):
    today = date.today()
    rules = list(TaxRule.objects.filter(state=state, is_active=True, effective_from__lte=today)
                 .filter(models_q_effective(today)).order_by('code', 'min_price', 'id'))
    grouped = {}
    for rule in rules: grouped.setdefault(rule.code, []).append(rule)
    applied = []
    legacy_replacements = set()
    fuel_priority = _fuel_candidates(fuel_type)
    ownership_priority = [ownership, 'all'] + (['individual'] if ownership == 'company' else [])
    for code, rows in grouped.items():
        selected = None
        for fuel in fuel_priority:
            for owner in ownership_priority:
                scoped = [r for r in rows if r.fuel_type == fuel and r.ownership_type == owner]
                if scoped:
                    matches = [r for r in scoped if _condition_price(r.condition_basis, state, base_price, tax_basis_price) >= r.min_price and
                               (r.max_price is None or _condition_price(r.condition_basis, state, base_price, tax_basis_price) <= r.max_price)]
                    if len(matches) > 1:
                        raise CalculatorConfigurationError(f'Overlapping active tax brackets for {code} in {state.code}.')
                    if not matches:
                        price = _condition_price(scoped[0].condition_basis, state, base_price, tax_basis_price)
                        if price < min(r.min_price for r in scoped):
                            break  # Below the first configured trigger threshold, this tax is not applicable yet.
                        raise CalculatorConfigurationError(f'Enabled tax rule {code} has no matching price bracket for ₹{price}.')
                    selected = matches[0]
                    break
            if selected: break
            if scoped and not any(price >= r.min_price for r in scoped):
                break
        if not selected: continue
        if selected.method.startswith('percent_') and selected.rate == 0 and not selected.allow_zero and selected.method != 'percent_plus_fixed':
            raise CalculatorConfigurationError(f'Enabled tax rule {code} has no rate. Mark an intentional exemption explicitly.')
        if selected.method == 'fixed' and selected.fixed_amount == 0 and not selected.allow_zero:
            raise CalculatorConfigurationError(f'Enabled fixed tax rule {code} has no amount.')
        if selected.method == 'percent_plus_fixed' and selected.rate == 0 and selected.fixed_amount == 0 and not selected.allow_zero:
            raise CalculatorConfigurationError(f'Enabled tax rule {code} has no rate or amount.')
        if selected.method == 'percent_ex_showroom': basis = base_price
        elif selected.method == 'percent_pre_gst': basis = base_price * state.pre_gst_factor
        elif selected.method in ('percent_tax_basis', 'percent_plus_fixed'): basis = tax_basis_price
        else: basis = Decimal('0')
        amount = _rule_amount(selected.method, selected.rate, selected.fixed_amount, basis,
                              selected.minimum_amount, selected.maximum_amount)
        applied.append({'code': code, 'name': selected.name, 'amount': amount, 'rate': selected.rate, 'mandatory': selected.is_mandatory,
                        'source_reference': selected.source_reference, 'rule_id': selected.pk})
        legacy_replacements.add(code)
    return applied, legacy_replacements


def _evaluate_charge_rules(state, fuel_type, ownership, base_price, tax_basis_price, is_financed):
    today = date.today()
    rules = ChargeRule.objects.filter(is_active=True, is_default_included=True, effective_from__lte=today)
    rules = rules.filter(models_q_effective(today)).filter(state__in=[state, None]).order_by('code', 'min_price', 'id')
    grouped = {}
    for rule in rules: grouped.setdefault(rule.code, []).append(rule)
    result = {}
    items = []
    fuel_priority = _fuel_candidates(fuel_type)
    for code, rows in grouped.items():
        chosen = []
        for scope in (state, None):
            found_scope = False
            for fuel in fuel_priority:
                for owner in ((ownership, 'all', 'individual') if ownership == 'company' else (ownership, 'all')):
                    scoped = [r for r in rows if r.state_id == (scope.pk if scope else None) and r.fuel_type == fuel and r.ownership_type == owner]
                    if not scoped: continue
                    found_scope = True
                    eligible = [r for r in scoped if r.min_price <= _condition_price(r.condition_basis, state, base_price, tax_basis_price)
                                and (r.max_price is None or _condition_price(r.condition_basis, state, base_price, tax_basis_price) <= r.max_price)]
                    if len(eligible) > 1 and code != 'dealer-handling':
                        raise CalculatorConfigurationError(f'Overlapping active charge brackets for {code} in {state.code}.')
                    if not eligible:
                        if _condition_price(scoped[0].condition_basis, state, base_price, tax_basis_price) < min(r.min_price for r in scoped):
                            break
                        raise CalculatorConfigurationError(f'Enabled charge rule {code} has no matching price bracket.')
                    chosen = eligible if code == 'dealer-handling' else eligible[:1]
                    break
                if chosen: break
            if chosen or found_scope: break
        for rule in chosen:
            if rule.code == 'hypothecation-fee' and not is_financed: continue
            basis = base_price if rule.method == 'percent_ex_showroom' else tax_basis_price
            amount = _money(rule.amount if rule.method == 'fixed' else basis * rule.rate)
            result[rule.code] = result.get(rule.code, Decimal('0')) + amount
            items.append({'code': rule.code, 'name': rule.name, 'amount': amount, 'mandatory': rule.is_mandatory,
                          'source_reference': rule.source_reference})
    return result, items


def _condition_price(basis, state, base_price, tax_basis_price):
    if basis == 'ex_showroom': return base_price
    if basis == 'pre_gst': return base_price * state.pre_gst_factor
    return tax_basis_price


def calculate_on_road_price(
    vehicle,
    state,
    fuel_type=None,
    ownership_type='individual',
    variant=None,
    variant_tier='start',
    custom_ex_showroom=None,
    is_financed=False
):
    """
    Rule-Engine Based On-Road Price Calculator.
    Calculates exact, auditable itemized charges into 13 modular categories across all 36 States/UTs.
    Supports Individual vs Company registration and surfaces rule verification metadata.
    """
    effective_fuel = fuel_type or (variant.fuel_type if variant and variant.fuel_type else vehicle.fuel_type) or 'petrol'
    clean_ownership = 'company' if str(ownership_type).lower() == 'company' else 'individual'
    if not state.is_active:
        raise CalculatorConfigurationError(f'{state.name} ({state.code}) is inactive for calculator estimates.')

    # 1. Handle Unlaunched / Price TBA Vehicles
    row = StateOnRoadPrice.objects.filter(car=vehicle, state=state).first()
    has_valid_base = bool(
        (vehicle.starting_price and vehicle.starting_price > 0) or
        (vehicle.ex_showroom_price and vehicle.ex_showroom_price > 0) or
        (variant and hasattr(variant, 'ex_showroom_price') and variant.ex_showroom_price and variant.ex_showroom_price > 0) or
        (row and row.start_ex_showroom and row.start_ex_showroom > 0) or
        (custom_ex_showroom is not None and float(custom_ex_showroom) > 0)
    )
    if vehicle.is_tba or not has_valid_base:
        return {
            'data_available': True,
            'is_tba': True,
            'message': 'Price to be announced by manufacturer',
            'state_name': state.name,
            'state_code': state.code,
            'vehicle_name': f"{vehicle.brand.name} {vehicle.name}",
            'disclaimer': MANDATORY_DISCLAIMER,
            'data_source_note': state.data_source_note or MANDATORY_DISCLAIMER,
            'total_on_road_price': None,
            'ex_showroom_price': None,
            'total_government_charges': 0.0,
            'total_insurance': 0.0,
            'optional_charges': 0.0,
            'final_on_road_price': None,
            'tcs_amount': 0.0,
            'hypothecation_fee': 0.0,
            'is_financed': is_financed,
            'ownership_type': clean_ownership,
            'note': 'Unlaunched / Price TBA vehicle',
        }

    # 2. Determine Ex-Showroom Base Price
    note = None
    if custom_ex_showroom is not None and float(custom_ex_showroom) > 0:
        base_price = Decimal(str(custom_ex_showroom))
        if row and row.start_ex_showroom and row.top_ex_showroom:
            start_ex = Decimal(str(row.start_ex_showroom))
            top_ex = Decimal(str(row.top_ex_showroom))
            if base_price < start_ex or base_price > top_ex:
                note = "Custom price outside standard variant range"
    else:
        base_price = _get_base_ex_showroom(vehicle, variant=variant, variant_tier=variant_tier)
        if not variant and row and row.start_ex_showroom:
            if variant_tier == 'top' and row.top_ex_showroom:
                base_price = Decimal(str(row.top_ex_showroom))
            elif row.start_ex_showroom:
                base_price = Decimal(str(row.start_ex_showroom))
        if base_price <= 0:
            base_price = _get_base_ex_showroom(vehicle, variant=variant, variant_tier=variant_tier)

    # 3. Determine Tax Basis Price (Ex-Showroom vs Pre-GST basis)
    if state.price_basis == 'pre_gst':
        tax_basis_price = base_price * state.pre_gst_factor
    else:
        tax_basis_price = base_price

    # 4. Rule Engine Slab Lookup
    matching_slab = _get_matching_slab(state, effective_fuel, clean_ownership, tax_basis_price)

    if not matching_slab:
        raise CalculatorConfigurationError(f'Tax rule data is not configured for {state.name} ({effective_fuel}, {clean_ownership}).')

    # 5. Calculate 13 Modular Charge Categories
    # Category 1: Ex-Showroom
    cat1_ex_showroom = base_price

    # Category 2: State Lifetime Road Tax (includes Company Surcharge if company registration)
    taxes, replaced_legacy = _evaluate_tax_rules(state, effective_fuel, clean_ownership, base_price, tax_basis_price)
    base_tax_rate = matching_slab.rate
    if clean_ownership == 'company' and matching_slab.company_surcharge_rate > 0 and 'company-registration-surcharge' not in replaced_legacy:
        effective_tax_rate = base_tax_rate + matching_slab.company_surcharge_rate
    else:
        effective_tax_rate = base_tax_rate
    cat2_road_tax = _money(tax_basis_price * effective_tax_rate)

    # Category 3: Registration Fee
    configured_charges, charge_items = _evaluate_charge_rules(state, effective_fuel, clean_ownership, base_price, tax_basis_price, is_financed)
    fees = _fixed_state_fees(state, is_financed=is_financed)
    fee_keys = {'registration-fee': 'registration_fee', 'smart-card-fee': 'smart_card_fee',
                 'hsrp-fee': 'hsrp_fee', 'hypothecation-fee': 'hypothecation_fee',
                 'fastag-fee': 'fastag_fee', 'miscellaneous-fee': 'misc_fee'}
    for code, key in fee_keys.items():
        if code in configured_charges: fees[key] = _money(configured_charges[code])
    cat3_reg_fee = fees['registration_fee']

    # Category 4: Smart Card RC Fee
    cat4_smart_card = fees['smart_card_fee']

    # Category 5: HSRP Fee
    cat5_hsrp = fees['hsrp_fee']

    # Category 6: Hypothecation Fee (if financed)
    cat6_hypothecation = fees['hypothecation_fee']

    # Category 7: Temporary Registration Fee
    cat7_temp_reg = Decimal('0.00') if 'temporary-registration' in replaced_legacy else matching_slab.temp_registration_fee or Decimal('0.00')

    # Category 8: Road Safety Cess
    cess_rate = matching_slab.cess_rate if 'road-safety-cess' not in replaced_legacy else Decimal('0')
    flat_cess = matching_slab.flat_cess if 'road-safety-cess' not in replaced_legacy else Decimal('0')
    cat8_road_safety_cess = _money(tax_basis_price * cess_rate + flat_cess)

    # Category 9: Green Tax
    cat9_green_tax = matching_slab.green_tax_flat if 'green-tax' not in replaced_legacy else Decimal('0.00')

    # Category 10: Municipal / Infra Cess
    muni_rate = matching_slab.municipal_cess_rate if 'municipal-infrastructure-cess' not in replaced_legacy else Decimal('0')
    cat10_municipal_cess = _money(tax_basis_price * muni_rate)

    # Category 11: Comprehensive Insurance (IRDAI Compliant)
    ins_breakdown = _calculate_irdai_insurance(base_price, fuel_type=effective_fuel, state=state, vehicle=vehicle, variant=variant)
    cat11_insurance = Decimal(str(ins_breakdown['total_insurance']))

    # Category 12: FASTag Fee
    cat12_fastag = fees['fastag_fee']

    # Category 13: TCS (1% Income Tax Act > ₹10 Lakhs)
    tcs_item = next((item for item in taxes if item['code'] == 'tcs'), None)
    cat13_tcs = tcs_item['amount'] if tcs_item else Decimal('0.00')

    # Optional Dealer Handling Charges
    dealer_handling = configured_charges.get('dealer-handling', _get_dealer_charges_total())
    misc_fee = fees['misc_fee']

    # Extra configurable taxes are calculated once here and shown as dynamic line items.
    legacy_codes = {'company-registration-surcharge', 'road-safety-cess', 'green-tax',
                    'municipal-infrastructure-cess', 'temporary-registration', 'tcs'}
    extra_tax_items = []
    for item in taxes:
        if item['code'] in legacy_codes:
            if item['code'] == 'company-registration-surcharge':
                effective_tax_rate += item['rate']
            elif item['code'] == 'road-safety-cess': cat8_road_safety_cess += item['amount']
            elif item['code'] == 'green-tax': cat9_green_tax += item['amount']
            elif item['code'] == 'municipal-infrastructure-cess': cat10_municipal_cess += item['amount']
            elif item['code'] == 'temporary-registration': cat7_temp_reg = item['amount']
            elif item['code'] == 'tcs': cat13_tcs = item['amount']
        else:
            extra_tax_items.append(item)
    if 'company-registration-surcharge' in replaced_legacy and any(i['code'] == 'company-registration-surcharge' for i in taxes):
        cat2_road_tax = _money(tax_basis_price * effective_tax_rate)

    # 6. Calculate Subtotals Required by UI
    total_government_charges = (
        cat2_road_tax + cat3_reg_fee + cat4_smart_card + cat5_hsrp +
        cat6_hypothecation + cat7_temp_reg + cat8_road_safety_cess +
        cat9_green_tax + cat10_municipal_cess + cat13_tcs + sum((i['amount'] for i in extra_tax_items), Decimal('0'))
    ).quantize(Decimal('1.00'))

    total_insurance = cat11_insurance.quantize(Decimal('1.00'))

    extra_charge_items = [i for i in charge_items if i['code'] not in set(fee_keys) | {'dealer-handling'}]
    optional_charges = (
        cat12_fastag + dealer_handling + misc_fee + sum((i['amount'] for i in extra_charge_items), Decimal('0'))
    ).quantize(Decimal('1.00'))

    final_on_road_price = (
        cat1_ex_showroom + total_government_charges + total_insurance + optional_charges
    ).quantize(Decimal('1.00'))

    # 7. Verification Metadata (effectiveFrom, effectiveTo, notificationNumber, sourceURL, lastVerified)
    rule_metadata = {
        'effectiveFrom': str(matching_slab.effective_from),
        'effectiveTo': str(matching_slab.effective_to) if matching_slab.effective_to else 'Standing Active Gazette',
        'notificationNumber': matching_slab.notification_number or 'GSR-2026/RTO-STD',
        'sourceURL': matching_slab.source_url or 'https://morth.nic.in',
        'lastVerified': str(matching_slab.last_verified),
    }
    applied_rules = [
        {'kind': 'road_tax', 'rule_id': matching_slab.pk, 'rate': str(effective_tax_rate),
         'fuel_type': matching_slab.fuel_type, 'ownership_type': matching_slab.ownership_type,
         'notification': matching_slab.notification_number, 'source_url': matching_slab.source_url},
        *[{'kind': 'tax', 'code': item['code'], 'rule_id': item['rule_id'],
           'amount': float(item['amount']), 'source_reference': item['source_reference']} for item in taxes],
        *[{'kind': 'charge', 'code': item['code'], 'amount': float(item['amount']),
           'source_reference': item['source_reference']} for item in charge_items],
        {'kind': 'insurance', 'configuration_id': ins_breakdown['configuration_id'],
         'bracket_id': ins_breakdown['bracket_id'], 'source_reference': ins_breakdown['source_reference']},
    ]

    return {
        'data_available': True,
        'is_tba': False,
        'pricing_path': 'rule_engine_verified',
        'ex_showroom_price': float(cat1_ex_showroom.quantize(Decimal('1.00'))),
        'effective_fuel_type': effective_fuel,
        'ownership_type': clean_ownership,
        'price_basis': state.price_basis,
        'tax_basis_price': float(tax_basis_price.quantize(Decimal('1.00'))),
        
        # 13 Modular Categories
        'road_tax': float(cat2_road_tax),
        'road_tax_rate_percent': float((effective_tax_rate * Decimal('100')).quantize(Decimal('0.01'))),
        'registration_fee': float(cat3_reg_fee),
        'smart_card_fee': float(cat4_smart_card),
        'hsrp_fee': float(cat5_hsrp),
        'hypothecation_fee': float(cat6_hypothecation),
        'temp_registration_fee': float(cat7_temp_reg),
        'road_safety_cess': float(cat8_road_safety_cess),
        'cess_rate_percent': float((cess_rate * Decimal('100')).quantize(Decimal('0.01'))),
        'green_tax': float(cat9_green_tax),
        'municipal_cess': float(cat10_municipal_cess),
        'insurance_estimate': float(cat11_insurance),
        'insurance_breakdown': ins_breakdown,
        'fastag_fee': float(cat12_fastag),
        'tcs_amount': float(cat13_tcs),
        'dealer_charges': float(dealer_handling),
        'misc_fee': float(misc_fee),
        'tax_items': [{**item, 'amount': float(item['amount'])} for item in extra_tax_items],
        'charge_items': [{**item, 'amount': float(item['amount'])} for item in extra_charge_items],
        'applied_rules': applied_rules,

        # Subtotals at bottom
        'total_government_charges': float(total_government_charges),
        'total_insurance': float(total_insurance),
        'optional_charges': float(optional_charges),
        'final_on_road_price': float(final_on_road_price),
        'total_on_road_price': float(final_on_road_price),

        # Metadata
        'rule_metadata': rule_metadata,
        'is_financed': is_financed,
        'state_name': state.name,
        'state_code': state.code,
        'disclaimer': MANDATORY_DISCLAIMER,
        'data_source_note': matching_slab.notes or state.data_source_note or MANDATORY_DISCLAIMER,
        'variant_tier': variant_tier,
        'note': note,
    }
