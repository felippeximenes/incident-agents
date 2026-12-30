from importlib.metadata import version

import incident_agents


def test_package_is_installed_and_importable() -> None:
    assert incident_agents.__doc__
    assert version("incident-agents") == "0.1.0"
