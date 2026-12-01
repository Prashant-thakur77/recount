"""The deploy workflow fails loudly and rolls back; the AWS setup always leaves a public URL."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = ROOT / ".github" / "workflows" / "deploy.yml"
SETUP = ROOT / "infra" / "aws-setup.sh"
VARIABLES = ("AWS_DEPLOY_ROLE", "AWS_ECR_REPOSITORY", "LAMBDA_FUNCTION", "AWS_REGION")


def _job() -> dict[str, Any]:
    job: dict[str, Any] = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))["jobs"]["deploy"]
    return job


def _step(name_part: str) -> tuple[int, dict[str, Any]]:
    for index, step in enumerate(_job()["steps"]):
        if name_part in step.get("name", ""):
            return index, step
    raise AssertionError(f"no step named like {name_part!r}")


def test_deploy_job_is_never_skipped_silently() -> None:
    assert "if" not in _job()


@pytest.mark.parametrize("missing", VARIABLES)
def test_a_missing_repository_variable_fails_the_deploy(missing: str) -> None:
    index, step = _step("Check the deploy configuration")
    assert index == 0
    env = {name: "set" for name in VARIABLES if name != missing}
    run = subprocess.run(
        ["bash", "-e", "-c", step["run"]],
        env={"PATH": os.environ["PATH"], **env},
        capture_output=True,
        text=True,
        check=False,
    )
    assert run.returncode != 0
    assert missing in run.stdout + run.stderr


def test_the_configuration_check_passes_when_every_variable_is_set() -> None:
    _, step = _step("Check the deploy configuration")
    run = subprocess.run(
        ["bash", "-e", "-c", step["run"]],
        env={"PATH": os.environ["PATH"], **{name: "set" for name in VARIABLES}},
        capture_output=True,
        text=True,
        check=False,
    )
    assert run.returncode == 0, run.stdout + run.stderr


def test_a_failed_release_is_rolled_back_to_the_recorded_image() -> None:
    record, record_step = _step("Record the live image")
    deploy, _ = _step("Deploy to Lambda")
    smoke, _ = _step("Smoke test")
    rollback, rollback_step = _step("Roll back")
    assert record < deploy < smoke < rollback
    assert "Code.ResolvedImageUri" in record_step["run"]
    assert "failure()" in rollback_step["if"]
    assert f"steps.{record_step['id']}.outputs.image" in rollback_step["if"]
    assert "update-function-code" in rollback_step["run"]
    assert "tools.smoke" in rollback_step["run"]  # the restored release is checked too


# A stand-in for the AWS CLI. The file $FAKE_URL_AUTH_FILE holds the function URL's auth type
# (empty: no URL yet), and creating or updating the URL changes it, as AWS would.
FAKE_AWS = r"""#!/usr/bin/env bash
echo "$*" >> "$CALLS"
AUTH_TYPE=$(cat "$FAKE_URL_AUTH_FILE")
case "$*" in
  "lambda create-function-url-config"*|"lambda update-function-url-config"*)
    case "$*" in *"--auth-type NONE"*) echo NONE > "$FAKE_URL_AUTH_FILE" ;; esac ;;
  "sts get-caller-identity"*) echo 123456789012 ;;
  "ecr get-login-password"*) echo token ;;
  "iam get-role"*"--query"*) echo arn:aws:iam::123456789012:role/r ;;
  "lambda get-function-url-config"*)
    [ -n "$AUTH_TYPE" ] || exit 255
    case "$*" in
      *AuthType*) echo "$AUTH_TYPE" ;;
      *FunctionUrl*) echo https://example.lambda-url.us-east-1.on.aws/ ;;
      *) echo "{\"AuthType\": \"$AUTH_TYPE\"}" ;;
    esac ;;
  "lambda get-policy"*) echo '{"Statement":[{"Sid":"public-url"},{"Sid":"public-invoke"}]}' ;;
esac
exit 0
"""


def _run_setup(tmp_path: Path, auth_type: str) -> list[str]:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    # The fake docker reads its piped password, as the real one does, so the pipe never breaks.
    fake_docker = '#!/usr/bin/env bash\n[ "$1" != login ] || cat >/dev/null\nexit 0\n'
    for name, body in {"aws": FAKE_AWS, "docker": fake_docker}.items():
        (bin_dir / name).write_text(body, encoding="utf-8")
        (bin_dir / name).chmod(0o755)
    calls = tmp_path / "calls.txt"
    calls.touch()
    url_auth = tmp_path / "url_auth.txt"
    url_auth.write_text(auth_type, encoding="utf-8")
    env = {
        "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
        "CALLS": str(calls),
        "FAKE_URL_AUTH_FILE": str(url_auth),
        "REPO": "owner/recount",
    }
    run = subprocess.run(
        ["bash", str(SETUP)],
        cwd=tmp_path,  # anything the script or the fakes write stays out of the checkout
        env=env,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        check=False,
    )
    assert run.returncode == 0, run.stdout + run.stderr
    return calls.read_text(encoding="utf-8").splitlines()


def test_setup_opens_an_existing_private_function_url(tmp_path: Path) -> None:
    calls = _run_setup(tmp_path, "AWS_IAM")
    assert any(
        call.startswith("lambda update-function-url-config") and "--auth-type NONE" in call
        for call in calls
    )
    assert not any(call.startswith("lambda create-function-url-config") for call in calls)


def test_setup_creates_a_public_url_when_there_is_none(tmp_path: Path) -> None:
    calls = _run_setup(tmp_path, "")
    assert any(
        call.startswith("lambda create-function-url-config") and "--auth-type NONE" in call
        for call in calls
    )


def test_setup_leaves_a_public_url_unchanged(tmp_path: Path) -> None:
    calls = _run_setup(tmp_path, "NONE")
    assert not any(call.startswith("lambda update-function-url-config") for call in calls)
    assert not any(call.startswith("lambda create-function-url-config") for call in calls)
