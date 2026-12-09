# Stock Desk Phase 2 — HANDOFF

## Chunk status
| Chunk | Status |
|---|---|
| 2a records, drafts, approval API | Built, `npm test` 68 pass + 1 todo (F2). Draft PR stacked on PR 2. |

## Endpoints
| Route | Credential | Does |
|---|---|---|
| `POST /api/assessments` | owner token → live · agent token → draft | body `{ record, reason, agent? }` |
| `POST /api/assessments/:id/approve` | owner token only | body `{ reason }` → new live row + `draft_approved` event |
| `GET /api/assessments/drafts` | owner token or owner login | pending drafts |
| `GET /api/assessments/:ticker/history` | owner token or owner login | change log, newest first |

## emci sets on Render
- `ASSESSMENT_OWNER_TOKEN`, `ASSESSMENT_AGENT_TOKEN`: two different values, e.g. `node -e "console.log(require('crypto').randomBytes(32).toString('base64url'))"` run twice.

## Open
- F2 (see PLAN.md): needs the real contract or emci's judgment number.

## Later
- Phase 3 prices push, Phase 5 approve screen (owner login + tap, on top of this API).
