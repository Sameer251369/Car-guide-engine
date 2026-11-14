from django.contrib import admin
from .models import Brand, Vehicle, VehicleVariant, VehicleImage, Reel

class VehicleVariantInline(admin.TabularInline):
    model = VehicleVariant
    extra = 1

class VehicleImageInline(admin.TabularInline):
    model = VehicleImage
    extra = 4
    fields = ('image_type', 'image_url', 'alt_text', 'is_primary', 'display_order')

@admin.register(Brand)
class BrandAdmin(admin.ModelAdmin):
    list_display = ('name', 'slug', 'created_at')
    prepopulated_fields = {'slug': ('name',)}
    search_fields = ('name',)

@admin.register(Vehicle)
class VehicleAdmin(admin.ModelAdmin):
    list_display = ('name', 'brand', 'body_type', 'fuel_type', 'ex_showroom_price', 'is_featured', 'is_active')
    list_filter = ('brand', 'body_type', 'fuel_type', 'is_featured', 'is_active')
    search_fields = ('name', 'brand__name')
    prepopulated_fields = {'slug': ('brand', 'name')}
    inlines = [VehicleVariantInline, VehicleImageInline]

@admin.register(VehicleVariant)
class VehicleVariantAdmin(admin.ModelAdmin):
    list_display = ('vehicle', 'variant_name', 'ex_showroom_price', 'transmission', 'fuel_type')
    list_filter = ('vehicle__brand', 'transmission')
    search_fields = ('vehicle__name', 'variant_name')


@admin.register(Reel)
class ReelAdmin(admin.ModelAdmin):
    list_display = ('title', 'is_published', 'display_order', 'created_at')
    list_editable = ('is_published', 'display_order')
    search_fields = ('title', 'caption')
