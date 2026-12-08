# Sources: the exact read for each

Every read here is read-only. Replace the example dates with the period
pinned in step 0.

## 1 and 2. Calendars (Google Calendar connector)

1. `list_calendars` once. The work calendar is the one named after the
   work address; the personal calendar is the primary one or the one
   marked personal. Ask if two candidates remain.
2. `list_events` per calendar with `calendarId`, `startTime`, `endTime`
   and `orderBy: startTime`.
3. Per event, read `summary`, `start`, `end`, the person's own
   `responseStatus` (declined means not attended) and the attendees'
   domains (an outside domain names the customer).

## 3. Claude Code sessions

```bash
python3 scripts/evidence.py sessions --from 2026-12-07 --to 2026-12-08 \
  --root ~/projects/employer --tz Europe/Amsterdam
```

- `--root` keeps the sessions that started under the employer's folder
  and drops other organisations' work. Leave it out to see everything.
- The first block lists per half hour who typed (H) and which sessions
  only ran (A). The second block lists every human prompt with its time
  and session.
- Sessions from other agents (opencode, Codex, Cursor) are not read.
  Ask whether the person uses one and read its history by hand if so.

## 4. Git commits

```bash
python3 scripts/evidence.py commits --from 2026-12-07 --to 2026-12-08 \
  --root ~/projects/employer --author "Last Name" --tz Europe/Amsterdam
```

It walks every repository directly under `--root`. Repositories deeper
than one level, or cloned elsewhere, need a second run with another
`--root`.

## 5. Time tracker (ClickUp connector)

- Clock and user: `clickup_get_user`.
- Existing entries: `clickup_get_time_entries` with `start_date` and
  `end_date`.
- Candidate tasks: `clickup_search` with the customer or topic as
  `keywords` and `assignees: ["me"]`, then `clickup_get_task` on the
  candidate to read its list, folder and status. The folder tells
  customer from internal.
- Writing: `clickup_add_time_entry` with `task_id`, `start`, `end_time`,
  `billable` and `description`.

Other trackers: use their connector or API the same way, and read entries
back after writing.

## 6. Mail and chat

- Mail (Gmail connector): `search_threads` with
  `after:YYYY/MM/DD before:YYYY/MM/DD in:sent` for what the person wrote,
  then the same without `in:sent` for customer threads. Check which
  account the connector holds; a personal account says nothing about work.
- Chat (Slack or ClickUp Chat connector): the person's own messages in
  the period, grouped by channel. A customer channel is evidence of
  customer work.
- No connector for the work account means the source is reported as not
  checked.
