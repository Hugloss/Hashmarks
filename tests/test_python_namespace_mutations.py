"""Use the observed lexical receiver to withdraw stale import and call targets."""

from pathlib import Path

import pytest
from contract_assertions import assert_object, assert_records

from hashmarks import CodeMap
from hashmarks.codemap.python_bindings import python_bindings
from hashmarks.python_ast_cache import parse_python_ast


def _call(source: str, callee: str = "api.dispatch") -> dict[str, object]:
    raw = source.encode()
    facts, _ = python_bindings(parse_python_ast(raw), raw, limit=200)
    return next(
        row
        for row in facts
        if row["kind"] == "call-site"
        and assert_object(row["expression"])["text"] == callee
    )


@pytest.mark.parametrize(
    "statement",
    [
        "vars(api)['dispatch'] = other",
        "from builtins import vars as namespace\ndel namespace(api)['dispatch']",
        "api.__dict__['dispatch'] = other",
        "d = api.__dict__\ne = d\ne['dis' + 'patch'] = other",
        "d = vars(api)\nd.pop('dispatch')",
        "d = vars(api)\nd.update(dispatch=other)",
        "api.__dict__.update({'dispatch': other})",
        "api.__dict__.__setitem__('dispatch', other)",
        "vars(api).clear()",
        "vars(api)[dynamic] = other",
        "api.__dict__.update(values)",
        "attrs = api.__dict__\ndef change(api): attrs['dispatch'] = api",
    ],
)
def test_namespace_writes_withdraw_import_identity_before_projection(
    tmp_path: Path, statement: str
) -> None:
    (tmp_path / "service.py").write_text("def dispatch(): pass\n")
    (tmp_path / "main.py").write_text(
        f"import service as api\ndef run(): return api.dispatch()\n{statement}\n"
    )
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        observed = cm.source.bindings("main.py", limit=3)
        call = next(
            row
            for row in assert_records(observed["facts"])
            if row["kind"] == "call-site"
        )
        assert observed["truncation"] == "truncated"
        assert call["qualification"] == "unknown" and call["target"] is None
        assert call["reasons"] == ["property-binding-may-be-mutated"]
        forward = cm.structure.locality("main.py::run", max_depth=1)
        reverse = cm.structure.locality("service.py::dispatch", max_depth=0)
    assert assert_records(forward["edges"])[0]["resolved_symbol_id"] is None
    assert (
        assert_records(forward["unresolved_calls"])[0]["target_text"] == "api.dispatch"
    )
    node = assert_records(reverse["nodes"])[0]
    assert node["exact_callers"] == []
    assert assert_records(node["unresolved_caller_candidates"])[0]["source"] == "run"


@pytest.mark.parametrize(
    "statement",
    [
        "vars(api)['different'] = other",
        "api.__dict__.update({'different': other}, separate=other)",
        "read_only = api.__dict__['dispatch']",
        "d = vars(api).copy()\nd['dispatch'] = other",
        "def change(api): api.__dict__['dispatch'] = other",
        "def change(vars): vars(api)['dispatch'] = other",
        "import unrelated as b\nb.vars(api)['dispatch'] = other",
        "import different\nvars(different)['dispatch'] = other",
        "def change(attrs): attrs['dispatch'] = other",
        "api.__dict__['dispatch']: object",
    ],
)
def test_independent_mutations_do_not_erase_import_origin(statement: str) -> None:
    call = _call(f"import service as api\n{statement}\napi.dispatch()\n")
    assert call["qualification"] == "qualified"
    assert assert_object(call["target"])["properties"] == ["dispatch"]


@pytest.mark.parametrize(
    ("prefix", "callee", "mutated"),
    [
        ("import pkg.service\npkg.service.dispatch = other", "api.dispatch", True),
        ("import pkg.service\napi.dispatch = other", "pkg.service.dispatch", True),
        (
            "from pkg import service as second\nsecond.dispatch = other",
            "api.dispatch",
            True,
        ),
        (
            "from pkg import service as second\napi.dispatch = other",
            "second.dispatch",
            True,
        ),
        ("import pkg.service\npkg.service = other", "api.dispatch", True),
        ("import pkg.different\npkg.different.dispatch = other", "api.dispatch", False),
        (
            "from .pkg import service as second\nsecond.dispatch = other",
            "api.dispatch",
            False,
        ),
    ],
)
def test_import_writes_match_dotted_spelling_and_relative_level(
    prefix: str, callee: str, mutated: bool
) -> None:
    call = _call(f"import pkg.service as api\n{prefix}\n{callee}()\n", callee)
    assert call["qualification"] == ("unknown" if mutated else "qualified")
    assert (call["target"] is None) is mutated


def test_later_namespace_write_keeps_the_helper_use_but_withdraws_its_target() -> None:
    source = (
        "import service as api\ndef use(provider): provider.dispatch()\n"
        "use(api)\nvars(api)['dispatch'] = other\n"
    ).encode()
    rows, _ = python_bindings(parse_python_ast(source), source, limit=200)
    joined = next(row for row in rows if row["kind"] == "conditional-call-binding")
    assert joined["target"] is None
    assert joined["qualification"] == "unknown"
    assert joined["reasons"] == ["property-binding-may-be-mutated"]
    assert joined["runtime_target"] == "not-established"
    assert joined["helper_edges"] == 1


@pytest.mark.parametrize(
    ("mutation", "qualified"),
    [
        ("namespace = globals\nnamespace()['api'] = other", False),
        (
            "from builtins import globals as namespace\nnamespace()['api'] = other",
            False,
        ),
        ("import builtins as b\nb.globals().pop('api')", False),
        ("reader = globals\nd = reader()\nd.update(values)", False),
        ("run = exec\nrun(code)", False),
        ("from custom import globals as namespace\nnamespace()['api'] = other", True),
        ("def change(globals):\n    alias = globals\n    alias()['api'] = other", True),
        ("namespace = globals\ncopy = namespace().copy()\ncopy['api'] = other", True),
    ],
)
def test_namespace_factories_require_an_unshadowed_builtin(
    mutation: str, qualified: bool
) -> None:
    call = _call(f"import service as api\n{mutation}\napi.dispatch()\n")
    assert call["qualification"] == ("qualified" if qualified else "unknown")
    if not qualified:
        assert call["reasons"] == ["dynamic-namespace-write"]


@pytest.mark.parametrize(
    "mutation",
    [
        "import builtins as b\nb.getattr = other",
        "import builtins as b\nvars(b)['getattr'] = other",
        "__builtins__ = custom",
    ],
)
def test_uncertain_builtin_getattr_cannot_supply_a_computed_import(
    mutation: str,
) -> None:
    row = _call(
        f"import service as api\n{mutation}\nfetch = getattr(api, 'dispatch')\nfetch()\n",
        "fetch",
    )
    assert row["qualification"] == "unknown" and row["target"] is None


@pytest.mark.parametrize(
    ("prefix", "body", "exact"),
    [
        ("import service as api\nglobals()['api'] = other", "api.dispatch()", False),
        (
            "import service as api\ng = globals\ng()['api'] = other",
            "api.dispatch()",
            False,
        ),
        (
            "import service as api\napi.dispatch = other\nfrom service import dispatch",
            "dispatch()",
            False,
        ),
        (
            "import service as api\nvars(api)['dispatch'] = other\nfrom service import dispatch as execute",
            "execute()",
            False,
        ),
        (
            "from service import dispatch\ndef change():\n    global dispatch\n    dispatch = other",
            "dispatch()",
            True,
        ),
        (
            "import service as api\ndef change():\n    global api\n    api = other",
            "api.dispatch()",
            True,
        ),
        (
            "import service as api",
            "global api\n    api = other\n    api.dispatch()",
            False,
        ),
        ("import service as api\napi.other = changed", "api.dispatch()", True),
        (
            "import service as api\ndef change(api): api.dispatch = other",
            "api.dispatch()",
            True,
        ),
        (
            "import service as api\ndef change():\n    global unrelated\n    unrelated = other",
            "api.dispatch()",
            True,
        ),
        ("globals()['api'] = other", "import service as api\n    api.dispatch()", True),
    ],
)
def test_module_rebindings_do_not_override_function_local_imports(
    tmp_path: Path, prefix: str, body: str, exact: bool
) -> None:
    (tmp_path / "service.py").write_text("def dispatch(): pass\n")
    (tmp_path / "main.py").write_text(f"{prefix}\ndef run():\n    {body}\n")
    target = "service.py::dispatch"
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        forward = cm.structure.locality("main.py::run", max_depth=1)
        reverse = cm.structure.locality(target, max_depth=0)
    edge = assert_records(forward["edges"])[0]
    assert edge["resolved_symbol_id"] == (target if exact else None)
    callers = assert_records(assert_records(reverse["nodes"])[0]["exact_callers"])
    assert [row["source"] for row in callers] == (["run"] if exact else [])


@pytest.mark.parametrize(
    ("provider_write", "facade_write", "qualified"),
    [
        ("del globals()['dispatch']", "", False),
        ("", "namespace = globals\nnamespace()['execute'] = other", False),
        ("", "import service as svc\nsvc.dispatch = other", False),
        ("copy = globals().copy()\ncopy['dispatch'] = other", "", True),
        ("", "def change(globals): globals()['execute'] = other", True),
    ],
)
def test_imported_calls_require_unmodified_provider_and_reexport_names(
    tmp_path: Path, provider_write: str, facade_write: str, qualified: bool
) -> None:
    (tmp_path / "service.py").write_text(f"def dispatch(): pass\n{provider_write}\n")
    (tmp_path / "api.py").write_text(
        f"from service import dispatch as execute\n{facade_write}\n"
    )
    (tmp_path / "main.py").write_text(
        "from api import execute as act\nimport api\n"
        "def process_order(): return act(), api.execute()\n"
    )
    target = "service.py::dispatch"
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        forward = cm.structure.locality("main.py::process_order", max_depth=1)
        reverse = cm.structure.locality(target, max_depth=0)
        dependencies = cm.relationships.deps("main.py")
        packet = cm.context.build("process_order", limit=1, disclosure="evidence")

    expected = target if qualified else None
    assert {
        edge["target_text"]: edge["resolved_symbol_id"]
        for edge in assert_records(forward["edges"])
    } == {"act": expected, "api.execute": expected}
    callers = assert_records(assert_records(reverse["nodes"])[0]["exact_callers"])
    assert [row["source"] for row in callers] == (
        ["process_order"] if qualified else []
    )
    imported = next(
        edge
        for edge in assert_records(dependencies["edges"])
        if edge["kind"] == "import" and edge["target"] == "api.execute"
    )
    assert imported["resolved_paths"] == ["api.py"]
    assert imported["symbol_resolution"] == (
        "qualified-import" if qualified else "unresolved"
    )
    assert [item.path for item in packet.items] == (
        ["main.py", "service.py"] if qualified else ["main.py"]
    )
