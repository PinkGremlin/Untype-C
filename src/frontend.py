import ast
import tokenize
from dataclasses import dataclass
from pathlib import Path


OPS = {ast.Add: "add", ast.Sub: "sub", ast.Mult: "mul"}


@dataclass(frozen=True)
class BinaryFunction:
    module: str
    name: str
    params: tuple[str, str]
    op: str

    def dump(self) -> str:
        a, b = self.params
        return f"{self.name}({a}, {b}):\n    %0 = {self.op} {a}, {b}\n    return %0"


def parse_module(path: Path) -> ast.Module:
    with tokenize.open(path) as src:
        tree = ast.parse(src.read(), str(path))
    compile(tree, str(path), "exec", dont_inherit=True)
    return tree


def parse(path: Path) -> BinaryFunction:
    tree = parse_module(path)
    if len(tree.body) != 1 or not isinstance(tree.body[0], ast.FunctionDef):
        raise ValueError("expected one function")
    return lower(tree.body[0], path.stem)


def lower(f: ast.FunctionDef, module: str) -> BinaryFunction:
    args = f.args
    extra = args.posonlyargs or args.kwonlyargs or args.defaults
    extra = extra or args.vararg or args.kwarg or getattr(f, "type_params", ())
    params = tuple(p.arg for p in args.args)
    if extra or len(params) != 2 or len(set(params)) != 2 or f.decorator_list:
        raise ValueError("expected two plain parameters")
    if f.returns or any(p.annotation for p in args.args):
        raise ValueError("annotations are not supported yet")

    if len(f.body) != 1 or not isinstance(f.body[0], ast.Return):
        raise ValueError("expected one return")
    match f.body[0].value:
        case ast.BinOp(ast.Name(id=left), operator, ast.Name(id=right)):
            op = OPS.get(type(operator))
            if op is None or (left, right) != params:
                raise ValueError("expected a + b, a - b, or a * b")
        case _:
            raise ValueError("expected a binary expression")

    if not module.isidentifier() or not all(s.isascii() for s in (module, f.name, *params)):
        raise ValueError("expected ASCII Python identifiers")
    return BinaryFunction(module, f.name, params, op)
