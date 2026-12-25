"""Builds the Studio-ready files from contract.py.

GenLayer Studio can fail its schema check on heavily commented files, so the
deployable copies hold two header lines and code, nothing else.

Docstrings are found with `ast` and comments with `tokenize`, never with
regular expressions, so a string that is a value (a prompt, for example) can
not be mistaken for a docstring. The result is parsed again and compared with
the source tree before it is written.

    python3 tools/make_deploy.py            write both files
    python3 tools/make_deploy.py --check    exit 1 if either file is stale

contract_deploy.py          class LeashBond, production windows
contract_testnet_deploy.py  class LeashBondTestnet, windows of minutes
"""
import ast
import io
import os
import sys
import tokenize

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HEADER = (
    "# v0.2.16\n"
    '# { "Depends": "py-genlayer:1jb45aa8ynh2a9c9xn3b7qqh8sm5q93hwfp7jqmwsfhh8jpz09h6" }\n'
)
CLASS = "LeashBond"
TESTNET = {
    "BIND_WINDOW": 2 * 3600,
    "VERSION_DELAY": 60,
    "PROPOSAL_TTL": 3600,
    "REPORT_WINDOW": 45 * 60,
    "RESPONSE_WINDOW": 3 * 60,
    "JUDGE_TIMEOUT": 10 * 60,
    "APPEAL_WINDOW": 5 * 60,
    "EXIT_NOTICE": 2 * 60,
    "RETRY_WINDOW": 10 * 60,
    "UNBONDING": 75 * 60,
}
SCOPES = (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)


def docstring_nodes(tree):
    for node in ast.walk(tree):
        if isinstance(node, SCOPES) and node.body:
            first = node.body[0]
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str):
                yield node, first


def without_docstrings(tree):
    for node, first in list(docstring_nodes(tree)):
        node.body = node.body[1:] or [ast.Pass()]
    return tree


def retime(tree):
    """Renames the class and swaps the window constants. Every constant in
    TESTNET must exist exactly once, so a rename in the source cannot leave a
    long window behind unnoticed."""
    found = set()
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and node.name == CLASS:
            node.name = CLASS + "Testnet"
            for stmt in node.body:
                if isinstance(stmt, ast.Assign) and isinstance(stmt.targets[0], ast.Name) and stmt.targets[0].id in TESTNET:
                    name = stmt.targets[0].id
                    if name in found:
                        raise SystemExit("constant defined twice: " + name)
                    found.add(name)
                    stmt.value = ast.Constant(TESTNET[name])
    if found != set(TESTNET):
        raise SystemExit("window constants not found: " + ", ".join(sorted(set(TESTNET) - found)))
    return tree


def comments_in(text):
    return [t for t in tokenize.generate_tokens(io.StringIO(text).readline) if t.type == tokenize.COMMENT]


def build(testnet=False):
    with open(os.path.join(ROOT, "contract.py"), encoding="utf-8") as fh:
        source = fh.read()
    tree = without_docstrings(ast.parse(source))
    if testnet:
        tree = retime(tree)
    code = ast.unparse(tree)
    text = HEADER + code + "\n"
    if ast.dump(ast.parse(text)) != ast.dump(ast.parse(code)):
        raise SystemExit("header changed the code")
    if len(comments_in(text)) != 2 or list(docstring_nodes(ast.parse(text))):
        raise SystemExit("a comment or docstring survived")
    return text


TARGETS = {"contract_deploy.py": False, "contract_testnet_deploy.py": True}


def main():
    check = "--check" in sys.argv[1:]
    stale = []
    for name, testnet in TARGETS.items():
        path = os.path.join(ROOT, name)
        text = build(testnet)
        if check:
            current = open(path, encoding="utf-8").read() if os.path.exists(path) else ""
            if ast.dump(ast.parse(current)) != ast.dump(ast.parse(text)) or not current.startswith(HEADER) \
                    or len(comments_in(current)) != 2:
                stale.append(name)
        else:
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(text)
            print("wrote " + name + " (" + str(len(text)) + " bytes)")
    if stale:
        raise SystemExit("out of date: " + ", ".join(stale))
    if check:
        print("deploy files are current")


if __name__ == "__main__":
    main()
