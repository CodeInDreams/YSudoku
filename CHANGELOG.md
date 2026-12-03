# Changelog

User-facing features and fixes are recorded here. See [CONTRIBUTING.md](CONTRIBUTING.md) for version and release rules.

## Unreleased

Target version: 1.4.0-beta

### Added

- Support local rule alternatives coupled by a shared integer, including marker-led path order and comparisons to the common parameter. Advertise this capability when the LLM checks whether a ruleset can be represented.
- Compile author-defined rules with a shorter LLM prompt, compact predicates, and reusable element scopes. Check solver capabilities before mapping elements and report unsupported rule combinations directly from the compiler.
- Support named region anchors, fixed same-region neighbor counts, linked endpoints, and signed totals over role digits. **Golf Course Architect 2 - The Back Nine** now has a complete explained solve, including the blue-dot direction and the two-under-par total.

### Fixed

- Cap output on every LLM request and respect the remaining daily output allowance. Fall back to local rule parsing if the provider truncates the response.
- Preserve the distinction between written digits and effective values when a liar-cell variant exceeds the solver's supported constraints.

## [1.3.0] - 2026-11-30

### Added

- Consume required digits through generic constraint protocols (`digit_demands`, `sum_terms`, `region_counts`, `choice_premise`) instead of rule-name branches.
- Share proven same-region relationships with the digit solver throughout Chaos Construction. A completed region becomes a full Sudoku unit immediately. Required-digit deductions account for targets that see every possible host through different relationships, with explanations in Chinese and English.
- Solve **Tringle and Cross** in a single walkthrough from region construction through the final digit.

### Fixed

- Use lighter Chaos Construction region fills so centre candidates stay legible. Prefer distinct colours for adjacent fragments when first colouring them, and use more varied pastel shades for fragments that meet later.
- Refute a region border when a few local completions either cut off unusable space or force a contradiction. Tringle and Cross now proves R6C1 belongs to the yellow region.
- Check whether a region assumption leaves too few places in a house for up to four distinct digits. Tringle and Cross now proves its 2467 clue spans four regions.
- Use proven distinct fragments to account for all region slots, then use short connections to determine ownership. Tringle and Cross now closes the region at the lower-left corner.
- Rule out groups of shortest connections by testing the cells they share. Tringle and Cross now puts R9C2 and R9C3 in the region that contains R3C3.
- Compare short connections between separated parts of the same region. Tringle and Cross now connects its purple region through R6C2, R7C2 and R8C2.
- Explain Chaos Construction deductions with a short list of concrete shapes or a single border refutation. Skip shape comparisons that require larger enumerations.
- Include generic IR sums in shared-sum reasoning, retain the evidence from compound rule choices, and apply digit and region checks together for Chaos Construction rules.
- Do not auto-regenerate missing frames after a solve failure; wait for an explicit retry.
- Keep region digit explanation notes out of `Step.events`, fixing `'str' object has no attribute 'to_dict'`.
- Match the board preview's aspect ratio, crop, and dark-mode dimming to the playback frames. Use the rendered opening frame once it is available.
- Keep the full outer border when cropping the playable grid.

## [1.2.0] - 2026-11-24

### Added

- Solve **The Smiler** by combining shaded inversion clues with 2×2, perimeter, and connectivity constraints. The walkthrough displays the two colour regions and explains how digit and colour deductions inform each other.
- Solve **Fidget** by combining Between Line endpoint choices with all-different house matching. Between lines now propagate back to their endpoints, and Renban deductions account for equal cells on palindrome and clone clues. Walkthroughs include the supporting cases.
- Solve **Renban Lies** with separate deductions for written digits and effective values. This supports liar-cell puzzles that combine the same model with Renban, Kropki, and XV clues.

### Fixed

- Distinguish Between, pink Renban, and grey palindrome lines in local rule detection. A consecutive Renban set no longer becomes a separate consecutive-line constraint.
- Count the starting cell of a looped Renban once when the line returns to it.
- Recover supplied answers when a SudokuPad canvas pads the playable grid with blank note cells.

## [1.1.0-beta] - 2026-11-24

### Added

- Import supported f-puzzles (`fpuz`) layouts served by SudokuPad, including puzzles opened through a Logic Masters link. Imported clues include killer cages, standard Kropki dots, and Dutch Whisper lines.
- Extend Chaos Construction deductions to uncoloured frontier cells and compare viable region shapes across fragments. The walkthrough explains new same-region and different-region relationships. Full Chaos Construction solving remains in development.

### Changed

- Shorten candidate and region-count refutation paths by replaying deductions and retaining shorter paths that reach the same result. Candidate summaries appear only when the solver ultimately stalls.

### Fixed

- Avoid interpreting the ordinary word “between” in dot rules as a Between Line clue.
- Report liar-cell puzzles that use separate written digits and effective values as unsupported. This prevents false rule conflicts caused by applying value-based constraints to written digits.

## [1.0.0] - 2026-11-23

- First stable release. Open SudokuPad puzzles or compatible Logic Masters links and replay bilingual, step-by-step Sudoku explanations.
- Reuse shared puzzle history and cached walkthroughs, with a choice to regenerate after solver or language changes.
- Self-host with local or optional LLM rule parsing, concurrency and usage limits, and configurable storage.

[1.3.0]: https://github.com/CodeInDreams/YSudoku/releases/tag/v1.3.0
[1.2.0]: https://github.com/CodeInDreams/YSudoku/releases/tag/v1.2.0
[1.1.0-beta]: https://github.com/CodeInDreams/YSudoku/releases/tag/v1.1.0-beta
[1.0.0]: https://github.com/CodeInDreams/YSudoku/releases/tag/v1.0.0
