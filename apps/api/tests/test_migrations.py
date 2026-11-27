"""Migration tests.

These exercise Alembic against the isolated `mylo_test_db` only — never the
shared development database (`mylo_db`). See `conftest.run_alembic`.
"""

from conftest import run_alembic


def test_alembic_upgrade_head_runs_successfully() -> None:
    result = run_alembic("upgrade", "head")

    assert result.returncode == 0, result.stderr


def test_alembic_current_reports_a_head_revision() -> None:
    result = run_alembic("current")

    assert result.returncode == 0, result.stderr
    assert "(head)" in result.stdout


def test_alembic_downgrade_to_base_runs_successfully() -> None:
    upgrade_result = run_alembic("upgrade", "head")
    assert upgrade_result.returncode == 0, upgrade_result.stderr

    downgrade_result = run_alembic("downgrade", "base")
    assert downgrade_result.returncode == 0, downgrade_result.stderr

    # Leave mylo_test_db back at head for subsequent test runs/tests.
    restore_result = run_alembic("upgrade", "head")
    assert restore_result.returncode == 0, restore_result.stderr


def test_run_alembic_refuses_shared_development_database() -> None:
    import pytest

    from conftest import DEV_DB_NAME

    with pytest.raises(RuntimeError, match="Refusing to run Alembic"):
        run_alembic("current", target_db=DEV_DB_NAME)
