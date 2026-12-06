import json
from datetime import timedelta
from unittest.mock import MagicMock, patch

from django.test import Client, TestCase
from django.utils import timezone

from accounts.auth import issue_token_pair
from accounts.models import Role, User
from ad_camp.models import AdCampaign, AdCreative, AdImpression, GameAdBreak
from ad_camp import services as ad_services
from games import services as game_services
from games.models import Game, GamePlayer, GameStatus, Round


class AdCampAPITestBase(TestCase):
    def setUp(self):
        self.client = Client()
        self.ads_base = '/api/v1/ads'
        self.games_base = '/api/v1/games'
        self.admin = User.objects.create_user(username='ad_admin', role=Role.ADMIN)
        self.host = User.objects.create_user(username='ad_host', role=Role.HOST)
        self.other_host = User.objects.create_user(username='ad_other_host', role=Role.HOST)
        self.player = User.objects.create_user(username='ad_player', role=Role.PLAYER)

        self.game = Game.objects.create(title='Ad Game', created_by=self.host)
        self.round = Round.objects.create(
            game=self.game, order=1, profile_type='standard', name='R1',
            question_count=1, time_per_question_ms=15000,
        )

    def auth_headers(self, user):
        tokens = issue_token_pair(user.id)
        return {'HTTP_AUTHORIZATION': f'Bearer {tokens["access_token"]}'}

    def ads_post(self, path, data, user=None):
        headers = self.auth_headers(user) if user else {}
        return self.client.post(f'{self.ads_base}{path}', data, content_type='application/json', **headers)

    def ads_get(self, path, user=None):
        headers = self.auth_headers(user) if user else {}
        return self.client.get(f'{self.ads_base}{path}', **headers)

    def ads_patch(self, path, data, user=None):
        headers = self.auth_headers(user) if user else {}
        return self.client.patch(f'{self.ads_base}{path}', data, content_type='application/json', **headers)

    def ads_delete(self, path, user=None):
        headers = self.auth_headers(user) if user else {}
        return self.client.delete(f'{self.ads_base}{path}', **headers)

    def games_post(self, path, data, user=None):
        headers = self.auth_headers(user) if user else {}
        return self.client.post(f'{self.games_base}{path}', data, content_type='application/json', **headers)

    def games_get(self, path, user=None):
        headers = self.auth_headers(user) if user else {}
        return self.client.get(f'{self.games_base}{path}', **headers)

    def games_patch(self, path, data, user=None):
        headers = self.auth_headers(user) if user else {}
        return self.client.patch(f'{self.games_base}{path}', data, content_type='application/json', **headers)

    def games_delete(self, path, user=None):
        headers = self.auth_headers(user) if user else {}
        return self.client.delete(f'{self.games_base}{path}', **headers)


class CampaignPermissionsAPITest(AdCampAPITestBase):
    def test_admin_can_create_platform_campaign(self):
        resp = self.ads_post('/campaigns/', {
            'owner_type': 'platform',
            'name': 'Platform Ad',
            'advertiser_name': 'Platform',
        }, user=self.admin)
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data['owner_type'], 'platform')
        self.assertIsNone(data['owner_id'])

    def test_regular_creator_cannot_create_platform_campaign(self):
        resp = self.ads_post('/campaigns/', {
            'owner_type': 'platform',
            'name': 'Bad Platform Ad',
            'advertiser_name': 'Platform',
        }, user=self.host)
        self.assertEqual(resp.status_code, 403)

    def test_creator_can_create_own_campaign(self):
        resp = self.ads_post('/campaigns/', {
            'owner_type': 'creator',
            'name': 'Creator Ad',
            'advertiser_name': 'Creator',
        }, user=self.host)
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data['owner_type'], 'creator')
        self.assertEqual(data['owner_id'], str(self.host.id))

    def test_creator_cannot_manage_another_creator_campaign(self):
        campaign = ad_services.create_campaign(
            self.other_host, owner_type='creator', name='Other', advertiser_name='Other'
        )
        resp = self.ads_get(f'/campaigns/{campaign.id}/', user=self.host)
        self.assertEqual(resp.status_code, 403)

    def test_creator_cannot_approve_own_campaign(self):
        campaign = ad_services.create_campaign(
            self.host, owner_type='creator', name='Mine', advertiser_name='Mine'
        )
        ad_services.submit_campaign_for_approval(self.host, campaign)
        resp = self.ads_post(f'/campaigns/{campaign.id}/approve/', {}, user=self.host)
        self.assertEqual(resp.status_code, 403)

    def test_admin_can_approve_reject_creator_campaign(self):
        campaign = ad_services.create_campaign(
            self.host, owner_type='creator', name='Mine', advertiser_name='Mine'
        )
        ad_services.submit_campaign_for_approval(self.host, campaign)

        resp = self.ads_post(f'/campaigns/{campaign.id}/approve/', {}, user=self.admin)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()['status'], 'active')

        campaign2 = ad_services.create_campaign(
            self.host, owner_type='creator', name='Mine2', advertiser_name='Mine2'
        )
        ad_services.submit_campaign_for_approval(self.host, campaign2)
        resp = self.ads_post(f'/campaigns/{campaign2.id}/reject/', {}, user=self.admin)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()['status'], 'rejected')


class CampaignEligibilityAPITest(AdCampAPITestBase):
    def test_inactive_campaign_cannot_be_configured_in_ad_break(self):
        campaign = ad_services.create_campaign(
            self.admin, owner_type='platform', name='Draft', advertiser_name='Draft', status='draft'
        )
        resp = self.games_post(
            f'/{self.game.id}/ad-breaks/',
            {
                'after_round_id': str(self.round.id),
                'campaign_id': str(campaign.id),
            },
            user=self.host,
        )
        self.assertEqual(resp.status_code, 400)

    def test_expired_campaign_cannot_be_served(self):
        past = timezone.now() - timedelta(days=7)
        campaign = ad_services.create_campaign(
            self.admin, owner_type='platform', name='Expired', advertiser_name='Expired',
            status='active', starts_at=past, ends_at=past + timedelta(days=1)
        )
        self.assertFalse(campaign.is_active_and_approved())


class GameAdBreakAPITest(AdCampAPITestBase):
    def setUp(self):
        super().setUp()
        self.platform_campaign = ad_services.create_campaign(
            self.admin, owner_type='platform', name='Platform', advertiser_name='Platform', status='active'
        )

    def test_round_cannot_be_assigned_to_ad_break_of_another_game(self):
        other_game = Game.objects.create(title='Other', created_by=self.other_host)
        other_round = Round.objects.create(
            game=other_game, order=1, profile_type='standard', name='OR',
            question_count=1, time_per_question_ms=15000,
        )
        resp = self.games_post(
            f'/{self.game.id}/ad-breaks/',
            {
                'after_round_id': str(other_round.id),
                'campaign_id': str(self.platform_campaign.id),
            },
            user=self.host,
        )
        self.assertEqual(resp.status_code, 404)

    def test_game_creator_can_configure_ad_break(self):
        resp = self.games_post(
            f'/{self.game.id}/ad-breaks/',
            {
                'after_round_id': str(self.round.id),
                'campaign_id': str(self.platform_campaign.id),
                'max_ads': 2,
                'max_duration_seconds': 30,
                'skip_after_seconds': 5,
            },
            user=self.host,
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data['game_id'], str(self.game.id))
        self.assertEqual(data['campaign_id'], str(self.platform_campaign.id))

    def test_another_user_cannot_configure_ad_break(self):
        resp = self.games_post(
            f'/{self.game.id}/ad-breaks/',
            {
                'after_round_id': str(self.round.id),
                'campaign_id': str(self.platform_campaign.id),
            },
            user=self.other_host,
        )
        self.assertEqual(resp.status_code, 403)

    def test_duplicate_ad_break_rejected(self):
        self.games_post(
            f'/{self.game.id}/ad-breaks/',
            {'after_round_id': str(self.round.id), 'campaign_id': str(self.platform_campaign.id)},
            user=self.host,
        )
        resp = self.games_post(
            f'/{self.game.id}/ad-breaks/',
            {'after_round_id': str(self.round.id), 'campaign_id': str(self.platform_campaign.id)},
            user=self.host,
        )
        self.assertEqual(resp.status_code, 422)


class CreativeValidationAPITest(AdCampAPITestBase):
    def setUp(self):
        super().setUp()
        self.campaign = ad_services.create_campaign(
            self.host, owner_type='creator', name='Creator', advertiser_name='Creator'
        )

    def test_image_creative_requires_media_url(self):
        resp = self.ads_post(
            f'/campaigns/{self.campaign.id}/creatives/',
            {'media_type': 'image', 'headline': 'Image Ad'},
            user=self.host,
        )
        self.assertEqual(resp.status_code, 422)

    def test_text_creative_works_without_media_url(self):
        resp = self.ads_post(
            f'/campaigns/{self.campaign.id}/creatives/',
            {'media_type': 'text', 'headline': 'Text Ad', 'description': 'Hello'},
            user=self.host,
        )
        self.assertEqual(resp.status_code, 200)

    def test_invalid_media_type_rejected(self):
        resp = self.ads_post(
            f'/campaigns/{self.campaign.id}/creatives/',
            {'media_type': 'audio', 'headline': 'Bad'},
            user=self.host,
        )
        self.assertEqual(resp.status_code, 422)


class ImpressionTrackingAPITest(AdCampAPITestBase):
    def setUp(self):
        super().setUp()
        self.campaign = ad_services.create_campaign(
            self.admin, owner_type='platform', name='Platform', advertiser_name='Platform', status='active'
        )
        self.creative = ad_services.create_creative(
            self.admin, self.campaign, media_type='text', headline='Ad', is_active=True
        )
        ad_services.configure_game_ad_break(
            self.host, self.game, after_round_id=self.round.id, campaign_id=self.campaign.id
        )
        self.game_player = GamePlayer.objects.create(game=self.game, user=self.player)

    def test_impression_validates_game_and_creative_association(self):
        other_game = Game.objects.create(title='Other', created_by=self.other_host)
        resp = self.ads_post('/impressions/', {
            'creative_id': str(self.creative.id),
            'game_id': str(other_game.id),
        }, user=self.player)
        self.assertEqual(resp.status_code, 400)

    def test_impression_records_successfully(self):
        resp = self.ads_post('/impressions/', {
            'creative_id': str(self.creative.id),
            'game_id': str(self.game.id),
            'player_id': str(self.game_player.id),
        }, user=self.player)
        self.assertEqual(resp.status_code, 200)
        impression_id = resp.json()['id']

        resp = self.ads_post(f'/impressions/{impression_id}/complete/', {}, user=self.player)
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.json()['completed'])

        resp = self.ads_post(f'/impressions/{impression_id}/click/', {}, user=self.player)
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.json()['clicked'])


class GameDefinitionIntegrationTest(AdCampAPITestBase):
    def setUp(self):
        super().setUp()
        self.campaign = ad_services.create_campaign(
            self.admin, owner_type='platform', name='Platform', advertiser_name='Platform', status='active'
        )
        self.creative = ad_services.create_creative(
            self.admin, self.campaign, media_type='text', headline='Ad', duration_seconds=10, is_active=True
        )
        ad_services.configure_game_ad_break(
            self.host, self.game, after_round_id=self.round.id, campaign_id=self.campaign.id
        )

    def test_game_definition_includes_ad_break_configuration(self):
        definition = game_services.build_game_definition(self.game)
        self.assertIn('ad_breaks', definition)
        self.assertEqual(len(definition['ad_breaks']), 1)
        ad_break = definition['ad_breaks'][0]
        self.assertEqual(ad_break['after_round'], str(self.round.id))
        self.assertEqual(len(ad_break['ads']), 1)
        self.assertEqual(ad_break['ads'][0]['creative_id'], str(self.creative.id))

    @patch('games.services.get_redis')
    def test_publish_no_state_channel_write(self, mock_get_redis):
        mock_client = MagicMock()
        mock_get_redis.return_value = mock_client
        game_services.publish_game_definition(self.game)

        set_args = mock_client.set.call_args
        self.assertEqual(set_args[0][0], f"game:{self.game.id}:definition")
        payload = json.loads(set_args[0][1])
        self.assertIn('ad_breaks', payload)

        publish_args = mock_client.publish.call_args
        self.assertEqual(publish_args[0][0], f"game:{self.game.id}:control")

        for call in mock_client.method_calls:
            self.assertNotIn(f"game:{self.game.id}:state", [str(a) for a in call.args])


class CampaignFiltersAPITest(AdCampAPITestBase):
    def test_filters_and_search(self):
        ad_services.create_campaign(self.admin, owner_type='platform', name='Alpha', advertiser_name='A')
        ad_services.create_campaign(self.host, owner_type='creator', name='Beta', advertiser_name='B')

        resp = self.ads_get('/campaigns/?owner_type=platform', user=self.host)
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(all(c['owner_type'] == 'platform' for c in resp.json()))

        resp = self.ads_get('/campaigns/?search=Alpha', user=self.host)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(len(resp.json()), 1)


class CampaignStatusTransitionTest(AdCampAPITestBase):
    def test_creator_campaign_must_be_approved_before_active(self):
        campaign = ad_services.create_campaign(
            self.host, owner_type='creator', name='Mine', advertiser_name='Mine'
        )
        resp = self.ads_post(f'/campaigns/{campaign.id}/activate/', {}, user=self.host)
        self.assertEqual(resp.status_code, 400)

    def test_platform_campaign_can_activate_directly(self):
        campaign = ad_services.create_campaign(
            self.admin, owner_type='platform', name='Platform', advertiser_name='Platform', status='active'
        )
        self.assertEqual(campaign.status, 'active')


class CreativeActivationAPITest(AdCampAPITestBase):
    def setUp(self):
        super().setUp()
        self.campaign = ad_services.create_campaign(
            self.host, owner_type='creator', name='Creator', advertiser_name='Creator'
        )
        self.creative = ad_services.create_creative(
            self.host, self.campaign, media_type='text', headline='Ad', is_active=False
        )

    def test_activate_deactivate_creative(self):
        resp = self.ads_post(f'/creatives/{self.creative.id}/activate/', {}, user=self.host)
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.json()['is_active'])

        resp = self.ads_post(f'/creatives/{self.creative.id}/deactivate/', {}, user=self.host)
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(resp.json()['is_active'])
