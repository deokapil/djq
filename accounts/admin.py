from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from accounts.models import SocialAccount, User, VerificationToken


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    list_display = ('username', 'email', 'phone', 'role', 'is_guest', 'email_verified', 'phone_verified', 'is_active', 'created_at')
    list_filter = ('role', 'is_guest', 'is_active', 'email_verified', 'phone_verified')
    search_fields = ('username', 'email', 'phone', 'display_name')
    ordering = ('-created_at',)
    readonly_fields = ('id', 'created_at', 'updated_at')

    fieldsets = (
        (None, {'fields': ('id', 'username', 'password')}),
        ('Personal', {'fields': ('email', 'phone', 'display_name')}),
        ('Role & Status', {'fields': ('role', 'is_guest', 'is_active', 'is_staff', 'is_superuser')}),
        ('Verification', {'fields': ('email_verified', 'phone_verified')}),
        ('Timestamps', {'fields': ('created_at', 'updated_at')}),
    )
    add_fieldsets = (
        (None, {
            'classes': ('wide',),
            'fields': ('username', 'email', 'password1', 'password2', 'role'),
        }),
    )


@admin.register(SocialAccount)
class SocialAccountAdmin(admin.ModelAdmin):
    list_display = ('user', 'provider', 'provider_id', 'email', 'created_at')
    list_filter = ('provider',)
    search_fields = ('user__username', 'provider_id', 'email')


@admin.register(VerificationToken)
class VerificationTokenAdmin(admin.ModelAdmin):
    list_display = ('purpose', 'phone', 'email', 'is_used', 'expires_at', 'created_at')
    list_filter = ('purpose', 'is_used')
    search_fields = ('phone', 'email', 'token')
    readonly_fields = ('id', 'created_at')
