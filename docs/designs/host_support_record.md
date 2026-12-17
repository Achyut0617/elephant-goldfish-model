# Host support record

- **Author:** @Achyut0617
- **Status:** Proposed
- **Date:** 2026-12-17
- **Scope issue:** #600

## Overview

Move the Harness Test Record in [TESTING.md](../../TESTING.md#harness-test-record)
into a versioned JSON file that unit tests validate offline. A small script
regenerates the existing Markdown table from that file, so maintainers keep
reading the same table and CI rejects a record or table that is incomplete or
out of date.

## The Problem

Host support is recorded only in a hand-edited Markdown table. Each cell mixes
a status with free text, such as `Pass; validator warnings` or
`Nine native reviewers completed`. Nothing checks that a row has all six
results, that a cell uses one of the defined values, or that a `Not run` row
leaves every workflow column empty. Comparing hosts or versions means reading
long cells by hand, and nothing in CI notices when a row is malformed.

#600 asks for a machine-readable record with separate results, explicit
statuses, and offline checks. On #600, @n3wth suggested a versioned JSON
record with offline schema validation, one verified host and one partial host
as the first sketch, and separate install, brainstorm, draft, review,
parent-turn isolation, and host-instruction exclusion results.

## Goals

- Record each host and version with its date, optional package revision,
  optional evidence commit, and optional evidence links.
- Give install, brainstorm, draft, review, parent-turn isolation, and
  instruction-file exclusion their own result, each with a status from a
  closed list.
- Represent `pass`, `partial`, `not_run`, `failed`, and `unsupported`
  explicitly, alongside the values TESTING.md already uses: `completed`,
  `unverified`, and `not_tested`.
- Generate the existing TESTING.md table from the record, keeping the current
  text of every row.
- Fail `pytest tests/unit` on a missing required field, an unknown key or
  status, or a table that no longer matches the record.

## Non-Goals

- Claiming support that native evidence does not verify. Every existing
  result keeps its current meaning, and partial or untested hosts stay
  partial or untested.
- Running authenticated model workflows in CI.
- Replacing fixture design findings with workflow execution evidence.
- Changing skill behavior, reviewer personas, or the support status table in
  [docs/harnesses.md](../harnesses.md).
- Adding a runtime dependency or a JSON Schema library.

## Open Questions

- **`completed` status**: TESTING.md uses `Completed` for Claude Cowork and
  ChatGPT Work, where a workflow finished but no fixture verified its
  artifacts. This design keeps it as its own status and defines it. Should it
  instead map to `unverified`?
- **ChatGPT Work review cell**: the cell `Nine native reviewers completed`
  does not start with a status label. This design rewrites it as
  `Completed; nine native reviewers`, which keeps its meaning.
- **Muse 1.4.15 paragraph**: the prose under the table describes a run that
  has no row. This design leaves it as prose. A later change could add it as
  an entry with `partial` results.

## Critical User Journeys (CUJs)

### CUJ 1: Record a new run

- **Given**: a contributor has run the workflows on a new host version.
- **When**: they add an entry to `docs/verification/host_support.json` and
  run `python scripts/host_support.py --write`.
- **Then**: the TESTING.md table gains the row, and `pytest tests/unit`
  passes.

### CUJ 2: Catch a hand edit

- **Given**: a contributor edits the TESTING.md table directly.
- **When**: CI runs `pytest tests/unit`.
- **Then**: the test fails and names the command that regenerates the table.

### CUJ 3: Reject an invalid result

- **Given**: an entry marks `draft` as `not_run` but `review` as `pass`, or
  uses a status outside the list.
- **When**: CI runs `pytest tests/unit`.
- **Then**: the test fails with the entry index and field.

## Technical Plan (Architecture)

```text
docs/verification/host_support.json   (source of truth, schema_version 1)
            |
            v
scripts/host_support.py  -- validate() --> errors, by entry and field
            |             -- render()   --> Markdown table
            v
TESTING.md, between <!-- host-support-record:start --> and :end -->
            ^
tests/unit/test_host_support.py  (check() must return no errors)
```

The record is one JSON object:

- `schema_version`: `1`. A breaking change raises it.
- `hosts`: a list in table order. Each entry has `harness`, `version`, `date`
  (`YYYY-MM-DD`), `results`, and `notes`, and may have `package_revision`,
  `evidence_commit` (7 to 40 hex characters), and `evidence` (https links).
- `results`: exactly the six checks. Each result has a `status` and may have
  `text` and `evidence`. When `text` is absent, the cell shows the status
  label. When present, it must start with that label, so a reader of the
  table always sees the status first.

Status values and their labels: `pass` (Pass), `completed` (Completed),
`partial` (Partial), `unverified` (Unverified), `not_tested` (Not tested),
`not_run` (Not run), `failed` (Failed), and `unsupported` (Unsupported).

Validation rules beyond types and required keys:

- `not_run` on any workflow check means every check after install is
  `not_run`, as TESTING.md defines.
- No cell contains `|` or a line break, so the table always renders.
- One entry per harness and version.

The first sketch, as @n3wth suggested on #600, is one verified host and one
partial host. Both entries reproduce today's rows exactly:

```json
{
  "harness": "Claude Code",
  "version": "2.1.308",
  "date": "2026-10-22",
  "results": {
    "install": {"status": "pass", "text": "Pass (`--plugin-dir`)"},
    "brainstorm": {"status": "pass", "text": "Pass (fixture)"},
    "draft": {"status": "pass", "text": "Pass (fixture)"},
    "review": {"status": "pass", "text": "Pass after fix (fixture)"},
    "parent_turn_isolation": {"status": "pass"},
    "instruction_file_exclusion": {"status": "pass", "text": "Pass (project `CLAUDE.md`)"}
  },
  "notes": "Isolation probe passed. ..."
}
```

```json
{
  "harness": "Claude Cowork",
  "version": "Opus 5.5 Medium, connected cloud task",
  "date": "2026-10-22",
  "results": {
    "install": {"status": "pass", "text": "Pass (ZIP)"},
    "brainstorm": {"status": "completed", "text": "Completed with direct-dispatch recovery"},
    "draft": {"status": "completed"},
    "review": {"status": "partial", "text": "Partial: stages 5–7"},
    "parent_turn_isolation": {"status": "unverified", "text": "Unverified; #105"},
    "instruction_file_exclusion": {"status": "not_tested", "text": "Not tested; #105"}
  },
  "notes": "Usage limit interrupted stage 8. ..."
}
```

## Alternatives Considered

### Alternative A: YAML record

- **Pros**: easier to hand-edit long notes. `pyyaml` is already pinned for
  tests.
- **Cons**: adds a parser dependency to a script that otherwise needs only
  the standard library, and YAML coerces values such as dates and versions.
- **Reason for Rejection**: rejected by author. JSON matches @n3wth's
  suggestion on #600 and keeps versions such as `2.1.308` as strings.

### Alternative B: JSON Schema file with the `jsonschema` package

- **Pros**: a standard schema that editors can use.
- **Cons**: adds a dependency to the hash-pinned CI requirements and cannot
  express the `not_run` rule or the label prefix without custom code.
- **Reason for Rejection**: rejected by author. Plain Python checks cover
  every rule offline.

### Alternative C: Validate the Markdown table only

- **Pros**: no new file.
- **Cons**: statuses stay mixed with free text, and the record stays hard to
  compare or reuse.
- **Reason for Rejection**: rejected by author. It does not meet the #600
  goal of a machine-readable record.

--------------------------------------------------------------------------------

## Non-Functional Requirements

- **Rollout & Rollback**: the table text stays the same apart from one cell
  (see Open Questions). Rolling back removes the markers, the record, the
  script, and the test.

### Additional Resources

- [#600](https://github.com/google/elephant-goldfish-model/issues/600)
- [#527](https://github.com/google/elephant-goldfish-model/issues/527), which links verification evidence from the support guide
- [TESTING.md harness test record](../../TESTING.md#harness-test-record)

### Future Improvements

- **Support guide**: generate or check the status table in
  [docs/harnesses.md](../harnesses.md) from the same record.
- **Site**: show the record on the website without a second copy.

--------------------------------------------------------------------------------

## Detailed Implementation Plan

### Target Files to Create/Modify

#### 1. `docs/verification/host_support.json` (Create)

- **Type / Scope**: data.
- **Proposed Changes**: one entry for each current table row, in the same
  order, with the fields above.

#### 2. `scripts/host_support.py` (Create)

- **Type / Scope**: Python script, standard library only.
- **Proposed Changes**: `validate(record) -> list[str]`,
  `render(record) -> str`, `check(root) -> list[str]`, and
  `write(root) -> list[str]`. With no arguments it checks; with `--write` it
  regenerates the table and writes nothing when the record is invalid.

#### 3. `TESTING.md` (Modify)

- **Type / Scope**: documentation.
- **Proposed Changes**: wrap the table in the two markers, point contributors
  to the record and command, and define `Completed`, `Failed`, and
  `Unsupported`.

#### 4. `tests/unit/test_host_support.py` (Create)

- **Type / Scope**: unit tests.
- **Proposed Changes**: the checked-in record is valid and the table is
  current; each invalid field, status, and shape is rejected; `not_run`
  coverage; duplicate entries; stale tables; missing markers; and `--write`
  preserving text outside the markers.

### Verification Plan

- **Unit Tests**: `python -m pytest tests/unit`
- **Static Analysis & Linting**: `ruff check .`
- **E2E/Integration**: none. No model workflow runs.
