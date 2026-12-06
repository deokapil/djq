from django.contrib import admin

from games.models import Game, GamePlayer, GameSession, Prize, Round, RoundQuestion


class RoundInline(admin.TabularInline):
    model = Round
    extra = 0
    fields = ('order', 'name', 'profile_type', 'question_count', 'time_per_question_ms', 'mid_leaderboard')


class PrizeInline(admin.TabularInline):
    model = Prize
    extra = 0
    fields = ('rank', 'label', 'value_display', 'claim_type', 'claim_url')


class RoundQuestionInline(admin.TabularInline):
    model = RoundQuestion
    extra = 0
    fields = ('order', 'question')
    autocomplete_fields = ('question',)


@admin.register(Game)
class GameAdmin(admin.ModelAdmin):
    list_display = ('title', 'status', 'created_by', 'join_code', 'max_players', 'scheduled_at', 'created_at')
    list_filter = ('status',)
    search_fields = ('title', 'join_code', 'created_by__username')
    ordering = ('-created_at',)
    readonly_fields = ('id', 'join_code', 'created_at', 'updated_at')
    inlines = [RoundInline, PrizeInline]


@admin.register(Round)
class RoundAdmin(admin.ModelAdmin):
    list_display = ('game', 'order', 'name', 'profile_type', 'question_count', 'time_per_question_ms')
    list_filter = ('profile_type', 'mid_leaderboard')
    search_fields = ('game__title', 'name')
    inlines = [RoundQuestionInline]


@admin.register(Prize)
class PrizeAdmin(admin.ModelAdmin):
    list_display = ('game', 'rank', 'label', 'value_display', 'claim_type')
    list_filter = ('claim_type',)
    search_fields = ('game__title', 'label')
    exclude = ('claim_code',)


@admin.register(GameSession)
class GameSessionAdmin(admin.ModelAdmin):
    list_display = ('game', 'player_count', 'peak_player_count', 'completed_at')
    readonly_fields = ('id', 'created_at', 'updated_at')


@admin.register(GamePlayer)
class GamePlayerAdmin(admin.ModelAdmin):
    list_display = ('game', 'user', 'joined_at')
    search_fields = ('game__title', 'user__username')
