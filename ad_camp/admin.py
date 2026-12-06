from django.contrib import admin

from ad_camp.models import AdCampaign, AdCreative, AdImpression, GameAdBreak


@admin.register(AdCampaign)
class AdCampaignAdmin(admin.ModelAdmin):
    list_display = ('name', 'owner_type', 'advertiser_name', 'status', 'starts_at', 'ends_at')
    list_filter = ('owner_type', 'status')
    search_fields = ('name', 'advertiser_name')


@admin.register(AdCreative)
class AdCreativeAdmin(admin.ModelAdmin):
    list_display = ('headline', 'campaign', 'media_type', 'is_active', 'duration_seconds')
    list_filter = ('media_type', 'is_active')


@admin.register(GameAdBreak)
class GameAdBreakAdmin(admin.ModelAdmin):
    list_display = ('game', 'after_round', 'campaign', 'enabled', 'max_ads')
    list_filter = ('enabled',)


@admin.register(AdImpression)
class AdImpressionAdmin(admin.ModelAdmin):
    list_display = ('creative', 'game', 'player', 'shown_at', 'completed', 'clicked')
    list_filter = ('completed', 'clicked')
