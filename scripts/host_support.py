# Copyright 2026 Google LLC
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     https://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""Validate the host support record and render its TESTING.md table.

The record in docs/verification/host_support.json is the source of truth.
Run with no arguments to check the record and the table, or with --write to
regenerate the table between the markers in TESTING.md.
"""

import argparse
import datetime
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
RECORD = Path("docs/verification/host_support.json")
TESTING = Path("TESTING.md")
START = "<!-- host-support-record:start -->"
END = "<!-- host-support-record:end -->"
SCHEMA_VERSION = 1

# Result keys in table order, with their column headings.
CHECKS = (
    ("install", "Install"),
    ("brainstorm", "Brainstorm"),
    ("draft", "Draft"),
    ("review", "Review"),
    ("parent_turn_isolation", "Parent-turn isolation"),
    ("instruction_file_exclusion", "Instruction-file exclusion"),
)
# Status values and the label each cell must start with.
STATUSES = {
    "pass": "Pass",
    "completed": "Completed",
    "partial": "Partial",
    "unverified": "Unverified",
    "not_tested": "Not tested",
    "not_run": "Not run",
    "failed": "Failed",
    "unsupported": "Unsupported",
}
REQUIRED_HOST_KEYS = ("harness", "version", "date", "results", "notes")
OPTIONAL_HOST_KEYS = ("package_revision", "evidence_commit", "evidence")
DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
COMMIT = re.compile(r"[0-9a-f]{7,40}")
EVIDENCE = re.compile(r"https://\S+")


def _text_errors(where: str, value: object) -> list[str]:
  """Returns errors for a value that must fit in one table cell."""
  if not isinstance(value, str) or not value.strip():
    return [f"{where}: must be a non-empty string"]
  if "|" in value or "\n" in value:
    return [f"{where}: must not contain '|' or a line break"]
  return []


def _evidence_errors(where: str, evidence: object) -> list[str]:
  """Returns errors for a list of evidence links."""
  if not (
      isinstance(evidence, list)
      and evidence
      and all(isinstance(url, str) and EVIDENCE.fullmatch(url) for url in evidence)
  ):
    return [f"{where}: must be a non-empty list of https URLs"]
  if len(set(evidence)) != len(evidence):
    return [f"{where}: must not repeat a URL"]
  return []


def _result_errors(where: str, result: object) -> list[str]:
  """Returns errors for one check result."""
  if not isinstance(result, dict):
    return [f"{where}: must be an object"]
  errors = [
      f"{where}: unknown key {key!r}" for key in result if key not in ("status", "text", "evidence")
  ]
  if "evidence" in result:
    errors += _evidence_errors(f"{where}.evidence", result["evidence"])
  status = result.get("status")
  if status not in STATUSES:
    return errors + [f"{where}.status: must be one of {', '.join(STATUSES)}"]
  if "text" in result:
    text_errors = _text_errors(f"{where}.text", result["text"])
    if not text_errors and not result["text"].startswith(STATUSES[status]):
      text_errors.append(f"{where}.text: must start with {STATUSES[status]!r}")
    errors += text_errors
  return errors


def _host_errors(where: str, host: object) -> list[str]:
  """Returns errors for one host entry."""
  if not isinstance(host, dict):
    return [f"{where}: must be an object"]
  errors = [f"{where}: missing {key!r}" for key in REQUIRED_HOST_KEYS if key not in host]
  errors += [
      f"{where}: unknown key {key!r}"
      for key in host
      if key not in REQUIRED_HOST_KEYS + OPTIONAL_HOST_KEYS
  ]
  for key in ("harness", "version", "notes", "package_revision"):
    if key in host:
      errors += _text_errors(f"{where}.{key}", host[key])
  if "date" in host:
    date = host["date"]
    try:
      if not (isinstance(date, str) and DATE.fullmatch(date)):
        raise ValueError
      datetime.date.fromisoformat(date)
    except ValueError:
      errors.append(f"{where}.date: must be a YYYY-MM-DD date")
  if "evidence_commit" in host and not (
      isinstance(host["evidence_commit"], str) and COMMIT.fullmatch(host["evidence_commit"])
  ):
    errors.append(f"{where}.evidence_commit: must be 7 to 40 lowercase hex characters")
  if "evidence" in host:
    errors += _evidence_errors(f"{where}.evidence", host["evidence"])
  results = host.get("results")
  if "results" in host and not isinstance(results, dict):
    return errors + [f"{where}.results: must be an object"]
  if isinstance(results, dict):
    names = [name for name, _ in CHECKS]
    errors += [f"{where}.results: missing {name!r}" for name in names if name not in results]
    errors += [f"{where}.results: unknown check {key!r}" for key in results if key not in names]
    for name in names:
      if name in results:
        errors += _result_errors(f"{where}.results.{name}", results[name])
    workflow = [results.get(name, {}) for name in names[1:]]
    statuses = [result.get("status") for result in workflow if isinstance(result, dict)]
    if "not_run" in statuses and set(statuses) != {"not_run"}:
      errors.append(
          f"{where}.results: 'not_run' means the workflows did not run, so every"
          " check after install must be 'not_run'"
      )
  return errors


def validate(record: object) -> list[str]:
  """Returns every schema error in a parsed record; empty when valid."""
  if not isinstance(record, dict):
    return ["record: must be an object"]
  errors = [f"record: unknown key {key!r}" for key in record if key not in ("schema_version", "hosts")]
  if record.get("schema_version") != SCHEMA_VERSION:
    errors.append(f"record.schema_version: must be {SCHEMA_VERSION}")
  hosts = record.get("hosts")
  if not isinstance(hosts, list) or not hosts:
    return errors + ["record.hosts: must be a non-empty list"]
  seen = set()
  for index, host in enumerate(hosts):
    where = f"hosts[{index}]"
    errors += _host_errors(where, host)
    if isinstance(host, dict):
      key = (host.get("harness"), host.get("version"))
      if key in seen:
        errors.append(f"{where}: repeats harness {key[0]!r} version {key[1]!r}")
      seen.add(key)
  return errors


def _cell(result: dict) -> str:
  """Returns the table text for one check result."""
  return result.get("text", STATUSES[result["status"]])


def render(record: dict) -> str:
  """Returns the Markdown table for a valid record, ending in a newline."""
  headings = ["Harness", "Version", "Date"] + [title for _, title in CHECKS] + ["Notes"]
  lines = [
      "| " + " | ".join(headings) + " |",
      "|" + " --- |" * len(headings),
  ]
  for host in record["hosts"]:
    cells = [host["harness"], host["version"], host["date"]]
    cells += [_cell(host["results"][name]) for name, _ in CHECKS]
    cells.append(host["notes"])
    lines.append("| " + " | ".join(cells) + " |")
  return "\n".join(lines) + "\n"


def _split(text: str) -> tuple[str, str, str]:
  """Splits TESTING.md text around the generated table, or raises ValueError."""
  start = text.find(START + "\n")
  end = text.find("\n" + END)
  if text.count(START) != 1 or text.count(END) != 1 or start < 0 or end < start:
    raise ValueError(f"{TESTING}: expected {START} and then {END}, each on its own line")
  body = start + len(START) + 1
  return text[:body], text[body:end + 1], text[end + 1:]


def load(root: Path) -> object:
  """Returns the parsed record under a repository root."""
  return json.loads((root / RECORD).read_text(encoding="utf-8"))


def check(root: Path) -> list[str]:
  """Returns errors in the record and in the generated TESTING.md table."""
  try:
    record = load(root)
  except (OSError, json.JSONDecodeError) as error:
    return [f"{RECORD}: {error}"]
  errors = validate(record)
  if errors:
    return errors
  try:
    _, table, _ = _split((root / TESTING).read_text(encoding="utf-8"))
  except (OSError, ValueError) as error:
    return [str(error)]
  if table != render(record):
    return [f"{TESTING}: table differs from {RECORD}; run python scripts/host_support.py --write"]
  return []


def write(root: Path) -> list[str]:
  """Regenerates the TESTING.md table; returns errors and writes nothing on error."""
  try:
    record = load(root)
  except (OSError, json.JSONDecodeError) as error:
    return [f"{RECORD}: {error}"]
  errors = validate(record)
  if errors:
    return errors
  path = root / TESTING
  try:
    head, _, tail = _split(path.read_text(encoding="utf-8"))
  except (OSError, ValueError) as error:
    return [str(error)]
  path.write_text(head + render(record) + tail, encoding="utf-8")
  return []


def main(argv: list[str] | None = None) -> int:
  parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
  parser.add_argument("--write", action="store_true", help="regenerate the TESTING.md table")
  parser.add_argument("--root", type=Path, default=ROOT, help=argparse.SUPPRESS)
  args = parser.parse_args(argv)
  errors = write(args.root) if args.write else check(args.root)
  for error in errors:
    print(error, file=sys.stderr)
  return 1 if errors else 0


if __name__ == "__main__":
  sys.exit(main())
