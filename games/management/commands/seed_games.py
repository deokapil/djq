"""
Management command: seed_games

Creates sample games for development and testing.

Usage:
    python manage.py seed_games
    python manage.py seed_games --clear   # remove existing seeded games first
"""
from django.core.management.base import BaseCommand, CommandError

from accounts.models import User
from games.models import Game, GameStatus, Prize, Round, RoundQuestion
from questions.models import Question

SEED_HOST_USERNAME = 'host_alice'
SEED_GAME_TITLES = ['DJQuiz Friday Night Trivia', 'General Knowledge Showdown']


class Command(BaseCommand):
    help = 'Seed the database with sample games for development'

    def add_arguments(self, parser):
        parser.add_argument(
            '--clear',
            action='store_true',
            help='Remove existing seeded games before re-creating them',
        )

    def handle(self, *args, **options):
        if options['clear']:
            deleted, _ = Game.objects.filter(title__in=SEED_GAME_TITLES).delete()
            self.stdout.write(f'Cleared {deleted} existing seeded object(s).')

        try:
            host = User.objects.get(username=SEED_HOST_USERNAME)
        except User.DoesNotExist:
            raise CommandError(
                f"Seed user '{SEED_HOST_USERNAME}' not found — run `seed_accounts` first."
            )

        if Game.objects.filter(title=SEED_GAME_TITLES[0]).exists():
            self.stdout.write('  skip (exists): draft game')
        else:
            draft = Game.objects.create(
                title=SEED_GAME_TITLES[0],
                description='A draft game, not yet published.',
                created_by=host,
            )
            self._add_round(draft, order=0, name='Warm Up', question_count=2)
            self.stdout.write(self.style.SUCCESS(f'  created draft game: {draft.title} (join_code={draft.join_code})'))

        if Game.objects.filter(title=SEED_GAME_TITLES[1]).exists():
            self.stdout.write('  skip (exists): scheduled game')
        else:
            scheduled = Game.objects.create(
                title=SEED_GAME_TITLES[1],
                description='A fully-authored, publish-ready game.',
                created_by=host,
                max_players=200,
            )
            self._add_round(scheduled, order=0, name='Round 1: Geography', question_count=3)
            self._add_round(scheduled, order=1, name='Round 2: Science', question_count=3)
            for rank, (label, value) in enumerate(
                [('1st Place', '₹5000 voucher'), ('2nd Place', '₹2000 voucher'), ('3rd Place', '₹500 voucher')],
                start=1,
            ):
                Prize.objects.create(
                    game=scheduled, rank=rank, label=label, value_display=value,
                    claim_type=Prize.CLAIM_MANUAL,
                )
            self.stdout.write(self.style.SUCCESS(
                f'  created scheduled-ready game: {scheduled.title} (join_code={scheduled.join_code})'
            ))

        self.stdout.write(self.style.SUCCESS('\nDone.'))

    def _add_round(self, game, *, order, name, question_count):
        round_obj = Round.objects.create(
            game=game,
            order=order,
            profile_type='standard',
            name=name,
            question_count=question_count,
            time_per_question_ms=15000,
        )
        for i in range(question_count):
            question = Question.objects.create(
                created_by=game.created_by,
                body=f"Sample question {i + 1} for {name}?",
                options=['Option A', 'Option B', 'Option C', 'Option D'],
                correct_index=0,
            )
            RoundQuestion.objects.create(round=round_obj, question=question, order=i)
        return round_obj
