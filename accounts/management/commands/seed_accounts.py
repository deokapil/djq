"""
Management command: seed_accounts

Creates sample users for development and testing.

Usage:
    python manage.py seed_accounts
    python manage.py seed_accounts --clear   # remove existing seeded accounts first
"""
from django.core.management.base import BaseCommand

from accounts.models import Role, User
from accounts import services


SEED_USERS = [
    # (username, email, password, role, is_guest)
    ('admin_tester', 'admin@djquiz.dev', 'Admin1234!', Role.ADMIN, False),
    ('host_alice',   'alice@djquiz.dev', 'Host1234!',  Role.HOST,  False),
    ('host_bob',     'bob@djquiz.dev',   'Host1234!',  Role.HOST,  False),
    ('player_carol', 'carol@djquiz.dev', 'Play1234!',  Role.PLAYER, False),
    ('player_dave',  'dave@djquiz.dev',  'Play1234!',  Role.PLAYER, False),
]

SEED_GUESTS = 5  # number of ephemeral guest accounts to create


class Command(BaseCommand):
    help = 'Seed the database with sample accounts for development'

    def add_arguments(self, parser):
        parser.add_argument(
            '--clear',
            action='store_true',
            help='Remove existing seeded accounts before re-creating them',
        )

    def handle(self, *args, **options):
        if options['clear']:
            emails = [u[1] for u in SEED_USERS]
            deleted, _ = User.objects.filter(email__in=emails).delete()
            self.stdout.write(f'Cleared {deleted} existing seeded user(s).')
            User.objects.filter(is_guest=True).delete()
            self.stdout.write('Cleared guest accounts.')

        created = 0
        for username, email, password, role, is_guest in SEED_USERS:
            if User.objects.filter(email=email).exists():
                self.stdout.write(f'  skip (exists): {email}')
                continue
            user = User.objects.create_user(
                username=username,
                email=email,
                password=password,
                role=role,
                email_verified=True,
                display_name=username.replace('_', ' ').title(),
            )
            created += 1
            self.stdout.write(self.style.SUCCESS(f'  created [{role}]: {email}'))

        # Create admin superuser
        if not User.objects.filter(username='superadmin').exists():
            User.objects.create_superuser(
                username='superadmin',
                password='SuperAdmin1234!',
                email='superadmin@djquiz.dev',
            )
            created += 1
            self.stdout.write(self.style.SUCCESS('  created [superuser]: superadmin@djquiz.dev'))

        # Create guest accounts
        for _ in range(SEED_GUESTS):
            guest = services.create_guest()
            self.stdout.write(f'  guest: {guest.username}')
            created += 1

        self.stdout.write(self.style.SUCCESS(f'\nDone. Created {created} account(s).'))
        self.stdout.write('\nCredentials for seeded accounts:')
        for username, email, password, role, _ in SEED_USERS:
            self.stdout.write(f'  {role:8} | {email:30} | {password}')
        self.stdout.write(f'  {"admin":8} | {"superadmin@djquiz.dev":30} | SuperAdmin1234!')
