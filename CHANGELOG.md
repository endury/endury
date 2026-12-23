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

### Changed

- The front door asks one question, and the ready screen opens your plan when
  you already have one.
- The chat consent and the privacy page say that an AI model other than the
  default can run on a service that keeps content to check for abuse. Chat
  asks you to tick the box once more.

### Fixed

- An account used with an API key on one device and Connect intervals.icu on
  another no longer keeps two copies of its data. Once a device connects, the
  account belongs to that sign-in: the others open read-only until they
  connect too.
- A ride recorded by two devices counts for its planned session again when
  intervals.icu keeps the other copy, or when you delete the copy it was
  linked to. Before, the session read done without its numbers, and the ride
  stood apart and counted twice in the week's load.

## [0.1.0]

The first public release: a free, open-source endurance coach that runs
entirely in your browser. Pick a race and it builds the whole preparation
from the training you already do, puts every session on your intervals.icu
calendar, and adapts when life gets in the way.
