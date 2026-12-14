"""Rejected namespace operations cannot manufacture other builtin writes."""

from pathlib import Path

import pytest
from contract_assertions import assert_records

from hashmarks import CodeMap


def _package(root: Path, source: str) -> Path:
    package = root / "pkg"
    package.mkdir()
    (package / "__init__.py").write_text("")
    (package / "impl.py").write_text("def build(): return 'original'\n")
    consumer = package / "consumer.py"
    consumer.write_text(source)
    return consumer


def _source(statements: str) -> str:
    return (
        "import builtins\nimport pkg.impl as impl\n"
        "def noop(*args): return {}\n"
        "def replacement(): return 'replacement'\n"
        + statements
        + "\ndef invoke():\n    from .impl import build\n    return build()\n"
    )


def _assert_call(cm: CodeMap, exact: bool) -> None:
    forward = cm.structure.locality("pkg/consumer.py::invoke", max_depth=1)
    assert [
        row["resolved_symbol_id"]
        for row in assert_records(forward["edges"])
        if row["target_text"] == "build"
    ] == ["pkg/impl.py::build" if exact else None]
    reverse = cm.structure.locality("pkg/impl.py::build", max_depth=0)
    owner = assert_records(reverse["nodes"])[0]
    assert owner["exact_caller_count"] == int(exact)
    assert owner["caller_reference_bound_complete"] is True
    bindings = cm.source.bindings("pkg/consumer.py", limit=1)
    assert bindings["availability"] == "observed"
    assert bindings["negative_evidence"] == "not-admissible"


@pytest.mark.parametrize(
    "prefix, namespace",
    [
        ("", "vars(builtins)"),
        ("namespace = vars(builtins)\n", "namespace"),
        ("from builtins import vars as inspect_vars\n", "inspect_vars(builtins)"),
        ("inspect_vars = vars\n", "inspect_vars(builtins)"),
        ("import builtins as runtime\n", "runtime.vars(runtime)"),
        ("", "builtins.vars(builtins)"),
    ],
)
@pytest.mark.parametrize(
    "writer, use",
    [
        ("getattr", "getattr(impl, '__dict__')['build'] = replacement"),
        ("setattr", "setattr(impl, 'build', replacement)"),
        ("delattr", "delattr(impl, 'build')"),
    ],
)
@pytest.mark.parametrize("rewrite_first", [False, True])
def test_rejected_vars_namespace_cannot_disable_a_qualified_writer(
    tmp_path: Path,
    prefix: str,
    namespace: str,
    writer: str,
    use: str,
    rewrite_first: bool,
) -> None:
    consumer = _package(tmp_path, "")
    with CodeMap(tmp_path) as cm:
        for rejected in (True, False, True):
            rewrite = "builtins.vars = noop" if rejected else ""
            dependent = f"{namespace}['{writer}'] = noop"
            actions = (rewrite, dependent) if rewrite_first else (dependent, rewrite)
            consumer.write_text(_source(prefix + "\n".join(actions) + "\n" + use))
            _assert_call(cm, exact=not rejected)


@pytest.mark.parametrize(
    "statements",
    [
        "builtins.vars = noop",
        "builtins.vars = noop\nvars(builtins).copy()['getattr'] = noop",
        "builtins.vars = noop\nvars(builtins)['different'] = noop",
        "def vars(obj): return {}\nvars(builtins)['getattr'] = noop",
        "def unrelated(vars):\n    vars(builtins)['getattr'] = noop",
        "builtins.vars = noop\nvars(builtins)[dynamic_key] = noop",
        "builtins.vars = noop\nvars(builtins).update(getattr=noop)",
        "builtins.vars = noop\nvars(builtins).clear()",
    ],
)
def test_namespace_copies_siblings_and_unqualified_operations_keep_other_writers(
    tmp_path: Path, statements: str
) -> None:
    _package(
        tmp_path,
        _source(statements + "\ngetattr(impl, '__dict__')['build'] = replacement"),
    )
    with CodeMap(tmp_path) as cm:
        _assert_call(cm, exact=False)


@pytest.mark.parametrize("alias", [False, True])
@pytest.mark.parametrize("rewrite_first", [False, True])
@pytest.mark.parametrize("operation", ["vars", "getattr", "setattr"])
def test_builtin_self_rewrite_cannot_manufacture_another_builtin_write(
    tmp_path: Path, alias: bool, rewrite_first: bool, operation: str
) -> None:
    prefix = ""
    if operation == "setattr":
        if alias:
            prefix = "from builtins import setattr as modify\n"
        call = "modify" if alias else "setattr"
        rewrite = f"{call}(builtins, 'setattr', noop)"
        dependent = f"{call}(builtins, 'getattr', noop)"
        use = "getattr(impl, '__dict__')['build'] = replacement"
    else:
        namespace = (
            "vars(builtins)" if operation == "vars" else "getattr(builtins, '__dict__')"
        )
        if alias:
            prefix = f"namespace = {namespace}\n"
            namespace = "namespace"
        rewrite = f"{namespace}['{operation}'] = noop"
        other = "getattr" if operation == "vars" else "setattr"
        dependent = f"{namespace}['{other}'] = noop"
        use = (
            "getattr(impl, '__dict__')['build'] = replacement"
            if operation == "vars"
            else "setattr(impl, 'build', replacement)"
        )
    actions = (rewrite, dependent) if rewrite_first else (dependent, rewrite)
    _package(tmp_path, _source(prefix + "\n".join(actions) + "\n" + use))
    with CodeMap(tmp_path) as cm:
        _assert_call(cm, exact=False)


@pytest.mark.parametrize("operation", ["vars", "getattr"])
def test_one_namespace_operation_retains_all_its_observed_builtin_writes(
    tmp_path: Path, operation: str
) -> None:
    if operation == "vars":
        rewrite = "vars(builtins).update(vars=noop, getattr=noop)"
        use = "getattr(impl, '__dict__')['build'] = replacement"
    else:
        rewrite = "getattr(builtins, '__dict__').update(getattr=noop, setattr=noop)"
        use = "setattr(impl, 'build', replacement)"
    _package(tmp_path, _source(rewrite + "\n" + use))
    with CodeMap(tmp_path) as cm:
        _assert_call(cm, exact=True)


@pytest.mark.parametrize("rewrite_first", [False, True])
def test_qualified_vars_rewrite_precedes_dependent_attribute_writer(
    tmp_path: Path, rewrite_first: bool
) -> None:
    rewrite = "vars(builtins)['setattr'] = noop"
    dependent = "setattr(builtins, 'getattr', noop)"
    actions = (rewrite, dependent) if rewrite_first else (dependent, rewrite)
    _package(
        tmp_path,
        _source(
            "\n".join(actions) + "\ngetattr(impl, '__dict__')['build'] = replacement"
        ),
    )
    with CodeMap(tmp_path) as cm:
        _assert_call(cm, exact=False)
