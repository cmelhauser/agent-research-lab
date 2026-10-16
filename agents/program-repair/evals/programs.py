"""Hidden programs: a correct reference, a parameter domain, and variants (buggy ones differ by one edit).

Every source defines `f`. A buggy variant is the reference with exactly one plausible slip: a comparison
or arithmetic operator, a constant off by one, a boolean connective, min for max, a loop bound.
"""


def i(name, lo, hi):
    return {"name": name, "type": "int", "min": lo, "max": hi}


def xs(name, lo, hi, vmin, vmax):
    return {"name": name, "type": "int_list", "min_len": lo, "max_len": hi, "min": vmin, "max": vmax}


def s(name, lo, hi, alphabet):
    return {"name": name, "type": "str", "min_len": lo, "max_len": hi, "alphabet": alphabet}


def flt(name, lo, hi):
    return {"name": name, "type": "float", "min": lo, "max": hi}


PROGRAMS = [
    {
        "name": "sign_of",
        "params": [i("x", -50, 50)],
        "ref": "def f(x):\n    if x > 0:\n        return 1\n    if x < 0:\n        return -1\n    return 0\n",
        "bugs": [
            "def f(x):\n    if x >= 0:\n        return 1\n    if x < 0:\n        return -1\n    return 0\n",
            "def f(x):\n    if x > 0:\n        return 1\n    if x < 0:\n        return 1\n    return 0\n",
        ],
    },
    {
        "name": "max_of_three",
        "params": [i("a", -30, 30), i("b", -30, 30), i("c", -30, 30)],
        "ref": "def f(a, b, c):\n    best = a\n    if b > best:\n        best = b\n    if c > best:\n        best = c\n    return best\n",
        "bugs": [
            "def f(a, b, c):\n    best = a\n    if b > best:\n        best = b\n    if c < best:\n        best = c\n    return best\n",
            "def f(a, b, c):\n    best = a\n    if b < best:\n        best = b\n    if c > best:\n        best = c\n    return best\n",
        ],
    },
    {
        "name": "sum_to",
        "params": [i("n", 0, 40)],
        "ref": "def f(n):\n    total = 0\n    for k in range(1, n + 1):\n        total += k\n    return total\n",
        "bugs": [
            "def f(n):\n    total = 0\n    for k in range(1, n):\n        total += k\n    return total\n",
            "def f(n):\n    total = 0\n    for k in range(0, n + 1):\n        total -= k\n    return total\n",
        ],
    },
    {
        "name": "count_evens",
        "params": [xs("xs", 0, 9, -20, 20)],
        "ref": "def f(xs):\n    n = 0\n    for x in xs:\n        if x % 2 == 0:\n            n += 1\n    return n\n",
        "bugs": [
            "def f(xs):\n    n = 0\n    for x in xs:\n        if x % 2 == 1:\n            n += 1\n    return n\n",
            "def f(xs):\n    n = 1\n    for x in xs:\n        if x % 2 == 0:\n            n += 1\n    return n\n",
        ],
    },
    {
        "name": "is_prime",
        "params": [i("n", 0, 120)],
        "ref": "def f(n):\n    if n < 2:\n        return False\n    k = 2\n    while k * k <= n:\n        if n % k == 0:\n            return False\n        k += 1\n    return True\n",
        "bugs": [
            "def f(n):\n    if n < 2:\n        return False\n    k = 2\n    while k * k < n:\n        if n % k == 0:\n            return False\n        k += 1\n    return True\n",
            "def f(n):\n    if n < 1:\n        return False\n    k = 2\n    while k * k <= n:\n        if n % k == 0:\n            return False\n        k += 1\n    return True\n",
        ],
    },
    {
        "name": "ticket_price",
        "params": [i("age", 0, 100)],
        "ref": "def f(age):\n    if age < 12:\n        return 5\n    if age >= 65:\n        return 6\n    return 10\n",
        "bugs": [
            "def f(age):\n    if age <= 12:\n        return 5\n    if age >= 65:\n        return 6\n    return 10\n",
            "def f(age):\n    if age < 12:\n        return 5\n    if age > 65:\n        return 6\n    return 10\n",
        ],
    },
    {
        "name": "last_index",
        "params": [xs("xs", 0, 8, 0, 5), i("v", 0, 5)],
        "ref": "def f(xs, v):\n    found = -1\n    for idx in range(len(xs)):\n        if xs[idx] == v:\n            found = idx\n    return found\n",
        "bugs": [
            "def f(xs, v):\n    found = 0\n    for idx in range(len(xs)):\n        if xs[idx] == v:\n            found = idx\n    return found\n",
            "def f(xs, v):\n    found = -1\n    for idx in range(len(xs)):\n        if xs[idx] != v:\n            found = idx\n    return found\n",
        ],
    },
    {
        "name": "average",
        "params": [xs("xs", 1, 8, -20, 20)],
        "ref": "def f(xs):\n    return sum(xs) / len(xs)\n",
        "bugs": [
            "def f(xs):\n    return sum(xs) / (len(xs) + 1)\n",
            "def f(xs):\n    return sum(xs) // len(xs)\n",
        ],
    },
    {
        "name": "digit_sum",
        "params": [i("n", 0, 99999)],
        "ref": "def f(n):\n    total = 0\n    while n > 0:\n        total += n % 10\n        n //= 10\n    return total\n",
        "bugs": [
            "def f(n):\n    total = 0\n    while n > 0:\n        total += n % 10\n        n //= 100\n    return total\n",
            "def f(n):\n    total = 0\n    while n > 0:\n        total *= n % 10\n        n //= 10\n    return total\n",
        ],
    },
    {
        "name": "power",
        "params": [i("base", -5, 5), i("exp", 0, 8)],
        "ref": "def f(base, exp):\n    result = 1\n    for _ in range(exp):\n        result *= base\n    return result\n",
        "bugs": [
            "def f(base, exp):\n    result = 1\n    for _ in range(exp + 1):\n        result *= base\n    return result\n",
            "def f(base, exp):\n    result = 0\n    for _ in range(exp):\n        result *= base\n    return result\n",
        ],
    },
    {
        "name": "fib",
        "params": [i("n", 0, 25)],
        "ref": "def f(n):\n    a, b = 0, 1\n    for _ in range(n):\n        a, b = b, a + b\n    return a\n",
        "bugs": [
            "def f(n):\n    a, b = 0, 1\n    for _ in range(n):\n        a, b = b, a - b\n    return a\n",
            "def f(n):\n    a, b = 1, 1\n    for _ in range(n):\n        a, b = b, a + b\n    return a\n",
        ],
    },
    {
        "name": "all_positive",
        "params": [xs("xs", 0, 7, -5, 5)],
        "ref": "def f(xs):\n    for x in xs:\n        if x <= 0:\n            return False\n    return True\n",
        "bugs": [
            "def f(xs):\n    for x in xs:\n        if x < 0:\n            return False\n    return True\n",
            "def f(xs):\n    for x in xs:\n        if x <= 0:\n            return True\n    return True\n",
        ],
    },
    {
        "name": "discount_price",
        "params": [i("price", 0, 500), i("pct", 0, 100)],
        "ref": "def f(price, pct):\n    return price - price * pct / 100\n",
        "bugs": [
            "def f(price, pct):\n    return price + price * pct / 100\n",
            "def f(price, pct):\n    return price - price * pct / 10\n",
        ],
    },
    {
        "name": "middle_char",
        "params": [s("w", 1, 9, "abcdexyz")],
        "ref": "def f(w):\n    return w[len(w) // 2]\n",
        "bugs": [
            "def f(w):\n    return w[len(w) // 2 + 1]\n",
            "def f(w):\n    return w[len(w) // 2 - 1]\n",
        ],
    },
    {
        "name": "is_triangle",
        "params": [i("a", 1, 12), i("b", 1, 12), i("c", 1, 12)],
        "ref": "def f(a, b, c):\n    return a + b > c and a + c > b and b + c > a\n",
        "bugs": [
            "def f(a, b, c):\n    return a + b >= c and a + c > b and b + c > a\n",
            "def f(a, b, c):\n    return a + b > c and a + c > b and b + c < a\n",
        ],
    },
]
