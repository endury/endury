<!-- SPDX-License-Identifier: AGPL-3.0-or-later -->
# Changelog

What changed for the athlete, newest first. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/); the detail
behind each line is in the git history.

## [Unreleased]

### Added

- Connect intervals.icu: sign in at intervals.icu and approve what Endury may
  do, instead of pasting an API key. The access covers your activities,
  wellness, calendar and settings only, and removing Endury from your apps at
  intervals.icu ends it. An API key still works.
- A planned session shows its steps on its sheet, without opening another
  page.
- A session can move to a day that has passed, by the coach, by dragging it
  on the calendar or from its sheet, so one you did on another day sits
  beside its activity.
- The day swap also offers a session of another sport.
- The Ironman plan rehearses race effort in the water: a set of 600 m reps
  opens some of the long Friday swims in the build, the race-distance swim
  and the first taper week.
- The Ironman plan's late long runs start easy and finish at full-distance
  race pace. They used to finish faster than you will race.
- A new race plan tells you when you already train clearly more than its
  first three months ask for.
- Update targets: after you save a new FTP, threshold pace, threshold heart
  rate or swim pace, the calendar offers to put your coming sessions on it.
  A ride or run keeps its length and repeats and shows new watts, paces and
  heart rates. A swim keeps its time in the water, so its metres follow your
  new pace. Until you choose it, a session keeps the numbers of the
  threshold it was built on.

### Changed

- The front door asks one question, and the ready screen opens your plan when
  you already have one.
- The chat consent and the privacy page say that an AI model other than the
  default can run on a service that keeps content to check for abuse. Chat
  asks you to tick the box once more.
- The Ironman plan no longer puts an easy week straight before the taper.
  Its last big weekend, three weeks before the race, keeps an easy long run
  of up to two hours beside the long ride and a short run off the bike.
- Ironman test days leave you fresher: a day between the bike and the run
  test in the first week, and in the build the tests come late in the
  recovery week. The FTP test shows its whole protocol, step by step.
- Swims that stayed at their shortest for a whole phase now grow through it.
  Ironman plans swim somewhat more for it, half-Ironman plans slightly more.
- Ironman recovery weeks are lighter on the legs: the Sunday run is at most
  three quarters of your longest long run so far.
- Drill swims take turns between a mixed set and one focus at a time.
- The long ride with sweet-spot blocks builds up over the plan and then keeps
  its longest blocks, in Ironman, half-Ironman and maintenance plans. Before,
  the blocks went up and down from ride to ride.
- After a break of two weeks or more, your second week back is eased too,
  not only the first. A recovery week stays as planned when you return in
  one, because it is light already.
- In the week of a C race, the session on race day no longer moves to the
  day before the race when an earlier day is free.

### Fixed

- Restoring a week you made easier brings back the sessions as the plan had
  them. Some came back one repeat longer or shorter: a tempo ride planned as
  2 x 13 minutes returned as 2 x 12. A plan made before this update can
  still do that until it is replanned.
- A session you swapped in or added keeps the sentence that says so when
  its week is made easier or restored.
- A workout you changed on intervals.icu keeps your changes when you move
  its session to another day. The move used to put the plan's version back.
- Making a week easier, or restoring it, first names the workouts you
  changed on intervals.icu, before it replaces them with the plan's version.
- A session moved into or out of a recovery week is counted there: swapping
  or adding a session in that week gets its recovery-week note right.
- A session changed after your thresholds moved goes to your watch at the
  intensity its card shows. When you made a week easier or restored it,
  swapped a session or added one after your FTP, threshold pace or threshold
  heart rate had changed, its targets were sent too hard after a gain and too
  easy after a loss, by as much as the threshold had moved. The same held for
  a replanned session sent again with Sync now.
- An account used with an API key on one device and Connect intervals.icu on
  another no longer keeps two copies of its data. Once a device connects, the
  account belongs to that sign-in: the others open read-only until they
  connect too.
- A ride recorded by two devices counts for its planned session again when
  intervals.icu keeps the other copy, or when you delete the copy it was
  linked to. Before, the session read done without its numbers, and the ride
  stood apart and counted twice in the week's load.
- A replan keeps your level. The plan's own recovery and race weeks no longer
  read as lost fitness, which made the rest of the plan shorter than it
  should be, and a replan late in the peak no longer shortens the long ride
  of the first taper week.
- After a replan the week count and the interval sets go on where they
  stood, and you are no longer warned about a peak you have already trained.
- Session descriptions say what the session is. They count it within its
  phase, name the right phase, and no longer quote lengths or reps the card
  does not show.
- The easy parts of tempo and threshold runs are at a pace you can jog, not
  walk, and the Ironman plan's long run off the bike always says what to eat
  and drink.
- The long ride with sweet-spot blocks in a maintenance block no longer tells
  you to ride in race-day kit. That cue shows only in a plan that builds
  towards a triathlon.
- Trimming a week, restoring it and the easier weeks after a pause now keep
  the kind of blocks each session was planned with. A session whose blocks
  change from week to week had fallen back to its first week's blocks: a long
  ride planned as 3 x 27 minutes of sweet spot came back as 3 x 20.
- A long ride with sweet-spot blocks keeps two blocks when it is short. From
  the third such ride of a plan on, a ride under about two and a quarter
  hours held one block, with less sweet spot than the rides before it: in a
  lighter plan as it was built, and in any plan once a week was trimmed. It
  now keeps both blocks and rides less between them.

## [0.1.0]

The first public release: a free, open-source endurance coach that runs
entirely in your browser. Pick a race and it builds the whole preparation
from the training you already do, puts every session on your intervals.icu
calendar, and adapts when life gets in the way.
