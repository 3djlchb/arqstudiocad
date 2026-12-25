"""The CI workflows keep ADR 0037's hardening: a read-only token, every
action pinned to a commit, checkouts without stored credentials, the Python
audit, and Dependabot keeping the pins current; and every job stops at a
time limit of its own."""

import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
GITHUB = ROOT / ".github"
WORKFLOWS = sorted((GITHUB / "workflows").glob("*.yml"))

#: ``uses: owner/repo@<40 hex digits>  # vX.Y.Z``
PINNED = re.compile(r"^\s*- uses: [\w.-]+/[\w./-]+@[0-9a-f]{40}  # v\d+\.\d+\.\d+$")


def test_there_are_workflows_to_check() -> None:
    assert {w.name for w in WORKFLOWS} >= {"ci.yml", "packages.yml"}


@pytest.mark.parametrize("workflow", WORKFLOWS, ids=lambda w: w.name)
def test_the_token_only_reads(workflow: Path) -> None:
    text = workflow.read_text(encoding="utf-8")
    assert re.search(r"(?m)^permissions:\n  contents: read\n", text), "top-level read-only token"
    assert not re.search(r"(?m)^\s+\w[\w-]*: write$", text), "no job asks for write access"


@pytest.mark.parametrize("workflow", WORKFLOWS, ids=lambda w: w.name)
def test_every_action_is_pinned_to_a_commit(workflow: Path) -> None:
    uses = [line for line in workflow.read_text(encoding="utf-8").splitlines() if "uses:" in line]
    assert uses, "a workflow with no actions checks nothing"
    loose = [line.strip() for line in uses if not PINNED.match(line)]
    assert not loose, f"pin these to a commit SHA, release in a comment: {loose}"


@pytest.mark.parametrize("workflow", WORKFLOWS, ids=lambda w: w.name)
def test_checkouts_keep_no_credentials(workflow: Path) -> None:
    lines = workflow.read_text(encoding="utf-8").splitlines()
    checkouts = [i for i, line in enumerate(lines) if "- uses: actions/checkout@" in line]
    assert checkouts
    for i in checkouts:
        assert lines[i + 1].strip() == "with:", lines[i]
        assert lines[i + 2].strip() == "persist-credentials: false", lines[i]


def test_ci_audits_every_locked_python_package() -> None:
    text = (GITHUB / "workflows" / "ci.yml").read_text(encoding="utf-8")
    assert "uv export --locked --no-emit-project" in text
    assert re.search(r"uvx pip-audit@\d+\.\d+\.\d+ --strict --require-hashes", text)


def test_dependabot_keeps_the_pinned_actions_current() -> None:
    text = (GITHUB / "dependabot.yml").read_text(encoding="utf-8")
    assert "package-ecosystem: github-actions" in text


def test_the_security_policy_says_how_to_report() -> None:
    text = (ROOT / "SECURITY.md").read_text(encoding="utf-8")
    assert "security/advisories/new" in text
    assert "## Principles for what is not built yet" in text


def test_the_fuzzers_read_the_application_s_acadrust() -> None:
    def patch(path: Path) -> list[str]:
        text = path.read_text(encoding="utf-8")
        return re.findall(r"(?m)^acadrust = \{ git = .*\}$", text)

    root = patch(ROOT / "Cargo.toml")
    assert len(root) == 1, "the root Cargo.toml patches AcadRust once"
    assert patch(ROOT / "fuzz" / "Cargo.toml") == root, "fuzz/Cargo.toml: the same AcadRust"


def test_the_fuzzers_run_weekly_on_a_pinned_nightly() -> None:
    toolchain = (ROOT / "fuzz" / "rust-toolchain.toml").read_text(encoding="utf-8")
    assert re.search(r'(?m)^channel = "nightly-\d{4}-\d{2}-\d{2}"$', toolchain)
    workflow = (GITHUB / "workflows" / "fuzz.yml").read_text(encoding="utf-8")
    assert "schedule:" in workflow
    assert "target: [read_dwg, read_dxf]" in workflow


def test_an_action_is_pinned_to_the_same_commit_everywhere() -> None:
    pins: dict[str, set[str]] = {}
    for workflow in WORKFLOWS:
        for found in re.finditer(r"- uses: ([\w./-]+)@(\w+)", workflow.read_text(encoding="utf-8")):
            pins.setdefault(found[1], set()).add(found[2])
    apart = {action: commits for action, commits in pins.items() if len(commits) > 1}
    assert not apart, f"one commit per action in every workflow: {apart}"


@pytest.mark.parametrize("workflow", WORKFLOWS, ids=lambda w: w.name)
def test_every_job_has_a_time_limit(workflow: Path) -> None:
    # A hung runner otherwise holds a pull request for GitHub's six hours.
    text = workflow.read_text(encoding="utf-8")
    jobs_text = text[text.index("\njobs:\n") :]
    # Each job is a key two spaces in, up to the next one.
    jobs = re.split(r"(?m)^  (?=[\w-]+:$)", jobs_text)[1:]
    assert jobs, "a workflow with no jobs"
    for job in jobs:
        name = job.split(":", 1)[0]
        limit = re.search(r"(?m)^    timeout-minutes: (.+)$", job)
        assert limit, f"give job {name} a timeout-minutes"
        value = limit.group(1)
        if value.isdigit():
            assert 5 <= int(value) <= 360, f"{name}: {value} minutes"


def macos_jobs(event: str) -> list[str]:
    """The macOS jobs of ci.yml for ``event``, from its matrices."""
    text = (GITHUB / "workflows" / "ci.yml").read_text(encoding="utf-8")
    assert text.count("        os: [ubuntu-24.04, windows-2025, macos-15]\n") == 2
    assert text.count('        python: ["3.12", "3.13", "3.14"]\n') == 1
    excludes = re.findall(r"(?m)^        exclude: \$\{\{ (.+) \}\}$", text)
    assert len(excludes) == 2, "the rust and the python jobs each exclude by event"
    left_out = []
    for exclude in excludes:
        *by_event, otherwise = exclude.split(" || ")
        assert otherwise == "fromJSON('[]')", "any other event excludes nothing"
        chosen: list[dict[str, str]] = []
        for choice in by_event:
            found = re.fullmatch(r"github\.event_name == '(\w+)' && fromJSON\('(.+)'\)", choice)
            assert found, choice
            if found[1] == event:
                chosen = json.loads(found[2])
        assert all(entry["os"] == "macos-15" for entry in chosen), "only macOS is left out"
        left_out.append(chosen)
    rust, python = left_out
    jobs = [] if {"os": "macos-15"} in rust else ["rust"]
    for version in ("3.12", "3.13", "3.14"):
        # GitHub leaves out what matches every key an entry gives.
        if not any(entry.get("python", version) == version for entry in python):
            jobs.append(version)
    return jobs


def test_macos_runs_whole_once_a_day_and_not_at_every_push_to_main() -> None:
    # macOS arm64 runners are short, and a job not taken in 15 minutes is
    # cancelled: a push to main asks for none, so that the next pull request
    # has them.
    assert macos_jobs("pull_request") == ["rust", "3.12"]
    assert macos_jobs("push") == []
    assert macos_jobs("schedule") == ["rust", "3.12", "3.13", "3.14"]
    assert macos_jobs("workflow_dispatch") == ["rust", "3.12", "3.13", "3.14"]


def test_ci_runs_once_a_day_and_a_push_does_not_cancel_that_run() -> None:
    text = (GITHUB / "workflows" / "ci.yml").read_text(encoding="utf-8")
    assert re.search(r'(?m)^  schedule:\n(?:    #.*\n)*    - cron: "\d+ \d+ \* \* \*"$', text)
    assert "  group: ci-${{ github.event_name }}-${{ github.ref }}\n" in text
