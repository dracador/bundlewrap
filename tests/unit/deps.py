from bundlewrap.deps import (
    remove_dep_from_items,
    remove_item_dependents,
)


class _FakeItem:
    """
    Stand-in for an Item for tests that exercise dep manipulation
    helpers. Carries the attributes those helpers actually read or
    write: id, _deps, _deps_needs, _deps_needed_by, cascade_skip.
    """

    def __init__(self, item_id, cascade_skip=True):
        self.id = item_id
        self._deps = set()
        self._deps_needs = set()
        self._deps_needed_by = set()
        self.cascade_skip = cascade_skip

    def __repr__(self):
        return f"<FakeItem {self.id}>"


def _build_dependents(items):
    """
    Mirror what production code does after prepare_dependencies, so
    these tests don't need a full Repo/Node setup.
    """
    for item in items:
        item._dependents = set()
    for item in items:
        for dep in item._deps:
            dep._dependents.add(item)


def test_remove_dep_from_items_only_touches_dependents():
    a = _FakeItem("a")
    b = _FakeItem("b")
    c = _FakeItem("c")
    d = _FakeItem("d")  # unrelated to a

    b._deps = {a}
    c._deps = {a}
    d._deps = {b}

    items = {a, b, c, d}
    _build_dependents(items)

    remove_dep_from_items(items, a)

    assert a not in b._deps
    assert a not in c._deps
    # d never had a as a dep
    assert b in d._deps


def test_remove_dep_from_items_no_dependents_is_noop():
    a = _FakeItem("a")
    b = _FakeItem("b")  # has no deps at all
    items = {a, b}
    _build_dependents(items)

    remove_dep_from_items(items, a)

    assert b._deps == set()


def test_remove_item_dependents_cascades_via_needs():
    a = _FakeItem("a")
    b = _FakeItem("b")
    c = _FakeItem("c")  # depends on b through `after`, not `needs`

    b._deps = {a}
    b._deps_needs = {a}
    c._deps = {a}
    # c depends on a but NOT through needs / needed_by

    items = {a, b, c}
    _build_dependents(items)

    remaining, removed = remove_item_dependents(items, a)

    # b had a in _deps_needs, so it's cascade-removed
    assert b in removed
    assert b not in remaining
    # c had a in _deps but only via "after", so it stays
    assert c in remaining
    # _deps cleared on both
    assert a not in b._deps
    assert a not in c._deps


def test_remove_item_dependents_recurses_when_cascade_skip():
    a = _FakeItem("a")
    b = _FakeItem("b", cascade_skip=True)
    c = _FakeItem("c")

    b._deps = {a}
    b._deps_needs = {a}
    c._deps = {b}
    c._deps_needs = {b}

    items = {a, b, c}
    _build_dependents(items)

    remaining, removed = remove_item_dependents(items, a)

    assert b in removed
    assert c in removed
    assert remaining == {a}


def test_remove_item_dependents_does_not_recurse_when_cascade_skip_false():
    a = _FakeItem("a")
    b = _FakeItem("b", cascade_skip=False)
    c = _FakeItem("c")

    b._deps = {a}
    b._deps_needs = {a}
    c._deps = {b}
    c._deps_needs = {b}

    items = {a, b, c}
    _build_dependents(items)

    remaining, removed = remove_item_dependents(items, a)

    # b is removed (cascade target), c is NOT (b doesn't cascade)
    assert b in removed
    assert c not in removed
    # but b is removed from c's _deps via the cascade_skip=False branch
    assert b not in c._deps
