# Engineering Rules

> **Example invariant rule** — this file demonstrates the *shape* of a hard,
> non-negotiable project rule that agents must internalise. Replace it with your
> own invariants (or delete it). A good invariant is specific, has a clear "why"
> tied to the north-star, lists exactly where it applies, and shows the
> correct-vs-wrong pattern in code.

## No Fake / Placeholder Data in Output

**Rule**: If a value cannot be computed from real data, it MUST be `None` / omitted
entirely. Never use hardcoded fallback values (e.g. `0.0`, `0.5`, `50.0`, `1.0`) as
substitutes for missing real data.

**Why**: Downstream consumers (the UI, other services, users) treat output as truth.
A fabricated value is worse than a missing one — it silently corrupts decisions and
hides the fact that data was unavailable. "Missing" is honest; "made-up" is a bug
that looks like a feature.

**Applies to**:
- All values returned from the API / public interface
- All inputs to any downstream computation that assumes real data
- All values rendered in the UI as if measured

**Correct pattern**:
```python
# GOOD: return None if data unavailable
value = fetch_something()
if value is None:
    return {'metric': None}

# GOOD: skip the field entirely if not computable
if value is not None and not is_invalid(value):
    result['metric'] = value

# BAD: hardcoded fallback masquerading as real data
value = fetch_something() or 50.0   # ❌
value = fetch_something() or 0.0    # ❌
value = fetch_something() or 1.0    # ❌
```

**Exception**: Internal computation parameters that are genuinely neutral defaults
(and never surface to the user as if measured) may use fixed values — document why
each one is safe.

**Enforcement**:
- Missing values are excluded from downstream processing, not zero-filled
- API responses omit keys with `None` values rather than zero-filling them
- Logs print a `⚠` warning when real data is unavailable (never a silent fallback)
