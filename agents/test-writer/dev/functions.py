"""Public practice functions: a spec, a correct reference and buggy variants (different from the hidden ones)."""

PRACTICE = [
    {
        "spec": {
            "name": "abs_diff",
            "description": "The absolute difference between a and b.",
            "params": [
                {"name": "a", "type": "int", "min": -50, "max": 50},
                {"name": "b", "type": "int", "min": -50, "max": 50},
            ],
            "constraints": [],
        },
        "ref": "def f(a, b):\n    return abs(a - b)\n",
        "mutants": [
            "def f(a, b):\n    return a - b\n",
            "def f(a, b):\n    return abs(a) - abs(b)\n",
            "def f(a, b):\n    return abs(a - b) if a != b else 1\n",
        ],
    },
    {
        "spec": {
            "name": "shipping_cost",
            "description": "Shipping costs 5.0 for parcels under 2.0 kg, 8.0 from 2.0 kg up to 10.0 kg, and 15.0 from 10.0 kg up. Express shipping doubles the cost.",
            "params": [
                {"name": "weight", "type": "float", "min": 0.1, "max": 30.0},
                {"name": "express", "type": "bool"},
            ],
            "constraints": [],
        },
        "ref": "def f(weight, express):\n    c = 5.0 if weight < 2.0 else (8.0 if weight < 10.0 else 15.0)\n    return c * 2 if express else c\n",
        "mutants": [
            "def f(weight, express):\n    c = 5.0 if weight <= 2.0 else (8.0 if weight < 10.0 else 15.0)\n    return c * 2 if express else c\n",
            "def f(weight, express):\n    c = 5.0 if weight < 2.0 else (8.0 if weight <= 10.0 else 15.0)\n    return c * 2 if express else c\n",
            "def f(weight, express):\n    c = 5.0 if weight < 2.0 else (8.0 if weight < 10.0 else 15.0)\n    return c\n",
        ],
    },
    {
        "spec": {
            "name": "first_repeated",
            "description": "The first value in the list that appears earlier in the list, or None if no value repeats.",
            "params": [{"name": "xs", "type": "int_list", "min_len": 0, "max_len": 8, "min": 0, "max": 9}],
            "constraints": [],
        },
        "ref": "def f(xs):\n    seen = set()\n    for x in xs:\n        if x in seen:\n            return x\n        seen.add(x)\n    return None\n",
        "mutants": [
            "def f(xs):\n    for i, x in enumerate(xs):\n        if x in xs[i + 1:]:\n            return x\n    return None\n",
            "def f(xs):\n    seen = set()\n    for x in xs[1:]:\n        if x in seen:\n            return x\n        seen.add(x)\n    return None\n",
            "def f(xs):\n    return None\n",
        ],
    },
]
