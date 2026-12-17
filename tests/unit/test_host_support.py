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

"""The host support record validates offline and matches its TESTING.md table."""

import copy
import json
from pathlib import Path
import runpy
import shutil

import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def hs() -> dict:
  return runpy.run_path(str(ROOT / "scripts/host_support.py"))


@pytest.fixture
def record(hs: dict) -> dict:
  return hs["load"](ROOT)


@pytest.fixture
def repo(hs: dict, tmp_path: Path) -> Path:
  for path in (hs["RECORD"], hs["TESTING"]):
    (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(ROOT / path, tmp_path / path)
  return tmp_path


def _save(hs: dict, root: Path, record: dict) -> None:
  (root / hs["RECORD"]).write_text(json.dumps(record, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def test_checked_in_record_is_valid_and_table_is_current(hs: dict) -> None:
  assert hs["check"](ROOT) == []


def test_every_host_records_each_check_separately(hs: dict, record: dict) -> None:
  names = [name for name, _ in hs["CHECKS"]]
  for host in record["hosts"]:
    assert list(host["results"]) == names


def test_write_is_a_no_op_on_a_current_table(hs: dict, repo: Path) -> None:
  before = (repo / hs["TESTING"]).read_text(encoding="utf-8")
  assert hs["write"](repo) == []
  assert (repo / hs["TESTING"]).read_text(encoding="utf-8") == before


def test_text_outside_the_markers_is_preserved(hs: dict, repo: Path, record: dict) -> None:
  path = repo / hs["TESTING"]
  head, _, tail = hs["_split"](path.read_text(encoding="utf-8"))
  record["hosts"][0]["notes"] = "Changed note."
  _save(hs, repo, record)
  assert hs["write"](repo) == []
  new_head, table, new_tail = hs["_split"](path.read_text(encoding="utf-8"))
  assert (new_head, new_tail) == (head, tail)
  assert "| Changed note. |" in table


def test_check_reports_a_stale_table(hs: dict, repo: Path, record: dict) -> None:
  record["hosts"][0]["version"] = "9.9.9"
  _save(hs, repo, record)
  [error] = hs["check"](repo)
  assert "table differs" in error and "--write" in error
  assert hs["write"](repo) == []
  assert hs["check"](repo) == []


def test_default_cell_text_is_the_status_label(hs: dict) -> None:
  assert hs["_cell"]({"status": "not_tested"}) == "Not tested"
  assert hs["_cell"]({"status": "pass", "text": "Pass (fixture)"}) == "Pass (fixture)"


def _set(path: list, value: object):
  def mutate(host: dict) -> None:
    target = host
    for key in path[:-1]:
      target = target[key]
    target[path[-1]] = value
  return mutate


def _drop(path: list):
  def mutate(host: dict) -> None:
    target = host
    for key in path[:-1]:
      target = target[key]
    del target[path[-1]]
  return mutate


@pytest.mark.parametrize(
    ("mutate", "message"),
    [
        (_set(["results", "review", "status"], "passed"), "must be one of"),
        (_set(["results", "review", "text"], "Partial: stages 5-7"), "must start with 'Pass'"),
        (_set(["results", "review", "extra"], True), "unknown key 'extra'"),
        (_drop(["results", "draft"]), "missing 'draft'"),
        (_set(["results", "speed"], {"status": "pass"}), "unknown check 'speed'"),
        (_drop(["notes"]), "missing 'notes'"),
        (_set(["notes"], "a | b"), "must not contain '|'"),
        (_set(["notes"], "line\nbreak"), "must not contain '|'"),
        (_set(["harness"], ""), "non-empty string"),
        (_set(["date"], "2026-13-01"), "YYYY-MM-DD"),
        (_set(["date"], "Oct 22"), "YYYY-MM-DD"),
        (_set(["evidence_commit"], "XYZ"), "hex"),
        (_set(["package_revision"], ""), "non-empty string"),
        (_set(["results", "review", "evidence"], ["ftp://x"]), "https URLs"),
        (_set(["evidence"], ["http://example.com"]), "https URLs"),
        (_set(["evidence"], []), "https URLs"),
        (_set(["evidence"], ["https://a.example", "https://a.example"]), "repeat"),
        (_set(["owner"], "someone"), "unknown key 'owner'"),
        (_set(["results"], []), "results: must be an object"),
    ],
)
def test_invalid_host_is_rejected(hs: dict, record: dict, mutate, message: str) -> None:
  # Claude Code records a pass in every column, so any mutation is the only error.
  bad = copy.deepcopy(record)
  [host] = [h for h in bad["hosts"] if h["harness"] == "Claude Code"]
  mutate(host)
  errors = hs["validate"](bad)
  assert errors and any(message in error for error in errors), errors


def test_not_run_must_cover_every_workflow_check(hs: dict, record: dict) -> None:
  bad = copy.deepcopy(record)
  [host] = [h for h in bad["hosts"] if h["harness"] == "Claude Code"]
  host["results"]["draft"] = {"status": "not_run"}
  assert any("'not_run' means" in error for error in hs["validate"](bad))
  for name in ("brainstorm", "draft", "review", "parent_turn_isolation", "instruction_file_exclusion"):
    host["results"][name] = {"status": "not_run"}
  assert hs["validate"](bad) == []


def test_repeated_host_version_is_rejected(hs: dict, record: dict) -> None:
  bad = copy.deepcopy(record)
  bad["hosts"].append(copy.deepcopy(bad["hosts"][0]))
  assert any("repeats harness" in error for error in hs["validate"](bad))


@pytest.mark.parametrize(
    ("record", "message"),
    [
        ([], "must be an object"),
        ({"hosts": [{}]}, "schema_version: must be 1"),
        ({"schema_version": 1, "hosts": []}, "non-empty list"),
        ({"schema_version": 1, "hosts": [{}], "extra": 1}, "unknown key 'extra'"),
    ],
)
def test_invalid_record_shape_is_rejected(hs: dict, record: object, message: str) -> None:
  assert any(message in error for error in hs["validate"](record))


def test_write_changes_nothing_when_the_record_is_invalid(hs: dict, repo: Path, record: dict) -> None:
  before = (repo / hs["TESTING"]).read_text(encoding="utf-8")
  record["schema_version"] = 2
  _save(hs, repo, record)
  assert hs["write"](repo)
  assert (repo / hs["TESTING"]).read_text(encoding="utf-8") == before


@pytest.mark.parametrize("marker", ["START", "END"])
def test_missing_marker_is_an_error(hs: dict, repo: Path, marker: str) -> None:
  path = repo / hs["TESTING"]
  path.write_text(path.read_text(encoding="utf-8").replace(hs[marker], ""), encoding="utf-8")
  [error] = hs["check"](repo)
  assert "host-support-record" in error


def test_main_exit_codes(hs: dict, repo: Path, record: dict, capsys: pytest.CaptureFixture) -> None:
  assert hs["main"](["--root", str(repo)]) == 0
  record["hosts"][0]["notes"] = "Changed note."
  _save(hs, repo, record)
  assert hs["main"](["--root", str(repo)]) == 1
  assert "table differs" in capsys.readouterr().err
  assert hs["main"](["--root", str(repo), "--write"]) == 0
  assert hs["main"](["--root", str(repo)]) == 0


def test_malformed_json_is_reported(hs: dict, repo: Path) -> None:
  (repo / hs["RECORD"]).write_text("{", encoding="utf-8")
  [error] = hs["check"](repo)
  assert str(hs["RECORD"]) in error
