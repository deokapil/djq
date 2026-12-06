"""
Management command: export_openapi

Writes the current django-ninja OpenAPI schema to openapi.json at the repo
root, so the API contract is committed and reviewable in diffs.

Usage:
    python manage.py export_openapi
    python manage.py export_openapi --output path/to/file.json
"""
import json

from django.conf import settings
from django.core.management.base import BaseCommand

from djquiz.api import api


class Command(BaseCommand):
    help = 'Export the OpenAPI schema to a JSON file'

    def add_arguments(self, parser):
        parser.add_argument(
            '--output',
            default=str(settings.BASE_DIR / 'openapi.json'),
            help='Output file path (default: openapi.json at repo root)',
        )

    def handle(self, *args, **options):
        schema = api.get_openapi_schema()
        output_path = options['output']
        with open(output_path, 'w') as f:
            json.dump(dict(schema), f, indent=2, sort_keys=True)
            f.write('\n')
        self.stdout.write(self.style.SUCCESS(f'Wrote OpenAPI schema to {output_path}'))
