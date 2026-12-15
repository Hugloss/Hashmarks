"""Body-shape evidence is bounded syntax with explicit information loss."""

from __future__ import annotations

import ast
from dataclasses import FrozenInstanceError
from hashlib import sha256

import pytest

from hashmarks.codemap.navigation_body_shape import observe_python_body
from hashmarks.python_ast_cache import parse_python_ast


def _function(source: str) -> ast.FunctionDef | ast.AsyncFunctionDef:
    node = parse_python_ast(source).body[0]
    assert isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    return node


def _set_attribute(target: object, attribute: str, value: object) -> None:
    """Exercise runtime immutability without a statically invalid assignment."""
    setattr(target, attribute, value)


def _private_callback(name: str, value: str, message: str) -> str:
    return f"""def {name}(callback, *args, **kwargs):
    failed = False
    try:
        {value} = callback(*args, **kwargs)
    except Exception:
        failed = True
    if failed:
        raise ValueError({message!r})
    return {value}
"""


def test_renamed_domain_callbacks_share_shape_but_keep_differences() -> None:
    left = observe_python_body(
        _function(_private_callback("private_call", "result", "private invoice error"))
    )
    right = observe_python_body(
        _function(_private_callback("invoke_model", "output", "private part error"))
    )
    assert left.state == right.state == "observed"
    assert left.shape_state == right.shape_state == "observed"
    assert (
        left.normalization
        == right.normalization
        == ("identifier-and-literal-normalized")
    )
    assert left.shape == right.shape and left.shape is not None
    assert left.exact != right.exact
    assert left.identifiers != right.identifiers
    assert left.literals != right.literals
    assert "private invoice" not in repr(left)
    assert left.shape.hex() not in repr(left)


@pytest.mark.parametrize(
    "other",
    [
        "def calc(a, b):\n    result = a + b\n    return result\n",
        "def calc(b, a):\n    result = a - b\n    return result\n",
        "def calc(a, b):\n    result = b - a\n    return result\n",
    ],
)
def test_operators_and_argument_position_relationships_are_significant(
    other: str,
) -> None:
    left = observe_python_body(
        _function("def calc(x, y):\n    value = x - y\n    return value\n")
    )
    right = observe_python_body(_function(other))
    assert left.shape != right.shape


@pytest.mark.parametrize(
    "other",
    [
        "def calc(rows):\n    value = sum(rows)\n    return value\n",
        "def calc(rows):\n    value = rows.count()\n    return value\n",
        "def calc(rows):\n    value = len(rows, default=1)\n    return value\n",
    ],
)
def test_free_calls_member_names_and_call_keywords_remain_distinct(other: str) -> None:
    left = observe_python_body(
        _function("def calc(items):\n    value = len(items)\n    return value\n")
    )
    assert left.shape != observe_python_body(_function(other)).shape


def test_member_spelling_is_not_normalized_as_a_local_name() -> None:
    source = "def calc(items):\n    value = items.pop()\n    return value\n"
    left = observe_python_body(_function(source))
    right = observe_python_body(_function(source.replace(".pop()", ".clear()")))
    assert left.shape != right.shape


def test_literal_types_and_boolean_control_flags_remain_significant() -> None:
    source = "def calc():\n    value = 2\n    return value\n"
    initial = observe_python_body(_function(source))
    changed = observe_python_body(_function(source.replace("2", "3")))
    assert initial.shape == changed.shape and initial.literals != changed.literals
    assert (
        initial.shape
        != observe_python_body(_function(source.replace("2", "2.0"))).shape
    )
    true = observe_python_body(_function(source.replace("2", "True")))
    false = observe_python_body(_function(source.replace("2", "False")))
    assert true.shape != false.shape


def test_substantial_single_return_predicate_is_observed() -> None:
    source = """def valid(value):
    return (type(value) is str and 1 <= len(value) <= 128
            and value.isprintable() and value == value.strip())
"""
    left = observe_python_body(_function(source))
    right = observe_python_body(_function(source.replace("value", "label")))
    assert left.state == right.state == "observed"
    assert left.shape == right.shape


@pytest.mark.parametrize(
    "body", ["pass", "...", "return 1", "return item", "return item.value"]
)
def test_trivial_single_statement_bodies_are_excluded(body: str) -> None:
    observed = observe_python_body(
        _function(f"def placeholder(item: ImportantType):\n    {body}\n")
    )
    assert observed.state == observed.shape_state == "trivial"
    assert observed.exact is None and observed.shape is None


def test_exact_body_compatibility_and_admitted_ast_immutability() -> None:
    node = _function('''@wrapper
def first(value=source()):
    """A different description."""
    total = value + 1
    return total
''')
    before = ast.dump(node, include_attributes=True)
    expected = ast.Module(body=node.body[1:], type_ignores=[])
    observed = observe_python_body(node)
    other = observe_python_body(
        _function(
            "def second(value=other()):\n    total = value + 1\n    return total\n"
        )
    )
    assert observed.exact == sha256(ast.dump(expected).encode()).digest()
    assert observed.exact == other.exact and observed.shape == other.shape
    assert ast.dump(node, include_attributes=True) == before
    with pytest.raises(FrozenInstanceError):
        _set_attribute(observed, "state", "changed")


@pytest.mark.parametrize(
    "source",
    [
        "def f(values):\n    result = lambda value: value + 1\n    return result\n",
        "def f():\n    global value\n    value = 1\n    return value\n",
        "def f():\n    import math\n    return math.pi\n",
        "def f():\n    def nested(): return 1\n    return nested()\n",
    ],
)
def test_unsupported_binding_scopes_keep_exact_observation_only(source: str) -> None:
    observed = observe_python_body(_function(source))
    assert observed.state == "observed" and observed.exact is not None
    assert observed.shape_state == "unsupported-scope" and observed.shape is None
    assert observed.normalization is None


def test_node_limit_is_observable_and_does_not_count_an_unread_tail() -> None:
    node = _function("def f(value):\n    result = value + 1\n    return result\n")
    observed = observe_python_body(node, max_nodes=4)
    assert observed.state == observed.shape_state == "node-limit"
    assert observed.normalization is None
    assert observed.node_count == 5
    assert observed.exact is None and observed.shape is None


def test_parameter_binding_budget_can_withhold_only_shape() -> None:
    args = ",".join(f"arg{index}" for index in range(30))
    node = _function(f"def f({args}):\n    value = 1\n    return value\n")
    observed = observe_python_body(node, max_nodes=20)
    assert observed.state == "observed" and observed.exact is not None
    assert observed.shape_state == "parameter-limit" and observed.shape is None
    assert observed.normalization is None


@pytest.mark.parametrize("bound", [0, -1, True, 513])
def test_invalid_node_budget_fails_before_observation(bound: int) -> None:
    with pytest.raises(ValueError, match="max_nodes"):
        observe_python_body(_function("def f(): pass\n"), max_nodes=bound)


def test_large_integer_serialization_is_observably_unavailable() -> None:
    node = _function("def f():\n    value = 0x" + "F" * 4000 + "\n    return value\n")
    observed = observe_python_body(node)
    assert observed.state == observed.shape_state == "syntax-limit"
    assert observed.exact is None and observed.shape is None


def test_exception_binding_and_async_call_patterns_keep_local_roles() -> None:
    source = """async def query(callback):
    try:
        result = await callback()
    except ValueError as error:
        result = str(error)
    return result
"""
    left = observe_python_body(_function(source))
    right = observe_python_body(
        _function(
            source.replace("callback", "fetch")
            .replace("result", "answer")
            .replace("error", "failure")
        )
    )
    assert left.shape == right.shape and left.shape is not None
    assert left.identifiers != right.identifiers


def test_parameter_reassignment_does_not_match_a_new_local() -> None:
    reassigned = _function(
        "def first(items, last=None):\n    for last in items: pass\n    return last\n"
    )
    local = _function(
        "def second(rows):\n    for item in rows: pass\n    return item\n"
    )
    assert observe_python_body(reassigned).shape != observe_python_body(local).shape


def test_unused_trailing_parameters_do_not_renumber_body_locals() -> None:
    original = observe_python_body(
        _function("def first(item):\n    value = item + 1\n    return value\n")
    )
    other = observe_python_body(
        _function("def second(item, extra):\n    value = item + 2\n    return value\n")
    )
    assert original.shape == other.shape and original.shape is not None
    assert original.identifiers == other.identifiers
    assert original.literals != other.literals


def test_deleted_function_local_is_not_a_free_name() -> None:
    text = "def first():\n    del item\n    return 42\n"
    original = observe_python_body(_function(text))
    renamed = observe_python_body(_function(text.replace("item", "other")))
    assert original.shape == renamed.shape and original.shape is not None
    assert original.identifiers != renamed.identifiers


def test_nonunique_parameters_preserve_only_exact_syntax() -> None:
    node = _function("def edit(x, x):\n    value = x + 1\n    return value\n")
    observed = observe_python_body(node)
    assert observed.shape is None and observed.shape_state == "unsupported-scope"
    assert observed.exact is not None


@pytest.mark.skipif(
    not hasattr(ast, "TypeAlias"), reason="requires native type alias syntax"
)
def test_type_alias_annotation_scope_does_not_collapse_onto_a_parameter() -> None:
    for source in (
        "def first(T):\n    type Alias[T] = list[T]\n    return Alias\n",
        "def second(value):\n    type Other[T] = list[value]\n    return Other\n",
    ):
        observation = observe_python_body(_function(source))
        assert observation.exact is not None
        assert (
            observation.shape is None and observation.shape_state == "unsupported-scope"
        )


@pytest.mark.skipif(not hasattr(ast, "TemplateStr"), reason="requires native templates")
def test_template_expression_text_has_no_normalized_shape() -> None:
    observation = observe_python_body(
        _function('def first(value):\n    label = t"cost {value}"\n    return label\n')
    )
    assert observation.exact is not None
    assert observation.shape is None and observation.shape_state == "unsupported-syntax"


def test_shape_budget_failure_preserves_successful_exact_observation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from hashmarks.codemap import navigation_body_shape

    def exhausted(*args: object) -> bytes:
        raise RecursionError

    node = _function("def example(x):\n    value = x + 1\n    return value\n")
    expected = observe_python_body(node).exact
    monkeypatch.setattr(navigation_body_shape, "_digest", exhausted)
    observed = observe_python_body(node)
    assert observed.state == "observed" and observed.exact == expected
    assert observed.shape_state == "syntax-limit" and observed.shape is None
    assert observed.normalization is None


@pytest.mark.parametrize(
    "expression",
    [
        "[item + 17 for item in items]",
        "{item + 17 for item in items}",
        "{item: item + 17 for item in items}",
        "(item + 17 for item in items)",
        "[[inner + 17 for inner in outer] for outer in items]",
    ],
)
def test_comprehensions_compare_only_literals_and_preserve_the_admitted_tree(
    expression: str,
) -> None:
    source = f"def first(items):\n    result = {expression}\n    return result\n"
    node = _function(source)
    before = ast.dump(node, include_attributes=True)
    left = observe_python_body(node)
    right = observe_python_body(_function(source.replace("17", "23")))
    assert left.state == right.state == "observed"
    assert left.shape_state == right.shape_state == "observed"
    assert left.normalization == right.normalization == "literal-normalized"
    assert left.shape == right.shape and left.shape is not None
    assert left.exact != right.exact and left.literals != right.literals
    assert left.identifiers == right.identifiers
    assert ast.dump(node, include_attributes=True) == before


def test_comprehension_guard_messages_remain_private_and_distinguishable() -> None:
    source = """def admit(items):
    if any(item > 17 for item in items):
        raise ValueError("private source message")
    return items
"""
    left = observe_python_body(_function(source))
    right = observe_python_body(
        _function(source.replace("private source message", "other private message"))
    )
    assert left.normalization == right.normalization == "literal-normalized"
    assert left.shape == right.shape and left.shape is not None
    assert left.exact != right.exact and left.literals != right.literals
    assert left.identifiers == right.identifiers
    assert "private source message" not in repr(left)
    assert left.shape.hex() not in repr(left)


@pytest.mark.parametrize(
    "other",
    [
        "[row + 17 for row in items]",
        "[item + 17 for item in source]",
        "[items + 17 for item in items]",
        "[item - 17 for item in items]",
        "[item + 17 for item in items if item]",
        "{item + 17 for item in items}",
        "(item + 17 for item in items)",
    ],
)
def test_literal_only_comprehensions_keep_names_operators_and_scope_syntax(
    other: str,
) -> None:
    original = observe_python_body(
        _function(
            "def calc(items):\n    result = [item + 17 for item in items]\n"
            "    return result\n"
        )
    )
    changed = observe_python_body(
        _function(f"def calc(items):\n    result = {other}\n    return result\n")
    )
    assert original.normalization == changed.normalization == "literal-normalized"
    assert original.shape != changed.shape


def test_literal_only_comprehension_does_not_rename_outer_parameters() -> None:
    source = (
        "def calc(items):\n    value = sum(item for item in items)\n    return value\n"
    )
    left = observe_python_body(_function(source))
    right = observe_python_body(_function(source.replace("items", "rows")))
    assert left.normalization == right.normalization == "literal-normalized"
    assert left.shape != right.shape and left.identifiers != right.identifiers


def test_literal_only_mode_keeps_body_syntax_without_inferring_binding_roles() -> None:
    source = (
        "def collect(items, total):\n"
        "    total: Literal[1] = sum(x for x in items)\n"
        "    return total\n"
    )
    parameter = observe_python_body(_function(source))
    local = observe_python_body(
        _function(source.replace("items, total", "items").replace("[1]", "[2]"))
    )
    assert parameter.normalization == local.normalization == "literal-normalized"
    assert parameter.shape == local.shape and parameter.shape is not None
    assert parameter.identifiers == local.identifiers
    assert parameter.literals != local.literals
    assert parameter.exact != local.exact


def test_comprehension_boolean_flags_and_async_iteration_stay_distinct() -> None:
    source = (
        "async def calc(items):\n"
        "    result = [item async for item in items if True]\n    return result\n"
    )
    original = observe_python_body(_function(source))
    false = observe_python_body(_function(source.replace("True", "False")))
    synchronous = observe_python_body(_function(source.replace(" async for", " for")))
    assert original.normalization == false.normalization == "literal-normalized"
    assert synchronous.normalization == "literal-normalized"
    assert original.shape != false.shape and original.shape != synchronous.shape


def test_assignment_expression_names_in_comprehensions_are_preserved() -> None:
    source = """def calc(items):
    total = 0
    result = [(total := item + 17) for item in items]
    return total, result
"""
    original = observe_python_body(_function(source))
    renamed = observe_python_body(_function(source.replace("total", "other")))
    changed = observe_python_body(_function(source.replace("17", "23")))
    assert original.normalization == renamed.normalization == "literal-normalized"
    assert original.shape != renamed.shape
    assert original.shape == changed.shape and original.literals != changed.literals


@pytest.mark.parametrize(
    "prefix",
    [
        "    def helper(): return 1\n",
        "    class Helper: pass\n",
        "    helper = lambda value: value\n",
        "    global helper\n",
        "    nonlocal helper\n",
        "    import math\n",
        "    match items:\n        case []: pass\n",
    ],
)
def test_comprehension_does_not_admit_other_unsupported_binding_syntax(
    prefix: str,
) -> None:
    observation = observe_python_body(
        _function(
            f"def calc(items):\n{prefix}"
            "    result = [item + 17 for item in items]\n    return result\n"
        )
    )
    assert observation.exact is not None
    assert observation.shape is None and observation.shape_state == "unsupported-scope"
    assert observation.normalization is None


def test_literal_only_comprehension_preserves_parameter_admission_bounds() -> None:
    body = "\n    result = [item + 17 for item in items]\n    return result\n"
    duplicate = observe_python_body(_function("def calc(items, items):" + body))
    assert duplicate.exact is not None and duplicate.shape is None
    assert duplicate.shape_state == "unsupported-scope"
    parameters = ",".join(["items", *(f"extra{index}" for index in range(32))])
    bounded = observe_python_body(
        _function(f"def calc({parameters}):" + body), max_nodes=32
    )
    assert bounded.exact is not None and bounded.shape is None
    assert bounded.shape_state == "parameter-limit"
    assert bounded.normalization is duplicate.normalization is None
