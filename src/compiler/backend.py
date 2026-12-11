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
	size_t refs;
	char data[];
} untype_text_buffer;

typedef struct {
	const char *data;
	size_t len;
	untype_text_buffer *owner;
} untype_text;

static inline untype_text untype_text_keep(untype_text value)
{
	if (value.owner) ++value.owner->refs;
	return value;
}

static inline void untype_text_drop(untype_text *value)
{
	if (value->owner && --value->owner->refs == 0) free(value->owner);
}

/* GCC and Clang release owned slot references on every exit from scope. */
#define UNTYPE_OWNED __attribute__((cleanup(untype_text_drop)))

static inline void untype_text_set(untype_text *out, untype_text value)
{
	value = untype_text_keep(value);
	untype_text_drop(out);
	*out = value;
}

static inline untype_text_buffer *untype_text_new(size_t len)
{
	if (len >= INT64_MAX || len > SIZE_MAX - sizeof(untype_text_buffer)) return NULL;
	untype_text_buffer *buffer = malloc(sizeof(*buffer) + len);
	if (buffer) buffer->refs = 1;
	return buffer;
}

static inline void untype_text_take(untype_text *out, untype_text_buffer *buffer, size_t len)
{
	untype_text_drop(out);
	*out = (untype_text){buffer->data, len, buffer};
}

static inline bool untype_text_join(const untype_text *parts, size_t count, untype_text *out)
{
	size_t len = 0;
	for (size_t i = 0; i < count; ++i) {
		if (parts[i].len > SIZE_MAX - len) return false;
		len += parts[i].len;
	}
	if (!len) {
		untype_text_set(out, (untype_text){"", 0, NULL});
		return true;
	}
	untype_text_buffer *buffer = untype_text_new(len);
	if (!buffer) return false;
	char *dest = buffer->data;
	for (size_t i = 0; i < count; ++i) {
		memcpy(dest, parts[i].data, parts[i].len);
		dest += parts[i].len;
	}
	untype_text_take(out, buffer, len);
	return true;
}

enum { UNTYPE_NUMBER_CAP = 21 };

static inline bool untype_text_number(int64_t value, char *buffer, untype_text *out)
{
	int size = snprintf(buffer, UNTYPE_NUMBER_CAP, "%" PRId64, value);
	if (size < 0 || size >= UNTYPE_NUMBER_CAP) return false;
	untype_text_set(out, (untype_text){buffer, (size_t)size, NULL});
	return true;
}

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
	if (stop <= start) return (untype_text){"", 0, NULL};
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
	untype_text_set(out, untype_text_span(value, index, index + 1));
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
	"#include <stdbool.h>\n#include <inttypes.h>\n#include <stdio.h>\n#include <stdlib.h>\n#include <string.h>",
	DEPTH_SUPPORT,
	TEXT_SUPPORT,
])
