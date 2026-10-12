"""Convert English number words (0-999) into integers."""

UNITS = {
    "zero": 0,
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
    "eleven": 11,
    "twelve": 12,
    "thirteen": 13,
    "fourteen": 14,
    "fifteen": 15,
    "sixteen": 16,
    "seventeen": 17,
    "eighteen": 18,
    "nineteen": 19,
}
TENS = {
    "twenty": 20,
    "thirty": 30,
    "forty": 40,
    "fifty": 50,
    "sixty": 60,
    "seventy": 70,
    "eighty": 80,
    "ninety": 90,
}


def words_to_number(text: str) -> int:
    """Convert English number words (0-999) to an integer.

    Supports the standard construction for this range: an optional
    tens/units/teens term, an optional "hundred" multiplier, and an
    optional trailing "and" plus a tens/units/teens remainder (e.g.
    "three hundred and forty-two", "seven hundred twelve", "eighty").
    """
    current = 0
    for word in text.lower().replace("-", " ").split():
        if word == "and":
            continue
        if word in UNITS:
            current += UNITS[word]
        elif word in TENS:
            current += TENS[word]
        elif word == "hundred":
            current = (current or 1) * 100
        else:
            raise ValueError(f"unknown word: {word}")
    return current
