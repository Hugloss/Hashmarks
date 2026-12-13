from scripts.agent_evaluation.economics import (
    verification_surface,
    verification_surface_equivalent,
)


def test_pytest_more_specific_selector_satisfies_file_authority() -> None:
    authority = ["python", "-m", "pytest", "-q", "tests/test_widget.py"]
    candidate = ["python", "-m", "pytest", "-q", "tests/test_widget.py::test_widget"]
    assert verification_surface(candidate) == {
        "runner": "pytest",
        "surface": "tests/test_widget.py",
        "selector": "test_widget",
    }
    assert verification_surface_equivalent(candidate, authority) is True


def test_pytest_file_only_does_not_satisfy_secret_exact_selector() -> None:
    authority = ["python", "-m", "pytest", "-q", "tests/test_widget.py::test_widget"]
    candidate = ["python", "-m", "pytest", "-q", "tests/test_widget.py"]
    assert verification_surface_equivalent(candidate, authority) is False


def test_verification_surface_requires_same_runner_and_surface() -> None:
    assert verification_surface_equivalent(
        ["go", "test", "./route"], ["go", "test", "./route"]
    )
    assert not verification_surface_equivalent(
        ["go", "test", "./other"], ["go", "test", "./route"]
    )
    assert verification_surface_equivalent(
        ["tsc", "--noEmit", "-p", "tsconfig.json"],
        ["tsc", "--noEmit", "--project", "tsconfig.json"],
    )
