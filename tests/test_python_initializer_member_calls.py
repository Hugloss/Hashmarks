from pathlib import Path

import pytest
from contract_assertions import assert_records

from hashmarks import CodeMap


@pytest.mark.parametrize(
    ("initializer", "shadowed"),
    [
        ("instance.work = replacement", {"work"}),
        ("alias = instance\n        setattr(alias, 'work', replacement)", {"work"}),
        ("setattr(instance, field, replacement)", {"work", "keep"}),
        ("object.__setattr__(instance, 'work', replacement)", {"work"}),
        ("instance.__setattr__('work', replacement)", {"work"}),
        ("alias = instance\n        alias.__setattr__('work', replacement)", {"work"}),
        ("instance.__setattr__(field, replacement)", {"work", "keep"}),
        ("instance.__delattr__('work')", {"work"}),
        ("super().__setattr__('work', replacement)", {"work"}),
        ("super(__class__, instance).__setattr__('work', replacement)", {"work"}),
        ("super = other\n        super().__setattr__('work', replacement)", set()),
        ("other.__setattr__('work', replacement)", set()),
        ("b.object.__setattr__(instance, 'work', replacement)", {"work"}),
        ("object.__delattr__(instance, 'work')", {"work"}),
        ("b.setattr(instance, 'work', replacement)", {"work"}),
        ("put(instance, 'work', replacement)", {"work"}),
        ("put(instance, field, replacement)", {"work", "keep"}),
        (
            "assign = object.__setattr__\n        assign(instance, 'work', replacement)",
            {"work"},
        ),
        ("other.__setattr__(instance, 'work', replacement)", set()),
        (
            "object = other\n        object.__setattr__(instance, 'work', replacement)",
            set(),
        ),
        ("put = other\n        put(instance, 'work', replacement)", set()),
        ("b = other\n        b.setattr(instance, 'work', replacement)", set()),
        ("object.__setattr__(other, 'work', replacement)", set()),
        ("other.work = replacement", set()),
        ("def deferred(): instance.work = replacement", set()),
    ],
)
def test_instance_calls_consume_writes_on_the_initializer_parameter(
    tmp_path: Path, initializer: str, shadowed: set[str]
) -> None:
    path = tmp_path / "worker.py"
    source = (
        "import builtins as b\nfrom builtins import setattr as put\n"
        "def replacement(): return 2\n"
        "class Worker:\n"
        f"    def __init__(instance, /, other, field):\n        {initializer}\n"
        "    def work(self): return 1\n    def keep(self): return 3\n"
        "    def run(self): return self.work(), self.keep()\n"
        "    @classmethod\n    def via_cls(cls, obj): return cls.work(obj)\n"
        "def via_class(obj): return Worker.work(obj)\n"
    )
    path.write_text(source)
    with CodeMap(tmp_path) as codemap:
        for replaced in (True, False):
            if not replaced:
                path.write_text(source.replace(initializer, "pass"))
            forward = codemap.structure.locality("worker.py::Worker.run", max_depth=1)
            assert {
                row["target_text"]: row["resolved_symbol_id"]
                for row in assert_records(forward["edges"])
            } == {
                f"self.{name}": None
                if replaced and name in shadowed
                else f"worker.py::Worker.{name}"
                for name in ("work", "keep")
            }
            reverse = codemap.structure.locality("worker.py::Worker.work", max_depth=0)
            callers = assert_records(
                assert_records(reverse["nodes"])[0]["exact_callers"]
            )
            expected = {"Worker.via_cls", "via_class"}
            if not replaced or "work" not in shadowed:
                expected.add("Worker.run")
            assert {row["source"] for row in callers} == expected
            unused = codemap.structure.locality("worker.py::replacement", max_depth=0)
            assert assert_records(unused["nodes"])[0]["exact_callers"] == []


def test_inherited_initializer_can_shadow_a_subclass_override(tmp_path: Path) -> None:
    (tmp_path / "base.py").write_text(
        "class Base:\n    def __init__(self): self.work = lambda: 2\n"
        "    def work(self): return 1\n"
        "    def keep(self): return 3\n"
    )
    (tmp_path / "child.py").write_text(
        "from base import Base as Parent\n"
        "class Override(Parent):\n    def work(self): return 3\n"
        "    def run(self): return self.work()\n"
        "class Independent(Parent):\n    def __init__(self): pass\n"
        "    def run(self): return self.work()\n"
        "class Delegate(Parent):\n    def __init__(self): super().__init__()\n"
        "    def run(self): return self.work(), self.keep()\n"
        "class Shadowed(Parent):\n    def __init__(self, super): super().__init__()\n"
        "    def run(self): return self.work()\n"
    )
    with CodeMap(tmp_path) as codemap:
        override = codemap.structure.locality("child.py::Override.run", max_depth=1)
        independent = codemap.structure.locality(
            "child.py::Independent.run", max_depth=1
        )
        assert [
            row["resolved_symbol_id"]
            for row in assert_records(override["unresolved_calls"])
        ] == [None]
        assert [
            row["resolved_symbol_id"] for row in assert_records(independent["edges"])
        ] == ["base.py::Base.work"]
        delegated = codemap.structure.locality("child.py::Delegate.run", max_depth=1)
        assert {
            row["target_text"]: row["resolved_symbol_id"]
            for row in assert_records(delegated["edges"])
        } == {"self.work": None, "self.keep": "base.py::Base.keep"}
        shadowed = codemap.structure.locality("child.py::Shadowed.run", max_depth=1)
        assert (
            assert_records(shadowed["edges"])[0]["resolved_symbol_id"]
            == "base.py::Base.work"
        )
        reverse = codemap.structure.locality("child.py::Override.work", max_depth=0)
        assert assert_records(reverse["nodes"])[0]["exact_callers"] == []


def test_competing_initializers_preserve_an_observed_instance_write(
    tmp_path: Path,
) -> None:
    (tmp_path / "worker.py").write_text(
        "class Writes:\n    def __init__(self): self.work = lambda: 2\n"
        "class Other:\n    def __init__(self): pass\n"
        "class Worker(Writes, Other):\n"
        "    def work(self): return 1\n    def run(self): return self.work()\n"
    )
    with CodeMap(tmp_path) as codemap:
        packet = codemap.structure.locality("worker.py::Worker.run", max_depth=1)
        assert [
            row["resolved_symbol_id"]
            for row in assert_records(packet["unresolved_calls"])
        ] == [None]
        reverse = codemap.structure.locality("worker.py::Worker.work", max_depth=0)
        assert assert_records(reverse["nodes"])[0]["exact_callers"] == []


@pytest.mark.parametrize(
    ("call", "shadowed"),
    [
        ("super(Worker, instance).__init__()", True),
        ("super(__class__, instance).__init__()", True),
        ("__class__ = Other\n        super(__class__, instance).__init__()", False),
        ("super(__class__, other).__init__()", False),
        ("Parent.__init__(instance)", True),
        ("Alias.__init__(instance)", True),
        ("proxy = instance\n        Alias.__init__(proxy)", True),
        ("super(Worker, other).__init__()", False),
        ("super(Parent, instance).__init__()", False),
        ("super = other\n        super(Worker, instance).__init__()", False),
        ("Worker = other\n        super(Worker, instance).__init__()", False),
        ("Parent.__init__(other)", False),
        ("Parent = other\n        Parent.__init__(instance)", False),
        ("Other.__init__(instance)", False),
    ],
)
def test_explicit_initializer_dispatch_requires_the_base_and_instance(
    tmp_path: Path, call: str, shadowed: bool
) -> None:
    (tmp_path / "base.py").write_text(
        "class Base:\n    def __init__(self): self.work = lambda: 2\n"
    )
    (tmp_path / "worker.py").write_text(
        "from base import Base as Parent, Base as Alias\n"
        "class Other:\n    def __init__(self): pass\n"
        "class Worker(Parent, Other):\n"
        f"    def __init__(instance, /, other):\n        {call}\n"
        "    def work(self): return 1\n    def keep(self): return 3\n"
        "    def run(self): return self.work(), self.keep()\n"
    )
    with CodeMap(tmp_path) as cm:
        forward = cm.structure.locality("worker.py::Worker.run", max_depth=1)
        assert {
            row["target_text"]: row["resolved_symbol_id"]
            for row in assert_records(forward["edges"])
        } == {
            "self.work": None if shadowed else "worker.py::Worker.work",
            "self.keep": "worker.py::Worker.keep",
        }
        reverse = cm.structure.locality("worker.py::Worker.work", max_depth=0)
        callers = assert_records(assert_records(reverse["nodes"])[0]["exact_callers"])
        assert [row["source"] for row in callers] == (
            [] if shadowed else ["Worker.run"]
        )


def test_local_base_initializer_dispatch_rechecks_the_current_source(
    tmp_path: Path,
) -> None:
    path = tmp_path / "worker.py"
    source = (
        "class Base:\n    def __init__(self): self.work = lambda: 2\n"
        "class Worker(Base):\n"
        "    def __init__(self, other): Base.__init__(self)\n"
        "    def work(self): return 1\n    def run(self): return self.work()\n"
    )
    with CodeMap(tmp_path) as cm:
        for target in ("self", "other"):
            path.write_text(
                source.replace("Base.__init__(self)", f"Base.__init__({target})")
            )
            packet = cm.structure.locality("worker.py::Worker.run", max_depth=1)
            assert [
                row["resolved_symbol_id"] for row in assert_records(packet["edges"])
            ] == [None if target == "self" else "worker.py::Worker.work"]
            reverse = cm.structure.locality("worker.py::Worker.work", max_depth=0)
            callers = assert_records(
                assert_records(reverse["nodes"])[0]["exact_callers"]
            )
            assert [row["source"] for row in callers] == (
                [] if target == "self" else ["Worker.run"]
            )


@pytest.mark.parametrize(
    ("header", "call", "shadowed"),
    [
        ("Base", "Base.__init__(self=self)", True),
        ("Base", "Base.__init__(self=other, other=self)", False),
        ("Alias", "Alias.__init__(self)", True),
        ("Alias", "super().__init__()", True),
        ("Alias", "Alias.__init__(other)", False),
    ],
)
def test_local_initializer_arguments_bind_the_declared_receiver(
    tmp_path: Path, header: str, call: str, shadowed: bool
) -> None:
    (tmp_path / "worker.py").write_text(
        "class Base:\n    def __init__(self, other=None): self.work = lambda: 2\n"
        "Alias = Base\n"
        f"class Worker({header}):\n"
        f"    def __init__(self, other): {call}\n"
        "    def work(self): return 1\n    def run(self): return self.work()\n"
    )
    with CodeMap(tmp_path) as cm:
        packet = cm.structure.locality("worker.py::Worker.run", max_depth=1)
        edge = assert_records(packet["edges"])[0]
        assert edge["resolved_symbol_id"] == (
            None if shadowed else "worker.py::Worker.work"
        )


@pytest.mark.parametrize(
    ("imports", "header", "call"),
    [
        ("import base", "base.Base", "super().__init__()"),
        ("import base as b", "b.Base", "b.Base.__init__(self)"),
        (
            "import base as b\nParent = b.Base",
            "Parent",
            "super(Worker, self).__init__()",
        ),
        (
            "from base import Base as Parent\nAlias = Parent",
            "Alias",
            "Parent.__init__(self)",
        ),
    ],
)
def test_imported_base_origin_survives_dotted_and_assignment_aliases(
    tmp_path: Path, imports: str, header: str, call: str
) -> None:
    (tmp_path / "base.py").write_text(
        "class Base:\n    def __init__(self): self.work = lambda: 2\n"
        "    def keep(self): return 3\n"
    )
    (tmp_path / "worker.py").write_text(
        f"{imports}\nclass Worker({header}):\n    def __init__(self): {call}\n"
        "    def work(self): return 1\n    def run(self): return self.work(), self.keep()\n"
    )
    with CodeMap(tmp_path) as cm:
        forward = cm.structure.locality("worker.py::Worker.run", max_depth=1)
        assert {
            row["target_text"]: row["resolved_symbol_id"]
            for row in assert_records(forward["edges"])
        } == {"self.work": None, "self.keep": "base.py::Base.keep"}
        for target, expected in (
            ("worker.py::Worker.work", []),
            ("base.py::Base.keep", ["Worker.run"]),
        ):
            reverse = cm.structure.locality(target, max_depth=0)
            callers = assert_records(
                assert_records(reverse["nodes"])[0]["exact_callers"]
            )
            assert [row["source"] for row in callers] == expected


@pytest.mark.parametrize("kind", ["def", "async def"])
@pytest.mark.parametrize(
    ("statement", "shadowed"),
    [
        ("self.__setattr__('work', lambda: 2)", True),
        ("super().__setattr__('work', lambda: 2)", True),
        ("target = self; target.__delattr__('work')", True),
        ("other.__setattr__('work', lambda: 2)", False),
        ("self.__setattr__('different', lambda: 2)", False),
    ],
)
def test_bound_writer_in_the_calling_method_withdraws_only_the_same_receiver(
    tmp_path: Path, kind: str, statement: str, shadowed: bool
) -> None:
    (tmp_path / "worker.py").write_text(
        "class Worker:\n    def work(self): return 1\n"
        f"    {kind} run(self, other):\n        {statement}\n        return self.work()\n"
    )
    with CodeMap(tmp_path) as cm:
        packet = cm.structure.locality("worker.py::Worker.run", max_depth=1)
        edge = next(
            row
            for row in assert_records(packet["edges"])
            if row["target_text"] == "self.work"
        )
        assert edge["resolved_symbol_id"] == (
            None if shadowed else "worker.py::Worker.work"
        )
        reverse = cm.structure.locality("worker.py::Worker.work", max_depth=0)
        callers = assert_records(assert_records(reverse["nodes"])[0]["exact_callers"])
        assert [row["source"] for row in callers] == (
            [] if shadowed else ["Worker.run"]
        )


@pytest.mark.parametrize(
    ("prefix", "base", "initializer", "exact"),
    [
        ("from external import Foreign\n", "Foreign", "", True),
        ("", "factory()", "    def __init__(self): super().__init__()\n", False),
        ("", "factory()", "    def __init__(self): pass\n", True),
        ("", "object", "    def __init__(self): super().__init__()\n", True),
        (
            "from builtins import object as Root\n",
            "Root",
            "    def __init__(self): super().__init__()\n",
            True,
        ),
        (
            "object = factory()\n",
            "object",
            "    def __init__(self): super().__init__()\n",
            False,
        ),
    ],
)
def test_unresolved_explicit_initializer_delegation_keeps_an_instance_call_uncertain(
    tmp_path: Path, prefix: str, base: str, initializer: str, exact: bool
) -> None:
    (tmp_path / "worker.py").write_text(
        f"{prefix}class Worker({base}):\n{initializer}"
        "    def work(self): return 1\n    def run(self): return self.work()\n"
    )
    with CodeMap(tmp_path) as cm:
        packet = cm.structure.locality("worker.py::Worker.run", max_depth=1)
        edge = assert_records(packet["edges"])[0]
        assert edge["resolved_symbol_id"] == (
            "worker.py::Worker.work" if exact else None
        )


@pytest.mark.parametrize(
    ("header", "initializer", "after", "exact"),
    [
        ("(Base)", "__init__ = initialize", "", False),
        ("(Base)", "__init__ = Base.__init__", "", False),
        (
            "(Base)",
            "if flag:\n        def __init__(self): self.work = lambda: 3",
            "",
            False,
        ),
        ("", "__init__ = initialize", "", False),
        ("", "def __init__(self): pass", "Worker.__init__ = initialize", False),
        (
            "",
            "def __init__(self): pass",
            "setattr(Worker, '__init__', initialize)",
            False,
        ),
        ("(Base)", "def __init__(self): pass", "", True),
        ("", "def __init__(self): pass", "Other.__init__ = initialize", True),
    ],
)
def test_rebound_initializer_does_not_keep_exact_instance_callers(
    tmp_path: Path, header: str, initializer: str, after: str, exact: bool
) -> None:
    (tmp_path / "worker.py").write_text(
        "def initialize(self): self.work = lambda: 2\n"
        "class Other: pass\n"
        "class Base:\n    def __init__(self): self.work = lambda: 2\n"
        f"class Worker{header}:\n    {initializer}\n"
        "    def work(self): return 1\n    def run(self): return self.work()\n"
        "def direct(instance): return Worker.work(instance)\n"
        f"{after}\n"
    )
    with CodeMap(tmp_path) as cm:
        packet = cm.structure.locality("worker.py::Worker.run", max_depth=1)
        edge = assert_records(packet["edges"])[0]
        assert edge["resolved_symbol_id"] == (
            "worker.py::Worker.work" if exact else None
        )
        reverse = cm.structure.locality("worker.py::Worker.work", max_depth=0)
        callers = assert_records(assert_records(reverse["nodes"])[0]["exact_callers"])
        assert {row["source"] for row in callers} == (
            {"Worker.run", "direct"} if exact else {"direct"}
        )


@pytest.mark.parametrize(
    "mutation",
    [
        "Base.__init__ = initialize",
        "model.Base.__init__ = initialize",
        "setattr(Base, '__init__', initialize)",
    ],
)
def test_imported_initializer_write_only_affects_classes_that_inherit_it(
    tmp_path: Path, mutation: str
) -> None:
    (tmp_path / "model.py").write_text("class Base:\n    def __init__(self): pass\n")
    (tmp_path / "worker.py").write_text(
        "import model\nfrom model import Base\n"
        f"def initialize(self): self.work = lambda: 2\n{mutation}\n"
        "class Worker(Base):\n"
        "    def work(self): return 1\n    def run(self): return self.work()\n"
        "class Independent(Base):\n    def __init__(self): pass\n"
        "    def work(self): return 1\n    def run(self): return self.work()\n"
    )
    with CodeMap(tmp_path) as cm:
        for owner in ("Worker", "Independent"):
            packet = cm.structure.locality(f"worker.py::{owner}.run", max_depth=1)
            edge = assert_records(packet["edges"])[0]
            assert edge["resolved_symbol_id"] == (
                None if owner == "Worker" else "worker.py::Independent.work"
            )
