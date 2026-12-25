"""The generated Studio files: two header lines, code, nothing else."""
import ast
import importlib.util
import os
import unittest

from _bootstrap import ROOT

_spec = importlib.util.spec_from_file_location("make_deploy", os.path.join(ROOT, "tools", "make_deploy.py"))
make = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(make)


def read(name):
    with open(os.path.join(ROOT, name), encoding="utf-8") as fh:
        return fh.read()


def constants(name):
    cls = next(n for n in ast.parse(read(name)).body if isinstance(n, ast.ClassDef) and n.name.startswith("LeashBond"))
    return cls.name, {s.targets[0].id: ast.dump(s.value) for s in cls.body if isinstance(s, ast.Assign)}


class DeployFiles(unittest.TestCase):
    def test_header_then_code(self):
        for name in make.TARGETS:
            text = read(name)
            self.assertTrue(text.startswith(make.HEADER))
            self.assertEqual(text.split("\n")[2], "from genlayer import *")
            self.assertEqual(len(make.comments_in(text)), 2)
            self.assertEqual(list(make.docstring_nodes(ast.parse(text))), [])

    def test_files_are_current(self):
        for name, testnet in make.TARGETS.items():
            self.assertEqual(ast.dump(ast.parse(read(name))), ast.dump(ast.parse(make.build(testnet))))

    def test_prompt_survived_stripping(self):
        for name in make.TARGETS:
            self.assertIn("You check whether one payment made by an AI agent", read(name))

    def test_testnet_differs_only_in_name_and_windows(self):
        a_name, a = constants("contract_deploy.py")
        b_name, b = constants("contract_testnet_deploy.py")
        self.assertEqual((a_name, b_name), ("LeashBond", "LeashBondTestnet"))
        self.assertEqual({k for k in a if a[k] != b[k]}, set(make.TESTNET))

    def test_testnet_windows_fit_a_phone_session(self):
        t = make.TESTNET
        self.assertLessEqual(t["RESPONSE_WINDOW"], 300)
        self.assertGreater(t["UNBONDING"], t["REPORT_WINDOW"] + t["RESPONSE_WINDOW"] + 2 * t["JUDGE_TIMEOUT"] + t["APPEAL_WINDOW"])

    def test_every_public_method_is_documented_in_the_source(self):
        cls = next(n for n in ast.parse(read("contract.py")).body if isinstance(n, ast.ClassDef) and n.name == "LeashBond")
        for fn in cls.body:
            if isinstance(fn, ast.FunctionDef) and fn.decorator_list:
                self.assertTrue(ast.get_docstring(fn), fn.name)


if __name__ == "__main__":
    unittest.main()
