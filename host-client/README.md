# Mayhem Host Client

React + TypeScript SPA for hosts to manage questions. Talks to the Rails API.

## Setup

```bash
npm install
npm run dev
```

Dev server runs on `:5173` and proxies `/api/*` to `http://localhost:3000`
(your Rails app) — see `vite.config.ts`.

## Expected Rails API endpoints

Auth (suggest Devise + devise-jwt on the Rails side):

- `POST /api/v1/host/login` — body `{ email, password }`, returns `{ token, user }`
- `GET /api/v1/host/me` — returns current host user, 401 if token invalid/expired

Questions (standard CRUD, scoped to the authenticated host):

- `GET /api/v1/host/questions`
- `GET /api/v1/host/questions/:id`
- `POST /api/v1/host/questions`
- `PATCH /api/v1/host/questions/:id`
- `DELETE /api/v1/host/questions/:id`

Question payload shape (keep in sync with `src/features/questions/types.ts`):

```jsonc
{
  "prompt": "string",
  "questionType": "multiple_choice" | "true_false" | "text",
  "options": ["string", "..."],   // optional, for multiple_choice
  "correctAnswer": "string",
  "points": 100,
  "timeLimitSeconds": 20
}
```

## Structure

```
src/
  api/client.ts              # axios instance, token storage, 401 handling
  auth/                      # AuthContext, ProtectedRoute, LoginPage
  features/questions/        # types, api calls, list + form pages
  routes/index.tsx           # route table
  App.tsx                    # providers (React Query, Router, Auth)
```

## Next steps

- Wire real Rails endpoints and adjust field names/casing (Rails JSON is
  often snake_case — either transform in `api.ts` or configure your Rails
  serializer to emit camelCase).
- Add `options` field editing to `QuestionFormPage` for multiple-choice
  questions (currently only `correctAnswer` is editable).
- Consider httpOnly cookie-based auth instead of localStorage if Rails
  and the SPA can share a domain/subdomain — more XSS-resistant.
- Add pagination/search to the questions list once volume grows.
