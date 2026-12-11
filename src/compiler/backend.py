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
}

/* Text views start and end on UTF-8 code point boundaries. */
static inline bool untype_text_start(char byte)
{
	return ((unsigned char)byte & 0xc0) != 0x80;
}

static inline int64_t untype_text_length(untype_text value)
{
	int64_t length = 0;
	for (size_t i = 0; i < value.len; ++i)
		length += untype_text_start(value.data[i]);
	return length;
}

static inline size_t untype_text_offset(untype_text value, int64_t index)
{
	size_t i = 0;
	while (index-- > 0) {
		do { ++i; } while (i < value.len && !untype_text_start(value.data[i]));
	}
	return i;
}

static inline untype_text untype_text_span(untype_text value, int64_t start, int64_t stop)
{
	if (stop <= start) return (untype_text){"", 0};
	size_t first = untype_text_offset(value, start);
	value.data += first;
	value.len -= first;
	value.len = untype_text_offset(value, stop - start);
	return value;
}

static inline bool untype_text_index(untype_text value, int64_t index, untype_text *out)
{
	int64_t length = untype_text_length(value);
	if (index < 0) index += length;
	if (index < 0 || index >= length) {
		fputs("IndexError: string index out of range\\n", stderr);
		return false;
	}
	*out = untype_text_span(value, index, index + 1);
	return true;
}

static inline int64_t untype_text_bound(int64_t index, int64_t length)
{
	if (index < 0) index += length;
	if (index < 0) return 0;
	return index > length ? length : index;
}

static inline untype_text untype_text_slice(untype_text value, int64_t start, int64_t stop)
{
	int64_t length = untype_text_length(value);
	return untype_text_span(value, untype_text_bound(start, length), untype_text_bound(stop, length));
}

static inline bool untype_text_contains(untype_text value, untype_text needle)
{
	if (!needle.len) return true;
	if (needle.len > value.len) return false;
	for (size_t i = 0; i <= value.len - needle.len; ++i)
		if (memcmp(value.data + i, needle.data, needle.len) == 0) return true;
	return false;
}

static inline int untype_text_order(untype_text a, untype_text b)
{
	/* UTF-8 byte order preserves code point order for valid text. */
	size_t common = a.len < b.len ? a.len : b.len;
	int order = memcmp(a.data, b.data, common);
	return order ? order : (a.len > b.len) - (a.len < b.len);
}
"""

HEADER = "\n\n".join([
	"#include <stdbool.h>\n#include <inttypes.h>\n#include <stdio.h>\n#include <string.h>",
	DEPTH_SUPPORT,
	TEXT_SUPPORT,
])
