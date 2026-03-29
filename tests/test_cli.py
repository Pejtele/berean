# tests/test_cli.py
from click.testing import CliRunner
from berean.cli.main import cli


runner = CliRunner()


def test_cli_help():
    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert "Berean" in result.output


def test_cli_serve_help():
    result = runner.invoke(cli, ["serve", "--help"])
    assert result.exit_code == 0
    assert "--port" in result.output


def test_cli_ingest_help():
    result = runner.invoke(cli, ["ingest", "--help"])
    assert result.exit_code == 0
    assert "all" in result.output


def test_cli_word_help():
    result = runner.invoke(cli, ["word", "--help"])
    assert result.exit_code == 0


def test_cli_reverse_map_help():
    result = runner.invoke(cli, ["reverse-map", "--help"])
    assert result.exit_code == 0


def test_cli_concepts_help():
    result = runner.invoke(cli, ["concepts", "--help"])
    assert result.exit_code == 0


def test_cli_concept_help():
    result = runner.invoke(cli, ["concept", "--help"])
    assert result.exit_code == 0


def test_cli_ingest_catss_help():
    result = runner.invoke(cli, ["ingest", "catss", "--help"])
    assert result.exit_code == 0
    assert "--dry-run" in result.output


def test_cli_claim_help():
    result = runner.invoke(cli, ["claim", "--help"])
    assert result.exit_code == 0


def test_cli_claim_add_help():
    result = runner.invoke(cli, ["claim", "add", "--help"])
    assert result.exit_code == 0


def test_cli_claim_undertested_help():
    result = runner.invoke(cli, ["claim", "undertested", "--help"])
    assert result.exit_code == 0


def test_cli_claim_add_coverage_help():
    result = runner.invoke(cli, ["claim", "add-coverage", "--help"])
    assert result.exit_code == 0


def test_cli_claim_auto_coverage_help():
    result = runner.invoke(cli, ["claim", "auto-coverage", "--help"])
    assert result.exit_code == 0


def test_cli_claim_examine_help():
    result = runner.invoke(cli, ["claim", "examine", "--help"])
    assert result.exit_code == 0


def test_cli_claim_coverage_help():
    result = runner.invoke(cli, ["claim", "coverage", "--help"])
    assert result.exit_code == 0


def test_cli_claim_status_help():
    result = runner.invoke(cli, ["claim", "status", "--help"])
    assert result.exit_code == 0


def test_cli_claim_list_help():
    result = runner.invoke(cli, ["claim", "list", "--help"])
    assert result.exit_code == 0
