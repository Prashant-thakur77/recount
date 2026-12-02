"""The deploy workflow fails loudly and rolls back; the AWS setup always leaves a public URL."""

from __future__ import annotations

import json
import os
import shutil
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
  "lambda get-policy"*)
    [ "$FAKE_AWS_MODE" != no-policy ] || exit 255
    echo '{"Statement":[{"Sid":"public-url"},{"Sid":"public-invoke"}]}' ;;
  "lambda remove-permission"*) [ "$FAKE_AWS_MODE" != no-policy ] || exit 255 ;;
esac
exit 0
"""


def _run_setup(tmp_path: Path, auth_type: str, fake_aws: str = "") -> list[str]:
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
        "FAKE_AWS_MODE": fake_aws,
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


def _setup_calls(tmp_path: Path, fake_aws: str = "") -> list[str]:
    return _run_setup(tmp_path, "NONE", fake_aws)


def test_setup_replaces_the_public_access_statements_even_when_present(tmp_path: Path) -> None:
    """Statements with the right names but stale conditions are removed and written again."""
    calls = _setup_calls(tmp_path)  # the fake policy already holds both statement names
    for sid, action in (
        ("public-url", "lambda:InvokeFunctionUrl --principal * --function-url-auth-type NONE"),
        ("public-invoke", "lambda:InvokeFunction --principal * --invoked-via-function-url"),
    ):
        removed = [i for i, c in enumerate(calls) if c.startswith("lambda remove-permission")
                   and f"--statement-id {sid}" in c]  # fmt: skip
        added = [i for i, c in enumerate(calls) if c.startswith("lambda add-permission")
                 and f"--statement-id {sid} --action {action}" in c]  # fmt: skip
        assert removed and added and removed[0] < added[0], (sid, calls)


def test_setup_adds_the_public_access_statements_when_there_are_none(tmp_path: Path) -> None:
    calls = _setup_calls(tmp_path, fake_aws="no-policy")
    assert sum(c.startswith("lambda add-permission") for c in calls) == 2


def test_the_lifecycle_rule_never_expires_the_live_or_rollback_image(tmp_path: Path) -> None:
    calls = _setup_calls(tmp_path)
    policy_call = next(c for c in calls if c.startswith("ecr put-lifecycle-policy"))
    rules = json.loads(policy_call.split("--lifecycle-policy-text ", 1)[1])["rules"]
    rules.sort(key=lambda rule: rule["rulePriority"])
    keep = rules[0]["selection"]
    assert keep["tagStatus"] == "tagged" and keep["tagPrefixList"] == ["keep-"]
    assert keep["countNumber"] >= 2  # keep-live and keep-rollback: never more than two images
    assert rules[-1]["selection"]["tagStatus"] == "any"


# A stand-in for the AWS CLI in the workflow's steps. FAKE_* variables choose its answers.
FAKE_DEPLOY_AWS = r"""#!/usr/bin/env bash
echo "$*" >> "$CALLS"
case "$*" in
  "lambda get-function "*) echo "123.dkr.ecr.us-east-1.amazonaws.com/recount@sha256:live" ;;
  "lambda get-function-url-config"*) echo https://example.lambda-url.us-east-1.on.aws/ ;;
  "lambda get-function-configuration"*)
    status=$(head -n 1 "$FAKE_STATUSES"); sed -i 1d "$FAKE_STATUSES"
    echo "${status:-Successful}" ;;
  "ecr batch-get-image"*)
    if [ -n "$FAKE_IMAGE_GONE" ]; then echo None
    else case "$*" in
      *MediaType*) echo application/vnd.oci.image.index.v1+json ;;
      *) echo '{"schemaVersion":2}' ;;
    esac; fi ;;
  "ecr put-image"*)
    if [ -n "$FAKE_TAG_EXISTS" ]; then
      echo "An error occurred (ImageAlreadyExistsException) when calling PutImage" >&2; exit 254
    fi ;;
esac
exit 0
"""


def _run_step(
    tmp_path: Path, name_part: str, statuses: tuple[str, ...] = (), **fake: str
) -> tuple[subprocess.CompletedProcess[str], list[str], str]:
    _, step = _step(name_part)
    shutil.copytree(ROOT / "infra", tmp_path / "infra")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    fakes = {"aws": FAKE_DEPLOY_AWS, "sleep": "#!/usr/bin/env bash\nexit 0\n",
             "uv": "#!/usr/bin/env bash\necho \"uv $*\" >> \"$CALLS\"\nexit 0\n"}  # fmt: skip
    for tool, body in fakes.items():
        (bin_dir / tool).write_text(body, encoding="utf-8")
        (bin_dir / tool).chmod(0o755)
    calls, outputs, status_file = (tmp_path / n for n in ("calls", "outputs", "statuses"))
    calls.touch()
    outputs.touch()
    status_file.write_text("".join(f"{s}\n" for s in statuses), encoding="utf-8")
    env = {
        "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
        "CALLS": str(calls),
        "GITHUB_OUTPUT": str(outputs),
        "FAKE_STATUSES": str(status_file),
        "FAKE_IMAGE_GONE": "",
        "FAKE_TAG_EXISTS": "",
        "IMAGE": "123.dkr.ecr.us-east-1.amazonaws.com/recount:abc123",
        "FUNCTION": "recount",
        "PREVIOUS": "123.dkr.ecr.us-east-1.amazonaws.com/recount@sha256:live",
        **fake,
    }
    run = subprocess.run(
        ["bash", "-e", "-o", "pipefail", "-c", step["run"]],
        cwd=tmp_path,
        env=env,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        check=False,
    )
    return run, calls.read_text("utf-8").splitlines(), outputs.read_text("utf-8")


def test_the_live_image_is_tagged_so_the_lifecycle_rule_keeps_it(tmp_path: Path) -> None:
    run, calls, outputs = _run_step(tmp_path, "Record the live image")
    assert run.returncode == 0, run.stdout + run.stderr
    assert "image=123.dkr.ecr.us-east-1.amazonaws.com/recount@sha256:live" in outputs
    assert any(
        c.startswith("ecr put-image --repository-name recount --image-tag keep-rollback")
        for c in calls
    ), calls
    assert any("imageDigest=sha256:live" in c for c in calls if c.startswith("ecr batch-get-image"))


def test_a_tag_the_image_already_has_is_not_an_error(tmp_path: Path) -> None:
    run, _, _ = _run_step(tmp_path, "Record the live image", FAKE_TAG_EXISTS="1")
    assert run.returncode == 0, run.stdout + run.stderr


def test_no_deploy_starts_without_an_image_to_roll_back_to(tmp_path: Path) -> None:
    run, _, outputs = _run_step(tmp_path, "Record the live image", FAKE_IMAGE_GONE="1")
    assert run.returncode != 0
    assert "image=" not in outputs
    assert "not in ECR" in run.stdout + run.stderr


def test_a_release_that_passes_is_kept_as_the_live_image(tmp_path: Path) -> None:
    smoke, _ = _step("Smoke test")
    keep, _ = _step("Keep the new live image")
    assert smoke < keep
    run, calls, _ = _run_step(tmp_path, "Keep the new live image")
    assert run.returncode == 0, run.stdout + run.stderr
    assert any(
        c.startswith("ecr put-image --repository-name recount --image-tag keep-live") for c in calls
    )
    assert any("imageTag=abc123" in c for c in calls if c.startswith("ecr batch-get-image"))


def test_the_rollback_waits_for_an_update_still_in_progress(tmp_path: Path) -> None:
    run, calls, _ = _run_step(tmp_path, "Roll back", statuses=("InProgress", "InProgress"))
    assert run.returncode == 0, run.stdout + run.stderr
    polls = [i for i, c in enumerate(calls) if c.startswith("lambda get-function-configuration")]
    update = next(i for i, c in enumerate(calls) if c.startswith("lambda update-function-code"))
    assert len(polls) == 3 and polls[-1] < update
    assert "--image-uri 123.dkr.ecr.us-east-1.amazonaws.com/recount@sha256:live" in calls[update]


def test_a_rollback_that_cannot_start_fails_loudly(tmp_path: Path) -> None:
    run, calls, _ = _run_step(tmp_path, "Roll back", statuses=("InProgress",) * 1000)
    assert run.returncode != 0
    assert not any(c.startswith("lambda update-function-code") for c in calls)
    assert "by hand" in run.stdout + run.stderr
