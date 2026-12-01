"""Python helpers that use the Skill's native JSON and CLI workflow."""

from os import fspath

from report_config import write_json
from sinotecho_report_creator import cli_parser, execute


def write_config(path, config):
    """Write a new TianGong report or management configuration."""
    write_json(path, config)
    return path


def compile_design(config_file, output_file):
    """Compile an importable report design without an online connection."""
    return _run("compile", "--config", config_file, "--output", output_file)


def preview(config_file, review_file, *, host=None):
    """Return the online change preview and store the confirmation record."""
    return _run("preview", "--config", config_file, "--review", review_file, host=host)


def save(config_file, review_file, *, confirmed=False, manage=False, host=None):
    """Apply a preview after the calling agent receives confirmation."""
    if confirmed is not True:
        raise ValueError("请先由用户确认报表预览")
    return _run("manage" if manage else "create", "--config", config_file, "--review", review_file, "--yes", host=host)


def verify(config_file, review_file, *, host=None):
    """Find the outcome of the same request after a lost response."""
    return _run("verify", "--config", config_file, "--review", review_file, host=host)


def _run(*arguments, host=None):
    options = [fspath(argument) for argument in arguments]
    if host is not None:
        options.extend(("--host", host))
    return execute(cli_parser().parse_args(options))
