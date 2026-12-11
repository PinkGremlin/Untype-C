import ast


class Unsupported(ValueError):
	def __init__(self, node, reason):
		self.node = node
		super().__init__(reason)


def c_name(name):
	if name.isascii():
		return "v_" + name
	return "u_" + name.encode().hex()


def assigned_names(node):
	return {n.id for n in ast.walk(node) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)}


def without_docstring(node):
	return node.body[1:] if ast.get_docstring(node, clean=False) is not None else node.body
