"""Small statistics helpers (no dependencies)."""
import math
import random


def wilson(k, n, z=1.96):
    """Wilson score interval for a binomial proportion k/n -> (lo, hi)."""
    if n <= 0:
        return (0.0, 0.0)
    p = k / n
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return (max(0.0, (c - h) / d), min(1.0, (c + h) / d))


def bootstrap_ratio(pairs, reps=2000, seed=1, alpha=0.05):
    """Percentile bootstrap CI for sum(a)/sum(b) over (a, b) pairs, resampling
    whole utterances (the unit that is actually independent)."""
    if not pairs:
        return (0.0, 0.0)
    rng = random.Random(seed)
    n, vals = len(pairs), []
    for _ in range(reps):
        a = b = 0
        for _ in range(n):
            x, y = pairs[rng.randrange(n)]
            a += x; b += y
        vals.append(a / b if b else 0.0)
    vals.sort()
    return (vals[int(alpha / 2 * reps)], vals[min(reps - 1, int((1 - alpha / 2) * reps))])
