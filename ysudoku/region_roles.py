"""Local support for roles on the boundary of named, connected regions."""

from dataclasses import dataclass
from itertools import combinations, product
from math import isqrt

from .constraints import Constraint
from .state import Contradiction, Reason, bits, cell_name


def mask(cells):
    return sum(1 << c for c in set(cells))


def cells(value):
    return tuple(i - 1 for i in bits(value))


@dataclass(frozen=True)
class Role:
    name: str
    label_zh: str
    region: str
    candidates: tuple[int, ...]
    degree: int


@dataclass(frozen=True)
class Position:
    cell: int
    inside: tuple[int, ...]
    outside: tuple[int, ...]


@dataclass(frozen=True)
class RoleTerm:
    role: str
    at: str
    weight: int

    def cell(self, position):
        return position.cell if self.at == "cell" else position.inside[0]


class RegionRoles(Constraint):
    """Named anchors, distinct roles, required adjacency and signed digit totals."""

    kind = "region_roles"

    def __init__(self, anchors, roles, links, marked, same, terms, total):
        self.anchors = anchors
        self.roles = roles
        self.links = links
        self.marked = marked
        self.same = same
        self.terms = terms
        self.total = total

    def describe(self):
        return "区域锚点与端点"

    def to_dict(self):
        return {
            "kind": self.kind, "anchors": self.anchors, "same": self.same,
            "roles": [{"name": role.name, "label_zh": role.label_zh, "region": role.region, "degree": role.degree,
                       "cells": role.candidates} for role in self.roles.values()],
            "links": self.links, "marked": self.marked,
            "terms": [vars(term) for term in self.terms], "total": self.total,
        }

    @classmethod
    def from_spec(cls, raw, elements, n):
        if not isinstance(raw.get("anchors"), dict) or not isinstance(raw.get("roles"), list):
            raise ValueError("region roles require anchors and a role list")

        def scope(value):
            sequence = elements[value].cells if isinstance(value, str) else value
            result = tuple(dict.fromkeys(sequence))
            if not result or any(type(c) is not int or not 0 <= c < n*n for c in result):
                raise ValueError("invalid cell scope")
            return result

        anchors = {name: scope(value) for name, value in raw["anchors"].items()}
        if not 1 <= len(anchors) <= n or any(len(group) > n for group in anchors.values()):
            raise ValueError("invalid region anchors")
        if sum(map(len, anchors.values())) != len(set().union(*map(set, anchors.values()))):
            raise ValueError("distinct region anchors cannot overlap")
        roles = {}
        for item in raw["roles"]:
            name, region, degree = item["name"], item["region"], item["degree"]
            if (not isinstance(name, str) or region not in anchors or name in roles
                    or type(degree) is not int or not 0 <= degree <= 4):
                raise ValueError("invalid role")
            candidates = scope(item["cells"]) if "cells" in item else tuple(range(n*n))
            roles[name] = Role(name, str(item.get("label_zh") or name), region, candidates, degree)
        if any(sum(role.region == name for role in roles.values()) > n for name in anchors):
            raise ValueError("a region cannot have more distinct roles than cells")
        links = tuple(tuple(link) for link in raw.get("links", []))
        if len(set(links)) != len(links) or any(len(link) != 2 or link[0] == link[1] or
                                               not all(role in roles for role in link) for link in links):
            raise ValueError("invalid role link")
        marked = tuple(scope(edge) for edge in raw.get("marked", []))
        if marked and (not links or any(len(edge) != 2 or not adjacent(*edge, n) for edge in marked)):
            raise ValueError("invalid marked role link")
        terms = tuple(RoleTerm(item["role"], item["at"], item["weight"]) for item in raw.get("terms", []))
        if len({term.role for term in terms}) != len(terms):
            raise ValueError("a role may have one signed term")
        for term in terms:
            if (term.role not in roles or type(term.weight) is not int or term.weight not in (-1, 1)
                    or term.at not in ("cell", "neighbor")
                    or term.at == "neighbor" and roles[term.role].degree != 1):
                raise ValueError("invalid role sum term")
        total = raw.get("total")
        if terms and (type(total) is not int or abs(total) > len(terms)*n):
            raise ValueError("invalid role sum")
        same = tuple(scope(group) for group in raw.get("same", []))
        if any(len(group) > n for group in same):
            raise ValueError("same-region scope exceeds region capacity")
        return cls(anchors, roles, links, marked, same, terms, total)

    def check_regions(self, values, region_of):
        from .chaos_regions import RegionFragments
        from .state import State

        n = isqrt(len(values))
        state = State(n, [])
        state.dom = [1 << (value - 1) for value in values]
        board = RegionFragments(state)
        board.groups = {}
        board.owner = [region_of[cell] for cell in range(n*n)]
        for cell, region in enumerate(board.owner):
            board.groups.setdefault(region, set()).add(cell)
        if any(len({board.owner[cell] for cell in group}) != 1
               for group in (*self.anchors.values(), *self.same)):
            return False
        if len({board.owner[group[0]] for group in self.anchors.values()}) != len(self.anchors):
            return False
        try:
            return RolePropagation(self, board).resolved()
        except Contradiction:
            return False


def adjacent(a, b, n):
    ar, ac = divmod(a, n)
    br, bc = divmod(b, n)
    return abs(ar - br) + abs(ac - bc) == 1


class RolePropagation:
    """Keep role tables as local alternatives; commit only common consequences."""

    def __init__(self, rule, board):
        self.rule = rule
        self.board = board
        self.reported = set()
        self.positions = {}
        for name, role in rule.roles.items():
            options = []
            for cell in role.candidates:
                near = cells(board.expand(1 << cell))
                for inside in combinations(near, role.degree):
                    outside = tuple(c for c in near if c not in inside)
                    options.append(Position(cell, inside, outside))
            self.positions[name] = tuple(options)

    def establish(self):
        board, rule = self.board, self.rule
        for group in (*rule.anchors.values(), *rule.same):
            for cell in group[1:]:
                root, other = board.owner[group[0]], board.owner[cell]
                if root != other:
                    board.merge(root, other)
            board.mark(board.owner[group[0]])
        for a, b in combinations(rule.anchors.values(), 2):
            board.apart(board.owner[a[0]], board.owner[b[0]])

    def _geometry(self):
        board, rule = self.board, self.rule
        roots = {name: board.owner[group[0]] for name, group in rule.anchors.items()}
        groups = {root: mask(group) for root, group in board.groups.items()}
        allowed = {
            name: board.board & ~sum(group for other, group in groups.items()
                                     if other != root and board.blocked(root, other))
            for name, root in roots.items()
        }
        cache = {}

        def fits(region, positions):
            key = (region, positions)
            if key not in cache:
                owned = groups[roots[region]]
                excluded = 0
                for position in positions:
                    for c in (position.cell, *position.inside):
                        owned |= groups[board.owner[c]]
                    for c in position.outside:
                        excluded |= groups[board.owner[c]]
                available = allowed[region] & ~excluded
                # Every included fragment must fit in one reachable nine-cell (or n-cell) region.
                reach = board.reachable(owned, available) if owned & ~available == 0 else 0
                supported = owned.bit_count() <= board.n <= reach.bit_count() and owned & ~reach == 0
                if len(cache) < 8192:
                    cache[key] = supported
                return supported
            return cache[key]

        return fits

    def _sum_support(self, options):
        terms = self.rule.terms
        if not terms:
            return {}
        domains = self.board.state.dom
        choices = [{term.weight * v for p in options[term.role] for v in bits(domains[term.cell(p)])}
                   for term in terms]

        def accumulate(sources):
            layers = [{0}]
            for source in sources:
                layers.append({a + b for a in layers[-1] for b in source})
            return layers

        front, back = accumulate(choices), accumulate(reversed(choices))
        total = self.rule.total
        if total not in front[-1]:
            raise Contradiction("角色格数字无法满足总和")
        keep = {}
        for i, term in enumerate(terms):
            remaining = {a + b for a in front[i] for b in back[len(terms) - i - 1]}
            allowed = {v for v in choices[i] if total - v in remaining}
            support = sum(1 << (v * term.weight - 1) for v in allowed)
            options[term.role] = [p for p in options[term.role] if domains[term.cell(p)] & support]
            keep[term] = support, remaining
        return keep

    def propagate(self):
        rule, board = self.rule, self.board
        fits = self._geometry()
        options = {name: [p for p in self.positions[name] if fits(role.region, (p,))]
                   for name, role in rule.roles.items()}
        # Roles in the same region must admit compatible borders.
        same_region = [(a, b) for a, b in combinations(rule.roles, 2)
                       if rule.roles[a].region == rule.roles[b].region]
        before = None
        while before != tuple(map(len, options.values())):
            before = tuple(map(len, options.values()))
            if not all(before):
                raise Contradiction("区域端点没有可用位置")
            for a, b in same_region:
                left, right = set(), set()
                for p, q in product(options[a], options[b]):
                    if p.cell != q.cell and fits(rule.roles[a].region, (p, q)):
                        left.add(p)
                        right.add(q)
                options[a] = [p for p in options[a] if p in left]
                options[b] = [q for q in options[b] if q in right]
            for a, b in rule.links:
                right = {p.cell for p in options[b]}
                options[a] = [p for p in options[a] if any(c in right for c in cells(board.expand(1 << p.cell)))]
                left = {p.cell for p in options[a]}
                options[b] = [p for p in options[b] if any(c in left for c in cells(board.expand(1 << p.cell)))]
            bindings = []
            for edge in rule.marked:
                matched = [(a, b, x, y) for a, b in rule.links for x, y in (edge, edge[::-1])
                           if any(p.cell == x for p in options[a]) and any(q.cell == y for q in options[b])]
                if not matched:
                    raise Contradiction("标出的边连接不到任何允许的角色对")
                bindings.append(matched)
                required = set.intersection(*(set(pair[:2]) for pair in matched))
                for name in sorted(required):
                    positions = {x if a == name else y for a, _, x, y in matched}
                    options[name] = [p for p in options[name] if p.cell in positions]
            keep = self._sum_support(options)
        self.positions = options
        return options, bindings, keep

    def _closed_pair(self, binding):
        """Explain a reversed marked link when two endpoint cells seal a region."""
        a, b, x, y = binding
        roles = self.rule.roles
        board = self.board
        if board.n <= 2:
            return "", ""
        for known, cell, side in ((a, x, 1), (b, y, 0)):
            role = roles[known]
            remaining = set(role.candidates) - {cell}
            if role.degree != 1 or len(remaining) != 1:
                continue
            other, = remaining
            if (board.owner[cell] != board.owner[other] or not adjacent(cell, other, board.n)
                    or board.owner[cell] != board.owner[self.rule.anchors[role.region][0]]):
                continue
            alternatives = [roles[link[side]] for link in self.rule.links
                            if roles[link[side]].region == role.region and cell in roles[link[side]].candidates]
            if len(alternatives) != 1 or alternatives[0].degree != 1 or alternatives[0].name == known:
                continue
            here, there = cell_name(cell, board.n), cell_name(other, board.n)
            alternate = alternatives[0].name
            return (
                f"反过来若 {here} 是{alternatives[0].label_zh}，{there} 就必须是{role.label_zh}。"
                f"两格彼此是唯一的同区邻格，会封死一个只有 2 格的区，达不到 {board.n} 格。",
                f"In the reverse direction, if {here} were {alternate}, {there} would be {known}. "
                f"They would be each other's only neighbour in their region, cutting it off at two cells instead of {board.n}.",
            )
        return "", ""

    def next_deduction(self):
        board, rule = self.board, self.rule
        options, bindings, keep = self.propagate()
        for edge, matched in zip(rule.marked, bindings):
            if len(matched) == 1 and edge not in self.reported:
                self.reported.add(edge)
                a, b, x, y = matched[0]
                xn, yn = cell_name(x, board.n), cell_name(y, board.n)
                zh, en = self._closed_pair(matched[0])
                return list(edge), (f"{zh}标出的边只剩一种端点安排。"
                    f"{xn} 是{rule.roles[a].label_zh}，{yn} 是{rule.roles[b].label_zh}。"), (
                    f"{en} The marked edge has one supported orientation. {xn} is {a} and {yn} is {b}.".strip()), []
        for name, positions in options.items():
            anchor = rule.anchors[rule.roles[name].region][0]
            inside = set.intersection(*(set((p.cell, *p.inside)) for p in positions))
            outside = set.intersection(*(set(p.outside) for p in positions))
            same = sorted(c for c in inside if board.owner[c] != board.owner[anchor])
            apart = sorted(c for c in outside if not board.blocked(board.owner[anchor], board.owner[c]))
            if not same and not apart:
                continue
            for c in same:
                if board.owner[c] != board.owner[anchor]:
                    board.merge(board.owner[anchor], board.owner[c])
            for c in apart:
                board.apart(board.owner[anchor], board.owner[c])
            zh, en = region_effects(rule.roles[name], positions, same, apart, board.n)
            return sorted({anchor, *same, *apart, *(p.cell for p in positions)}), zh, en, []
        for term, (support, other_sums) in keep.items():
            targets = {term.cell(p) for p in options[term.role]}
            if len(targets) != 1:
                continue
            target, = targets
            removed = board.state.dom[target] & ~support
            if removed:
                board.state.begin()
                board.state.restrict(target, support, Reason("region_role_sum", {"cells": [target]}))
                name = cell_name(target, board.n)
                digits = ", ".join(map(str, bits(removed)))
                sign = "+" if term.weight == 1 else "−"
                return [target], (
                    f"{rule.roles[term.role].label_zh}的贡献是 {sign}{name}，"
                    f"其余各项可凑出的和为 {ranges(other_sums, ' 至 ')}。"
                    f"要使总和等于 {rule.total}，{name} 排除 {digits}。"), (
                    f"{term.role} contributes {sign}{name}. The remaining contributions total {ranges(other_sums, ' to ')}. "
                    f"To reach {rule.total}, exclude {digits} from {name}."), board.state.end()
        return None

    def resolved(self):
        options, _, _ = self.propagate()
        return all(len(items) == 1 for items in options.values())


def region_effects(role, positions, same, apart, n):
    def names(group):
        return ", ".join(cell_name(c, n) for c in group) or "—"

    locations = names(sorted({p.cell for p in positions}))
    return (
        f"{role.label_zh}的剩余落点为 {locations}。"
        f"这些情况下，同区格都包括 {names(same)}，异区格都包括 {names(apart)}。",
        f"The remaining locations for {role.name} are {locations}. Every such placement implies these relationships. "
        f"Cells in its region: {names(same)}. Cells outside its region: {names(apart)}.",
    )


def ranges(values, separator):
    spans = []
    for value in sorted(values):
        if spans and value == spans[-1][1] + 1:
            spans[-1] = (spans[-1][0], value)
        else:
            spans.append((value, value))
    return ", ".join(str(a) if a == b else f"{a}{separator}{b}" for a, b in spans)
