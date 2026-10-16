"""Hidden target languages for the regex-synth suite.

A target is a list of parts: ("cls", kind, lo, hi) a run of digits ("d"), lowercase ("l") or uppercase
("u") letters; ("lit", text) fixed text; ("alt", chars) one character out of a few separators.
"""

TARGETS = [
    {"name": "phone", "parts": [("cls", "d", 3, 3), ("lit", "-"), ("cls", "d", 4, 4)]},
    {"name": "zip", "parts": [("cls", "d", 5, 5)]},
    {
        "name": "date",
        "parts": [("cls", "d", 4, 4), ("alt", "-/"), ("cls", "d", 2, 2), ("alt", "-/"), ("cls", "d", 2, 2)],
    },
    {"name": "clock", "parts": [("cls", "d", 1, 2), ("lit", ":"), ("cls", "d", 2, 2)]},
    {
        "name": "ssn",
        "parts": [("cls", "d", 3, 3), ("lit", "-"), ("cls", "d", 2, 2), ("lit", "-"), ("cls", "d", 4, 4)],
    },
    {"name": "plate", "parts": [("cls", "u", 3, 3), ("lit", "-"), ("cls", "d", 4, 4)]},
    {"name": "user_id", "parts": [("lit", "ID"), ("cls", "d", 4, 8)]},
    {"name": "handle", "parts": [("cls", "l", 3, 8), ("lit", "_"), ("cls", "d", 1, 3)]},
    {
        "name": "mailbox",
        "parts": [("cls", "l", 3, 8), ("lit", "@"), ("cls", "l", 3, 6), ("lit", "."), ("cls", "l", 2, 3)],
    },
    {
        "name": "version",
        "parts": [
            ("lit", "v"),
            ("cls", "d", 1, 2),
            ("lit", "."),
            ("cls", "d", 1, 2),
            ("lit", "."),
            ("cls", "d", 1, 2),
        ],
    },
    {"name": "price", "parts": [("lit", "$"), ("cls", "d", 1, 4), ("lit", "."), ("cls", "d", 2, 2)]},
    {"name": "percent", "parts": [("cls", "d", 1, 3), ("lit", "%")]},
    {"name": "hashtag", "parts": [("lit", "#"), ("cls", "l", 3, 10)]},
    {"name": "mention", "parts": [("lit", "@"), ("cls", "l", 2, 6), ("cls", "d", 1, 2)]},
    {"name": "sku", "parts": [("cls", "u", 2, 2), ("cls", "d", 3, 3), ("cls", "l", 1, 2)]},
    {
        "name": "address",
        "parts": [
            ("cls", "d", 1, 3),
            ("lit", "."),
            ("cls", "d", 1, 3),
            ("lit", "."),
            ("cls", "d", 1, 3),
            ("lit", "."),
            ("cls", "d", 1, 3),
        ],
    },
    {"name": "filename", "parts": [("cls", "l", 2, 8), ("lit", "."), ("cls", "l", 2, 3)]},
    {
        "name": "snake",
        "parts": [("cls", "l", 2, 5), ("lit", "_"), ("cls", "l", 2, 5), ("lit", "_"), ("cls", "l", 2, 5)],
    },
    {
        "name": "triple",
        "parts": [("cls", "d", 1, 3), ("lit", ","), ("cls", "d", 1, 3), ("lit", ","), ("cls", "d", 1, 3)],
    },
    {"name": "span", "parts": [("cls", "d", 1, 3), ("alt", "-:"), ("cls", "d", 1, 3)]},
    {"name": "bracketed", "parts": [("lit", "("), ("cls", "d", 2, 4), ("lit", ")")]},
    {"name": "name_tag", "parts": [("cls", "u", 1, 1), ("cls", "l", 2, 8), ("lit", " "), ("cls", "d", 2, 2)]},
    {
        "name": "serial",
        "parts": [("cls", "u", 2, 2), ("lit", "-"), ("cls", "d", 2, 2), ("lit", "-"), ("cls", "u", 2, 2)],
    },
    {"name": "order", "parts": [("lit", "ORD-"), ("cls", "d", 5, 5)]},
    {"name": "temperature", "parts": [("alt", "+-"), ("cls", "d", 1, 2), ("lit", "C")]},
    {"name": "path", "parts": [("lit", "/"), ("cls", "l", 2, 6), ("lit", "/"), ("cls", "l", 2, 6)]},
    {"name": "ticket", "parts": [("cls", "u", 3, 4), ("alt", "-_"), ("cls", "d", 1, 5)]},
]
