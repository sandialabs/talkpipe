"""Every built-in source and segment declares what it requires and emits.

A component counts as declared when it carries a ``declare_io`` declaration,
overrides ``io_signature``, or is a decorated function whose annotations
give a signature. Anything else must be listed in ``UNDECLARED`` with the
reason nothing can be said about it.
"""

import pytest

from talkpipe.chatterlang import registry
from talkpipe.pipe.core import (
    AbstractFieldSegment,
    AbstractSegment,
    AbstractSource,
    component_io,
)

UNDECLARED = {
    "lambda": "evaluates an arbitrary expression",
    "snippet": "compiles a script file when the pipeline runs",
    "toDataFrame": "emits a pandas DataFrame; pandas is imported only on use",
    "reduceTSNE": "emits a numpy array; numpy is imported only on use",
}

_BASES = (AbstractSegment, AbstractSource, AbstractFieldSegment)


def _builtins():
    for reg in (registry.input_registry, registry.segment_registry):
        for name, cls in sorted(reg.all.items()):
            module = getattr(cls, "_original_func", cls).__module__
            if module.startswith("talkpipe."):
                yield name, cls


def _is_declared(cls) -> bool:
    if getattr(cls, "__io__", None) is not None:
        return True
    base_impls = {b.__dict__["io_signature"].__func__ for b in _BASES}
    if cls.io_signature.__func__ not in base_impls:
        return True
    return not component_io(cls).is_unknown


@pytest.mark.parametrize(("name", "cls"), list(_builtins()))
def test_builtin_declares_a_signature(name, cls):
    declared = _is_declared(cls)
    if name in UNDECLARED:
        assert not declared, f"{name} is declared now; remove it from UNDECLARED"
        return
    assert declared, (
        f"{name} declares no signature. Add @declare_io(...) above its "
        "@segment / @source / class, or list it in UNDECLARED with a reason."
    )


def test_allow_list_names_exist():
    names = {name for name, _ in _builtins()}
    assert set(UNDECLARED) <= names
