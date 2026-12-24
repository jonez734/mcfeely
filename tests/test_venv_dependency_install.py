"""The shared Postoffice venv installs app deps without replacing bbsengine6."""

from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_install_venv_installs_postoffice_only_dependencies_before_wheel():
    makefile = (ROOT / "Makefile").read_text(encoding="utf-8")
    pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    install = makefile.split("\ninstall-venv:", 1)[1].split("\nuninstall-venv:", 1)[0]
    dependency_specs = 'POSTOFFICE_RUNTIME_DEPS := "cryptography>=41.0.0" "passlib>=1.7.4"'
    dependency_install = "$(PIP) install --no-cache-dir $(POSTOFFICE_RUNTIME_DEPS)"
    wheel_install = (
        "$(PIP) install $(PIP_UPGRADE_FLAG) --no-deps "
        "$(WHEEL_DIR)/$(DIST_NAME)-*.whl"
    )
    pip_check = "$(OPERATOR_PYTHON) -m pip check"

    assert dependency_specs in makefile
    assert '"cryptography>=41.0.0"' in pyproject
    assert '"passlib>=1.7.4"' in pyproject
    assert '"bed>=0.6.0.dev20261218164342"' in pyproject
    assert dependency_install in install
    assert wheel_install in install
    assert pip_check in install
    assert install.index(dependency_install) < install.index(wheel_install)
    assert install.index(wheel_install) < install.index(pip_check)
    assert "bbsengine6" not in dependency_specs
