---
name: book-hours
description: Reconstructs a person's working hours from evidence and books them in their time tracker - work calendar, Claude Code session transcripts, git commits, the tracker's own entries, mail and chat - so every hour lands once, on the task it belongs to, billable only where a customer pays for it. Use when asked to book, log, register or fill in hours or a timesheet, to reconstruct what someone worked on yesterday, today or this week, to write time entries in ClickUp, Toggl, Harvest, Jira Tempo or a similar tracker, or when hours are missing and need catching up. Dutch - boek mijn uren, uren schrijven, urenregistratie, wat heb ik gisteren gedaan, tijd registreren.
---

# Book hours from evidence

The person wants their hours in the tracker without reconstructing the day
themselves. The job is an honest timesheet: every hour once, on the task
it belongs to, with the evidence behind it. Speed comes from knowing the
sources, not from guessing.

## 0. Pin the period and the clock

- Read the current time from the tracker (in ClickUp: `clickup_get_user`,
  its `current_time` and `timezone`), never from your own clock. Just after
  midnight, "today" usually means the working day that just ended: say
  which dates you took.
- "This week" means the working days of this week that have already
  passed. Never book a day or a meeting that has not happened yet.
- Read what is already booked for the period (`clickup_get_time_entries`
  or the tracker's equivalent). An already booked hour is not booked again.

## 1. Gather every source

Run the independent reads in parallel. The [sources reference](sources.md)
has the exact call or command for each.

| # | Source | What it proves |
|---|---|---|
| 1 | Work calendar | Meetings attended (accepted, not declined), the person's own time blocks; external attendees reveal the customer |
| 2 | Personal calendar | The edges of the working day: commute, gym, appointments |
| 3 | Claude Code sessions (`scripts/evidence.py sessions`) | What the person was busy with, per half hour: H means they typed, A means an agent ran alone |
| 4 | Git commits (`scripts/evidence.py commits`) | What shipped and when, per repository |
| 5 | Time tracker | Existing entries, candidate tasks, which lists belong to which customer |
| 6 | Work mail and chat | Customer contact without a meeting |

A source without a connector in this session is reported as not checked,
by name, in the final message. It is never silently skipped.

## 2. Build the timeline

Lay the sources over each other per half hour, from the first sign of
work to the last.

- **A meeting the person attended owns its slot.** Prompts typed during a
  customer meeting do not turn that time into a second entry.
- **Only H counts as presence.** A session that ran on its own overnight,
  or an agent that finished after the person left, is not working time.
  Commits an agent made under the person's name show the topic, not the
  hour.
- **The day's edges come from the calendars.** Work does not start before
  the commute ends unless H or a meeting says so.
- A slot with no evidence stays a gap. Ask about it, never fill it.

## 3. Map every block to a task and a billable flag

- **Billable** only when the work was done for a customer who pays for
  it: a meeting with that customer, work in that customer's repository or
  ticket, or work the person confirms is in the customer's agreement.
- **Not billable**: internal work, platform work for everyone, reviews,
  personal development, and internal knowledge transfer unless the person
  says the customer pays for it.
- **Never two entries for one hour.** If someone asks for the same time
  on a customer and on internal work, explain that this counts the hour
  twice and the customer may pay for it, then book it once.
- A task's place in the tracker beats its name. An internal-sounding task
  in a customer's list makes internal work billable: pick or ask for an
  internal task instead.
- Side ventures and private matters the person mentions in sessions are
  not booked on the employer.

## 4. Book what is certain, ask about the rest

1. Book the blocks with a clear task and a clear billable flag. In
   ClickUp: `clickup_add_time_entry` with `start`, `end_time`, `billable`
   and a short description that names the evidence (the meeting title or
   the topic).
2. Read the period back from the tracker and check every entry's start,
   end and billable flag. A wrong timezone shows up here.
3. Report in the person's language: what is booked (a table with day,
   time, task link, billable, evidence), then numbered questions for the
   rest, each with your recommendation, then the sources you could not
   check.

Booking is the only write this skill makes. It never sends mail or chat,
never changes a calendar, and never edits or deletes an entry it did not
create in this session unless the person names it.

## Gotchas

- Session transcripts start in one directory and wander. `evidence.py`
  labels a session by the directory it started in; read the prompts to
  learn the topic, because one repository holds many topics.
- Git worktrees hold the same commits as their main checkout.
  `evidence.py commits` deduplicates them by hash and skips git notes.
- A calendar block the person created that same morning is a plan, not
  proof. Check it against H and the commits.
- Calendars can sit in different timezones (Europe/Brussels and
  Europe/Amsterdam share an offset, UTC does not). Convert before laying
  them over each other.
