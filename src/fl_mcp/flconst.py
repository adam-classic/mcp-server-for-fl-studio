"""Liest die Zahlenkonstanten aus FLs midi.py, ohne den Code auszufuehren."""

import ast
import operator
import sys

from fl_mcp import pfade

FL_MIDI_PY = (r"C:\Program Files\Image-Line\FL Studio 2026\Shared\Python\Lib\midi.py" if sys.platform == "win32"
              else str(pfade.fl_app() / "Contents" / "Resources" / "FL" / "Shared" / "Python" / "Lib" / "midi.py"))

_BINOPS = {ast.Add: operator.add, ast.Sub: operator.sub,
           ast.BitOr: operator.or_, ast.LShift: operator.lshift,
           ast.Mult: operator.mul, ast.RShift: operator.rshift}


def _eval(node: ast.AST, env: dict[str, int]) -> int:
    if isinstance(node, ast.Constant) and type(node.value) is int:
        return node.value
    if isinstance(node, ast.Name):
        return env[node.id]
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        return -_eval(node.operand, env)
    if isinstance(node, ast.BinOp) and type(node.op) in _BINOPS:
        return _BINOPS[type(node.op)](_eval(node.left, env), _eval(node.right, env))
    raise ValueError("nicht unterstuetzt")


def load(path: str = FL_MIDI_PY) -> dict[str, int]:
    """Top-Level `NAME = ausdruck` mit Ganzzahlen, bekannten Namen, + - * | << >> und Klammern."""
    with open(path, encoding="utf-8") as f:
        tree = ast.parse(f.read())
    env: dict[str, int] = {}
    for node in tree.body:
        if (isinstance(node, ast.Assign) and len(node.targets) == 1
                and isinstance(node.targets[0], ast.Name)):
            try:
                env[node.targets[0].id] = _eval(node.value, env)
            except (ValueError, KeyError, TypeError, OverflowError):
                continue
    return env
