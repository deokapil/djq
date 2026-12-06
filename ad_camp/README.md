# Hybrid Advertising System

This app adds platform-managed and quiz-creator-owned advertising to the DJQuiz platform.

## Models

- `AdCampaign` — owner type (`platform`/`creator`), scheduling, budget, status lifecycle.
- `AdCreative` — ad assets under a campaign (image, video, text).
- `GameAdBreak` — ties an eligible campaign to a round transition in a game.
- `AdImpression` — records when an ad is shown, completed, or clicked.

## REST Endpoints

Base URLs are `/api/v1/ads/` for campaign/creative/impression management and `/api/v1/games/{game_id}/ad-breaks/` for game-level break configuration.

### Campaigns

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/api/v1/ads/campaigns/` | List visible campaigns (filters: `owner_type`, `status`, `advertiser_name`, `search`) |
| POST | `/api/v1/ads/campaigns/` | Create a campaign |
| GET | `/api/v1/ads/campaigns/{id}/` | Retrieve a campaign |
| PATCH | `/api/v1/ads/campaigns/{id}/` | Update a campaign |
| DELETE | `/api/v1/ads/campaigns/{id}/` | Delete a campaign |
| POST | `/api/v1/ads/campaigns/{id}/submit/` | Submit creator campaign for approval |
| POST | `/api/v1/ads/campaigns/{id}/approve/` | Admin approve |
| POST | `/api/v1/ads/campaigns/{id}/reject/` | Admin reject |
| POST | `/api/v1/ads/campaigns/{id}/pause/` | Pause active campaign |
| POST | `/api/v1/ads/campaigns/{id}/activate/` | Activate eligible campaign |

### Creatives

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/api/v1/ads/campaigns/{id}/creatives/` | List campaign creatives |
| POST | `/api/v1/ads/campaigns/{id}/creatives/` | Create creative |
| GET | `/api/v1/ads/creatives/{id}/` | Retrieve creative |
| PATCH | `/api/v1/ads/creatives/{id}/` | Update creative |
| DELETE | `/api/v1/ads/creatives/{id}/` | Delete creative |
| POST | `/api/v1/ads/creatives/{id}/activate/` | Activate creative |
| POST | `/api/v1/ads/creatives/{id}/deactivate/` | Deactivate creative |

### Game Ad Breaks

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/api/v1/games/{game_id}/ad-breaks/` | List ad breaks |
| POST | `/api/v1/games/{game_id}/ad-breaks/` | Configure ad break |
| GET | `/api/v1/games/{game_id}/ad-breaks/{break_id}/` | Retrieve ad break |
| PATCH | `/api/v1/games/{game_id}/ad-breaks/{break_id}/` | Update ad break |
| DELETE | `/api/v1/games/{game_id}/ad-breaks/{break_id}/` | Remove ad break |
| POST | `/api/v1/games/{game_id}/ad-breaks/{break_id}/enable/` | Enable ad break |
| POST | `/api/v1/games/{game_id}/ad-breaks/{break_id}/disable/` | Disable ad break |
| GET | `/api/v1/games/{game_id}/ad-breaks/{break_id}/preview/` | Preview eligible creatives |

### Impressions

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/api/v1/ads/impressions/` | Record an impression |
| POST | `/api/v1/ads/impressions/{id}/complete/` | Mark impression completed |
| POST | `/api/v1/ads/impressions/{id}/click/` | Record a click |

## Permission Model

- **Platform admin** (`role=admin`): full control over all campaigns, creatives, approvals, and game ad breaks.
- **Quiz creator / host** (`role=host`): can create and manage their own campaigns and creatives, submit for approval, and configure ad breaks only in games they created.
- **Player** (`role=player`): can record impressions/completions/clicks for games they are part of.

## Example Requests

### Create a platform campaign (admin)

```bash
curl -X POST /api/v1/ads/campaigns/ \
  -H "Authorization: Bearer <token>" \
  -H "Content-Type: application/json" \
  -d '{
    "owner_type": "platform",
    "name": "Holiday Promo",
    "advertiser_name": "DJQuiz",
    "status": "active"
  }'
```

Response:

```json
{
  "id": "<uuid>",
  "owner_type": "platform",
  "owner_id": null,
  "name": "Holiday Promo",
  "advertiser_name": "DJQuiz",
  "description": "",
  "status": "active",
  "starts_at": null,
  "ends_at": null,
  "budget": null,
  "impression_limit": null,
  "created_at": "2026-12-05T...",
  "updated_at": "2026-12-05T..."
}
```

### Create a text creative

```bash
curl -X POST /api/v1/ads/campaigns/{campaign_id}/creatives/ \
  -H "Authorization: Bearer <token>" \
  -H "Content-Type: application/json" \
  -d '{
    "media_type": "text",
    "headline": "Play more quizzes!",
    "description": "Join the next game.",
    "duration_seconds": 10
  }'
```

### Configure an ad break

```bash
curl -X POST /api/v1/games/{game_id}/ad-breaks/ \
  -H "Authorization: Bearer <token>" \
  -H "Content-Type: application/json" \
  -d '{
    "after_round_id": "<round_uuid>",
    "campaign_id": "<campaign_uuid>",
    "max_ads": 2,
    "max_duration_seconds": 30,
    "skip_after_seconds": 5
  }'
```

### Record an impression

```bash
curl -X POST /api/v1/ads/impressions/ \
  -H "Authorization: Bearer <token>" \
  -H "Content-Type: application/json" \
  -d '{
    "creative_id": "<creative_uuid>",
    "game_id": "<game_uuid>",
    "player_id": "<player_uuid>"
  }'
```

## Game Definition Integration

Configured ad breaks are included in the JSON written to `game:{game_id}:definition` when `publish_game_definition` is called. Django writes only to the definition key and the control channel (`GAME_READY`). The Rust-owned state channel `game:{game_id}:state` is never touched by Django.

## Commands

Apply migrations:

```bash
python manage.py migrate ad_camp
```

Run ad system tests:

```bash
python manage.py test ad_camp
```

If your local test database user cannot create databases, use an in-memory SQLite database for tests:

```bash
DATABASE_URL=sqlite:///:memory: python manage.py test ad_camp
```

## Assumptions & Integration Notes

- Existing auth is JWT Bearer via `accounts.auth.jwt_auth`.
- The quiz creator role in this codebase is `Role.HOST`.
- Creatives use external media URLs; no binary media is stored in PostgreSQL or Redis.
- Campaign status changes go through dedicated action endpoints; direct `status` updates via PATCH are ignored.
- Ad-break eligibility is checked at configuration time and again when resolving creatives for preview or game definition.
