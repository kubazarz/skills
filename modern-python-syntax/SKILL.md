---
name: modern-python-syntax
description: Apply modern Python syntax features from versions 3.11 through 3.15 when writing, reviewing, or refactoring Python code. Use when the user asks to write Python, generate a Python snippet, refactor or modernize Python code, review a Python file, or explicitly mentions Python 3.11, 3.12, 3.13, 3.14, or 3.15. Prefer PEP 695 generic syntax over `typing.TypeVar`, PEP 654 exception groups with `except*`, PEP 701 expressive f-strings, `Self`, `TaskGroup`, unparenthesized `except`, and t-strings where appropriate. Skip when working on codebases targeting Python 3.10 or older.
metadata:
  version: 1.1.0
  python-versions: "3.11, 3.12, 3.13, 3.14, 3.15"
  category: code-style
---

# Modern Python Syntax (3.11 – 3.15)

## Purpose

Use the syntax and standard-library features available from Python 3.11 through 3.15 that fit the codebase's supported versions.

## When to apply

Before writing or editing Python, find the oldest version the codebase supports.

1. Check `pyproject.toml` for `requires-python` or `python_requires`
2. Check `.python-version`, `Pipfile`, or CI config if present
3. If no signal, **ask the user** which version they target before applying 3.12+ syntax
4. If the user is clearly on an older version (e.g., a Django LTS on 3.10), fall back to the legacy form and do not force the new syntax

Use each feature only if the oldest supported Python version meets its minimum version below. Python 3.15-only syntax requires a 3.15 or newer parser wherever the file is loaded, even inside a runtime version check.

## Feature reference

### Python 3.11

**PEP 654 — Exception groups and `except*`** (for concurrent / aggregate errors)

```python
# Raising several unrelated errors at once
raise ExceptionGroup("validation failed", [
    ValueError("bad email"),
    KeyError("missing id"),
])

# Handling them — each except* branch runs independently
try:
    run_all_tasks()
except* ValueError as eg:
    log_validation_errors(eg.exceptions)
except* ConnectionError as eg:
    retry(eg.exceptions)
```

Use this whenever multiple independent errors can surface together — especially inside `asyncio.TaskGroup`, parallel job runners, or batch validators. Do **not** convert ordinary sequential `try/except` to `except*` — it adds noise when there is no group.

**`asyncio.TaskGroup`** — run related tasks with sibling cancellation

```python
import asyncio


async def main() -> None:
    async with asyncio.TaskGroup() as group:
        first = group.create_task(asyncio.sleep(0, result=1))
        second = group.create_task(asyncio.sleep(0, result=2))
    print(first.result(), second.result())


asyncio.run(main())
```

A task failure other than `CancelledError` cancels the remaining tasks. After all tasks finish, `TaskGroup` raises ordinary failures together in an `ExceptionGroup`.

By default, `asyncio.gather()` propagates the first exception immediately while the other awaitables continue running. With `return_exceptions=True`, it collects exceptions alongside successful results.

**`typing.Self`** — for fluent builders, `__enter__`, and factory methods

```python
from typing import Self

class QueryBuilder:
    def where(self, **kw) -> Self:
        self._filters.update(kw)
        return self
```

Replaces `-> "QueryBuilder"` strings and TypeVar-bound-to-class tricks. Apply to any method returning `self` or an instance of the current class.

**`BaseException.add_note()`** — attach context to an in-flight exception

```python
try:
    parse(payload)
except ValueError as e:
    e.add_note(f"while parsing payload id={payload_id}")
    raise
```

Better than wrapping-and-re-raising when the original exception type should be preserved.

**`typing.LiteralString`, `Required`, `NotRequired`** — tighten type hints where they matter (SQL/shell safety, partial TypedDicts).

### Python 3.12

**PEP 695 — inline generic syntax and `type` statement** (the single biggest readability win)

```python
# Old (3.11 and earlier)
from typing import TypeVar, Generic
T = TypeVar("T")
class Stack(Generic[T]):
    def push(self, item: T) -> None: ...

# New (3.12+)
class Stack[T]:
    def push(self, item: T) -> None: ...

def first[T](items: list[T]) -> T:
    return items[0]

# Bounds and constraints
def longest[T: str](a: T, b: T) -> T: ...
def process[T: (int, str)](item: T) -> None: ...

# ParamSpec / TypeVarTuple
type IntFunc[**P] = Callable[P, int]
type LabeledTuple[*Ts] = tuple[str, *Ts]
```

**`type` statement for aliases** — unambiguous, lazy, and generic-friendly:

```python
type UserId = int
type Result[T] = tuple[T, Exception | None]
type JSON = dict[str, "JSON"] | list["JSON"] | str | int | float | bool | None
```

Drop the `from typing import TypeAlias` + `: TypeAlias =` dance. Drop module-level `TypeVar` declarations whenever the type parameter is used in exactly one place.

**PEP 701 — unrestricted f-strings**

```python
# Reuse the same quotes inside an f-string
print(f"user: {data["name"]}")

# Multi-line expressions, comments, backslashes are all legal now
result = f"""Total: {
    sum(
        line.amount  # skip voided
        for line in invoice.lines
        if not line.voided
    ):.2f
}"""
```

Useful when embedding dict lookups or non-trivial expressions — no more juggling single/double quotes.

**`pathlib.Path.walk()`** — traverse a directory tree from a `Path` object.

### Python 3.13

**PEP 696 — defaults for type parameters**

```python
# 3.13+
class Container[T = int]:
    def __init__(self, value: T) -> None:
        self.value = value

Container()       # T defaults to int
Container("hi")   # T inferred as str

type Response[T = dict[str, Any]] = tuple[int, T]
```

Great for generic container classes and response types where a sensible default exists.

**`typing.TypeIs`** — precise type narrowing (stricter than `TypeGuard`)

```python
from typing import TypeIs

def is_str_list(val: list[object]) -> TypeIs[list[str]]:
    return all(isinstance(x, str) for x in val)

def handle(items: list[object]) -> None:
    if is_str_list(items):
        # items narrowed to list[str] here
        # AND in the else branch, narrowed to "not list[str]"
        ...
```

Prefer `TypeIs` over `TypeGuard` for new narrowing helpers — it narrows both branches, not just the positive one.

**`typing.ReadOnly` in TypedDict** — mark immutable keys

```python
from typing import ReadOnly, TypedDict

class Song(TypedDict):
    name: ReadOnly[str]
    band: ReadOnly[str]
    plays: int   # still mutable
```

**`warnings.deprecated()` decorator** — machine-readable deprecation for runtime + type checker

```python
from warnings import deprecated

@deprecated("Use fetch_user_v2 instead; removed in 2.0")
def fetch_user(id: int) -> User: ...
```

### Python 3.14

**PEP 758 — unparenthesized `except`**

```python
# Still valid
try:
    do_work()
except (ValueError, TypeError):
    ...

# New concise form (no `as` clause)
try:
    do_work()
except ValueError, TypeError:
    ...

# Parentheses still REQUIRED when binding with `as`
try:
    do_work()
except (ValueError, TypeError) as e:
    log(e)
```

Same rule applies to `except*`. Drop parentheses only when there is no `as` clause.

**PEP 649 — deferred evaluation of annotations**

Forward references no longer need string quotes at definition time:

```python
from dataclasses import dataclass, field


@dataclass
class LinkedList:
    head: Node


@dataclass
class Node:
    next: Node | None = None
    children: list[Node] = field(default_factory=list)
```

When writing new code for 3.14, drop the string quotes around self-referential and forward-referenced types. Do **not** do this in libraries that still support 3.13 or earlier — it will break at runtime.

**PEP 750 — t-strings (template string literals)**

Unlike `f"..."`, a `t"..."` produces a `Template` object with static parts and interpolations separated — let a consumer function handle escaping:

```python
from string.templatelib import Template

def sql(template: Template) -> tuple[str, list]:
    query_parts, params = [], []
    for part in template:
        if isinstance(part, str):
            query_parts.append(part)
        else:
            query_parts.append("?")
            params.append(part.value)
    return "".join(query_parts), params

user_id = 42
stmt, params = sql(t"SELECT * FROM users WHERE id = {user_id}")
# stmt   == "SELECT * FROM users WHERE id = ?"
# params == [42]
```

Reach for t-strings when building SQL, shell commands, HTML, or logging templates where user values must be escaped or separated from structure. Reach for f-strings for everything else. **Do not** use t-strings just because they exist — plain f-strings remain correct for ordinary formatting.

**PEP 765 — `return`/`break`/`continue` in `finally` is now a `SyntaxWarning`**

```python
# This now warns — and usually indicates a real bug
def foo():
    try:
        raise ValueError("oops")
    finally:
        return "swallowed"   # SyntaxWarning: 'return' in a 'finally' block
```

When reviewing code, flag these — they silently swallow exceptions.

**PEP 734 — subinterpreters in the stdlib**

For CPU-bound work on 3.14, `concurrent.interpreters` and `concurrent.futures.InterpreterPoolExecutor` are now first-class. Consider them as an alternative to `multiprocessing` when the overhead of process creation hurts and data-passing is simple.

### Python 3.15

**PEP 798 — Starred comprehensions**

Use `*` to flatten iterables in list and set comprehensions and generator expressions. Use `**` to merge mappings in a dict comprehension. Later mappings win when keys repeat.

```python
batches = [[1, 2], [2, 3]]
assert [*batch for batch in batches] == [1, 2, 2, 3]
assert {*batch for batch in batches} == {1, 2, 3}
assert tuple(*batch for batch in batches) == (1, 2, 2, 3)

updates = [{"x": 1}, {"x": 2, "y": 3}]
assert {**update for update in updates} == {"x": 2, "y": 3}
```

**PEP 810 — Explicit lazy imports**

Use `lazy import` at module scope when deferral meaningfully improves startup and the first use can safely trigger module execution, side effects, and any import failure.

```python
import sys

lazy import statistics

assert "statistics" not in sys.modules
assert statistics.mean([2, 4]) == 3
assert "statistics" in sys.modules
```

**PEP 661 — `sentinel()`**

Use a named sentinel when an omitted argument has a different meaning from any valid value, including `None`. Compare the sentinel by identity.

```python
UNSET = sentinel("UNSET")


def label(value: str | None | UNSET = UNSET) -> str | None:
    if value is UNSET:
        return "untitled"
    return value


assert label() == "untitled"
assert label(None) is None
```

**PEP 814 — `frozendict`**

Use `frozendict` for a shallowly immutable mapping. Nested values can still be mutable. The mapping is hashable only when every key and value is hashable.

```python
options = frozendict(mode="fast", retries=2)
cache = {options: "ready"}
assert cache[options] == "ready"
```

**PEP 728 — `TypedDict` with `closed=True` and `extra_items`**

Use `closed=True` to exclude undeclared keys, or `extra_items=T` to give undeclared keys a value type. Type checkers enforce these rules. Instances are ordinary dictionaries at runtime.

```python
from typing import TypedDict


class Job(TypedDict, closed=True):
    name: str


class Counters(TypedDict, extra_items=int):
    name: str


job: Job = {"name": "backup"}
counters: Counters = {"name": "backup", "files": 12}
assert job["name"] == counters["name"]
assert counters.get("files") == 12
```

**PEP 747 — `typing.TypeForm`**

Use `TypeForm` to annotate APIs or data that accept type expressions as values, including parameterized types and unions. An annotation describes the accepted expressions to type checkers. Runtime validation requires separate logic.

```python
from typing import TypeForm

schemas: dict[str, TypeForm[object]] = {"tags": list[str], "count": int | None}
assert schemas["tags"] == list[str]
```

## Decision flow for a write/edit task

1. **Determine target version** (pyproject.toml → user → assume 3.11 minimum for new code)
2. **Type hints**: if ≥ 3.12, use `class Foo[T]:` and `type Alias = ...`. If ≥ 3.13, add parameter defaults where useful.
3. **Forward references**: if ≥ 3.14, drop the string quotes. Otherwise keep them.
4. **Exception handling**:
   - Multiple exception types, no `as` clause, ≥ 3.14 → drop the parens
   - Concurrent/aggregate errors → raise `ExceptionGroup`, catch with `except*`
   - Need to enrich an exception → `add_note()`, don't wrap-and-reraise
5. **Async**. Choose `TaskGroup` when one task failure should cancel its siblings. Preserve `gather()` semantics when callers rely on them.
6. **Fluent / self-returning methods**: annotate with `Self`
7. **Templates for SQL/shell/HTML on ≥ 3.14**: consider t-strings; otherwise f-strings

## Anti-patterns to flag in review

- `TypeVar("T")` at module scope when T is used only by one class/function (≥ 3.12: inline it)
- `StrOrInt: TypeAlias = str | int` (≥ 3.12: use the `type` statement)
- `-> "ClassName"` return annotation inside `ClassName` (≥ 3.11: use `Self`; ≥ 3.14: drop the quotes entirely)
- Manual task creation and cleanup for related tasks that should cancel as a group (use `TaskGroup` on 3.11+)
- `try: ... except (E,): ...` with a one-element tuple — the parens are unnecessary even on older versions
- `return` or `break` inside a `finally:` block (always a bug; 3.14 now warns)

## What this skill does NOT do

- Does not rewrite working code just for stylistic modernization unless the user asks
- Does not use any 3.14-only syntax on pre-3.14 targets
- Does not touch free-threaded build / JIT / subinterpreter runtime concerns — those are runtime/deployment topics, not syntax
- Does not replace f-strings with t-strings by default; t-strings are for structured templates, not everyday formatting

## Sources

Official "What's New" documents:
- Python 3.11: https://docs.python.org/3/whatsnew/3.11.html
- Python 3.12: https://docs.python.org/3/whatsnew/3.12.html
- Python 3.13: https://docs.python.org/3/whatsnew/3.13.html
- Python 3.14: https://docs.python.org/3/whatsnew/3.14.html
- Python 3.15: https://docs.python.org/3/whatsnew/3.15.html
