"""
Test suite for games app.

Run with:
    python manage.py test games
    python manage.py test games --verbosity=2
"""
import json
from unittest.mock import MagicMock, patch

from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.test import Client, TestCase
from django.utils import timezone

from accounts.auth import issue_token_pair
from accounts.models import Role, User
from games import services
from games.models import Game, GamePlayer, GameSession, GameStatus, Prize, Round, RoundQuestion
from questions.models import Question

# ── Model tests ───────────────────────────────────────────────────────────────

class GameModelTest(TestCase):
    def setUp(self):
        self.host = User.objects.create_user(username='host1', role=Role.HOST)

    def test_join_code_generated_on_save(self):
        game = Game.objects.create(title='Test Game', created_by=self.host)
        self.assertEqual(len(game.join_code), 8)

    def test_join_code_unique(self):
        g1 = Game.objects.create(title='G1', created_by=self.host)
        g2 = Game.objects.create(title='G2', created_by=self.host)
        self.assertNotEqual(g1.join_code, g2.join_code)

    def test_redis_channel_is_derived_not_stored(self):
        game = Game.objects.create(title='G', created_by=self.host)
        self.assertEqual(game.redis_channel, f"game:{game.id}:state")
        self.assertEqual(game.definition_key, f"game:{game.id}:definition")
        self.assertEqual(game.control_channel, f"game:{game.id}:control")

    def test_can_join_scheduled(self):
        game = Game.objects.create(title='G', created_by=self.host, status=GameStatus.SCHEDULED)
        self.assertTrue(game.can_join(late_join_window_seconds=60))

    def test_can_join_live_within_window(self):
        game = Game.objects.create(
            title='G', created_by=self.host, status=GameStatus.LIVE, started_at=timezone.now()
        )
        self.assertTrue(game.can_join(late_join_window_seconds=60))

    def test_cannot_join_live_after_window(self):
        started = timezone.now() - timezone.timedelta(seconds=120)
        game = Game.objects.create(
            title='G', created_by=self.host, status=GameStatus.LIVE, started_at=started
        )
        self.assertFalse(game.can_join(late_join_window_seconds=60))

    def test_cannot_join_draft(self):
        game = Game.objects.create(title='G', created_by=self.host, status=GameStatus.DRAFT)
        self.assertFalse(game.can_join(late_join_window_seconds=60))


class RoundModelTest(TestCase):
    def setUp(self):
        self.host = User.objects.create_user(username='host2', role=Role.HOST)
        self.game = Game.objects.create(title='G', created_by=self.host)

    def test_time_per_question_too_low_rejected(self):
        round_obj = Round(
            game=self.game, order=0, profile_type='standard', name='R1',
            question_count=1, time_per_question_ms=1000,
        )
        with self.assertRaises(ValidationError):
            round_obj.full_clean()

    def test_time_per_question_too_high_rejected(self):
        round_obj = Round(
            game=self.game, order=0, profile_type='standard', name='R1',
            question_count=1, time_per_question_ms=999999,
        )
        with self.assertRaises(ValidationError):
            round_obj.full_clean()

    def test_time_per_question_in_range_ok(self):
        round_obj = Round(
            game=self.game, order=0, profile_type='standard', name='R1',
            question_count=1, time_per_question_ms=15000,
        )
        round_obj.full_clean()  # should not raise

    def test_duplicate_order_rejected_by_db(self):
        Round.objects.create(
            game=self.game, order=0, profile_type='standard', name='R1',
            question_count=1, time_per_question_ms=15000,
        )
        from django.db import IntegrityError, transaction
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Round.objects.create(
                    game=self.game, order=0, profile_type='standard', name='R2',
                    question_count=1, time_per_question_ms=15000,
                )


class RoundQuestionModelTest(TestCase):
    def setUp(self):
        self.host = User.objects.create_user(username='host3', role=Role.HOST)
        self.game = Game.objects.create(title='G', created_by=self.host)
        self.round = Round.objects.create(
            game=self.game, order=0, profile_type='standard', name='R1',
            question_count=1, time_per_question_ms=15000,
        )
        self.question = Question.objects.create(
            created_by=self.host, body='Q?', options=['A', 'B'], correct_index=0,
        )

    def test_same_question_can_link_into_multiple_rounds(self):
        other_round = Round.objects.create(
            game=self.game, order=1, profile_type='standard', name='R2',
            question_count=1, time_per_question_ms=15000,
        )
        RoundQuestion.objects.create(round=self.round, question=self.question, order=0)
        RoundQuestion.objects.create(round=other_round, question=self.question, order=0)
        self.assertEqual(self.question.round_links.count(), 2)

    def test_duplicate_order_in_round_rejected_by_db(self):
        RoundQuestion.objects.create(round=self.round, question=self.question, order=0)
        other_question = Question.objects.create(created_by=self.host, body='Q2?', correct_value='x')
        from django.db import IntegrityError, transaction
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                RoundQuestion.objects.create(round=self.round, question=other_question, order=0)

    def test_same_question_twice_in_one_round_rejected_by_db(self):
        RoundQuestion.objects.create(round=self.round, question=self.question, order=0)
        from django.db import IntegrityError, transaction
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                RoundQuestion.objects.create(round=self.round, question=self.question, order=1)


class PrizeModelTest(TestCase):
    def setUp(self):
        host = User.objects.create_user(username='host4', role=Role.HOST)
        self.game = Game.objects.create(title='G', created_by=host)

    def test_url_claim_requires_claim_url(self):
        prize = Prize(game=self.game, rank=1, label='1st', value_display='$100', claim_type=Prize.CLAIM_URL)
        with self.assertRaises(ValidationError):
            prize.full_clean()

    def test_code_claim_requires_claim_code(self):
        prize = Prize(game=self.game, rank=1, label='1st', value_display='$100', claim_type=Prize.CLAIM_CODE)
        with self.assertRaises(ValidationError):
            prize.full_clean()

    def test_manual_claim_needs_nothing_extra(self):
        prize = Prize(game=self.game, rank=1, label='1st', value_display='$100', claim_type=Prize.CLAIM_MANUAL)
        prize.full_clean()  # should not raise

    def test_claim_code_encrypted_at_rest(self):
        prize = Prize.objects.create(
            game=self.game, rank=1, label='1st', value_display='$100',
            claim_type=Prize.CLAIM_CODE, claim_code='SECRET123',
        )
        self.assertEqual(prize.claim_code, 'SECRET123')  # decrypts transparently via ORM

        from django.db import connection
        with connection.cursor() as cursor:
            # id.hex (no dashes) matches both Postgres' native uuid column and
            # SQLite's dashless char(32) storage.
            cursor.execute("SELECT claim_code FROM game_prizes WHERE id = %s", [prize.id.hex])
            raw_value = cursor.fetchone()[0]
        self.assertNotEqual(raw_value, 'SECRET123')


# ── Service tests ────────────────────────────────────────────────────────────

class ValidateGameStartableTest(TestCase):
    def setUp(self):
        self.host = User.objects.create_user(username='host5', role=Role.HOST)
        self.game = Game.objects.create(title='G', created_by=self.host)

    def test_no_rounds_raises(self):
        with self.assertRaises(services.ConflictError):
            services.validate_game_startable(self.game)

    def test_round_with_zero_questions_raises(self):
        Round.objects.create(
            game=self.game, order=0, profile_type='standard', name='R1',
            question_count=2, time_per_question_ms=15000,
        )
        with self.assertRaises(services.ConflictError):
            services.validate_game_startable(self.game)

    def test_question_count_mismatch_raises(self):
        round_obj = Round.objects.create(
            game=self.game, order=0, profile_type='standard', name='R1',
            question_count=2, time_per_question_ms=15000,
        )
        question = Question.objects.create(created_by=self.host, body='Q1', options=['A', 'B'], correct_index=0)
        RoundQuestion.objects.create(round=round_obj, question=question, order=0)
        with self.assertRaises(services.ConflictError):
            services.validate_game_startable(self.game)

    def test_matching_counts_pass(self):
        round_obj = Round.objects.create(
            game=self.game, order=0, profile_type='standard', name='R1',
            question_count=1, time_per_question_ms=15000,
        )
        question = Question.objects.create(created_by=self.host, body='Q1', options=['A', 'B'], correct_index=0)
        RoundQuestion.objects.create(round=round_obj, question=question, order=0)
        services.validate_game_startable(self.game)  # should not raise


class PrizeRankValidationTest(TestCase):
    def setUp(self):
        host = User.objects.create_user(username='host6', role=Role.HOST)
        self.game = Game.objects.create(title='G', created_by=host)

    def test_first_prize_rank_one_ok(self):
        services.validate_prize_ranks(self.game, extra_rank=1)  # should not raise

    def test_first_prize_rank_two_rejected(self):
        with self.assertRaises(ValueError):
            services.validate_prize_ranks(self.game, extra_rank=2)

    def test_gap_rejected(self):
        Prize.objects.create(game=self.game, rank=1, label='1st', value_display='x', claim_type=Prize.CLAIM_MANUAL)
        with self.assertRaises(ValueError):
            services.validate_prize_ranks(self.game, extra_rank=3)

    def test_contiguous_ok(self):
        Prize.objects.create(game=self.game, rank=1, label='1st', value_display='x', claim_type=Prize.CLAIM_MANUAL)
        services.validate_prize_ranks(self.game, extra_rank=2)  # should not raise

    def test_recompact_after_delete(self):
        p1 = Prize.objects.create(game=self.game, rank=1, label='1st', value_display='x', claim_type=Prize.CLAIM_MANUAL)
        p2 = Prize.objects.create(game=self.game, rank=2, label='2nd', value_display='y', claim_type=Prize.CLAIM_MANUAL)
        p3 = Prize.objects.create(game=self.game, rank=3, label='3rd', value_display='z', claim_type=Prize.CLAIM_MANUAL)
        p1.delete()
        services.recompact_prize_ranks(self.game)
        ranks = sorted(self.game.prizes.values_list('rank', flat=True))
        self.assertEqual(ranks, [1, 2])


class JoinGameServiceTest(TestCase):
    def setUp(self):
        self.host = User.objects.create_user(username='host7', role=Role.HOST)
        self.player = User.objects.create_user(username='player7', role=Role.PLAYER)
        self.game = Game.objects.create(title='G', created_by=self.host, status=GameStatus.SCHEDULED)

    def test_join_success(self):
        player_obj = services.join_game(self.player, self.game.join_code)
        self.assertEqual(player_obj.user, self.player)

    def test_invalid_join_code_raises(self):
        with self.assertRaises(ValueError):
            services.join_game(self.player, 'NOTAREAL')

    def test_join_draft_game_raises_conflict(self):
        self.game.status = GameStatus.DRAFT
        self.game.save()
        with self.assertRaises(services.ConflictError):
            services.join_game(self.player, self.game.join_code)

    def test_double_join_raises_conflict(self):
        services.join_game(self.player, self.game.join_code)
        with self.assertRaises(services.ConflictError):
            services.join_game(self.player, self.game.join_code)


class RedisPublishTest(TestCase):
    def setUp(self):
        host = User.objects.create_user(username='host8', role=Role.HOST)
        self.game = Game.objects.create(title='G', created_by=host, status=GameStatus.SCHEDULED)
        self.round = Round.objects.create(
            game=self.game, order=0, profile_type='standard', name='R1',
            question_count=1, time_per_question_ms=15000,
        )
        question = Question.objects.create(created_by=host, body='Q1', options=['A', 'B'], correct_index=0)
        RoundQuestion.objects.create(round=self.round, question=question, order=0)
        Prize.objects.create(
            game=self.game, rank=1, label='1st', value_display='$100',
            claim_type=Prize.CLAIM_CODE, claim_code='SECRET',
        )

    def test_build_game_definition_shape(self):
        definition = services.build_game_definition(self.game)
        self.assertEqual(definition['game_id'], str(self.game.id))
        self.assertEqual(len(definition['rounds']), 1)
        self.assertEqual(definition['rounds'][0]['questions'][0]['correct_index'], 0)
        self.assertEqual(len(definition['prizes']), 1)
        # claim_code must never leave Django in the Redis payload
        self.assertNotIn('claim_code', definition['prizes'][0])

    @patch('games.services.get_redis')
    def test_publish_writes_definition_and_control_only(self, mock_get_redis):
        mock_client = MagicMock()
        mock_get_redis.return_value = mock_client

        result = services.publish_game_definition(self.game)

        self.assertTrue(result)
        set_args = mock_client.set.call_args
        self.assertEqual(set_args[0][0], f"game:{self.game.id}:definition")
        self.assertEqual(set_args[1]['ex'], 172800)
        payload = json.loads(set_args[0][1])
        self.assertEqual(payload['game_id'], str(self.game.id))

        publish_args = mock_client.publish.call_args
        self.assertEqual(publish_args[0][0], f"game:{self.game.id}:control")
        self.assertEqual(json.loads(publish_args[0][1]), {"type": "GAME_READY"})

        # Django must never write the Rust-owned state channel
        for call in mock_client.method_calls:
            self.assertNotIn(f"game:{self.game.id}:state", [str(a) for a in call.args])

    @patch('games.services.get_redis')
    def test_publish_failure_does_not_raise(self, mock_get_redis):
        mock_client = MagicMock()
        mock_client.set.side_effect = Exception("connection refused")
        mock_get_redis.return_value = mock_client

        result = services.publish_game_definition(self.game)
        self.assertFalse(result)  # caller (the /start/ endpoint) still returns 200

    @patch('games.services.get_redis')
    def test_publish_no_redis_configured(self, mock_get_redis):
        mock_get_redis.return_value = None
        result = services.publish_game_definition(self.game)
        self.assertFalse(result)


# ── API tests ────────────────────────────────────────────────────────────────

class GamesAPITestBase(TestCase):
    def setUp(self):
        cache.clear()
        self.client = Client()
        self.base = '/api/v1/games'
        self.host = User.objects.create_user(username='api_host', role=Role.HOST)
        self.other_host = User.objects.create_user(username='api_other_host', role=Role.HOST)
        self.admin = User.objects.create_user(username='api_admin', role=Role.ADMIN)
        self.player = User.objects.create_user(username='api_player', role=Role.PLAYER)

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


class GameCreateAPITest(GamesAPITestBase):
    def test_create_requires_auth(self):
        resp = self.post('/', {'title': 'X'})
        self.assertEqual(resp.status_code, 401)

    def test_create_success(self):
        resp = self.post('/', {'title': 'My Game'}, user=self.host)
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data['status'], 'draft')
        self.assertEqual(len(data['join_code']), 8)

    def test_get_nonexistent_game_404(self):
        resp = self.get('/00000000-0000-0000-0000-000000000000/', user=self.host)
        self.assertEqual(resp.status_code, 404)

    def test_get_others_game_403(self):
        game = Game.objects.create(title='G', created_by=self.host)
        resp = self.get(f'/{game.id}/', user=self.other_host)
        self.assertEqual(resp.status_code, 403)

    def test_admin_can_view_any_game(self):
        game = Game.objects.create(title='G', created_by=self.host)
        resp = self.get(f'/{game.id}/', user=self.admin)
        self.assertEqual(resp.status_code, 200)

    def test_update_draft_game(self):
        game = Game.objects.create(title='G', created_by=self.host)
        resp = self.patch(f'/{game.id}/', {'title': 'Updated'}, user=self.host)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()['title'], 'Updated')

    def test_update_non_draft_game_conflict(self):
        game = Game.objects.create(title='G', created_by=self.host, status=GameStatus.LIVE)
        resp = self.patch(f'/{game.id}/', {'title': 'Updated'}, user=self.host)
        self.assertEqual(resp.status_code, 409)


class GameLifecycleAPITest(GamesAPITestBase):
    def _make_startable_game(self):
        game = Game.objects.create(title='G', created_by=self.host)
        round_obj = Round.objects.create(
            game=game, order=0, profile_type='standard', name='R1',
            question_count=1, time_per_question_ms=15000,
        )
        question = Question.objects.create(created_by=self.host, body='Q1', options=['A', 'B'], correct_index=0)
        RoundQuestion.objects.create(round=round_obj, question=question, order=0)
        return game

    def test_publish_without_rounds_conflict(self):
        game = Game.objects.create(title='G', created_by=self.host)
        resp = self.post(f'/{game.id}/publish/', {}, user=self.host)
        self.assertEqual(resp.status_code, 409)

    def test_publish_success(self):
        game = self._make_startable_game()
        resp = self.post(f'/{game.id}/publish/', {}, user=self.host)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()['status'], 'scheduled')

    @patch('games.services.get_redis')
    def test_start_success_writes_redis(self, mock_get_redis):
        mock_client = MagicMock()
        mock_get_redis.return_value = mock_client

        game = self._make_startable_game()
        self.post(f'/{game.id}/publish/', {}, user=self.host)
        resp = self.post(f'/{game.id}/start/', {}, user=self.host)

        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()['status'], 'live')
        mock_client.set.assert_called_once()
        mock_client.publish.assert_called_once()
        self.assertTrue(GameSession.objects.filter(game=game).exists())

    @patch('games.services.get_redis')
    def test_start_still_returns_200_when_redis_down(self, mock_get_redis):
        mock_get_redis.return_value = None

        game = self._make_startable_game()
        self.post(f'/{game.id}/publish/', {}, user=self.host)
        resp = self.post(f'/{game.id}/start/', {}, user=self.host)
        self.assertEqual(resp.status_code, 200)

    def test_start_draft_game_conflict(self):
        game = self._make_startable_game()
        resp = self.post(f'/{game.id}/start/', {}, user=self.host)
        self.assertEqual(resp.status_code, 409)

    def test_end_live_game(self):
        game = Game.objects.create(title='G', created_by=self.host, status=GameStatus.LIVE, started_at=timezone.now())
        resp = self.post(f'/{game.id}/end/', {}, user=self.host)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()['status'], 'ended')

    def test_end_draft_game_conflict(self):
        game = Game.objects.create(title='G', created_by=self.host)
        resp = self.post(f'/{game.id}/end/', {}, user=self.host)
        self.assertEqual(resp.status_code, 409)


class JoinAPITest(GamesAPITestBase):
    def setUp(self):
        super().setUp()
        self.game = Game.objects.create(title='G', created_by=self.host, status=GameStatus.SCHEDULED)

    def test_join_success(self):
        resp = self.post('/join/', {'join_code': self.game.join_code}, user=self.player)
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(GamePlayer.objects.filter(game=self.game, user=self.player).exists())

    def test_join_invalid_code_400(self):
        resp = self.post('/join/', {'join_code': 'BADCODE1'}, user=self.player)
        self.assertEqual(resp.status_code, 400)

    def test_join_twice_conflict(self):
        self.post('/join/', {'join_code': self.game.join_code}, user=self.player)
        resp = self.post('/join/', {'join_code': self.game.join_code}, user=self.player)
        self.assertEqual(resp.status_code, 409)

    def test_join_draft_game_conflict(self):
        self.game.status = GameStatus.DRAFT
        self.game.save()
        resp = self.post('/join/', {'join_code': self.game.join_code}, user=self.player)
        self.assertEqual(resp.status_code, 409)

    def test_list_players_host_only(self):
        self.post('/join/', {'join_code': self.game.join_code}, user=self.player)
        resp = self.get(f'/{self.game.id}/players/', user=self.host)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(len(resp.json()), 1)

    def test_list_players_forbidden_for_non_owner(self):
        resp = self.get(f'/{self.game.id}/players/', user=self.other_host)
        self.assertEqual(resp.status_code, 403)

    def test_join_rate_limited(self):
        # 10/min allowed; the 11th request from the same client should 429.
        players = [User.objects.create_user(username=f'ratelimit{i}', role=Role.PLAYER) for i in range(11)]
        statuses = []
        for p in players:
            resp = self.post('/join/', {'join_code': 'NOPE0000'}, user=p)
            statuses.append(resp.status_code)
        self.assertIn(429, statuses)


class SessionLeaderboardAPITest(GamesAPITestBase):
    def setUp(self):
        super().setUp()
        self.game = Game.objects.create(title='G', created_by=self.host, status=GameStatus.LIVE, started_at=timezone.now())
        self.session = GameSession.objects.create(game=self.game, player_count=3, peak_player_count=5)

    def test_get_session(self):
        resp = self.get(f'/{self.game.id}/session/', user=self.host)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()['player_count'], 3)

    def test_leaderboard_before_ended_conflict(self):
        resp = self.get(f'/{self.game.id}/leaderboard/', user=self.host)
        self.assertEqual(resp.status_code, 409)

    def test_leaderboard_after_ended(self):
        self.game.status = GameStatus.ENDED
        self.game.save()
        self.session.final_leaderboard = [{'user': 'p1', 'score': 10}]
        self.session.save()
        resp = self.get(f'/{self.game.id}/leaderboard/', user=self.host)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()['final_leaderboard'][0]['score'], 10)


class RoundQuestionPrizeAPITest(GamesAPITestBase):
    def setUp(self):
        super().setUp()
        self.game = Game.objects.create(title='G', created_by=self.host)

    def test_create_round(self):
        resp = self.post(
            f'/{self.game.id}/rounds/',
            {'order': 0, 'profile_type': 'standard', 'name': 'R1', 'question_count': 1, 'time_per_question_ms': 15000},
            user=self.host,
        )
        self.assertEqual(resp.status_code, 200)

    def test_create_round_invalid_time_422(self):
        resp = self.post(
            f'/{self.game.id}/rounds/',
            {'order': 0, 'profile_type': 'standard', 'name': 'R1', 'question_count': 1, 'time_per_question_ms': 999},
            user=self.host,
        )
        self.assertEqual(resp.status_code, 422)

    def test_create_round_forbidden_for_non_owner(self):
        resp = self.post(
            f'/{self.game.id}/rounds/',
            {'order': 0, 'profile_type': 'standard', 'name': 'R1', 'question_count': 1, 'time_per_question_ms': 15000},
            user=self.other_host,
        )
        self.assertEqual(resp.status_code, 403)

    def test_add_question_to_round(self):
        round_obj = Round.objects.create(
            game=self.game, order=0, profile_type='standard', name='R1',
            question_count=1, time_per_question_ms=15000,
        )
        question = Question.objects.create(created_by=self.host, body='Q?', options=['A', 'B'], correct_index=0)
        resp = self.post(
            f'/{self.game.id}/rounds/{round_obj.id}/questions/',
            {'question_id': str(question.id), 'order': 0},
            user=self.host,
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()['question']['id'], str(question.id))

    def test_add_another_hosts_question_forbidden(self):
        round_obj = Round.objects.create(
            game=self.game, order=0, profile_type='standard', name='R1',
            question_count=1, time_per_question_ms=15000,
        )
        question = Question.objects.create(created_by=self.other_host, body='Q?', correct_value='A')
        resp = self.post(
            f'/{self.game.id}/rounds/{round_obj.id}/questions/',
            {'question_id': str(question.id), 'order': 0},
            user=self.host,
        )
        self.assertEqual(resp.status_code, 403)

    def test_add_question_duplicate_order_rejected(self):
        round_obj = Round.objects.create(
            game=self.game, order=0, profile_type='standard', name='R1',
            question_count=2, time_per_question_ms=15000,
        )
        q1 = Question.objects.create(created_by=self.host, body='Q1', correct_value='A')
        q2 = Question.objects.create(created_by=self.host, body='Q2', correct_value='B')
        self.post(f'/{self.game.id}/rounds/{round_obj.id}/questions/', {'question_id': str(q1.id), 'order': 0}, user=self.host)
        resp = self.post(f'/{self.game.id}/rounds/{round_obj.id}/questions/', {'question_id': str(q2.id), 'order': 0}, user=self.host)
        # UniqueConstraint is caught by full_clean()'s validate_unique before the DB write,
        # so this surfaces as a validation error rather than an IntegrityError.
        self.assertEqual(resp.status_code, 422)

    def test_same_question_reused_across_rounds(self):
        round1 = Round.objects.create(
            game=self.game, order=0, profile_type='standard', name='R1',
            question_count=1, time_per_question_ms=15000,
        )
        round2 = Round.objects.create(
            game=self.game, order=1, profile_type='standard', name='R2',
            question_count=1, time_per_question_ms=15000,
        )
        question = Question.objects.create(created_by=self.host, body='Q?', correct_value='A')
        resp1 = self.post(f'/{self.game.id}/rounds/{round1.id}/questions/', {'question_id': str(question.id), 'order': 0}, user=self.host)
        resp2 = self.post(f'/{self.game.id}/rounds/{round2.id}/questions/', {'question_id': str(question.id), 'order': 0}, user=self.host)
        self.assertEqual(resp1.status_code, 200)
        self.assertEqual(resp2.status_code, 200)

    def test_remove_round_question(self):
        round_obj = Round.objects.create(
            game=self.game, order=0, profile_type='standard', name='R1',
            question_count=1, time_per_question_ms=15000,
        )
        question = Question.objects.create(created_by=self.host, body='Q?', correct_value='A')
        link = RoundQuestion.objects.create(round=round_obj, question=question, order=0)
        resp = self.delete(f'/{self.game.id}/rounds/{round_obj.id}/questions/{link.id}/', user=self.host)
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(RoundQuestion.objects.filter(id=link.id).exists())

    def test_reorder_round_questions(self):
        round_obj = Round.objects.create(
            game=self.game, order=0, profile_type='standard', name='R1',
            question_count=2, time_per_question_ms=15000,
        )
        q1 = Question.objects.create(created_by=self.host, body='Q1', correct_value='A')
        q2 = Question.objects.create(created_by=self.host, body='Q2', correct_value='B')
        link1 = RoundQuestion.objects.create(round=round_obj, question=q1, order=0)
        link2 = RoundQuestion.objects.create(round=round_obj, question=q2, order=1)
        resp = self.post(
            f'/{self.game.id}/rounds/{round_obj.id}/questions/reorder/',
            {'ordered_ids': [str(link2.id), str(link1.id)]},
            user=self.host,
        )
        self.assertEqual(resp.status_code, 200)
        link1.refresh_from_db()
        link2.refresh_from_db()
        self.assertEqual(link2.order, 0)
        self.assertEqual(link1.order, 1)

    def test_reorder_rounds(self):
        r0 = Round.objects.create(game=self.game, order=0, profile_type='s', name='R1', question_count=1, time_per_question_ms=15000)
        r1 = Round.objects.create(game=self.game, order=1, profile_type='s', name='R2', question_count=1, time_per_question_ms=15000)
        resp = self.post(f'/{self.game.id}/rounds/reorder/', {'ordered_ids': [str(r1.id), str(r0.id)]}, user=self.host)
        self.assertEqual(resp.status_code, 200)
        r0.refresh_from_db()
        r1.refresh_from_db()
        self.assertEqual(r1.order, 0)
        self.assertEqual(r0.order, 1)

    def test_create_prize_rank_one(self):
        resp = self.post(
            f'/{self.game.id}/prizes/',
            {'rank': 1, 'label': '1st', 'value_display': '$100', 'claim_type': 'manual'},
            user=self.host,
        )
        self.assertEqual(resp.status_code, 200)

    def test_create_prize_non_contiguous_rank_400(self):
        resp = self.post(
            f'/{self.game.id}/prizes/',
            {'rank': 2, 'label': '2nd', 'value_display': '$50', 'claim_type': 'manual'},
            user=self.host,
        )
        self.assertEqual(resp.status_code, 400)

    def test_create_prize_url_claim_without_url_422(self):
        resp = self.post(
            f'/{self.game.id}/prizes/',
            {'rank': 1, 'label': '1st', 'value_display': '$100', 'claim_type': 'url'},
            user=self.host,
        )
        self.assertEqual(resp.status_code, 422)

    def test_delete_prize_recompacts_ranks(self):
        Prize.objects.create(game=self.game, rank=1, label='1st', value_display='a', claim_type=Prize.CLAIM_MANUAL)
        p2 = Prize.objects.create(game=self.game, rank=2, label='2nd', value_display='b', claim_type=Prize.CLAIM_MANUAL)
        Prize.objects.create(game=self.game, rank=3, label='3rd', value_display='c', claim_type=Prize.CLAIM_MANUAL)
        resp = self.delete(f'/{self.game.id}/prizes/{p2.id}/', user=self.host)
        self.assertEqual(resp.status_code, 200)
        ranks = sorted(self.game.prizes.values_list('rank', flat=True))
        self.assertEqual(ranks, [1, 2])


# ── Internal callback (HMAC) tests ──────────────────────────────────────────

class InternalCallbackAPITest(TestCase):
    def setUp(self):
        from django.test import override_settings
        self.client = Client()
        host = User.objects.create_user(username='host_internal', role=Role.HOST)
        self.game = Game.objects.create(title='G', created_by=host, status=GameStatus.LIVE, started_at=timezone.now())
        self.url = f'/api/v1/internal/games/{self.game.id}/session-ended/'
        self.body = json.dumps({'player_count': 4, 'peak_player_count': 6, 'final_leaderboard': [{'user': 'p1', 'score': 10}]})

    def _sign(self, secret, body):
        import hashlib
        import hmac
        return hmac.new(secret.encode(), body.encode(), hashlib.sha256).hexdigest()

    def test_valid_signature_accepted(self):
        from django.test import override_settings
        with override_settings(RUST_ENGINE_SECRET='testsecret'):
            sig = self._sign('testsecret', self.body)
            resp = self.client.post(self.url, data=self.body, content_type='application/json', HTTP_X_ENGINE_SIGNATURE=sig)
            self.assertEqual(resp.status_code, 200)
            self.game.refresh_from_db()
            self.assertEqual(self.game.status, GameStatus.ENDED)

    def test_missing_signature_401(self):
        from django.test import override_settings
        with override_settings(RUST_ENGINE_SECRET='testsecret'):
            resp = self.client.post(self.url, data=self.body, content_type='application/json')
            self.assertEqual(resp.status_code, 401)

    def test_tampered_body_401(self):
        from django.test import override_settings
        with override_settings(RUST_ENGINE_SECRET='testsecret'):
            sig = self._sign('testsecret', self.body)
            tampered = json.dumps({'player_count': 999, 'peak_player_count': 999, 'final_leaderboard': []})
            resp = self.client.post(self.url, data=tampered, content_type='application/json', HTTP_X_ENGINE_SIGNATURE=sig)
            self.assertEqual(resp.status_code, 401)

    def test_unconfigured_secret_503(self):
        from django.test import override_settings
        with override_settings(RUST_ENGINE_SECRET=''):
            resp = self.client.post(self.url, data=self.body, content_type='application/json', HTTP_X_ENGINE_SIGNATURE='whatever')
            self.assertEqual(resp.status_code, 503)


# ── Media upload tests ───────────────────────────────────────────────────────

class MediaUploadAPITest(TestCase):
    def setUp(self):
        cache.clear()
        self.client = Client()
        self.host = User.objects.create_user(username='media_host', role=Role.HOST)
        self.player = User.objects.create_user(username='media_player', role=Role.PLAYER)

    def auth_headers(self, user):
        tokens = issue_token_pair(user.id)
        return {'HTTP_AUTHORIZATION': f'Bearer {tokens["access_token"]}'}

    def test_upload_requires_auth(self):
        resp = self.client.post(
            '/api/v1/media/upload/',
            {'filename': 'a.png', 'content_type': 'image/png', 'media_type': 'image', 'file_size': 100},
            content_type='application/json',
        )
        self.assertEqual(resp.status_code, 401)

    def test_upload_forbidden_for_player(self):
        resp = self.client.post(
            '/api/v1/media/upload/',
            {'filename': 'a.png', 'content_type': 'image/png', 'media_type': 'image', 'file_size': 100},
            content_type='application/json',
            **self.auth_headers(self.player),
        )
        self.assertEqual(resp.status_code, 403)

    def test_upload_oversized_file_422(self):
        resp = self.client.post(
            '/api/v1/media/upload/',
            {'filename': 'a.png', 'content_type': 'image/png', 'media_type': 'image', 'file_size': 999_999_999},
            content_type='application/json',
            **self.auth_headers(self.host),
        )
        self.assertEqual(resp.status_code, 422)

    def test_upload_unconfigured_s3_returns_503(self):
        # No AWS_STORAGE_BUCKET_NAME set in test settings -> service unavailable.
        resp = self.client.post(
            '/api/v1/media/upload/',
            {'filename': 'a.png', 'content_type': 'image/png', 'media_type': 'image', 'file_size': 100},
            content_type='application/json',
            **self.auth_headers(self.host),
        )
        self.assertEqual(resp.status_code, 503)
