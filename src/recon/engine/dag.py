"""DAG construction, validation, and traversal."""

from collections import deque
from typing import Optional


class DAGError(Exception):
    """Raised when the DAG structure is invalid."""
    pass


def detect_cycles(stages: dict[str, list[str]]) -> Optional[list[str]]:
    """
    Detect cycles using Kahn's algorithm (in-degree BFS).
    Returns a list of nodes in a cycle if one exists, otherwise None.
    """
    all_nodes = set(stages.keys())
    # Also include nodes that appear only as dependencies
    for deps in stages.values():
        all_nodes.update(deps)

    in_degree: dict[str, int] = {node: 0 for node in all_nodes}
    adjacency: dict[str, list[str]] = {node: [] for node in all_nodes}

    for node, deps in stages.items():
        for dep in deps:
            adjacency[dep].append(node)
            in_degree[node] += 1

    queue = deque([n for n, d in in_degree.items() if d == 0])
    visited: set[str] = set()

    while queue:
        current = queue.popleft()
        visited.add(current)
        for neighbor in adjacency.get(current, []):
            in_degree[neighbor] -= 1
            if in_degree[neighbor] == 0:
                queue.append(neighbor)

    if len(visited) != len(all_nodes):
        # Find the cycle nodes
        cycle_nodes = all_nodes - visited
        return list(cycle_nodes)
    return None


def topological_sort(stages: dict[str, list[str]]) -> list[str]:
    """
    Produce a topological ordering of the DAG.
    Returns a list of stage names in dependency-respecting order.
    """
    all_nodes = set(stages.keys())
    for deps in stages.values():
        all_nodes.update(deps)

    in_degree = {node: 0 for node in all_nodes}
    adjacency: dict[str, list[str]] = {node: [] for node in all_nodes}

    for node, deps in stages.items():
        for dep in deps:
            adjacency[dep].append(node)
            in_degree[node] += 1

    queue = deque([n for n, d in in_degree.items() if d == 0])
    result = []

    while queue:
        current = queue.popleft()
        result.append(current)
        for neighbor in adjacency.get(current, []):
            in_degree[neighbor] -= 1
            if in_degree[neighbor] == 0:
                queue.append(neighbor)

    return result


def validate_dag(stages: dict[str, list[str]]) -> list[str]:
    """
    Validate a DAG definition.
    Returns a list of errors. Empty list means valid.
    """
    errors = []

    # 1. Check all dependency references exist
    all_names = set(stages.keys())
    for name, deps in stages.items():
        for dep in deps:
            if dep not in all_names and dep != "__root__":
                errors.append(
                    f"Stage '{name}' depends on '{dep}' which is not defined"
                )

    # 2. Check for cycles
    cycles = detect_cycles(stages)
    if cycles:
        errors.append(
            f"Cycle detected involving stages: {', '.join(sorted(cycles))}"
        )

    # 3. Check no self-dependency
    for name, deps in stages.items():
        if name in deps:
            errors.append(f"Stage '{name}' has a self-dependency")

    return errors


def find_runnable_stages(
    all_stages: dict[str, "StageInstance"],
    dependency_map: dict[str, list[str]],
    completed_ids: set[str],
    running_ids: set[str],
    failed_ids: set[str],
) -> list[str]:
    """
    Find all stages whose dependencies are fully met.

    Args:
        all_stages: Dict of stage_name -> StageInstance
        dependency_map: Dict of stage_name -> list of dep stage names
        completed_ids: Set of completed stage names
        running_ids: Set of currently running stage names
        failed_ids: Set of failed stage names

    Returns:
        List of stage names ready to run
    """
    runnable = []
    for name in all_stages:
        if name in completed_ids or name in running_ids or name in failed_ids:
            continue
        deps = dependency_map.get(name, [])
        if all(dep in completed_ids for dep in deps):
            runnable.append(name)
    return runnable


def get_dependency_map(stages: dict[str, list[str]]) -> dict[str, list[str]]:
    """Normalize dependency map to include all stages (even those with no deps)."""
    result = {}
    all_names = set(stages.keys())
    for deps in stages.values():
        all_names.update(deps)
    for name in all_names:
        result[name] = stages.get(name, [])
    return result
