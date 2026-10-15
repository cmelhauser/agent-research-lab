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
]
