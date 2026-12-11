"""C runtime pieces used by generated programs."""

DEPTH_SUPPORT = """\
static inline bool untype_check_depth(unsigned depth)
{
	if (depth < 256) return true;
	fputs("untype: recursion depth limit exceeded\\n", stderr);
	return false;
}"""

TEXT_SUPPORT = """\
typedef struct {
	const char *data;
	size_t len;
} untype_text;

static inline bool untype_write(untype_text value)
{
	return fwrite(value.data, 1, value.len, stdout) == value.len;
}

static inline bool untype_equal(untype_text a, untype_text b)
{
	return a.len == b.len && memcmp(a.data, b.data, a.len) == 0;
}"""

HEADER = "\n\n".join([
	"#include <stdbool.h>\n#include <inttypes.h>\n#include <stdio.h>\n#include <string.h>",
	DEPTH_SUPPORT,
	TEXT_SUPPORT,
])
