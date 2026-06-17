"""Tests for DAG construction and validation."""

import pytest
from recon.engine.dag import (
    detect_cycles,
    topological_sort,
    validate_dag,
    find_runnable_stages,
    get_dependency_map,
)


class TestCycleDetection:
    def test_no_cycle_linear(self):
        stages = {"a": [], "b": ["a"], "c": ["b"]}
        assert detect_cycles(stages) is None

    def test_no_cycle_diamond(self):
        stages = {"a": [], "b": ["a"], "c": ["a"], "d": ["b", "c"]}
        assert detect_cycles(stages) is None

    def test_cycle_detected(self):
        stages = {"a": ["c"], "b": ["a"], "c": ["b"]}
        cycles = detect_cycles(stages)
        assert cycles is not None
        assert len(cycles) > 0

    def test_self_cycle(self):
        stages = {"a": ["a"]}
        cycles = detect_cycles(stages)
        assert cycles is not None


class TestTopologicalSort:
    def test_linear(self):
        stages = {"a": [], "b": ["a"], "c": ["b"]}
        order = topological_sort(stages)
        assert order.index("a") < order.index("b") < order.index("c")

    def test_diamond(self):
        stages = {"a": [], "b": ["a"], "c": ["a"], "d": ["b", "c"]}
        order = topological_sort(stages)
        assert order.index("a") < order.index("b")
        assert order.index("a") < order.index("c")
        assert order.index("b") < order.index("d")
        assert order.index("c") < order.index("d")


class TestValidation:
    def test_valid_dag(self):
        stages = {"a": [], "b": ["a"], "c": ["a"]}
        assert validate_dag(stages) == []

    def test_missing_dependency(self):
        stages = {"a": ["nonexistent"], "b": ["a"]}
        errors = validate_dag(stages)
        assert len(errors) > 0
        assert "nonexistent" in errors[0]

    def test_self_dependency(self):
        stages = {"a": ["a"]}
        errors = validate_dag(stages)
        assert any("self-dependency" in e for e in errors)


class TestRunnableStages:
    def test_find_runnable(self):
        all_stages = {"a": None, "b": None, "c": None}
        dep_map = {"a": [], "b": ["a"], "c": ["a"]}

        # Nothing completed yet — only 'a' is runnable
        runnable = find_runnable_stages(all_stages, dep_map, set(), set(), set())
        assert runnable == ["a"]

        # After 'a' completes — 'b' and 'c' are runnable
        runnable = find_runnable_stages(all_stages, dep_map, {"a"}, set(), set())
        assert set(runnable) == {"b", "c"}

        # After all complete — nothing
        runnable = find_runnable_stages(all_stages, dep_map, {"a", "b", "c"}, set(), set())
        assert runnable == []

    def test_failed_block(self):
        all_stages = {"a": None, "b": None}
        dep_map = {"a": [], "b": ["a"]}

        # 'a' failed — 'b' should not be runnable
        runnable = find_runnable_stages(all_stages, dep_map, set(), set(), {"a"})
        assert runnable == []
