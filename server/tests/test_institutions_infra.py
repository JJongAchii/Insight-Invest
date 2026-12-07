"""기관 리서치 '자료' 화면의 배포 계약 — 폴러는 수집기 문서를 읽고 자기 투영만 쓰며, API는 서명용 읽기와 상태 파일 하나만 더한다."""

import re
from pathlib import Path

ROOT = Path(__file__).parents[2]
TEMPLATE = (ROOT / "infra/template.yaml").read_text(encoding="utf-8")
DEPLOY = (ROOT / ".github/workflows/deploy.yml").read_text(encoding="utf-8")


def block(start, end):
    after = TEMPLATE.split(f"  {start}:", 1)[1]
    return after.split(f"  {end}:", 1)[0] if end != "Outputs" else after.split("\nOutputs:", 1)[0]


def _resources(text):
    return re.findall(r"arn:(?:aws|\$\{AWS::Partition\}):s3:::\$\{DataBucket\}/([^\s]+)", text)


def statement(text, sid):
    return text.split(f"- Sid: {sid}\n", 1)[1].split("- Sid: ", 1)[0]


def test_poller_role_reads_institutions_and_writes_only_its_projection():
    role = block("InstitutionsPollerRole", "InstitutionsPollerLogGroup")

    assert set(_resources(statement(role, "ReadCollectorDocumentsAndProjection"))) == {
        "institutions/docs/*",
        "institutions/raw/*",
        "institutions/health/*",
        "app/institutions/*",
    }
    assert _resources(statement(role, "WriteProjectionAndText")) == ["app/institutions/*"]
    assert "s3:DeleteObject" not in role
    assert "s3:*" not in TEMPLATE


def test_poller_role_reads_alert_settings_and_writes_push_receipts():
    role = block("InstitutionsPollerRole", "InstitutionsPollerLogGroup")
    receipts = {"app/notification_subscriptions.parquet", "app/notification_deliveries.parquet"}

    assert set(_resources(statement(role, "ReadAlertSettingsAndPushState"))) == {
        "app/institutions_alerts.json",
        *receipts,
    }
    assert set(_resources(statement(role, "WritePushReceipts"))) == receipts
    # The settings file is missing until alerts are first saved; listing rights on it make S3
    # answer 404 (alerts off) rather than 403 (an error every run).
    listing = statement(role, "ListInstitutionsAndProjection")
    assert re.findall(r"^\s+- (\S+)$", listing, flags=re.M) == [
        "institutions/docs/*",
        "institutions/health/*",
        "app/institutions/*",
        "app/institutions_alerts.json",
        "app/notification_*",
    ]
    writes = _resources(statement(role, "WriteProjectionAndText")) + _resources(
        statement(role, "WritePushReceipts")
    )
    assert "app/institutions_alerts.json" not in writes  # the reader's settings: read only


def test_poller_function_has_push_keys():
    function = block("InstitutionsPollerFunction", "InstitutionsPollerSchedule")
    for expected in (
        "APP_DATA: !Sub s3://${DataBucket}/app",
        "WEB_PUSH_PUBLIC_KEY: !Ref WebPushPublicKey",
        "WEB_PUSH_PRIVATE_KEY: !Ref WebPushPrivateKey",
        "WEB_PUSH_SUBJECT: !Ref WebPushSubject",
    ):
        assert expected in function, expected


def test_api_role_signs_raw_reads_and_writes_only_the_state_file():
    read, writes = block("ApiRole", "ApiFunction").split(
        "Action: [s3:PutObject, s3:DeleteObject]", 1
    )

    assert "institutions/raw/*" in _resources(read)
    assert "app/institutions_read_state.parquet" in _resources(writes)
    assert "app/institutions/*" not in _resources(writes)
    assert not any(r.startswith("institutions/") for r in _resources(writes))


def test_poller_function_uses_the_shared_image_and_its_own_schedule():
    function = block("InstitutionsPollerFunction", "InstitutionsPollerSchedule")
    for expected in (
        "Code: { ImageUri: !Ref ImageUri }",
        'ImageConfig: { Command: ["app.institutions_poller.handler"] }',
        "Role: !GetAtt InstitutionsPollerRole.Arn",
        "MemorySize: 1536",
        "Timeout: 900",
        "ReservedConcurrentExecutions: 1",
        "INSTITUTIONS_BUCKET: !Ref DataBucket",
        "DependsOn: InstitutionsPollerLogGroup",
    ):
        assert expected in function, expected
    schedule = block("InstitutionsPollerSchedule", "InstitutionsPollerInvokePermission")
    # The quant-data collector runs at :03/:13/...; project five minutes later.
    assert "ScheduleExpression: cron(8/10 * * * ? *)" in schedule
    assert "Arn: !GetAtt InstitutionsPollerFunction.Arn" in schedule
    permission = block("InstitutionsPollerInvokePermission", "InstitutionsPollerInvokeConfig")
    assert "SourceArn: !GetAtt InstitutionsPollerSchedule.Arn" in permission
    log_group = block("InstitutionsPollerLogGroup", "InstitutionsPollerFunction")
    assert "/aws/lambda/insight-invest-institutions-poller" in log_group
    assert "RetentionInDays: 14" in log_group


def test_api_function_knows_the_institutions_bucket():
    assert "INSTITUTIONS_BUCKET: !Ref DataBucket" in block("ApiFunction", "ApiUrl")


def test_deploy_smoke_runs_the_poller_and_checks_the_library_api():
    assert "--function-name insight-invest-institutions-poller" in DEPLOY
    # The first projection extracts every document; the CLI must wait and must not re-invoke.
    smoke = DEPLOY.split("--function-name insight-invest-institutions-poller", 1)[0].rsplit(
        "\n", 2
    )[-1]
    assert "AWS_MAX_ATTEMPTS=1" in smoke
    assert "--cli-read-timeout 910" in DEPLOY
    # An alert step that errors (rights, keys) never fails the poller, so the smoke checks it.
    assert '(.alerts | has("error") | not)' in DEPLOY
    # Nor does a stance comparison that raises; it only says so in the alert step's summary.
    assert '(.alerts | has("stances_error") | not)' in DEPLOY
    assert "/institutions/status" in DEPLOY
    assert '.paths["/institutions/docs"].get' in DEPLOY
    assert '.paths["/institutions/docs/{doc_id}/archive"].get' in DEPLOY


def test_poller_failures_are_not_retried_by_lambda():
    # EventBridge invokes asynchronously; Lambda would retry a killed run twice more otherwise.
    config = block("InstitutionsPollerInvokeConfig", "Outputs")
    assert "Type: AWS::Lambda::EventInvokeConfig" in config
    assert "FunctionName: !Ref InstitutionsPollerFunction" in config
    assert "Qualifier: $LATEST" in config
    assert "MaximumRetryAttempts: 0" in config


def test_deploy_smoke_retries_a_throttled_poller_invoke():
    # A scheduled run can hold the single concurrency slot when the smoke invokes the poller.
    before = DEPLOY.split("--function-name insight-invest-institutions-poller", 1)[0]
    loop = before.rsplit("\n", 2)[-2]  # the line right above the invoke
    # A scheduled run can hold the one concurrency slot for up to 900 s.
    assert "for attempt in $(seq 1 17); do" in loop
    after = DEPLOY.split("--function-name insight-invest-institutions-poller", 1)[1]
    assert '[ "$attempt" = 17 ] && exit 1' in after.split("jq -e", 1)[0]
    assert "sleep 60" in after.split("jq -e", 1)[0]


def test_api_role_reads_and_writes_the_alert_settings():
    read, writes = block("ApiRole", "ApiFunction").split(
        "Action: [s3:PutObject, s3:DeleteObject]", 1
    )

    assert "app/*" in _resources(read)
    assert "app/institutions_alerts.json" in _resources(writes)


def test_poller_function_gets_the_model_key_and_its_own_budget():
    function = block("InstitutionsPollerFunction", "InstitutionsPollerSchedule")

    assert "OPENAI_API_KEY: !Ref OpenAIApiKey" in function
    assert 'INSTITUTIONS_ANALYSIS_MONTHLY_BUDGET_USD: "10.00"' in function


def test_deploy_smoke_checks_the_analysis_step():
    assert '(.analysis | has("error") | not)' in DEPLOY
    assert '.analysis.reason != "missing_api_key"' in DEPLOY
    assert ".analysis.provider_error == null" in DEPLOY  # a key, quota or schema refusal


def test_company_workload_can_only_read_request_and_write_its_results():
    provision = block("MarketDeskInstitutionFallbackAccess", "ApiRole")
    assert "Roles: [!Ref MarketDeskPublisherRole]" in provision
    assert "Users:" not in provision
    read, write = provision.split("Action: s3:PutObject", 1)
    assert _resources(read.split("Action: s3:GetObject", 1)[1]) == [
        "app/institutions/analysis/codex/request.json",
        "app/institutions/analysis/codex/results/*",
    ]
    assert _resources(write) == ["app/institutions/analysis/codex/results/*"]
