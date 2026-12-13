"""Regression tests for evidence URL validation (steward request, Dec 2026).

Run: python3 test_url_validation.py
Extracts the validation methods via AST so no GenLayer runtime is needed.
"""
import ast
import pathlib
import sys

SRC = pathlib.Path(__file__).parent / "grant_milestone_verifier.py"


def load():
    tree = ast.parse(SRC.read_text())
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and node.name == "GrantMilestoneVerifier":
            funcs = [n for n in node.body if isinstance(n, ast.FunctionDef)
                     and n.name in {"_evidence_host", "_is_allowed_evidence_url"}]
            ns = {}
            exec(compile(ast.Module(body=funcs, type_ignores=[]), str(SRC), "exec"), ns)
            return ns
    raise AssertionError("contract class not found")


class Dummy:
    pass


m = load()
d = Dummy()
d._evidence_host = lambda url: m["_evidence_host"](d, url)
check = lambda url: m["_is_allowed_evidence_url"](d, url, ["github.com"])

CASES = [
    # Allowed host in user information must not authorize a different host.
    ("https://github.com:443@attacker.example/report", False),
    ("https://github.com@attacker.example/report", False),
    ("https://user:github.com@attacker.example/report", False),
    ("https://attacker.example#@github.com/report", False),
    ("https://github.com.attacker.example/report", False),
    ("https://notgithub.com/report", False),
    ("http://github.com/report", False),
    # Legitimate evidence URLs still pass.
    ("https://github.com/Yanasari/grant-milestone-verifier", True),
    ("https://api.github.com/repos/x", True),
    ("https://github.com:443/Yanasari/x", True),
    ("https://GITHUB.COM/Yanasari/x", True),
]

failures = [(u, check(u), e) for u, e in CASES if check(u) != e]
for url, expected in CASES:
    print(f"{'ok ' if check(url) == expected else 'FAIL'} {url} -> {check(url)}")
print(f"{len(CASES) - len(failures)}/{len(CASES)} passed")
sys.exit(1 if failures else 0)
