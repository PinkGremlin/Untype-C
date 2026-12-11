import ast

from ..common import Unsupported, c_name
from .integers import INT
from .values import BOOL, TEXT, ScalarLowering


RESERVED = {"print", "range", "__name__", "__builtins__"}


class FunctionLowering(ScalarLowering):
	def __init__(self, program):
		super().__init__()
		self.program = program
		self.results = set()
		self.call_depth = "0"

	def statement(self, stmt):
		if isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Call):
			self.value(stmt.value)
			return False
		return super().statement(stmt)

	def return_value(self, stmt):
		if stmt.value is None:
			self.finish(stmt, "false", None)
		else:
			self.finish(stmt, *self.value(stmt.value))

	def finish(self, node, value, kind):
		self.results.add(kind)
		if len(self.results) > 1:
			raise Unsupported(node, "return paths have different types")
		# String returns retain the value before local references are released.
		if kind == TEXT:
			self.emit(f"untype_text_set(out, {value});")
		elif kind is not None:
			self.emit(f"*out = {value};")
		self.emit("return true;")

	def function(self, fn, label, params, kinds):
		self.call_depth = "untype_depth + 1"
		self.emit("if (!untype_check_depth(untype_depth)) return false;")
		self.types.update(zip(params, kinds))
		body = self.function_scope(fn, params)
		sig = ["unsigned untype_depth"]
		for param in params:
			name = c_name(param)
			kind = self.local_type(param)
			# String parameters keep their own reference for the function scope.
			if kind == TEXT:
				arg = f"arg_{name}"
				self.emit(f"{TEXT} {name} UNTYPE_OWNED = untype_text_keep({arg});")
				name = arg
			sig.append(f"{kind} {name}")
		if not self.block(body):
			self.finish(fn, "false", None)
		kind = next(iter(self.results))
		if kind is not None:
			sig.append(f"{kind} *out")
		head = f"static bool {label}({', '.join(sig)})"
		return head, self.body(head), kind

	def call(self, node):
		if not isinstance(node.func, ast.Name):
			raise Unsupported(node, "expected a named function")
		name = node.func.id
		# Built-in len() and str() for the supported scalar kinds.
		if name in ("len", "str") and name not in self.shadowed and name not in self.program.module_names:
			if name == "str" and not node.args and not node.keywords:
				return self.join_text([])
			if len(node.args) != 1 or node.keywords:
				raise Unsupported(node, f"{name} needs one positional argument")
			value, kind = self.value(node.args[0])
			if name == "len":
				if kind != TEXT:
					raise Unsupported(node, "len needs a string")
				return f"untype_text_length({value})", INT
			shown = self.display(value, kind)
			return self.join_text([shown]) if kind == INT else (shown, TEXT)
		if name in self.shadowed or name not in self.program.funcs:
			raise Unsupported(node, f"{name}: not a known script function")
		fn, params = self.program.funcs[name]
		if len(node.args) > len(params):
			raise Unsupported(node, f"{name}: too many arguments")
		args = {p: self.value(arg) for p, arg in zip(params, node.args)}
		keywords = params[len(fn.args.posonlyargs):]
		for kw in node.keywords:
			if kw.arg not in keywords or kw.arg in args:
				raise Unsupported(kw, f"{name}: invalid keyword argument")
			args[kw.arg] = self.value(kw.value)
		defaults = fn.args.defaults
		for p, default in zip(params[len(params) - len(defaults):], defaults):
			if p not in args:
				args[p] = self.value(default)
		if len(args) != len(params):
			raise Unsupported(node, f"{name}: missing argument")
		values = [self.call_depth] + [args[p][0] for p in params]
		kinds = tuple(args[p][1] for p in params)
		label, kind = self.program.specialize(name, kinds, node)
		out = "false"
		if kind is not None:
			out = self.temp(kind)
			values.append("&" + out)
		self.emit(f"if (!{label}({', '.join(values)})) return false;")
		return out, kind



UNKNOWN = object()


class NeedResult(Exception):
	def __init__(self, name):
		self.name = name


class Program:
	def __init__(self, module_names):
		self.module_names = module_names
		self.funcs = {}
		self.variants = {}
		self.active = {}
		self.code = []
		self.prototypes = []
		self.serial = 0
		self.trials = 0

	def define(self, fn, shadowed):
		if fn.name in RESERVED or fn.name in self.funcs or fn.name in shadowed:
			raise Unsupported(fn, f"{fn.name}: redefined script name")
		args = fn.args
		params = args.posonlyargs + args.args
		if fn.decorator_list or args.vararg or args.kwarg or args.kwonlyargs:
			raise Unsupported(fn, "expected plain parameters without decorators")
		if fn.returns or any(p.annotation for p in params) or getattr(fn, "type_params", ()):
			raise Unsupported(fn, "annotations in standalone functions")
		for default in args.defaults:
			if not isinstance(default, ast.Constant):
				raise Unsupported(default, "expected a literal default")
		self.funcs[fn.name] = fn, [p.arg for p in params]

	def specialize(self, name, kinds, site):
		key = name, kinds
		if key in self.variants:
			return self.variants[key]
		if name in self.active:
			args, label, guess = self.active[name]
			if args != kinds:
				raise Unsupported(site, f"{name}: recursive argument types changed")
			if guess is UNKNOWN:
				raise NeedResult(name)
			return label, guess
		if len(self.active) >= 48 or self.serial >= 256:
			raise Unsupported(site, "script specialization limit reached")

		fn, params = self.funcs[name]
		label = f"untype_{c_name(name)}_{self.serial}"
		self.serial += 1
		serial, variants, count = self.serial, self.variants.copy(), len(self.code)
		failure = None
		try:
			for guess in (UNKNOWN, INT, BOOL, TEXT, None):
				if guess is not UNKNOWN:
					self.trials += 1
					if self.trials > 64:
						raise Unsupported(site, "recursive type inference limit reached")
					# Discard callees compiled with the previous return type.
					self.serial = serial
					self.variants = variants.copy()
					del self.code[count:]
					del self.prototypes[count:]
				self.active[name] = kinds, label, guess
				try:
					head, code, kind = FunctionLowering(self).function(fn, label, params, kinds)
				except NeedResult as exc:
					if exc.name != name:
						raise
					continue
				except Unsupported as exc:
					if guess is UNKNOWN:
						raise
					failure = failure or exc
					continue
				if guess is UNKNOWN or kind == guess:
					self.prototypes.append(head + ";")
					self.code.append(code)
					self.variants[key] = label, kind
					return label, kind
		finally:
			del self.active[name]

		where = failure.node if failure else site
		detail = f": {failure}" if failure else ""
		raise Unsupported(where, f"{name}: could not infer recursive return type{detail}")
