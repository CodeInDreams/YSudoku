"""Identify a cell's region after distinct anchors fill the region quota."""

from collections import defaultdict
from dataclasses import dataclass
from itertools import combinations
from time import monotonic

from .region_refutation import _fork, _trial
from .state import Contradiction, bits, cell_name


MAX_ANCHOR_TRIALS = 36
MAX_SHORTEST_ROUTES = 10
MAX_ROUTE_CELL_TRIALS = 18


def _mask(cells):
    return sum(1 << cell for cell in cells)


def _cells(mask):
    return [cell - 1 for cell in bits(mask)]


def _check_deadline(deadline):
    if deadline is not None and monotonic() >= deadline:
        raise TimeoutError


@dataclass
class OwnershipProof:
    target: int
    owner: int
    cells: list[int]
    anchors: tuple[int, ...]
    detail: str
    english: str
    expanded: dict[str, str]


def _anchors(board, clues, deadline):
    roots = sorted(board.colours)
    if len(roots) < board.n:
        return None
    checked = {pair: [] for pair in combinations(roots, 2) if board.blocked(*pair)}
    candidates = sorted(combinations(roots, board.n),
                        key=lambda group: (sum(pair not in checked for pair in combinations(group, 2)), group))
    trials = 0
    for group in candidates:
        evidence = {}
        for pair in combinations(group, 2):
            if pair not in checked and trials < MAX_ANCHOR_TRIALS:
                _check_deadline(deadline)
                trials += 1
                trial = _fork(board)
                trial.merge(*pair)
                result = _trial(trial, clues, max_merges=4)
                checked[pair] = result
            reasons = checked.get(pair)
            if reasons is None:
                break
            if reasons:
                evidence[pair] = reasons
        else:
            return group, evidence
    return None


def _layers(board, owned, target, allowed, budget):
    """Return distance layers up to the target, within the free cell budget."""
    layers = [owned]
    scanned = owned
    for _ in range(budget):
        next_layer = board.expand(layers[-1]) & allowed & ~scanned
        if not next_layer:
            break
        layers.append(next_layer)
        if next_layer & target:
            return layers
        scanned |= next_layer
    return None


def _shortest_routes(board, layers, target):
    paths = [target]
    for layer in reversed(layers[1:-1]):
        paths = [path | (1 << cell) for path in paths
                 for cell in _cells(board.expand(path) & layer)]
        if len(paths) > MAX_SHORTEST_ROUTES:
            return None
    return paths


def _narrow_route_layers(board, clues, root, layers, target, deadline):
    """Remove cells that cannot lie on any route between the required endpoints."""
    trial = _fork(board)
    trial.merge(root, board.owner[target])
    viable = 1 << target
    narrowed = layers.copy()
    excluded = []
    attempts = 0
    for index in range(len(layers) - 2, 0, -1):
        layer = board.expand(viable) & layers[index]
        for cell in _cells(layer):
            if attempts >= MAX_ROUTE_CELL_TRIALS:
                return narrowed, excluded
            _check_deadline(deadline)
            attempts += 1
            alternative = _fork(trial)
            a, b = alternative.owner[root], alternative.owner[cell]
            if alternative.blocked(a, b):
                reasons = ["它与这条路线的已知格异区。"]
                english = ["It cannot share a region with the required route cells."]
            else:
                alternative.merge(a, b)
                proof = _trial(alternative, clues, max_merges=4)
                if proof is None or len(proof[1]) > 6:
                    continue
                actions, reasons = proof
                _, english = _trial(alternative, clues, actions, lang="en")
            layer &= ~(1 << cell)
            narrowed[index] &= ~(1 << cell)
            excluded.append((cell, reasons, english))
        narrowed[index] = viable = layer
        if not viable:
            break
    return narrowed, excluded


def _completed_pocket(board):
    completed = _mask(cell for group in board.groups.values() if len(group) == board.n for cell in group)
    return min((piece for piece in board.uncovered_components(completed)
                if piece.bit_count() % board.n), key=int.bit_count, default=0)


def _reject_route(board, clues, root, route):
    owned = board.groups[root]
    shape = owned | set(_cells(route))
    roots = {board.owner[cell] for cell in shape}
    if any(not board.groups[other] <= shape for other in roots):
        return "fragment", ["这条路线只能容纳某个已知片区的一部分。"], [
            "This route can fit only part of a known fragment."]
    for clue in clues:
        count = len(shape.intersection(clue.cells()))
        if count and all(len(clue.cells()) - count + 1 < needed for needed in clue.counts):
            first = cell_name(clue.cells()[0], board.n)
            return ("circle", [f"这条路线占了以 {first} 起的圈中 {count} 格，无法满足区域数。"],
                    [f"The route uses {count} cells of the circle starting at {first}, leaving too few regions."])
    trial = _fork(board)
    try:
        for other in sorted(roots - {root}):
            trial.merge(trial.owner[root], trial.owner[other])
    except Contradiction:
        return "border", ["这条路线与已知异区关系或互异数字冲突。"], [
            "The route conflicts with known borders or distinct digits."]
    pocket = _completed_pocket(trial)
    if pocket:
        size = pocket.bit_count()
        at = cell_name(_cells(pocket)[0], board.n)
        return ("pocket", [f"已完成的区域会把 {at} 所在的 {size} 格空地围住，无法分成 {board.n} 格区域。"],
                [f"The completed regions enclose {size} cells at {at}, which cannot be split into {board.n}-cell regions."])
    proof = _trial(trial, clues, max_merges=4)
    if proof:
        actions, reasons = proof
        if len(reasons) <= 6:
            _, english = _trial(trial, clues, actions, lang="en")
            return "growth", reasons, english
    return None


def _new_region_starts(board, circle):
    starts = []
    for root in circle:
        owned = board.groups[root]
        if len(owned) == board.n:
            starts.append(root)
            continue
        neighbours = {board.owner[cell] for cell in _cells(board.expand(_mask(owned)))}
        exits = {peer for peer in neighbours - set(circle) if not board.blocked(root, peer)}
        if not exits or not exits <= board.colours.keys():
            starts.append(root)
    return starts


def _describe(board, clues, target, owner, anchors, evidence, too_far, rejected, narrowed, common):
    n = board.n

    def names(cells, sep):
        return sep.join(cell_name(cell, n) for cell in cells)

    at, anchor = (cell_name(cell, n) for cell in (target, owner))
    distinct_clues = [tuple(board.owner[cell] for cell in clue.cells()) for clue in clues
                      if clue.counts == [len(clue.cells())]]
    circle = max((group for group in distinct_clues if set(group) <= set(anchors)),
                 key=lambda group: (len(group), -sum(len(board.groups[root]) for root in group)), default=())
    if circle:
        outside = [root for root in anchors if root not in circle]
        other = len(board.colours) - len(anchors)
        zh = [f"圈内 {names(circle, '、')} 各占一区，圈外 {names(outside, '、')} "
              "也两两异区且都不能并入圈内的区。"]
        en = [f"The circle cells at {names(circle, ', ')} each occupy a distinct region. "
              f"The fragments at {names(outside, ', ')} are distinct from each other and from those circle regions."]
        if other:
            zh.append(f"因此这个圈至多复用另外 {other} 个已有片区的区域。")
            en.append(f"The circle can share regions with at most {other} other marked fragments.")
        starts = _new_region_starts(board, circle)
        if other < len(circle) and 0 < len(starts) < len(circle):
            zh.append(f"其余圈格要长成一区必须接到已有片区，所以新开的区只能从 {names(starts, '、')} 起。")
            en.append(f"The other circle cells can only grow into existing fragments, so any new region "
                      f"must start at one of {names(starts, ', ')}.")
        zh.append(f"这已经占满 {n} 个区域名额。")
        en.append(f"All {n} region slots are accounted for.")
    else:
        zh = [f"{names(anchors, '、')} 两两异区，已经占满 {n} 个区域名额。"]
        en = [f"{names(anchors, ', ')} are pairwise in different regions, using all {n} region slots."]
    if too_far:
        zh.append(f"按已知异区关系、剩余格数和最短连通距离，{names(too_far, '、')} 都无法包含 {at}。")
        en.append(f"Known distinctions, remaining space and shortest connection distances rule out "
                  f"{names(too_far, ', ')} for {at}.")
    route_steps = {"zh": [], "en": []}
    cause_labels = {
        "fragment": ("拆开已知片区", "split a known fragment"),
        "circle": ("超出圈内的同区格数", "put too many circle cells in one region"),
        "border": ("违反已知边界或数字互异", "violate a known border or distinct digits"),
        "pocket": (f"切出格数无法被 {n} 整除的封闭空地", f"enclose an area whose size is not divisible by {n}"),
        "growth": ("造成区域或圈域容量冲突", "conflict with region or circle capacity"),
    }
    for other, cases in rejected.items():
        name = cell_name(other, n)
        count = len(cases)
        if removed := narrowed.get(other):
            zh.append(f"{at} 若归 {name} 所在区，必须沿最短路线补满。"
                      f"经过 {names((cell for cell, _, _ in removed), '、')} 的路线会造成矛盾，可整批排除。")
            en.append(f"To join the region at {name}, {at} needs a shortest route. "
                      f"Every route through {names((cell for cell, _, _ in removed), ', ')} fails.")
            for cell, reasons_zh, reasons_en in removed:
                place = cell_name(cell, n)
                route_steps["zh"].append(f"若路线经过 {place}，{' '.join(reasons_zh)}")
                route_steps["en"].append(f"If the route passes through {place}, {' '.join(reasons_en)}")
        if not count:
            zh.append("排除这些格后，已经没有连通路线。")
            en.append("Removing those cells leaves no connected route.")
            continue
        causes = [cause_labels[kind] for kind in dict.fromkeys(proof[0] for _, proof in cases)]
        if not removed:
            zh.append(f"{at} 若归 {name} 所在区，必须恰好沿最短路线补满。")
            en.append(f"To join the region at {name}, {at} must use its entire cell budget on a shortest route.")
        zh.append(f"剩下 {count} 条路线会{'或'.join(cause[0] for cause in causes)}。")
        en.append(f"Each of the {count} remaining routes would {' or '.join(cause[1] for cause in causes)}.")
        grouped = defaultdict(list)
        for route, (_, reasons_zh, reasons_en) in cases:
            grouped[tuple(reasons_zh), tuple(reasons_en)].append(route)
        for (reasons_zh, reasons_en), paths in grouped.items():
            path_zh = " 或 ".join("[" + names(_cells(p), "、") + "]" for p in paths)
            path_en = " or ".join("[" + names(_cells(p), ", ") + "]" for p in paths)
            route_steps["zh"].append(f"{name} 补入 {path_zh}。{' '.join(reasons_zh)}")
            route_steps["en"].append(f"Adding {path_en} at {name}. {' '.join(reasons_en)}")
    zh.append(f"因此 {at} 必须归 {anchor} 所在区。")
    en.append(f"Therefore {at} belongs to the region at {anchor}.")
    if common and common != [target]:
        zh.append(f"最短连通路径都经过 {names(common, '、')}，这些格一并同区。")
        en.append(f"Every shortest connection uses {names(common, ', ')}, so those cells also join the region.")

    anchor_steps = {"zh": defaultdict(list), "en": defaultdict(list)}
    for (left, right), (actions, reasons) in evidence.items():
        anchor_steps["zh"][tuple(reasons)].append(names((left, right), " 和 "))
        trial = _fork(board)
        trial.merge(left, right)
        _, english = _trial(trial, clues, actions, lang="en")
        anchor_steps["en"][tuple(english)].append(names((left, right), " and "))
    expanded = {"zh": [], "en": []}
    if evidence:
        expanded["zh"].append("已有边界、格数及互异数字已排除一部分合并。其余锚点的假设合并如下。")
        expanded["en"].append("Known borders, size and distinct digits already rule out some merges. "
                              "The remaining pairs are checked by assuming their fragments share a region.")
        for lang, cases in anchor_steps.items():
            for reasons, pairs in cases.items():
                sep = "、" if lang == "zh" else ", "
                expanded[lang].append(f"{sep.join(pairs)}. {' '.join(reasons)}")
    for lang, lines in expanded.items():
        lines.extend(route_steps[lang])
    return "\n".join(zh), "\n".join(en), {lang: "\n".join(lines) for lang, lines in expanded.items()}


def region_ownership(board, clues, *, deadline=None):
    # Prefer corners, where exhausting the connection budget usually leaves few routes.
    targets = sorted((cell for cell, owner in enumerate(board.owner)
                      if owner not in board.colours and len(board.groups[owner]) == 1),
                     key=lambda cell: (board.expand(1 << cell).bit_count(), cell))
    if not targets or not (witness := _anchors(board, clues, deadline)):
        return None
    anchors, evidence = witness
    masks = {root: _mask(group) for root, group in board.groups.items()}
    anchored = _mask(cell for root in anchors for cell in board.groups[root])
    for target in targets:
        _check_deadline(deadline)
        target_bit = 1 << target
        candidates, excluded = {}, []
        for root in anchors:
            owned = masks[root]
            budget = board.n - owned.bit_count()
            allowed = board.board & ~(anchored ^ owned)
            if board.blocked(root, target) or not (layers := _layers(board, owned, target_bit, allowed, budget)):
                excluded.append(root)
                continue
            candidates[root] = (layers, budget)
        if not 1 <= len(candidates) <= 2:
            continue
        rejected = {}
        narrowed = {}
        supported = {}
        for root, (layers, budget) in candidates.items():
            tight = len(layers) - 1 == budget
            paths = _shortest_routes(board, layers, target_bit) if tight else None
            removed = []
            if tight and paths is None and len(candidates) == 2:
                remaining, removed = _narrow_route_layers(board, clues, root, layers, target, deadline)
                paths = _shortest_routes(board, remaining, target_bit)
            if paths is None:
                supported[root] = [target_bit]
                continue
            cases, viable = [], []
            for path in paths:
                if proof := _reject_route(board, clues, root, path):
                    cases.append((path, proof))
                else:
                    viable.append(path)
            if viable:
                supported[root] = [target_bit] if removed else viable
            else:
                rejected[root] = cases
                narrowed[root] = removed
        if len(supported) != 1:
            continue
        owner, paths = next(iter(supported.items()))
        common = paths[0]
        for path in paths[1:]:
            common &= path
        targets_in_region = _cells(common)
        zh, en, expanded = _describe(board, clues, target, owner, anchors, evidence,
                                     excluded, rejected, narrowed, targets_in_region)
        return OwnershipProof(target, owner, targets_in_region, anchors, zh, en, expanded)
    return None
