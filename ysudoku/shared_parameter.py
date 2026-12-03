"""Local alternatives coupled by a finite shared integer domain."""

from dataclasses import dataclass
from functools import lru_cache
from operator import eq, ge, gt, le, lt, ne
from time import monotonic

from . import predicate
from .constraints import Constraint
from .state import Contradiction, Reason, bits

COMPARE = {"eq": eq, "ne": ne, "lt": lt, "le": le, "gt": gt, "ge": ge}


def _test(expression, size):
    """Compile a local predicate. Empty whole-scope reducers are shorthand."""
    if expression == ["ordered"]:
        return lambda digits: all(a < b for a, b in zip(digits, digits[1:]))
    if expression == ["all_different"]:
        return lambda digits: len(set(digits)) == len(digits)
    if expression == ["not", ["ordered"]]:
        ordered = _test(["ordered"], size)
        return lambda digits: not ordered(digits)

    def expand(node):
        if isinstance(node, list):
            if len(node) == 1 and node[0] in ("ordered", "all_different", "sum", "min",
                                              "max", "count_distinct"):
                return [node[0], *(f"${i}" for i in range(size))]
            return [expand(item) for item in node]
        return node

    compiled = predicate.parse(expand(expression))
    if any(i >= size for i in predicate.variables(compiled)):
        raise ValueError("shared_parameter predicate variable outside its scope")
    return lambda digits: predicate.evaluate(compiled, digits)


@dataclass(frozen=True)
class Case:
    name: str
    relation: str
    when: object


class ScopeSupport:
    def __init__(self, size, values, measure, distinct, cases, required):
        self.size = size
        self.measure = {"sum": sum, "min": min, "max": max, "count_distinct": lambda ds: len(set(ds))}[measure]
        self.distinct = distinct
        lookup = {}
        compiled = []
        for case in cases:
            compare = COMPARE[case.relation]
            if case.relation not in lookup:
                lookup[case.relation] = {
                    observed: sum(1 << i for i, v in enumerate(values) if compare(observed, v))
                    for observed in range(1, 9 * size + 1)
                }
            compiled.append((_test(case.when, size) if case.when is not None else None,
                             lookup[case.relation], case.name == required))
        self.cases = compiled
        self.table = lru_cache(maxsize=96)(self._table)

    def supports(self, digits):
        seen, required = 0, 0
        value = self.measure(digits)
        for condition, table, is_required in self.cases:
            if not condition or condition(digits):
                allowed = table[value]
                seen |= allowed
                if is_required:
                    required |= allowed
        return seen, required

    def _table(self, domains, peers):
        candidates = [list(bits(domain)) for domain in domains]
        digits = [0] * self.size
        supports = [[0] * 10 for _ in domains]
        required = [[0] * 10 for _ in domains]
        possible, possible_required = 0, 0

        def visit(i, used):
            nonlocal possible, possible_required
            if i == self.size:
                allowed, mandatory = self.supports(digits)
                if not allowed:
                    return
                possible |= allowed
                possible_required |= mandatory
                for j, digit in enumerate(digits):
                    supports[j][digit] |= allowed
                    required[j][digit] |= mandatory
                return
            for digit in candidates[i]:
                bit = 1 << digit
                if self.distinct:
                    if used & bit:
                        continue
                elif any(digits[j] == digit for j in peers[i]):
                    continue
                digits[i] = digit
                visit(i+1, used | bit)

        visit(0, 0)
        return possible, possible_required, supports, required


class SharedParameter(Constraint):
    kind = "shared_parameter"

    def __init__(self, name, values, required, groups, spec):
        self.name = name
        self.values = values
        self.required = required
        self.groups = groups
        self.spec = spec
        self.scope = sorted({c for _, cells, _ in groups for c in cells})
        self.full = (1 << len(values)) - 1

    @classmethod
    def from_spec(cls, raw, elements, n):
        def scope(cells):
            cells = tuple(cells)
            if (not 2 <= len(cells) <= 6 or len(set(cells)) != len(cells)
                    or any(type(c) is not int or not 0 <= c < n*n for c in cells)):
                raise ValueError("shared_parameter requires 2–6 distinct cells per scope")
            return cells

        name = raw.get("parameter", "S")
        lo, hi = raw["range"]
        if type(lo) is not int or type(hi) is not int or not -1000 <= lo <= hi <= 1000 or hi - lo >= 64:
            raise ValueError("shared_parameter range requires at most 64 integers")
        if n > 9:
            raise ValueError("shared_parameter supports up to 9 digits")
        values = tuple(range(lo, hi+1))
        required = raw.get("required_case")
        groups, used = [], []
        has_required = not required
        for definition in raw["groups"]:
            scopes = ([(eid, scope(elements[eid].cells)) for eid in definition["elements"]]
                      if definition.get("elements") else [(definition.get("label"), scope(definition["cells"]))])
            used.extend(definition.get("elements", []))
            if definition.get("origin") == "marker":
                if definition.get("reverse"):
                    raise ValueError("choose either marker orientation or reverse")
                markers = [e for e in elements.values() if e.kind == "marker" and len(e.cells) == 1]
                oriented = []
                for label, path in scopes:
                    endpoints = [e for e in markers if e.cells[0] in (path[0], path[-1])]
                    if len({e.cells[0] for e in endpoints}) != 1:
                        raise ValueError(f"{label or path}: expected a marker at exactly one endpoint")
                    used.extend(e.id for e in endpoints)
                    oriented.append((label, path if endpoints[0].cells[0] == path[0] else path[::-1]))
                scopes = oriented
            elif definition.get("reverse"):
                scopes = [(label, cells[::-1]) for label, cells in scopes]
            cases = [Case(item.get("name", ""), item["relation"], item.get("when"))
                     for item in definition["cases"]]
            if not cases:
                raise ValueError("shared_parameter groups require cases")
            has_required |= any(case.name == required for case in cases)
            tables = {size: ScopeSupport(size, values, definition.get("measure", "sum"),
                                         bool(definition.get("distinct")), cases, required)
                      for size in {len(cells) for _, cells in scopes}}
            groups.extend((label, cells, tables[len(cells)]) for label, cells in scopes)
        if not groups or not has_required:
            raise ValueError("shared_parameter requires scopes and a defined required_case")
        return cls(str(name), values, required, groups, raw), list(dict.fromkeys(used))

    def cells(self):
        return self.scope

    def describe(self):
        return f"共享参数 {self.name}"

    def to_dict(self):
        return self.spec

    def check(self, values):
        if any(not values[c] for c in self.scope):
            return True
        parameters, required = self.full, 0
        for _, cells, table in self.groups:
            digits = [values[c] for c in cells]
            if table.distinct and len(set(digits)) != len(digits):
                return False
            supported, present = table.supports(digits)
            parameters &= supported
            required |= present
        return bool(parameters & (required if self.required else self.full))

    def _supports(self, st):
        parameters = st.parameter_domains.get(self, self.full)
        tables, missing = [], []
        required = 0
        for label, cells, table in self.groups:
            peers = (() if table.distinct else
                     tuple(tuple(j for j in range(i) if cells[j] in st.peers[c]) for i, c in enumerate(cells)))
            local = tuple(st.dom[c] for c in cells)
            item = table.table(local, peers)
            parameters &= item[0]
            required |= item[1]
            tables.append(item)
            if item[0] != self.full:
                missing.append({"label": label, "cells": cells,
                                "excluded": [self.values[v-1] for v in bits(self.full & ~item[0])]})
        if self.required:
            parameters &= required
        return parameters, tables, missing

    def prune(self, st):
        parameters, tables, missing = self._supports(st)
        if not parameters:
            raise Contradiction(f"共享参数 {self.name} 没有可行值")
        reason = Reason(self.kind, {"parameter": self.name,
                                    "remaining": [self.values[i-1] for i in bits(parameters)],
                                    "rejected": missing, "required_case": self.required})
        changed = False
        for i, ((label, cells, _), (_, _, general, required_rows)) in enumerate(zip(self.groups, tables)):
            unrestricted = parameters
            if self.required:
                elsewhere = 0
                for j, (_, possible, _, _) in enumerate(tables):
                    if j != i:
                        elsewhere |= possible
                unrestricted &= elsewhere
            must_use = parameters & ~unrestricted
            for c, ordinary, forced in zip(cells, general, required_rows):
                mask = sum(1 << (d-1) for d in bits(st.dom[c])
                           if ordinary[d] & unrestricted or forced[d] & must_use)
                if mask != st.dom[c]:
                    data = {**reason.data, "cells": cells, "label": label}
                    changed |= st.restrict(c, mask, Reason(self.kind, data))
            if changed and st.record:
                return True
        return changed

    def probe(self, st, constraints):
        """Compare bounded, separate propagation of surviving parameter values."""
        from .search import _propagate_with_cause

        parameters, _, missing = self._supports(st)
        current = st.parameter_domains.get(self, self.full)
        if not parameters:
            raise Contradiction(f"共享参数 {self.name} 没有可行值")
        if current.bit_count() == 1:
            return None
        deadline = monotonic() + 3
        allowed = [0] * st.n2
        surviving, rejected = parameters, []
        for i in bits(parameters):
            if monotonic() >= deadline:
                # Untested alternatives keep their entire original support.
                allowed = st.dom.copy()
                break
            trial = st.copy()
            trial.parameter_domains[self] = 1 << (i-1)
            conflict = _propagate_with_cause(trial, constraints, max_rounds=16)
            if conflict:
                surviving &= ~(1 << (i-1))
                cause, scope, digit, visual = conflict
                rejected.append({"value": self.values[i-1], "cause": cause, "cells": list(visual["cells"]),
                                 "scope": list(scope), "digit": digit})
            else:
                allowed = [a | b for a, b in zip(allowed, trial.dom)]
        if not surviving:
            raise Contradiction(f"共享参数 {self.name} 没有可行值")
        st.parameter_domains[self] = surviving
        if surviving == current and allowed == st.dom:
            return None
        data = {"parameter": self.name, "remaining": [self.values[i-1] for i in bits(surviving)],
                "rejected": missing,
                "local_excluded": [self.values[i-1] for i in bits(current & ~parameters)],
                "conflicts": rejected, "required_case": self.required, "cells": self.scope,
                "comparison": True}
        reason = Reason(self.kind, data)
        for cell, mask in enumerate(allowed):
            st.restrict(cell, mask, reason)
        return reason
