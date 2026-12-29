# Shared timeline contract, draft 1

## Implemented by Chapters

Use one integer tick unit throughout a request. The example uses seconds. All positions are signed 64-bit integers. A source of duration D contains [0, D). D must be positive. A nonempty list of distinct, increasing chapter points identifies source markers. Bind titles to the original points outside the engine.

Cuts are ascending, nonoverlapping [start, end) spans of positive length within [0, D). Adjacent cuts are valid. Some source must survive. Inserts are positive lengths at ascending source boundaries in [0, D], including repeated positions. An insert at a cut boundary is valid. Reject one strictly inside a cut. Never pass already shifted coordinates into the same operation.

For a retained point, subtract the lengths of cuts ending at or before it and add lengths of inserts at or before it. Thus a chapter on a sponsor boundary follows the sponsor. A marker inside a cut is reported as removed. An adapter should surface these removals for editorial review. It must never silently move a title onto another chapter.

Subtract all cuts from D before adding inserts. Check each addition against INT64_MAX minus the running total before evaluating it. Each surviving chapter lies below the final duration. Subtract removed ticks before adding inserted ticks to avoid overflow. The regression oracle expands a small edited timeline, marking inserted ticks as having no source. For every retained point p it checks inverse(forward(p)) = p in the same unit. An inverse at an inserted tick is undefined.

## Boundary conversions for future adapters

Represent a rate as numerator/denominator ticks per second with both integers strictly positive. Reject zero or negative denominators before division and any nonpositive numerator. Preserve the fraction, e.g. 30000/1001. For source rate a/b and destination c/d, map nonnegative endpoint t to nearest integer t*b*c/(a*d), with ties toward the later tick. Reduce common factors first. Use exact integers or check every product and sum before evaluation, rejecting overflow. A quotient/remainder implementation rounds up when remainder >= divisor - remainder. Check the rounded endpoint fits i64.

Convert each absolute endpoint once. Compute interval lengths from converted endpoints. Never add independently rounded durations. Report collapsed spans and collisions explicitly. The round trip above holds on retained source ticks before quantization. Lossy rate conversions need not be invertible. Preserve original coordinates alongside display values. The current CLI does no rate conversion.

## Adapters

Parse source timestamps and retain titles in a side table keyed by the source tick. Convert each input once to a common exact unit. Apply edits once to an immutable source. For text timestamps, format only after mapping and reject display collisions. For JSON chapters preserve per-chapter metadata and handle deleted markers explicitly. Export to files for review without modifying a live feed.
