from django.contrib import admin

from questions.models import Question, QuestionTag


@admin.register(QuestionTag)
class QuestionTagAdmin(admin.ModelAdmin):
    list_display = ('tag_type', 'tag_name')
    list_filter = ('tag_type',)
    search_fields = ('tag_type', 'tag_name')


@admin.register(Question)
class QuestionAdmin(admin.ModelAdmin):
    list_display = ('question_text', 'created_by', 'created_at')
    search_fields = ('question_text', 'created_by__username')
    readonly_fields = ('id', 'created_at', 'updated_at')
