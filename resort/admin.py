from django.contrib import admin
from django.utils.html import format_html

from .media import has_image, image_url
from .models import ContactRequest, Feature, GalleryImage, Villa, VillaType


def _thumbnail(uploaded, static_path, height):
    """Parapamje e vogël; tregon edhe kur përdoret foto statike ose placeholder."""
    if not has_image(uploaded, static_path):
        return format_html('<span style="color:#999">{}</span>', 'No photo (placeholder shown)')
    origin = 'uploaded' if uploaded else 'project photo'
    return format_html(
        '<img src="{}" alt="" style="height:{}px;max-width:100%;object-fit:cover;border-radius:6px" '
        'title="{}" loading="lazy">',
        image_url(uploaded, static_path), height, origin,
    )


@admin.register(VillaType)
class VillaTypeAdmin(admin.ModelAdmin):
    list_display = ('name', 'slug', 'is_active', 'display_order')
    list_editable = ('is_active', 'display_order')
    list_filter = ('is_active',)
    prepopulated_fields = {'slug': ('name',)}
    search_fields = ('name', 'slug')


@admin.register(Feature)
class FeatureAdmin(admin.ModelAdmin):
    list_display = ('name', 'icon', 'display_order')
    list_editable = ('display_order',)
    search_fields = ('name', 'description')


class GalleryImageInline(admin.TabularInline):
    model = GalleryImage
    extra = 0
    fields = ('preview', 'image', 'caption', 'alt_text', 'category', 'display_order', 'is_published')
    readonly_fields = ('preview',)

    @admin.display(description='Preview')
    def preview(self, obj):
        return _thumbnail(obj.image, obj.static_image, 60)


@admin.register(Villa)
class VillaAdmin(admin.ModelAdmin):
    list_display = ('thumbnail', 'name', 'villa_type', 'rooms', 'area', 'is_published', 'display_order')
    list_display_links = ('thumbnail', 'name')
    list_editable = ('is_published', 'display_order')
    list_filter = ('villa_type', 'is_published')
    prepopulated_fields = {'slug': ('name',)}
    search_fields = ('name', 'slug', 'description')
    filter_horizontal = ('features',)
    inlines = (GalleryImageInline,)
    list_select_related = ('villa_type',)
    readonly_fields = (
        'image_preview', 'static_image',
        'plan_ground_preview', 'static_plan_ground',
        'plan_first_preview', 'static_plan_first',
        'plan_second_preview', 'static_plan_second',
    )
    fieldsets = (
        (None, {'fields': (
            'name', 'slug', 'villa_type', 'description', 'is_published', 'display_order',
        )}),
        ('Specifications', {'fields': ('rooms', 'area', 'bedrooms', 'bathrooms', 'floors', 'plot', 'features')}),
        ('Main photo', {'fields': ('image_preview', 'image', 'static_image')}),
        ('Floor plans', {'fields': (
            'plan_ground_preview', 'plan_ground', 'static_plan_ground',
            'plan_first_preview', 'plan_first', 'static_plan_first',
            'plan_second_preview', 'plan_second', 'static_plan_second',
        )}),
    )

    @admin.display(description='Photo')
    def thumbnail(self, obj):
        return _thumbnail(obj.image, obj.static_image, 48)

    @admin.display(description='Current photo')
    def image_preview(self, obj):
        return _thumbnail(obj.image, obj.static_image, 160)

    @admin.display(description='Current ground floor plan')
    def plan_ground_preview(self, obj):
        return _thumbnail(obj.plan_ground, obj.static_plan_ground, 120)

    @admin.display(description='Current first floor plan')
    def plan_first_preview(self, obj):
        return _thumbnail(obj.plan_first, obj.static_plan_first, 120)

    @admin.display(description='Current second floor plan')
    def plan_second_preview(self, obj):
        return _thumbnail(obj.plan_second, obj.static_plan_second, 120)


@admin.register(GalleryImage)
class GalleryImageAdmin(admin.ModelAdmin):
    list_display = ('thumbnail', 'caption', 'villa', 'category', 'is_published', 'display_order', 'created_at')
    list_display_links = ('thumbnail', 'caption')
    list_editable = ('is_published', 'display_order')
    list_filter = ('category', 'is_published')
    search_fields = ('caption', 'alt_text', 'villa__name')
    list_select_related = ('villa',)
    date_hierarchy = 'created_at'
    readonly_fields = ('preview', 'static_image')
    fields = ('villa', 'preview', 'image', 'static_image', 'caption', 'alt_text', 'category', 'display_order', 'is_published')

    @admin.display(description='Photo')
    def thumbnail(self, obj):
        return _thumbnail(obj.image, obj.static_image, 48)

    @admin.display(description='Current photo')
    def preview(self, obj):
        return _thumbnail(obj.image, obj.static_image, 160)


@admin.register(ContactRequest)
class ContactRequestAdmin(admin.ModelAdmin):
    list_display = ('fullname', 'email', 'phone', 'villa', 'status', 'created_at')
    list_filter = ('status', 'villa', 'created_at')
    search_fields = ('fullname', 'email', 'phone', 'message', 'villa__name')
    list_select_related = ('villa',)
    list_editable = ('status',)
    readonly_fields = ('created_at',)
    date_hierarchy = 'created_at'