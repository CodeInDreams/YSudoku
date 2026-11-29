"""Find Hall conflicts for still-unknown digits across distinctness scopes."""

from dataclasses import dataclass
from itertools import chain, combinations

from .state import Unit, bits, cell_name
from .unit_inference import rule_distinct_groups


@dataclass
class DigitCapacityConflict:
    unit: Unit
    sources: tuple[int, ...]
    hosts: tuple[int, ...]
    seen: tuple[int, ...]
    outside_domains: tuple[int, ...]
    mixed: tuple[int, ...]

    def text(self, n, lang="zh"):
        english = lang == "en"
        sep = ", " if english else "、"

        def names(cells):
            return sep.join(cell_name(c, n) for c in cells)

        sources = names(self.sources)
        count = len(self.sources)
        if english:
            unit = {"row": "Row", "col": "Column", "region": "Region",
                    "diagonal": "Diagonal", "line": "Line"}.get(self.unit.kind, "Unit")
            required = "one digit" if count == 1 else f"{count} distinct digits"
            lead = f"The cells at {sources} use {required}. {unit} {self.unit.index + 1} must contain the same values."
            slots = "one possible position" if len(self.hosts) == 1 else f"{len(self.hosts)} possible positions"
            reasons = [
                f"{names(self.seen)} must differ from all of those cells." if self.seen else "",
                f"{names(self.outside_domains)} have no overlapping candidates." if self.outside_domains else "",
                f"Distinctness and candidates rule out {names(self.mixed)}." if self.mixed else "",
                (f"Only {names(self.hosts)} remain available. There is room for {slots}, too few for {required}."
                 if self.hosts
                 else "No possible position remains."),
            ]
        else:
            lead = f"{sources} 需要 {count} 个互不相同的数字，{self.unit.label}也必须放下这些数字。"
            reasons = [
                f"{names(self.seen)} 与这些格的数字都互异。" if self.seen else "",
                f"{names(self.outside_domains)} 的候选与这些格没有交集。" if self.outside_domains else "",
                f"结合互异关系和候选，{names(self.mixed)} 也不能放入这些数字。" if self.mixed else "",
                (f"只剩 {names(self.hosts)} 这 {len(self.hosts)} 格可用，放不下 {count} 个数字。"
                 if self.hosts else "没有一个格能放入这些数字。"),
            ]
        return (" " if english else "").join([lead, *filter(None, reasons)])


def digit_distinct_scopes(constraints):
    """Read explicit distinctness and clues that require one digit per cell."""
    scopes = []
    for con in constraints:
        scopes.extend(rule_distinct_groups(con))
        demands = getattr(con, "digit_demands", lambda: None)()
        if demands:
            cells = tuple(sorted(set(con.cells())))
            if len(cells) == len(demands) and all(count == 1 for count in demands.values()):
                scopes.append(cells)
    return scopes


def _mask(cells):
    return sum(1 << cell for cell in set(cells))


def _cells(mask):
    return tuple(cell - 1 for cell in bits(mask))


def _peer_masks(n2, scopes):
    peers = [0] * n2
    for scope in scopes:
        mask = _mask(scope)
        for cell in scope:
            peers[cell] |= mask ^ (1 << cell)
    return peers


def digit_capacity_conflict(state, scopes, before, after, max_sources=4):
    """Return a local capacity conflict introduced by new distinctness scopes."""
    before, after = tuple(before), tuple(after)
    static = tuple(chain((unit.cells for unit in state.units), scopes))
    old_peers = _peer_masks(state.n2, chain(static, before))
    peers = _peer_masks(state.n2, chain(static, after))
    new_peers = [current & ~old for old, current in zip(old_peers, peers)]
    affected = _mask(cell for cell, mask in enumerate(new_peers) if mask)
    if not affected:
        return None

    houses = [(unit, _mask(unit.cells)) for unit in state.units if len(set(unit.cells)) == state.n]
    source_scopes = sorted({tuple(sorted(set(scope))) for scope in chain(static, after)
                            if _mask(scope) & affected})
    digit_hosts = [0] * (state.n + 1)
    for cell, mask in enumerate(state.dom):
        for digit in bits(mask):
            digit_hosts[digit] |= 1 << cell
    domain_hosts = [_hosts_for_digits(mask, digit_hosts) for mask in state.dom]
    allowed = [domain & ~peer for domain, peer in zip(domain_hosts, peers)]
    old_allowed = [domain & ~peer for domain, peer in zip(domain_hosts, old_peers)]
    for size in range(1, max_sources + 1):
        seen_sets = set()
        for scope in source_scopes:
            for sources in combinations(scope, size):
                if sources in seen_sets:
                    continue
                seen_sets.add(sources)
                if not any(new_peers[cell] for cell in sources):
                    continue
                common_peers = peers[sources[0]]
                hosts = old_hosts = domains = 0
                for cell in sources:
                    hosts |= allowed[cell]
                    old_hosts |= old_allowed[cell]
                    domains |= domain_hosts[cell]
                    common_peers &= peers[cell]
                was_distinct = all(old_peers[a] & (1 << b) for a, b in combinations(sources, 2))
                removed = old_hosts & ~hosts
                if was_distinct and not removed:
                    continue
                for unit, house in houses:
                    if was_distinct and not (removed & house):
                        continue
                    remaining = hosts & house
                    if remaining.bit_count() >= size:
                        continue
                    if was_distinct and (old_hosts & house).bit_count() < size:
                        continue
                    excluded = house & ~remaining
                    seen = excluded & common_peers
                    outside = excluded & ~domains & ~seen
                    return DigitCapacityConflict(unit, sources, _cells(remaining), _cells(seen),
                                                 _cells(outside), _cells(excluded & ~(seen | outside)))
    return None


def _hosts_for_digits(mask, digit_hosts):
    hosts = 0
    for digit in bits(mask):
        hosts |= digit_hosts[digit]
    return hosts
