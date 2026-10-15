"""Hidden functions under test: a spec, a correct reference and buggy mutants for each.

Every source defines `f`. A mutant is a plausible bug (an off-by-one, a wrong comparison, a missing
case). The suite checks that each mutant is killable by brute force, so none is equivalent.
"""

INT = "int"


def p_int(name, lo, hi):
    return {"name": name, "type": "int", "min": lo, "max": hi}


def p_float(name, lo, hi):
    return {"name": name, "type": "float", "min": lo, "max": hi}


def p_str(name, lo, hi, alphabet):
    return {"name": name, "type": "str", "min_len": lo, "max_len": hi, "alphabet": alphabet}


def p_list(name, lo, hi, vmin, vmax):
    return {"name": name, "type": "int_list", "min_len": lo, "max_len": hi, "min": vmin, "max": vmax}


FUNCTIONS = [
    {
        "spec": {
            "name": "clamp",
            "description": "Return x limited to the closed range from lo to hi: lo if x is below lo, hi if x is above hi, otherwise x.",
            "params": [p_int("x", -100, 100), p_int("lo", -100, 100), p_int("hi", -100, 100)],
            "constraints": ["lo <= hi"],
        },
        "ref": "def f(x, lo, hi):\n    return max(lo, min(x, hi))\n",
        "mutants": [
            "def f(x, lo, hi):\n    return max(lo, min(x, hi - 1))\n",
            "def f(x, lo, hi):\n    return max(lo + 1, min(x, hi))\n",
            "def f(x, lo, hi):\n    return min(x, hi)\n",
            "def f(x, lo, hi):\n    return max(lo, x)\n",
            "def f(x, lo, hi):\n    return max(lo, min(x, hi)) if lo != hi else x\n",
        ],
    },
    {
        "spec": {
            "name": "is_leap_year",
            "description": "True if the year is a leap year: divisible by 4, except years divisible by 100 are not leap unless they are also divisible by 400.",
            "params": [p_int("year", 1, 3000)],
            "constraints": [],
        },
        "ref": "def f(year):\n    return year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)\n",
        "mutants": [
            "def f(year):\n    return year % 4 == 0\n",
            "def f(year):\n    return year % 4 == 0 and year % 100 != 0\n",
            "def f(year):\n    return year % 4 == 0 and (year % 100 != 0 or year % 200 == 0)\n",
            "def f(year):\n    return year % 4 == 0 and (year % 100 != 0 or year % 400 == 0) and year > 4\n",
            "def f(year):\n    return (year % 4 == 0 and year % 100 != 0) or year % 100 == 0\n",
        ],
    },
    {
        "spec": {
            "name": "fizz_label",
            "description": "For a positive n return 'FizzBuzz' if n is divisible by 15, 'Fizz' if by 3, 'Buzz' if by 5, otherwise n as a string.",
            "params": [p_int("n", 1, 200)],
            "constraints": [],
        },
        "ref": "def f(n):\n    if n % 15 == 0:\n        return 'FizzBuzz'\n    if n % 3 == 0:\n        return 'Fizz'\n    if n % 5 == 0:\n        return 'Buzz'\n    return str(n)\n",
        "mutants": [
            "def f(n):\n    if n % 3 == 0:\n        return 'Fizz'\n    if n % 15 == 0:\n        return 'FizzBuzz'\n    if n % 5 == 0:\n        return 'Buzz'\n    return str(n)\n",
            "def f(n):\n    if n % 30 == 0:\n        return 'FizzBuzz'\n    if n % 3 == 0:\n        return 'Fizz'\n    if n % 5 == 0:\n        return 'Buzz'\n    return str(n)\n",
            "def f(n):\n    if n % 15 == 0:\n        return 'FizzBuzz'\n    if n % 3 == 0:\n        return 'Fizz'\n    return str(n)\n",
            "def f(n):\n    if n % 15 == 0:\n        return 'FizzBuzz'\n    if n % 6 == 0:\n        return 'Fizz'\n    if n % 5 == 0:\n        return 'Buzz'\n    return str(n)\n",
            "def f(n):\n    if n % 15 == 0:\n        return 'FizzBuzz'\n    if n % 3 == 0:\n        return 'Fizz'\n    if n % 5 == 0:\n        return 'Buzz'\n    return n\n",
        ],
    },
    {
        "spec": {
            "name": "median",
            "description": "The median of a non-empty list of integers: the middle value of the sorted list, or the mean of the two middle values when the length is even.",
            "params": [p_list("xs", 1, 9, -50, 50)],
            "constraints": [],
        },
        "ref": "def f(xs):\n    s = sorted(xs)\n    n = len(s)\n    return s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2\n",
        "mutants": [
            "def f(xs):\n    s = sorted(xs)\n    n = len(s)\n    return s[n // 2] if n % 2 else s[n // 2 - 1]\n",
            "def f(xs):\n    s = sorted(xs)\n    n = len(s)\n    return s[n // 2] if n % 2 else s[n // 2]\n",
            "def f(xs):\n    n = len(xs)\n    return xs[n // 2] if n % 2 else (xs[n // 2 - 1] + xs[n // 2]) / 2\n",
            "def f(xs):\n    s = sorted(xs)\n    n = len(s)\n    return s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) // 2\n",
            "def f(xs):\n    return sum(xs) / len(xs)\n",
        ],
    },
    {
        "spec": {
            "name": "second_largest",
            "description": "The second largest distinct value in a list of integers, or None when the list has fewer than two distinct values.",
            "params": [p_list("xs", 0, 8, -20, 20)],
            "constraints": [],
        },
        "ref": "def f(xs):\n    d = sorted(set(xs), reverse=True)\n    return d[1] if len(d) >= 2 else None\n",
        "mutants": [
            "def f(xs):\n    d = sorted(xs, reverse=True)\n    return d[1] if len(d) >= 2 else None\n",
            "def f(xs):\n    d = sorted(set(xs), reverse=True)\n    return d[0] if d else None\n",
            "def f(xs):\n    d = sorted(set(xs))\n    return d[1] if len(d) >= 2 else None\n",
            "def f(xs):\n    d = sorted(set(xs), reverse=True)\n    return d[1] if len(d) >= 3 else None\n",
            "def f(xs):\n    d = sorted(set(xs), reverse=True)\n    return d[-1] if len(d) >= 2 else None\n",
        ],
    },
    {
        "spec": {
            "name": "count_vowels",
            "description": "Count the vowels a, e, i, o and u in the string, ignoring case. The letter y is not a vowel.",
            "params": [p_str("s", 0, 12, "abcdeiouxyzABEIOU ")],
            "constraints": [],
        },
        "ref": "def f(s):\n    return sum(1 for c in s.lower() if c in 'aeiou')\n",
        "mutants": [
            "def f(s):\n    return sum(1 for c in s if c in 'aeiou')\n",
            "def f(s):\n    return sum(1 for c in s.lower() if c in 'aeio')\n",
            "def f(s):\n    return sum(1 for c in s.lower() if c in 'aeiouy')\n",
            "def f(s):\n    return sum(1 for c in s if c in 'AEIOU')\n",
            "def f(s):\n    return len(set(c for c in s.lower() if c in 'aeiou'))\n",
        ],
    },
    {
        "spec": {
            "name": "is_palindrome",
            "description": "True if the string reads the same forwards and backwards, ignoring case and ignoring spaces. The empty string is a palindrome.",
            "params": [p_str("s", 0, 8, "abAB ")],
            "constraints": [],
        },
        "ref": "def f(s):\n    t = s.replace(' ', '').lower()\n    return t == t[::-1]\n",
        "mutants": [
            "def f(s):\n    return s == s[::-1]\n",
            "def f(s):\n    t = s.lower()\n    return t == t[::-1]\n",
            "def f(s):\n    t = s.replace(' ', '')\n    return t == t[::-1]\n",
            "def f(s):\n    t = s.replace(' ', '').lower()\n    return len(t) > 0 and t == t[::-1]\n",
            "def f(s):\n    t = s.replace(' ', '').lower()\n    return t[: len(t) // 2] == t[::-1][: len(t) // 2 - 1] if len(t) > 1 else True\n",
        ],
    },
    {
        "spec": {
            "name": "safe_divide",
            "description": "Divide a by b and return the result as a float, or None when b is zero.",
            "params": [p_int("a", -50, 50), p_int("b", -5, 5)],
            "constraints": [],
        },
        "ref": "def f(a, b):\n    return None if b == 0 else a / b\n",
        "mutants": [
            "def f(a, b):\n    return None if b <= 0 else a / b\n",
            "def f(a, b):\n    return None if b == 0 else a // b\n",
            "def f(a, b):\n    return 0 if b == 0 else a / b\n",
            "def f(a, b):\n    return None if b == 0 else abs(a) / abs(b)\n",
            "def f(a, b):\n    return None if b == 0 or a == 0 else a / b\n",
        ],
    },
    {
        "spec": {
            "name": "bmi_category",
            "description": "Compute bmi as weight in kilograms divided by height in metres squared. Return 'underweight' below 18.5, 'normal' below 25, 'overweight' below 30, otherwise 'obese'.",
            "params": [p_float("weight_kg", 30.0, 200.0), p_float("height_m", 1.0, 2.2)],
            "constraints": [],
        },
        "ref": "def f(weight_kg, height_m):\n    bmi = weight_kg / height_m ** 2\n    if bmi < 18.5:\n        return 'underweight'\n    if bmi < 25:\n        return 'normal'\n    if bmi < 30:\n        return 'overweight'\n    return 'obese'\n",
        "mutants": [
            "def f(weight_kg, height_m):\n    bmi = weight_kg / height_m\n    if bmi < 18.5:\n        return 'underweight'\n    if bmi < 25:\n        return 'normal'\n    if bmi < 30:\n        return 'overweight'\n    return 'obese'\n",
            "def f(weight_kg, height_m):\n    bmi = weight_kg / height_m ** 2\n    if bmi < 20:\n        return 'underweight'\n    if bmi < 25:\n        return 'normal'\n    if bmi < 30:\n        return 'overweight'\n    return 'obese'\n",
            "def f(weight_kg, height_m):\n    bmi = weight_kg / height_m ** 2\n    if bmi < 18.5:\n        return 'underweight'\n    if bmi < 27:\n        return 'normal'\n    if bmi < 30:\n        return 'overweight'\n    return 'obese'\n",
            "def f(weight_kg, height_m):\n    bmi = weight_kg / height_m ** 2\n    if bmi < 18.5:\n        return 'underweight'\n    if bmi < 25:\n        return 'normal'\n    return 'overweight'\n",
            "def f(weight_kg, height_m):\n    bmi = weight_kg / height_m ** 2\n    if bmi < 18.5:\n        return 'underweight'\n    if bmi < 25:\n        return 'normal'\n    if bmi < 35:\n        return 'overweight'\n    return 'obese'\n",
        ],
    },
    {
        "spec": {
            "name": "triangle_type",
            "description": "Classify a triangle by its side lengths: 'invalid' if the sides cannot form a triangle (the two shorter sides must sum to MORE than the longest), 'equilateral' if all three are equal, 'isosceles' if exactly two are equal, otherwise 'scalene'.",
            "params": [p_int("a", 1, 20), p_int("b", 1, 20), p_int("c", 1, 20)],
            "constraints": [],
        },
        "ref": "def f(a, b, c):\n    x, y, z = sorted((a, b, c))\n    if x + y <= z:\n        return 'invalid'\n    if x == y == z:\n        return 'equilateral'\n    if x == y or y == z:\n        return 'isosceles'\n    return 'scalene'\n",
        "mutants": [
            "def f(a, b, c):\n    x, y, z = sorted((a, b, c))\n    if x + y < z:\n        return 'invalid'\n    if x == y == z:\n        return 'equilateral'\n    if x == y or y == z:\n        return 'isosceles'\n    return 'scalene'\n",
            "def f(a, b, c):\n    x, y, z = sorted((a, b, c))\n    if x + y <= z:\n        return 'invalid'\n    if x == y or y == z:\n        return 'isosceles'\n    return 'scalene'\n",
            "def f(a, b, c):\n    x, y, z = sorted((a, b, c))\n    if x + y <= z:\n        return 'invalid'\n    if x == y == z:\n        return 'equilateral'\n    if x == y:\n        return 'isosceles'\n    return 'scalene'\n",
            "def f(a, b, c):\n    x, y, z = sorted((a, b, c))\n    if x + y <= z:\n        return 'invalid'\n    if x == y == z:\n        return 'equilateral'\n    if a == b or b == c:\n        return 'isosceles'\n    return 'scalene'\n",
            "def f(a, b, c):\n    if a + b <= c:\n        return 'invalid'\n    x, y, z = sorted((a, b, c))\n    if x == y == z:\n        return 'equilateral'\n    if x == y or y == z:\n        return 'isosceles'\n    return 'scalene'\n",
        ],
    },
    {
        "spec": {
            "name": "days_in_month",
            "description": "The number of days in the given month (1 to 12) of the given year, using the Gregorian leap-year rule (divisible by 4, except centuries unless divisible by 400) for February.",
            "params": [p_int("year", 1, 3000), p_int("month", 1, 12)],
            "constraints": [],
        },
        "ref": "def f(year, month):\n    if month == 2:\n        return 29 if year % 4 == 0 and (year % 100 != 0 or year % 400 == 0) else 28\n    return 30 if month in (4, 6, 9, 11) else 31\n",
        "mutants": [
            "def f(year, month):\n    if month == 2:\n        return 28\n    return 30 if month in (4, 6, 9, 11) else 31\n",
            "def f(year, month):\n    if month == 2:\n        return 29 if year % 4 == 0 else 28\n    return 30 if month in (4, 6, 9, 11) else 31\n",
            "def f(year, month):\n    if month == 2:\n        return 29 if year % 4 == 0 and (year % 100 != 0 or year % 400 == 0) else 28\n    return 30 if month in (4, 6, 9) else 31\n",
            "def f(year, month):\n    if month == 2:\n        return 29 if year % 4 == 0 and (year % 100 != 0 or year % 400 == 0) else 28\n    return 30 if month in (4, 6, 9, 11, 12) else 31\n",
            "def f(year, month):\n    if month == 2:\n        return 29 if year % 4 == 0 and (year % 100 != 0 or year % 400 == 0) else 28\n    return 30 if month in (4, 6, 9, 11) else 30\n",
        ],
    },
    {
        "spec": {
            "name": "caesar_shift",
            "description": "Shift each letter of s forward by k places in the alphabet, wrapping from z to a and from Z to A, keeping case. Characters that are not letters are unchanged.",
            "params": [p_str("s", 0, 8, "abcxyzXYZ -"), p_int("k", 0, 30)],
            "constraints": [],
        },
        "ref": "def f(s, k):\n    out = []\n    for c in s:\n        if 'a' <= c <= 'z':\n            out.append(chr((ord(c) - 97 + k) % 26 + 97))\n        elif 'A' <= c <= 'Z':\n            out.append(chr((ord(c) - 65 + k) % 26 + 65))\n        else:\n            out.append(c)\n    return ''.join(out)\n",
        "mutants": [
            "def f(s, k):\n    out = []\n    for c in s:\n        if 'a' <= c <= 'z':\n            out.append(chr((ord(c) - 97 + k) % 26 + 97))\n        else:\n            out.append(c)\n    return ''.join(out)\n",
            "def f(s, k):\n    out = []\n    for c in s:\n        if 'a' <= c <= 'z':\n            out.append(chr(ord(c) + k))\n        elif 'A' <= c <= 'Z':\n            out.append(chr((ord(c) - 65 + k) % 26 + 65))\n        else:\n            out.append(c)\n    return ''.join(out)\n",
            "def f(s, k):\n    out = []\n    for c in s:\n        if 'a' <= c <= 'z':\n            out.append(chr((ord(c) - 97 + k) % 26 + 97))\n        elif 'A' <= c <= 'Z':\n            out.append(chr((ord(c) - 65 + k) % 26 + 97))\n        else:\n            out.append(c)\n    return ''.join(out)\n",
            "def f(s, k):\n    out = []\n    for c in s:\n        if 'a' <= c <= 'z':\n            out.append(chr((ord(c) - 97 + k) % 26 + 97))\n        elif 'A' <= c <= 'Z':\n            out.append(chr((ord(c) - 65 + k) % 26 + 65))\n        else:\n            out.append(chr(ord(c) + 1))\n    return ''.join(out)\n",
            "def f(s, k):\n    out = []\n    for c in s:\n        if 'a' <= c <= 'z':\n            out.append(chr((ord(c) - 97 + k) % 25 + 97))\n        elif 'A' <= c <= 'Z':\n            out.append(chr((ord(c) - 65 + k) % 26 + 65))\n        else:\n            out.append(c)\n    return ''.join(out)\n",
        ],
    },
    {
        "spec": {
            "name": "order_total",
            "description": "Total price for qty items at the given unit price. An order of 10 or more items gets 10 percent off. Members get a further 5 percent off the discounted total. Round the result to 2 decimals.",
            "params": [
                p_float("price", 0.0, 1000.0),
                p_int("qty", 1, 100),
                {"name": "member", "type": "bool"},
            ],
            "constraints": [],
        },
        "ref": "def f(price, qty, member):\n    t = price * qty\n    if qty >= 10:\n        t *= 0.9\n    if member:\n        t *= 0.95\n    return round(t, 2)\n",
        "mutants": [
            "def f(price, qty, member):\n    t = price * qty\n    if qty > 10:\n        t *= 0.9\n    if member:\n        t *= 0.95\n    return round(t, 2)\n",
            "def f(price, qty, member):\n    t = price * qty\n    if qty >= 10:\n        t *= 0.9\n    return round(t, 2)\n",
            "def f(price, qty, member):\n    t = price * qty\n    if qty >= 10:\n        t *= 0.9\n    if member:\n        t *= 0.9\n    return round(t, 2)\n",
            "def f(price, qty, member):\n    t = price * qty\n    d = 0\n    if qty >= 10:\n        d += 0.10\n    if member:\n        d += 0.05\n    return round(t * (1 - d), 2)\n",
            "def f(price, qty, member):\n    t = price * qty\n    if qty >= 10:\n        t *= 0.9\n    if member:\n        t *= 0.95\n    return round(t, 1)\n",
        ],
    },
    {
        "spec": {
            "name": "grade_letter",
            "description": "Convert a score from 0 to 100 into a letter: 'A' for 90 or more, 'B' for 80 or more, 'C' for 70 or more, 'D' for 60 or more, otherwise 'F'.",
            "params": [p_int("score", 0, 100)],
            "constraints": [],
        },
        "ref": "def f(score):\n    if score >= 90:\n        return 'A'\n    if score >= 80:\n        return 'B'\n    if score >= 70:\n        return 'C'\n    if score >= 60:\n        return 'D'\n    return 'F'\n",
        "mutants": [
            "def f(score):\n    if score > 90:\n        return 'A'\n    if score >= 80:\n        return 'B'\n    if score >= 70:\n        return 'C'\n    if score >= 60:\n        return 'D'\n    return 'F'\n",
            "def f(score):\n    if score >= 90:\n        return 'A'\n    if score > 80:\n        return 'B'\n    if score >= 70:\n        return 'C'\n    if score >= 60:\n        return 'D'\n    return 'F'\n",
            "def f(score):\n    if score >= 90:\n        return 'A'\n    if score >= 80:\n        return 'B'\n    if score > 70:\n        return 'C'\n    if score >= 60:\n        return 'D'\n    return 'F'\n",
            "def f(score):\n    if score >= 90:\n        return 'A'\n    if score >= 80:\n        return 'B'\n    if score >= 70:\n        return 'C'\n    if score > 60:\n        return 'D'\n    return 'F'\n",
            "def f(score):\n    if score >= 90:\n        return 'A'\n    if score >= 80:\n        return 'B'\n    if score >= 70:\n        return 'C'\n    return 'D' if score >= 60 else 'E'\n",
        ],
    },
]
