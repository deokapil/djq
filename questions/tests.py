"""
Test suite for questions app.

Run with:
    python manage.py test questions
"""
from django.core.exceptions import ValidationError
from django.test import Client, TestCase

from accounts.auth import issue_token_pair
from accounts.models import Role, User
from questions.models import Question, QuestionTag

# ── Model tests ───────────────────────────────────────────────────────────────

class QuestionModelTest(TestCase):
    def setUp(self):
        self.host = User.objects.create_user(username='q_host', role=Role.HOST)

    def test_requires_exactly_one_of_index_or_value(self):
        q = Question(created_by=self.host, body='Q?', options=['A', 'B'])
        with self.assertRaises(ValidationError):
            q.full_clean()

    def test_both_index_and_value_rejected(self):
        q = Question(
            created_by=self.host, body='Q?', options=['A', 'B'],
            correct_index=0, correct_value='A',
        )
        with self.assertRaises(ValidationError):
            q.full_clean()

    def test_correct_index_out_of_range_rejected(self):
        q = Question(created_by=self.host, body='Q?', options=['A', 'B'], correct_index=5)
        with self.assertRaises(ValidationError):
            q.full_clean()

    def test_valid_multiple_choice_question(self):
        q = Question(created_by=self.host, body='Q?', options=['A', 'B'], correct_index=1)
        q.full_clean()  # should not raise

    def test_valid_free_text_question(self):
        q = Question(created_by=self.host, body='Q?', correct_value='answer')
        q.full_clean()  # should not raise


class QuestionTagModelTest(TestCase):
    def test_unique_type_and_name(self):
        QuestionTag.objects.create(tag_type='subject', tag_name='history')
        from django.db import IntegrityError, transaction
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                QuestionTag.objects.create(tag_type='subject', tag_name='history')

    def test_same_name_different_type_allowed(self):
        QuestionTag.objects.create(tag_type='subject', tag_name='history')
        QuestionTag.objects.create(tag_type='difficulty', tag_name='history')  # should not raise


# ── API tests ────────────────────────────────────────────────────────────────

class QuestionsAPITestBase(TestCase):
    def setUp(self):
        self.client = Client()
        self.base = '/api/v1/questions'
        self.host = User.objects.create_user(username='qapi_host', role=Role.HOST)
        self.other_host = User.objects.create_user(username='qapi_other_host', role=Role.HOST)
        self.admin = User.objects.create_user(username='qapi_admin', role=Role.ADMIN)
        self.player = User.objects.create_user(username='qapi_player', role=Role.PLAYER)

    def auth_headers(self, user):
        tokens = issue_token_pair(user.id)
        return {'HTTP_AUTHORIZATION': f'Bearer {tokens["access_token"]}'}

    def post(self, path, data, user=None):
        headers = self.auth_headers(user) if user else {}
        return self.client.post(f'{self.base}{path}', data, content_type='application/json', **headers)

    def get(self, path, user=None):
        headers = self.auth_headers(user) if user else {}
        return self.client.get(f'{self.base}{path}', **headers)

    def patch(self, path, data, user=None):
        headers = self.auth_headers(user) if user else {}
        return self.client.patch(f'{self.base}{path}', data, content_type='application/json', **headers)

    def delete(self, path, user=None):
        headers = self.auth_headers(user) if user else {}
        return self.client.delete(f'{self.base}{path}', **headers)


class QuestionCreateAPITest(QuestionsAPITestBase):
    def test_create_requires_auth(self):
        resp = self.post('/', {'body': 'Q?', 'options': ['A', 'B'], 'correct_index': 0})
        self.assertEqual(resp.status_code, 401)

    def test_create_forbidden_for_player(self):
        resp = self.post(
            '/', {'body': 'Q?', 'options': ['A', 'B'], 'correct_index': 0}, user=self.player,
        )
        self.assertEqual(resp.status_code, 403)

    def test_create_success(self):
        resp = self.post(
            '/', {'body': 'Q?', 'options': ['A', 'B'], 'correct_index': 0}, user=self.host,
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data['created_by_id'], str(self.host.id))

    def test_create_invalid_correct_index_422(self):
        resp = self.post(
            '/', {'body': 'Q?', 'options': ['A', 'B'], 'correct_index': 9}, user=self.host,
        )
        self.assertEqual(resp.status_code, 422)

    def test_create_with_tags(self):
        tag = QuestionTag.objects.create(tag_type='subject', tag_name='history')
        resp = self.post(
            '/',
            {'body': 'Q?', 'correct_value': 'A', 'tag_ids': [tag.id]},
            user=self.host,
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()['tags'][0]['tag_name'], 'history')


class QuestionOwnershipAPITest(QuestionsAPITestBase):
    def setUp(self):
        super().setUp()
        self.question = Question.objects.create(created_by=self.host, body='Q?', correct_value='A')

    def test_owner_can_view(self):
        resp = self.get(f'/{self.question.id}/', user=self.host)
        self.assertEqual(resp.status_code, 200)

    def test_other_host_cannot_view(self):
        resp = self.get(f'/{self.question.id}/', user=self.other_host)
        self.assertEqual(resp.status_code, 403)

    def test_admin_can_view_any_question(self):
        resp = self.get(f'/{self.question.id}/', user=self.admin)
        self.assertEqual(resp.status_code, 200)

    def test_owner_can_update(self):
        resp = self.patch(f'/{self.question.id}/', {'body': 'Updated?'}, user=self.host)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()['body'], 'Updated?')

    def test_other_host_cannot_update(self):
        resp = self.patch(f'/{self.question.id}/', {'body': 'Hacked?'}, user=self.other_host)
        self.assertEqual(resp.status_code, 403)

    def test_admin_can_update_any_question(self):
        resp = self.patch(f'/{self.question.id}/', {'body': 'Admin edit'}, user=self.admin)
        self.assertEqual(resp.status_code, 200)

    def test_owner_can_delete(self):
        resp = self.delete(f'/{self.question.id}/', user=self.host)
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(Question.objects.filter(id=self.question.id).exists())

    def test_other_host_cannot_delete(self):
        resp = self.delete(f'/{self.question.id}/', user=self.other_host)
        self.assertEqual(resp.status_code, 403)


class QuestionListAPITest(QuestionsAPITestBase):
    def setUp(self):
        super().setUp()
        self.own_question = Question.objects.create(created_by=self.host, body='Mine', correct_value='A')
        self.other_question = Question.objects.create(created_by=self.other_host, body='Theirs', correct_value='B')

    def test_host_sees_only_own_questions(self):
        resp = self.get('/', user=self.host)
        self.assertEqual(resp.status_code, 200)
        bodies = [q['body'] for q in resp.json()]
        self.assertIn('Mine', bodies)
        self.assertNotIn('Theirs', bodies)

    def test_admin_sees_all_questions(self):
        resp = self.get('/', user=self.admin)
        bodies = [q['body'] for q in resp.json()]
        self.assertIn('Mine', bodies)
        self.assertIn('Theirs', bodies)

    def test_filter_by_tag(self):
        tag = QuestionTag.objects.create(tag_type='subject', tag_name='history')
        self.own_question.tags.add(tag)
        resp = self.get(f'/?tag_id={tag.id}', user=self.host)
        bodies = [q['body'] for q in resp.json()]
        self.assertEqual(bodies, ['Mine'])


class QuestionTagAPITest(QuestionsAPITestBase):
    def test_list_tags(self):
        QuestionTag.objects.create(tag_type='subject', tag_name='history')
        resp = self.get('/tags/', user=self.host)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(len(resp.json()), 1)

    def test_create_tag_host_allowed(self):
        resp = self.post('/tags/', {'tag_type': 'subject', 'tag_name': 'science'}, user=self.host)
        self.assertEqual(resp.status_code, 200)

    def test_create_tag_player_forbidden(self):
        resp = self.post('/tags/', {'tag_type': 'subject', 'tag_name': 'science'}, user=self.player)
        self.assertEqual(resp.status_code, 403)

    def test_delete_tag_admin_only(self):
        tag = QuestionTag.objects.create(tag_type='subject', tag_name='history')
        resp = self.delete(f'/tags/{tag.id}/', user=self.host)
        self.assertEqual(resp.status_code, 403)
        resp = self.delete(f'/tags/{tag.id}/', user=self.admin)
        self.assertEqual(resp.status_code, 200)
