from django.contrib import admin
from django.urls import reverse
from django.utils.html import format_html
from .models import (State, RoadTaxSlab, TaxRule,
                     ChargeRule, InsuranceConfig, InsuranceBracket)


class RoadTaxSlabInline(admin.StackedInline):
    model = RoadTaxSlab
    extra = 0
    fieldsets = (
        ('Road Tax Rate', {'fields': ('fuel_type', 'ownership_type', 'min_price', 'max_price', 'rate', 'company_surcharge_rate')}),
        ('Legacy Additional Charges (kept for compatibility)', {'fields': ('cess_rate', 'flat_cess', 'green_tax_flat', 'municipal_cess_rate', 'temp_registration_fee')}),
        ('Effective Dates & Source', {'fields': ('effective_from', 'effective_to', 'is_active', 'notification_number', 'source_url', 'last_verified', 'notes')}),
    )


class TaxRuleInline(admin.StackedInline):
    model = TaxRule
    extra = 0
    fieldsets = (
        ('Rule Identity', {'fields': ('name', 'code', 'is_active', 'is_mandatory')}),
        ('Applicability', {'fields': ('fuel_type', 'ownership_type', 'condition_basis', 'min_price', 'max_price')}),
        ('Calculation', {'fields': ('method', 'rate', 'fixed_amount', 'minimum_amount', 'maximum_amount', 'allow_zero')}),
        ('Effective Dates & Source', {'fields': ('effective_from', 'effective_to', 'source_reference', 'notes')}),
    )


class ChargeRuleInline(admin.StackedInline):
    model = ChargeRule
    extra = 0
    fieldsets = (
        ('Charge Identity', {'fields': ('name', 'code', 'is_active', 'is_mandatory', 'is_default_included', 'description')}),
        ('Applicability', {'fields': ('fuel_type', 'ownership_type', 'condition_basis', 'min_price', 'max_price')}),
        ('Calculation', {'fields': ('method', 'amount', 'rate')}),
        ('Effective Dates & Source', {'fields': ('effective_from', 'effective_to', 'source_reference')}),
    )


class InsuranceConfigInline(admin.StackedInline):
    model = InsuranceConfig
    extra = 0
    show_change_link = True
    fields = ('zone', 'idv_percent', 'petrol_od_rate', 'diesel_od_rate', 'cng_od_rate', 'hybrid_od_rate',
              'electric_od_rate', 'cng_tp_kit_3yr', 'insurance_gst_percent', 'is_active', 'effective_from',
              'effective_to', 'source_reference', 'notes')


@admin.register(State)
class StateAdmin(admin.ModelAdmin):
    list_display = ('name', 'code', 'price_basis', 'is_active', 'updated_at')
    list_filter = ('price_basis', 'is_active')
    search_fields = ('name', 'code')
    readonly_fields = ('updated_at', 'global_insurance_rules')
    fieldsets = (
        ('State Settings', {'fields': ('name', 'code', 'price_basis', 'pre_gst_factor', 'is_active', 'updated_at')}),
        ('Configuration Provenance', {'fields': ('tax_configuration_notes', 'source_reference', 'data_source_note')}),
        ('National Insurance Fallback', {'fields': ('global_insurance_rules',)}),
        ('Legacy Fixed Fees (used as fallback)', {'classes': ('collapse',), 'fields': (
            'registration_fee', 'smart_card_fee', 'hsrp_fee', 'hypothecation_fee', 'fastag_fee', 'misc_fee')}),
    )
    inlines = (RoadTaxSlabInline, TaxRuleInline, ChargeRuleInline, InsuranceConfigInline)

    @admin.display(description='Insurance Defaults')
    def global_insurance_rules(self, obj):
        url = reverse('admin:calculator_insuranceconfig_changelist')
        return format_html('<a href="{}">View or edit national insurance rules and TP brackets</a>', url)


class InsuranceBracketInline(admin.TabularInline):
    model = InsuranceBracket
    extra = 0
    fields = ('fuel_type', 'basis', 'label', 'min_capacity', 'max_capacity', 'min_price', 'max_price', 'premium', 'od_rate')


@admin.register(InsuranceConfig)
class InsuranceConfigAdmin(admin.ModelAdmin):
    list_display = ('state', 'zone', 'idv_percent', 'insurance_gst_percent', 'is_active', 'effective_from', 'effective_to')
    list_filter = ('is_active', 'zone', 'state')
    inlines = (InsuranceBracketInline,)


@admin.register(ChargeRule)
class ChargeRuleAdmin(admin.ModelAdmin):
    list_display = ('name', 'code', 'state', 'method', 'amount', 'rate', 'is_active', 'is_default_included')
    list_filter = ('is_active', 'state', 'method', 'is_default_included')
    search_fields = ('name', 'code', 'description')


@admin.register(TaxRule)
class TaxRuleAdmin(admin.ModelAdmin):
    list_display = ('name', 'code', 'state', 'fuel_type', 'ownership_type', 'method', 'min_price', 'max_price', 'is_active')
    list_filter = ('state', 'code', 'fuel_type', 'ownership_type', 'method', 'is_active')
    search_fields = ('name', 'code', 'source_reference')
