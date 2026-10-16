"""Public practice programs (different from the hidden ones): a reference, a domain and buggy variants."""

PRACTICE = [
    {
        "name": "triple_sum",
        "params": [
            {"name": "a", "type": "int", "min": -9, "max": 9},
            {"name": "b", "type": "int", "min": -9, "max": 9},
        ],
        "ref": "def f(a, b):\n    return a + b + 3\n",
        "bugs": ["def f(a, b):\n    return a - b + 3\n", "def f(a, b):\n    return a + b + 2\n"],
    },
    {
        "name": "smaller",
        "params": [
            {"name": "a", "type": "int", "min": -9, "max": 9},
            {"name": "b", "type": "int", "min": -9, "max": 9},
        ],
        "ref": "def f(a, b):\n    return a if a < b else b\n",
        "bugs": ["def f(a, b):\n    return a if a > b else b\n"],
    },
    {
        "name": "count_big",
        "params": [{"name": "xs", "type": "int_list", "min_len": 0, "max_len": 6, "min": 0, "max": 20}],
        "ref": "def f(xs):\n    n = 0\n    for x in xs:\n        if x >= 10:\n            n += 1\n    return n\n",
        "bugs": [
            "def f(xs):\n    n = 0\n    for x in xs:\n        if x > 10:\n            n += 1\n    return n\n"
        ],
    },
    {
        "name": "range_sum",
        "params": [{"name": "n", "type": "int", "min": 0, "max": 12}],
        "ref": "def f(n):\n    t = 0\n    for i in range(n + 1):\n        t += i * 2\n    return t\n",
        "bugs": [
            "def f(n):\n    t = 0\n    for i in range(n):\n        t += i * 2\n    return t\n",
            "def f(n):\n    t = 0\n    for i in range(n + 1):\n        t += i + 2\n    return t\n",
            "def f(n):\n    t = 0\n    for i in range(n + 1):\n        t -= i * 2\n    return t\n",
        ],
    },
    {
        "name": "clamp_flag",
        "params": [
            {"name": "a", "type": "int", "min": -20, "max": 120},
            {"name": "b", "type": "int", "min": -20, "max": 120},
        ],
        "ref": "def f(a, b):\n    if a > 0 and b < 100:\n        return max(a, b) // 10\n    return -1\n",
        "bugs": [
            "def f(a, b):\n    if a > 0 or b < 100:\n        return max(a, b) // 10\n    return -1\n",
            "def f(a, b):\n    if a > 0 and b < 100:\n        return min(a, b) // 10\n    return -1\n",
            "def f(a, b):\n    if a > 0 and b < 100:\n        return max(a, b) / 10\n    return -1\n",
            "def f(a, b):\n    if a > 0 and b < 10:\n        return max(a, b) // 10\n    return -1\n",
            "def f(a, b):\n    if a > 0 and b < 100:\n        return max(a, b) // 10\n    return 1\n",
        ],
    },
    {
        "name": "has_neg",
        "params": [{"name": "xs", "type": "int_list", "min_len": 0, "max_len": 6, "min": -5, "max": 9}],
        "ref": "def f(xs):\n    r = False\n    for x in xs:\n        if x < 0:\n            r = True\n    return r\n",
        "bugs": [
            "def f(xs):\n    r = True\n    for x in xs:\n        if x < 0:\n            r = True\n    return r\n",
            "def f(xs):\n    r = False\n    for x in xs:\n        if x < 0:\n            r = False\n    return r\n",
        ],
    },
]
