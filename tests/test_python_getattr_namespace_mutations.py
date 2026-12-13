"""Literal getters of an object's namespace retain existing mutation authority."""

from __future__ import annotations

from pathlib import Path
from textwrap import indent

import pytest
from contract_assertions import assert_records

from hashmarks import CodeMap


def _package(root: Path, source: str) -> None:
    package = root / "pkg"
    package.mkdir()
    (package / "__init__.py").write_text("")
    (package / "impl.py").write_text("def build(): return 'original'\n")
    (package / "consumer.py").write_text(
        "import pkg.impl as impl\n"
        + source
        + "\ndef invoke():\n    from .impl import build\n    return build()\n"
    )


def _assert_import_observation(
    root: Path, *, exact: bool, bounded: bool = False
) -> None:
    with CodeMap(root) as cm:
        forward = cm.structure.locality("pkg/consumer.py::invoke", max_depth=1)
        reverse = cm.structure.locality("pkg/impl.py::build", max_depth=0)
        bindings = cm.source.bindings("pkg/consumer.py", limit=1)
    assert [
        row["resolved_symbol_id"]
        for row in assert_records(forward["edges"])
        if row["target_text"] == "build"
    ] == ["pkg/impl.py::build" if exact else None]
    owner = assert_records(reverse["nodes"])[0]
    assert [row["source"] for row in assert_records(owner["exact_callers"])] == (
        ["invoke"] if exact else []
    )
    assert owner["caller_reference_bound_complete"] is (not bounded)
    assert bindings["availability"] == ("unavailable" if bounded else "observed")
    if bounded:
        assert bindings["completeness"] == "unknown"
        assert bindings["observed_fact_count"] is None
        assert bindings["negative_evidence"] == "not-admissible"


@pytest.mark.parametrize("alias", [False, True])
@pytest.mark.parametrize(
    ("write", "exact"),
    [
        ("{namespace}['build'] = replacement", False),
        ("del {namespace}['build']", False),
        ("{namespace}.update(build=replacement)", False),
        ("{namespace}.__setitem__('build', replacement)", False),
        ("{namespace}[dynamic_key] = replacement", False),
        ("{namespace}.update(values)", False),
        ("{namespace}.clear()", False),
        ("{namespace}['other'] = replacement", True),
        ("{namespace}.copy()['build'] = replacement", True),
    ],
)
def test_literal_getter_namespace_keeps_member_and_wildcard_writes(
    tmp_path: Path, alias: bool, write: str, exact: bool
) -> None:
    namespace = "getattr(impl, '__dict__')"
    prefix = f"namespace = {namespace}\n" if alias else ""
    _package(
        tmp_path, prefix + write.format(namespace="namespace" if alias else namespace)
    )
    _assert_import_observation(tmp_path, exact=exact)


@pytest.mark.parametrize(
    "source",
    [
        "def getattr(obj, name): return {}\ngetattr(impl, '__dict__')['build'] = replacement",
        "def unrelated(getattr):\n    getattr(impl, '__dict__')['build'] = replacement",
        "__builtins__ = supplied\ngetattr(impl, '__dict__')['build'] = replacement",
        "import builtins\nbuiltins.getattr = replacement\ngetattr(impl, '__dict__')['build'] = replacement",
        "import builtins\nvars(builtins)['getattr'] = replacement\ngetattr(impl, '__dict__')['build'] = replacement",
        "import builtins\nsetattr(builtins, 'getattr', replacement)\ngetattr(impl, '__dict__')['build'] = replacement",
        "getattr(impl, 'different')['build'] = replacement",
    ],
)
def test_namespace_getter_qualification_does_not_invent_import_mutations(
    tmp_path: Path, source: str
) -> None:
    _package(tmp_path, source)
    _assert_import_observation(tmp_path, exact=True)


@pytest.mark.parametrize("alias", [False, True])
@pytest.mark.parametrize("rewrite_first", [False, True])
def test_getter_namespace_builtin_rewrites_qualify_dependent_namespaces(
    tmp_path: Path, alias: bool, rewrite_first: bool
) -> None:
    namespace = "getattr(builtins, '__dict__')"
    rewrite = (
        f"namespace = {namespace}\nnamespace['getattr'] = replacement"
        if alias
        else f"{namespace}['getattr'] = replacement"
    )
    dependent = "getattr(impl, '__dict__')['build'] = replacement"
    statements = [rewrite, dependent] if rewrite_first else [dependent, rewrite]
    _package(
        tmp_path,
        "import builtins\ndef replacement(obj, name): return {}\n"
        + "\n".join(statements),
    )
    _assert_import_observation(tmp_path, exact=True)


@pytest.mark.parametrize("name_alias", [False, True])
@pytest.mark.parametrize("depth", [8, 9])
@pytest.mark.parametrize("member", ["build", "other"])
def test_getter_namespace_retains_name_and_namespace_alias_bounds(
    tmp_path: Path, name_alias: bool, depth: int, member: str
) -> None:
    origin = "'__dict__'" if name_alias else "getattr(impl, '__dict__')"
    source = f"alias_0 = {origin}\n" + "".join(
        f"alias_{number} = alias_{number - 1}\n" for number in range(1, depth)
    )
    namespace = (
        f"getattr(impl, alias_{depth - 1})" if name_alias else f"alias_{depth - 1}"
    )
    _package(tmp_path, source + f"{namespace}['{member}'] = replacement")
    _assert_import_observation(
        tmp_path, exact=depth == 8 and member == "other", bounded=depth == 9
    )


@pytest.mark.parametrize("namespace_depth", [6, 7])
@pytest.mark.parametrize("member", ["build", "other"])
def test_namespace_extraction_keeps_the_combined_alias_bound(
    tmp_path: Path, namespace_depth: int, member: str
) -> None:
    source = (
        "name_0 = '__dict__'\nname_1 = name_0\n"
        "namespace_0 = getattr(impl, name_1)\n"
        + "".join(
            f"namespace_{number} = namespace_{number - 1}\n"
            for number in range(1, namespace_depth)
        )
        + f"namespace_{namespace_depth - 1}['{member}'] = replacement"
    )
    _package(tmp_path, source)
    _assert_import_observation(
        tmp_path,
        exact=namespace_depth == 6 and member == "other",
        bounded=namespace_depth == 7,
    )


@pytest.mark.parametrize(
    "rewrite",
    [
        "builtins.getattr = replacement",
        "vars(builtins)['getattr'] = replacement",
        "setattr(builtins, 'getattr', replacement)",
        "getattr(builtins, '__dict__')['getattr'] = replacement",
        "builtin_namespace = getattr(builtins, '__dict__')\nbuiltin_namespace['getattr'] = replacement",
    ],
)
@pytest.mark.parametrize("combined", [False, True])
def test_rewritten_getter_is_rejected_before_bounded_namespace_proofs(
    tmp_path: Path, rewrite: str, combined: bool
) -> None:
    name_depth = 2 if combined else 9
    source = f"import builtins\n{rewrite}\nname_0 = '__dict__'\n" + "".join(
        f"name_{number} = name_{number - 1}\n" for number in range(1, name_depth)
    )
    namespace = f"getattr(impl, name_{name_depth - 1})"
    if combined:
        source += f"namespace_0 = {namespace}\n" + "".join(
            f"namespace_{number} = namespace_{number - 1}\n" for number in range(1, 7)
        )
        namespace = "namespace_6"
    _package(tmp_path, source + f"{namespace}['build'] = replacement")
    _assert_import_observation(tmp_path, exact=True)


@pytest.mark.parametrize("receiver", ["self", "cls", "Service"])
@pytest.mark.parametrize("member", ["build", "other"])
def test_getter_namespace_matches_existing_receiver_write_qualification(
    tmp_path: Path, receiver: str, member: str
) -> None:
    path = tmp_path / "owner.py"
    methods = "    def build(self): return 1\n    def keep(self): return 2\n"
    write = f"{{namespace}}['{member}'] = replacement\n"
    if receiver == "self":
        source = (
            "class Service:\n    def __init__(self):\n"
            + indent(write, "        ")
            + methods
            + "    def invoke(self): return self.build(), self.keep()\n"
        )
        target = "owner.py::Service.invoke"
    elif receiver == "cls":
        source = (
            "class Service:\n"
            + methods
            + "    @classmethod\n    def invoke(cls, obj):\n"
            + indent(write, "        ")
            + "        return cls.build(obj), cls.keep(obj)\n"
        )
        target = "owner.py::Service.invoke"
    else:
        source = (
            "class Service:\n"
            + methods
            + write
            + "def invoke(obj): return Service.build(obj), Service.keep(obj)\n"
        )
        target = "owner.py::invoke"
    # These are source-observation parity controls. Class namespaces can be
    # read-only at runtime; neither form certifies mutation execution.
    observations = []
    with CodeMap(tmp_path) as cm:
        for namespace in (f"{receiver}.__dict__", f"getattr({receiver}, '__dict__')"):
            path.write_text(source.format(namespace=namespace))
            packet = cm.structure.locality(target, max_depth=1)
            observations.append(
                {
                    str(row["target_text"]).split(".")[-1]: row["resolved_symbol_id"]
                    for row in assert_records(packet["edges"])
                    if str(row["target_text"]).split(".")[-1] in {"build", "keep"}
                }
            )
    assert observations[1] == observations[0]
    assert observations[1]["keep"] == "owner.py::Service.keep"


@pytest.mark.parametrize(
    "writer, use",
    [
        ("setattr", "setattr(impl, 'build', replacement)"),
        ("delattr", "delattr(impl, 'build')"),
        ("vars", "vars(impl)['build'] = replacement"),
    ],
)
@pytest.mark.parametrize("rewrite_first", [False, True])
def test_getter_namespace_rewrite_precedes_dependent_builtin_writers(
    tmp_path: Path, writer: str, use: str, rewrite_first: bool
) -> None:
    _package(tmp_path, "")
    consumer = tmp_path / "pkg/consumer.py"
    with CodeMap(tmp_path) as cm:
        for target in (
            f"builtins.{writer}",
            f"vars(builtins)['{writer}']",
            f"getattr(builtins, '__dict__')['{writer}']",
            f"namespace['{writer}']",
            "namespace['different']",
        ):
            rewrite = f"{target} = noop"
            actions = (rewrite, use) if rewrite_first else (use, rewrite)
            consumer.write_text(
                "import pkg.impl as impl\nimport builtins\n"
                "def noop(*args): return {}\ndef replacement(): return 42\n"
                "namespace = getattr(builtins, '__dict__')\n"
                + "\n".join(actions)
                + "\ndef invoke():\n    from .impl import build\n    return build()\n"
            )
            packet = cm.structure.locality("pkg/consumer.py::invoke")
            exact = "different" not in target
            assert [
                row["resolved_symbol_id"]
                for row in assert_records(packet["edges"])
                if row["target_text"] == "build"
            ] == ["pkg/impl.py::build" if exact else None]
            reverse = cm.structure.locality("pkg/impl.py::build", max_depth=0)
            assert assert_records(reverse["nodes"])[0]["exact_caller_count"] == int(
                exact
            )
