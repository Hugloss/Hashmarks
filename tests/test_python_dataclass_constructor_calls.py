"""Static class identity is narrower than method or generated initializer identity."""

from __future__ import annotations

from pathlib import Path

import pytest
from contract_assertions import assert_records

from hashmarks import CodeMap
from hashmarks.codemap import python_binding_scope

_TARGET = "model.py::Entry"
_CLASS = (
    "class Entry:\n"
    "    key: str\n"
    "    @staticmethod\n"
    "    def helper(): return 1\n"
    "def local(): return Entry(key='local')\n"
)
_MODEL = "from dataclasses import dataclass as record\n@record(frozen=True)\n" + _CLASS


def _calls(cm: CodeMap, source: str) -> dict[str, object]:
    packet = cm.structure.locality(source, max_depth=1)
    return {
        str(row["target_text"]): row["resolved_symbol_id"]
        for row in assert_records(packet["edges"])
    }


def _callers(cm: CodeMap) -> set[object]:
    packet = cm.structure.locality(_TARGET, max_depth=0)
    node = assert_records(packet["nodes"])[0]
    return {row["source"] for row in assert_records(node["exact_callers"])}


@pytest.mark.parametrize(
    "header",
    [
        "from dataclasses import dataclass\n@dataclass",
        "from dataclasses import dataclass as record\n@record(frozen=True)",
        "import dataclasses as dc\n@dc.dataclass()",
        "import dataclasses\n@dataclasses.dataclass(slots=False, eq=False)",
        "import dataclasses as dc\nrecord = dc.dataclass\n@record(kw_only=True)",
    ],
)
def test_direct_class_calls_preserve_the_authored_class_only(
    tmp_path: Path, header: str
) -> None:
    (tmp_path / "model.py").write_text(header + "\n" + _CLASS)
    (tmp_path / "api.py").write_text("from model import Entry as Published\n")
    (tmp_path / "client.py").write_text(
        "from api import Published as Imported\n"
        "import model as m\n"
        "def use(): return Imported(key='a'), m.Entry(key='b'), Imported.helper()\n"
        "class Child(Imported):\n"
        "    def inherited(self): return self.helper()\n"
    )
    with CodeMap(tmp_path) as cm:
        assert _calls(cm, "model.py::local") == {"Entry": _TARGET}
        assert _calls(cm, "client.py::use") == {
            "Imported": _TARGET,
            "m.Entry": _TARGET,
            "Imported.helper": None,
        }
        assert _calls(cm, "client.py::Child.inherited") == {"self.helper": None}
        assert _callers(cm) == {"local", "use"}


@pytest.mark.parametrize(
    "header",
    [
        "from dataclasses import dataclass\n@dataclass(slots=True)",
        "from dataclasses import dataclass\n@dataclass(slots=0)",
        "from dataclasses import dataclass\n@dataclass(frozen=flag)",
        "from dataclasses import dataclass\n@dataclass(**opts)",
        "from dataclasses import dataclass\n@dataclass(other)",
        "from dataclasses import dataclass\n@dataclass(replace=True)",
        "from dataclasses import dataclass\n@custom\n@dataclass",
        "from dataclasses import dataclass\n@dataclass\n@custom",
        "from elsewhere import dataclass\n@dataclass",
        "from .dataclasses import dataclass\n@dataclass",
        "from dataclasses import *\n@dataclass",
        "import dataclasses.extra\n@dataclasses.dataclass",
        "def dataclass(cls): return object\n@dataclass",
        "from dataclasses import dataclass\ndataclass = replace\n@dataclass",
        "if flag:\n    from dataclasses import dataclass\n@dataclass",
        "import dataclasses as dc\nother = dc\nother.dataclass = replace\n@dc.dataclass",
        "import dataclasses as dc\nsetattr(dc, 'dataclass', replace)\n@dc.dataclass",
        "import dataclasses as d\nd.dataclass = replace\ndel d\nfrom dataclasses import dataclass\n@dataclass",
        "import dataclasses as d\na = d\na.dataclass = replace\na = None\n@d.dataclass",
        "if flag: import dataclasses as d\nd.dataclass = replace\nfrom dataclasses import dataclass\n@dataclass",
        "from dataclasses import dataclass\nglobals()['dataclass'] = replace\n@dataclass",
    ],
)
def test_uncertain_class_publication_keeps_candidate_only(
    tmp_path: Path, header: str
) -> None:
    (tmp_path / "model.py").write_text(
        header + "\nclass Entry: pass\ndef local(): return Entry()\n"
    )
    with CodeMap(tmp_path) as cm:
        packet = cm.structure.locality("model.py::local", max_depth=1)
        edge = assert_records(packet["unresolved_calls"])[0]
        assert edge["resolved_symbol_id"] is None
        assert edge["candidate_symbol_ids"] == [_TARGET]
        assert _callers(cm) == set()


def test_decorator_identity_tracks_repository_owners_and_source_edits(
    tmp_path: Path,
) -> None:
    model = tmp_path / "model.py"
    model.write_text(_MODEL)
    shadow = tmp_path / "dataclasses.py"
    stub = tmp_path / "dataclasses.pyi"
    with CodeMap(tmp_path) as cm:
        assert _callers(cm) == {"local"}
        shadow.write_text("def dataclass(**opts): return lambda cls: object\n")
        assert _calls(cm, "model.py::local") == {"Entry": None}
        stub.write_text("def dataclass(**opts): ...\n")
        assert _callers(cm) == set()
        shadow.unlink()
        assert _callers(cm) == set()
        stub.unlink()
        assert _callers(cm) == {"local"}
        model.write_text(_MODEL.replace("frozen=True", "slots=True"))
        assert _callers(cm) == set()
        model.write_text(_MODEL)
        assert _callers(cm) == {"local"}


@pytest.mark.parametrize("writer", ["api.py", "client.py"])
@pytest.mark.parametrize("cleanup", ["", "del d\n"])
def test_witnessed_decorator_mutation_blocks_imported_class_calls(
    tmp_path: Path, writer: str, cleanup: str
) -> None:
    (tmp_path / "model.py").write_text(_MODEL)
    (tmp_path / "api.py").write_text("from model import Entry\n")
    (tmp_path / "client.py").write_text(
        "from api import Entry as Make\nimport api\n"
        "def use(): return Make('a'), api.Entry('b')\n"
    )
    path = tmp_path / writer
    source = path.read_text()
    with CodeMap(tmp_path) as cm:
        for member in ("dataclass", "other"):
            path.write_text(
                f"import dataclasses as d\nd.{member} = replace\n" + cleanup + source
            )
            target = _TARGET if member == "other" else None
            assert _calls(cm, "client.py::use") == {"Make": target, "api.Entry": target}
            assert _callers(cm) == ({"local", "use"} if target else {"local"})


def test_constructor_evidence_does_not_survive_a_binding_bound(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "model.py").write_text(_MODEL)
    with CodeMap(tmp_path) as cm:
        assert _callers(cm) == {"local"}
        with monkeypatch.context() as limited:
            limited.setattr(python_binding_scope, "MAX_BINDING_NODES", 2)
            assert _callers(cm) == set()
        assert _callers(cm) == {"local"}
