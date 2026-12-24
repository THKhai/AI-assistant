# Web UI test cases

Run 2026-12-24 in Chrome against a throw-away preview server (temp DB, seeded data, fake LLM), roles admin / member / demo.
Result: 47 checks, all pass after the fixes listed at the end.

| Area | Case | Expected |
|---|---|---|
| Home | Admin welcome | 4 shortcuts; Recall badge shows due count; Admin section visible |
| Home | Member welcome | 3 shortcuts; no Admin, no planner buttons |
| Home | Demo welcome | 2 shortcuts; Notes, Recall and Account hidden |
| Ask | Question covered by notes | Answer with `[n]` marker chips; only the cited notes listed under it |
| Ask | Another user's note | "Not in your notes" message (no leak across users) |
| Ask | Demo account | Answers from the sample notes only |
| Notes | Empty title or text | Form does not submit (required fields) |
| Notes | Save | Success message with passage count; row added; tags shown as `#tag` |
| Notes | Same text twice | "You already saved this text. Nothing changed." |
| Notes | Make cards | Draft cards written, or a clear message if none could be written |
| Notes | Empty library | "No notes yet" invitation |
| Notes | Demo writes via API | 403 |
| Recall | Due card | Ruled index card; grade buttons hidden until the card is turned |
| Recall | Space / Enter / click | Card turns; focus moves to the first grade button |
| Recall | Grade buttons | Each shows the next interval (SM-2) |
| Recall | Grade | "Next time: in N days"; badge count drops; next card shown |
| Recall | Draft: edit + Keep | Draft removed; edited question saved |
| Recall | Draft: Discard | Draft removed |
| Recall | Nothing due | Empty state explains when cards come back |
| Goals | Today list | Tasks with Start / Mark done; goals with pace bar + on track / behind |
| Goals | Start, then Mark done | "Started: …" then "Done: …"; done task leaves the Today list |
| Chat | Free chat | Reply shown |
| Planner | Daily session + reply | Opening message (Telegram `*bold*` rendered bold) and replies |
| Planner | Status | Week summary |
| Account | Password mismatch / too short | Inline error |
| Account | 2FA setup | QR + manual key; short code and wrong code errors |
| Admin | Users | All users listed; pending has Approve/Reject; no Delete on yourself |
| Admin | Run migrations | Result message |
| Admin | Member calls admin API | 403 |
| A11y | Form fields | Every field has a label |
| A11y | Icon-only buttons | `aria-label` present |
| Console | Every page | No errors |
| Mobile 390 px | Home, Recall | Menu button opens the sidebar; card and grades fit (2×2) |

Fixes made from this run: task Start/Done had no feedback; planner `*bold*` showed raw asterisks; demo "Nothing planned" told demo users to start a plan they cannot open; System map removed (not useful to users).
Not covered: login / sign-up pages, real DeepSeek answers, real Telegram.
