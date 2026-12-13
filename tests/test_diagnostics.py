from lofi_focus_tui.diagnostics import DiagnosticCheck, format_diagnostics, run_diagnostics


def test_run_diagnostics_reports_core_checks(tmp_path):
    checks = run_diagnostics(
        config_path=tmp_path / "missing.toml",
        cache_dir=tmp_path / "cache",
        import_checker=lambda module: module == "sys",
        service_probe=lambda base_url: False,
    )

    by_name = {check.name: check for check in checks}

    assert set(by_name) == {
        "python",
        "config",
        "ace-step",
        "sounddevice",
        "generation settings",
        "cache",
        "outputs",
        "ace-step service",
        "device",
    }
    assert by_name["python"].status == "ok"
    assert by_name["config"].status == "ok"
    assert by_name["cache"].status == "ok"
    assert by_name["outputs"].status == "ok"
    assert by_name["device"].status == "ok"
    assert by_name["ace-step"].status == "warn"
    assert by_name["sounddevice"].status == "warn"
    assert by_name["generation settings"].status == "ok"
    service = by_name["ace-step service"]
    assert service.status == "warn"
    assert "uv run acestep-api" in service.message


def test_run_diagnostics_reports_failed_config(tmp_path):
    config_path = tmp_path / "config.toml"
    config_path.write_text("[generation]\nbackend = \"bad\"\n", encoding="utf-8")

    checks = run_diagnostics(
        config_path=config_path,
        cache_dir=tmp_path / "cache",
        import_checker=lambda module: False,
    )

    by_name = {check.name: check for check in checks}

    assert by_name["config"].status == "fail"


def test_format_diagnostics_outputs_status_lines():
    output = format_diagnostics(
        [
            DiagnosticCheck(name="python", status="ok", message="3.13"),
            DiagnosticCheck(name="ace-step", status="warn", message="not installed"),
        ]
    )

    assert "[ok] python: 3.13" in output
    assert "[warn] ace-step: not installed" in output


def test_run_diagnostics_warns_on_drifted_generation_settings(tmp_path):
    config_path = tmp_path / "config.toml"
    config_path.write_text(
        "[generation]\nbackend = \"ace-step-http\"\ninference_steps = 27\n"
        "guidance_scale = 15.0\n",
        encoding="utf-8",
    )

    checks = run_diagnostics(
        config_path=config_path,
        cache_dir=tmp_path / "cache",
        import_checker=lambda module: False,
        service_probe=lambda base_url: True,
    )

    by_name = {check.name: check for check in checks}
    settings = by_name["generation settings"]
    assert settings.status == "warn"
    assert "inference_steps=27" in settings.message
    assert "docs/ace-step.md" in settings.message
    assert by_name["ace-step service"].status == "ok"


def test_run_diagnostics_reports_reachable_service(tmp_path):
    config_path = tmp_path / "config.toml"
    config_path.write_text(
        "[generation]\nbackend = \"ace-step-http\"\n",
        encoding="utf-8",
    )
    probed = []

    checks = run_diagnostics(
        config_path=config_path,
        cache_dir=tmp_path / "cache",
        import_checker=lambda module: False,
        service_probe=lambda base_url: probed.append(base_url) or True,
    )

    by_name = {check.name: check for check in checks}
    assert by_name["ace-step service"].status == "ok"
    assert probed == ["http://127.0.0.1:8001"]


def test_run_diagnostics_distinguishes_wrong_service_on_the_port(tmp_path):
    config_path = tmp_path / "config.toml"
    config_path.write_text(
        "[generation]\nbackend = \"ace-step-http\"\n",
        encoding="utf-8",
    )

    checks = run_diagnostics(
        config_path=config_path,
        cache_dir=tmp_path / "cache",
        import_checker=lambda module: False,
        service_probe=lambda base_url: "wrong-service",
    )

    by_name = {check.name: check for check in checks}
    service = by_name["ace-step service"]
    assert service.status == "warn"
    assert "another HTTP service answers" in service.message
    assert "/release_task" in service.message


def test_run_diagnostics_warns_on_plaintext_remote_http_with_api_key(tmp_path):
    config_path = tmp_path / "config.toml"
    config_path.write_text(
        '[generation]\nbackend = "ace-step-http"\n'
        '[ace_step_http]\nbase_url = "http://192.0.2.5:8001"\napi_key = "secret"\n',
        encoding="utf-8",
    )
    config_path.chmod(0o600)

    checks = run_diagnostics(
        config_path=config_path,
        cache_dir=tmp_path / "cache",
        import_checker=lambda module: False,
        service_probe=lambda base_url: True,
    )

    by_name = {check.name: check for check in checks}
    assert by_name["transport"].status == "warn"
    assert "Bearer key travels in cleartext to 192.0.2.5" in by_name["transport"].message
    assert by_name["config permissions"].status == "ok"


def test_run_diagnostics_accepts_https_remote_service(tmp_path):
    config_path = tmp_path / "config.toml"
    config_path.write_text(
        '[generation]\nbackend = "ace-step-http"\n'
        '[ace_step_http]\nbase_url = "https://gpu.example:8443"\n',
        encoding="utf-8",
    )

    checks = run_diagnostics(
        config_path=config_path,
        cache_dir=tmp_path / "cache",
        import_checker=lambda module: False,
        service_probe=lambda base_url: True,
    )

    by_name = {check.name: check for check in checks}
    assert by_name["transport"].status == "ok"
    assert "config permissions" not in by_name


def test_run_diagnostics_warns_on_world_readable_config_with_api_key(tmp_path):
    config_path = tmp_path / "config.toml"
    config_path.write_text(
        '[generation]\nbackend = "mock"\n[runpod]\napi_key = "secret"\n',
        encoding="utf-8",
    )
    config_path.chmod(0o644)

    checks = run_diagnostics(
        config_path=config_path,
        cache_dir=tmp_path / "cache",
        import_checker=lambda module: False,
    )

    by_name = {check.name: check for check in checks}
    perms = by_name["config permissions"]
    assert perms.status == "warn"
    assert "chmod 600" in perms.message


def test_run_diagnostics_warns_on_disabled_enable_thinking(tmp_path):
    """Diagnostics warns when enable_thinking is False."""
    config_path = tmp_path / "config.toml"
    config_path.write_text(
        "[generation]\nbackend = \"ace-step-http\"\nenable_thinking = false\n",
        encoding="utf-8",
    )

    checks = run_diagnostics(
        config_path=config_path,
        cache_dir=tmp_path / "cache",
        import_checker=lambda module: False,
        service_probe=lambda base_url: True,
    )

    by_name = {check.name: check for check in checks}
    settings = by_name["generation settings"]
    assert settings.status == "warn"
    assert "enable_thinking=false" in settings.message
    assert "5Hz LM planning disabled" in settings.message


def test_run_diagnostics_ok_with_enable_thinking_true(tmp_path):
    """Diagnostics reports ok when enable_thinking is True (default)."""
    config_path = tmp_path / "config.toml"
    config_path.write_text(
        "[generation]\nbackend = \"ace-step-http\"\nenable_thinking = true\n",
        encoding="utf-8",
    )

    checks = run_diagnostics(
        config_path=config_path,
        cache_dir=tmp_path / "cache",
        import_checker=lambda module: False,
        service_probe=lambda base_url: True,
    )

    by_name = {check.name: check for check in checks}
    settings = by_name["generation settings"]
    assert settings.status == "ok"
    assert "enable_thinking" not in settings.message
