from pathlib import Path

import pytest
from contract_assertions import assert_records

from hashmarks.codemap import CodeMap, python_binding_scope


def test_local_from_imports_keep_forward_and_reverse_declaration_identity(
    tmp_path: Path,
) -> None:
    package = tmp_path / "pkg"
    package.mkdir()
    (package / "__init__.py").write_text("from .service import build as export\n")
    (package / "service.py").write_text("def build(): return {}\n")
    (tmp_path / "other.py").write_text("def build(): return {}\n")
    (package / "worker.py").write_text(
        "from other import build\n"
        "def outside(): return build()\n"
        "def local():\n    from pkg.service import build\n    return build()\n"
        "async def aliased():\n"
        "    from pkg.service import build as construct\n    return construct()\n"
        "def relative():\n    from . import export as create\n    return create()\n"
        "class Worker:\n"
        "    def run(self):\n"
        "        from .service import build as construct\n        return construct()\n"
        "def header():\n    from .service import build\n"
        "    def inner(value=build()): return value\n    return inner\n"
    )
    with CodeMap(tmp_path) as codemap:
        for caller in (
            "local",
            "aliased",
            "relative",
            "Worker.run",
            "header",
            "outside",
        ):
            expected = (
                "other.py::build" if caller == "outside" else "pkg/service.py::build"
            )
            packet = codemap.structure.locality(f"pkg/worker.py::{caller}", max_depth=1)
            assert [
                row["resolved_symbol_id"] for row in assert_records(packet["edges"])
            ] == [expected]
        for path, callers in (
            (
                "pkg/service.py",
                {"local", "aliased", "relative", "Worker.run", "header"},
            ),
            ("other.py", {"outside"}),
        ):
            reverse = codemap.structure.locality(f"{path}::build", max_depth=0)
            node = assert_records(reverse["nodes"])[0]
            assert {
                row["source"] for row in assert_records(node["exact_callers"])
            } == callers


@pytest.mark.parametrize(
    "body",
    [
        "    result = make()\n    from service import build as make\n    return result\n",
        "    from service import build as make; return make()\n",
        "    if values: from service import build as make\n    return make()\n",
        "    from service import build as make\n    make = values[0]\n    return make()\n",
        "    from service import build as make\n    result = make()\n    make = values[0]\n    return result\n",
        "    from service import build as make\n    return [make() for make in values]\n",
        "    from service import build as make\n    return (lambda make: make())\n",
        "    from service import build as make\n    exec(values[0])\n    return make()\n",
        "    from service import build as make\n"
        "    def replace():\n        nonlocal make\n        make = values[0]\n"
        "    return make()\n",
        "    import service\n    service.build = values[0]\n"
        "    from service import build as make\n    return make()\n",
    ],
)
def test_local_from_import_requires_an_unshadowed_preceding_binding(
    tmp_path: Path, body: str
) -> None:
    (tmp_path / "service.py").write_text("def build(): return {}\n")
    (tmp_path / "other.py").write_text("def build(): return {}\n")
    (tmp_path / "worker.py").write_text(
        "from other import build as make\ndef local(values):\n" + body
    )
    with CodeMap(tmp_path) as codemap:
        packet = codemap.structure.locality("worker.py::local")
        assert [
            row["resolved_symbol_id"]
            for row in assert_records(packet["edges"])
            if row["target_text"] == "make"
        ] == [None]
        for path in ("other.py", "service.py"):
            reverse = codemap.structure.locality(f"{path}::build", max_depth=0)
            assert assert_records(reverse["nodes"])[0]["exact_callers"] == []


def test_local_from_import_does_not_override_a_parameter_or_close_over_an_import(
    tmp_path: Path,
) -> None:
    (tmp_path / "service.py").write_text("def build(): return {}\n")
    (tmp_path / "worker.py").write_text(
        "from service import build\n"
        "def parameter(build):\n    from service import build\n    return build()\n"
        "def outer():\n    from service import build\n"
        "    def inner(): return build()\n    return inner\n"
    )
    with CodeMap(tmp_path) as codemap:
        for caller in ("parameter", "outer.inner"):
            packet = codemap.structure.locality(f"worker.py::{caller}")
            assert [
                row["resolved_symbol_id"] for row in assert_records(packet["edges"])
            ] == [None]
        reverse = codemap.structure.locality("service.py::build", max_depth=0)
        assert assert_records(reverse["nodes"])[0]["exact_callers"] == []


@pytest.mark.parametrize(
    "facade",
    [
        "from cycle import build\n",
        "if condition:\n    from service import build\n",
    ],
)
def test_local_from_import_keeps_uncertain_reexports_unresolved(
    tmp_path: Path, facade: str
) -> None:
    (tmp_path / "service.py").write_text("def build(): return {}\n")
    (tmp_path / "facade.py").write_text(facade)
    (tmp_path / "cycle.py").write_text("from facade import build\n")
    (tmp_path / "worker.py").write_text(
        "def local():\n    from facade import build as make\n    return make()\n"
    )
    with CodeMap(tmp_path) as codemap:
        packet = codemap.structure.locality("worker.py::local")
        (edge,) = assert_records(packet["edges"])
        assert edge["resolved_symbol_id"] is None
        reverse = codemap.structure.locality("service.py::build", max_depth=0)
        assert assert_records(reverse["nodes"])[0]["exact_callers"] == []


def test_local_from_import_requires_source_visible_import_and_declaration(
    tmp_path: Path,
) -> None:
    (tmp_path / "service.py").write_text("def build(): return {}\n")
    (tmp_path / "facade.py").write_text("from service import build\n")
    (tmp_path / "worker.py").write_text(
        "def hidden_target():\n    from facade import build\n    return build()\n"
    )
    (tmp_path / "hidden.py").write_text(
        "def hidden_source():\n    from service import build\n    return build()\n"
    )
    (tmp_path / ".hashmarks-context.toml").write_text(
        "[[rule]]\npattern='facade.py'\nvisibility='outline'\n"
        "[[rule]]\npattern='hidden.py'\nvisibility='outline'\n"
    )
    with CodeMap(tmp_path) as codemap:
        for target in ("worker.py::hidden_target", "hidden.py::hidden_source"):
            packet = codemap.structure.locality(target)
            assert [
                row["resolved_symbol_id"] for row in assert_records(packet["edges"])
            ] == [None]
        reverse = codemap.structure.locality("service.py::build", max_depth=0)
        assert assert_records(reverse["nodes"])[0]["exact_callers"] == []


def test_local_from_import_binding_bound_cannot_prove_reverse_completeness(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "service.py").write_text("def build(): return {}\n")
    (tmp_path / "worker.py").write_text(
        "def local():\n    from service import build as make\n"
        "    unused = [1, 2, 3, 4, 5, 6, 7, 8]\n    return make()\n"
    )
    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        monkeypatch.setattr(python_binding_scope, "MAX_BINDING_NODES", 15)
        reverse = codemap.structure.locality("service.py::build", max_depth=0)
        node = assert_records(reverse["nodes"])[0]
        assert node["exact_callers"] == []
        assert node["caller_reference_bound_complete"] is False


@pytest.mark.parametrize(
    ("writer_import", "receiver", "call_import"),
    [
        ("from . import service", "service", "from pkg.service import build as make"),
        ("import pkg.service", "pkg.service", "from .service import build as make"),
    ],
)
@pytest.mark.parametrize("member", ["build", "other"])
def test_local_from_import_matches_mutations_across_relative_and_absolute_spellings(
    tmp_path: Path, writer_import: str, receiver: str, call_import: str, member: str
) -> None:
    package = tmp_path / "pkg"
    package.mkdir()
    (package / "__init__.py").write_text("")
    (package / "service.py").write_text("def build(): return {}\n")
    (package / "worker.py").write_text(
        f"def local(values):\n    {writer_import}\n"
        f"    {receiver}.{member} = values[0]\n    {call_import}\n    return make()\n"
    )
    with CodeMap(tmp_path) as codemap:
        packet = codemap.structure.locality("pkg/worker.py::local")
        (edge,) = assert_records(packet["edges"])
        assert edge["resolved_symbol_id"] == (
            None if member == "build" else "pkg/service.py::build"
        )
        reverse = codemap.structure.locality("pkg/service.py::build", max_depth=0)
        node = assert_records(reverse["nodes"])[0]
        assert [row["source"] for row in assert_records(node["exact_callers"])] == (
            [] if member == "build" else ["local"]
        )
