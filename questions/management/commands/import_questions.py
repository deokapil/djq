import importlib

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from questions.models import create_multiple_choice_question
from django.contrib.auth import get_user_model

class Command(BaseCommand):
    help = "Import questions from an external question-set module"

    def add_arguments(self, parser):
        parser.add_argument(
            "--source",
            type=str,
            required=True,
            help="Question module, e.g. sherlock_holmes"
        )

    def handle(self, *args, **options):
        source = options["source"]

        try:
            module = importlib.import_module(
                f"question_sets.{source}"
            )
        except ModuleNotFoundError as exc:
            raise CommandError(
                f"Question set '{source}' not found"
            ) from exc

        questions = getattr(module, "questions", None)

        if not questions:
            raise CommandError("No questions found in source module")

        imported = 0
        User = get_user_model()
        admin = User.objects.get(username="kapil@gmail.com")
        with transaction.atomic():
            for item in questions:
                create_multiple_choice_question(
                    question_text=item["question_text"],
                    options=item["options"],
                    allow_multiple=False,
                    points=10,
                    created_by=admin,
                )
                imported += 1

        self.stdout.write(
            self.style.SUCCESS(
                f"Successfully imported {imported} questions "
                f"from {source}"
            )
        )