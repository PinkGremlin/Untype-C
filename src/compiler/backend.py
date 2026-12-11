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

static inline size_t untype_text_find_bytes(untype_text value, untype_text needle, bool reverse)
{
	if (!needle.len) return reverse ? value.len : 0;
	if (needle.len > value.len) return SIZE_MAX;
	size_t last = value.len - needle.len;
	for (size_t i = 0; i <= last; ++i) {
		size_t at = reverse ? last - i : i;
		if (memcmp(value.data + at, needle.data, needle.len) == 0) return at;
	}
	return SIZE_MAX;
}

static inline bool untype_text_contains(untype_text value, untype_text needle)
{
	return untype_text_find_bytes(value, needle, false) != SIZE_MAX;
}

/* Unlike slicing, an original start beyond the end can't match even "". */
static inline bool untype_text_window(untype_text *value, int64_t *start, int64_t stop)
{
	int64_t length = untype_text_length(*value);
	if (*start > length) return false;
	*start = untype_text_bound(*start, length);
	stop = untype_text_bound(stop, length);
	if (stop < *start) return false;
	*value = untype_text_span(*value, *start, stop);
	return true;
}

static inline bool untype_text_has_affix(untype_text value, untype_text affix, bool suffix)
{
	if (affix.len > value.len) return false;
	size_t at = suffix ? value.len - affix.len : 0;
	return memcmp(value.data + at, affix.data, affix.len) == 0;
}

static inline bool untype_text_affix(untype_text value, untype_text affix, int64_t start,
		int64_t stop, bool suffix)
{
	return untype_text_window(&value, &start, stop) && untype_text_has_affix(value, affix, suffix);
}

static inline untype_text untype_text_remove_affix(untype_text value, untype_text affix, bool suffix)
{
	if (untype_text_has_affix(value, affix, suffix)) {
		if (!suffix) value.data += affix.len;
		value.len -= affix.len;
	}
	return value;
}

static inline int64_t untype_text_find(untype_text value, untype_text needle, int64_t start,
		int64_t stop, bool reverse)
{
	if (!untype_text_window(&value, &start, stop)) return -1;
	size_t at = untype_text_find_bytes(value, needle, reverse);
	if (at == SIZE_MAX) return -1;
	value.len = at;
	return start + untype_text_length(value);
}

static inline bool untype_text_find_required(untype_text value, untype_text needle, int64_t start,
		int64_t stop, bool reverse, int64_t *out)
{
	int64_t at = untype_text_find(value, needle, start, stop, reverse);
	if (at < 0) {
		fputs("ValueError: substring not found\\n", stderr);
		return false;
	}
	*out = at;
	return true;
}

static inline int64_t untype_text_count(untype_text value, untype_text needle, int64_t start,
		int64_t stop)
{
	if (!untype_text_window(&value, &start, stop)) return 0;
	if (!needle.len) return untype_text_length(value) + 1;
	int64_t count = 0;
	size_t at;
	while ((at = untype_text_find_bytes(value, needle, false)) != SIZE_MAX) {
		value.data += at + needle.len;
		value.len -= at + needle.len;
		++count;
	}
	return count;
}

static inline bool untype_text_replace(untype_text value, untype_text old, untype_text replacement,
		int64_t limit, untype_text *out)
{
	int64_t matches = limit == 0 ? 0 : untype_text_count(value, old, 0, INT64_MAX);
	if (limit >= 0 && matches > limit) matches = limit;
	if (!matches) {
		untype_text_set(out, value);
		return true;
	}
	size_t n = (size_t)matches;
	size_t len = value.len - n * old.len;
	if (replacement.len > (SIZE_MAX - len) / n) return false;
	len += n * replacement.len;
	if (!len) {
		untype_text_set(out, (untype_text){"", 0, NULL});
		return true;
	}
	untype_text_buffer *buffer = untype_text_new(len);
	if (!buffer) return false;
	char *dest = buffer->data;
	for (size_t i = 0; i < n; ++i) {
		/* An empty needle matches before each code point and at the end. */
		size_t prefix = old.len ? untype_text_find_bytes(value, old, false)
			: (i == 0 ? 0 : untype_text_offset(value, 1));
		memcpy(dest, value.data, prefix);
		dest += prefix;
		memcpy(dest, replacement.data, replacement.len);
		dest += replacement.len;
		value.data += prefix + old.len;
		value.len -= prefix + old.len;
	}
	memcpy(dest, value.data, value.len);
	untype_text_take(out, buffer, len);
	return true;
}

static inline uint32_t untype_text_codepoint(untype_text point)
{
	const unsigned char *bytes = (const unsigned char *)point.data;
	if (point.len == 1) return bytes[0];
	uint32_t code = bytes[0] & (0x7f >> point.len);
	for (size_t i = 1; i < point.len; ++i) code = (code << 6) | (bytes[i] & 0x3f);
	return code;
}

static inline bool untype_text_space(untype_text point)
{
	uint32_t code = untype_text_codepoint(point);
	return (code >= 0x09 && code <= 0x0d) || (code >= 0x1c && code <= 0x20)
		|| code == 0x85 || code == 0xa0 || code == 0x1680
		|| (code >= 0x2000 && code <= 0x200a) || code == 0x2028 || code == 0x2029
		|| code == 0x202f || code == 0x205f || code == 0x3000;
}

static inline bool untype_text_in_set(untype_text chars, untype_text point)
{
	return chars.data ? untype_text_contains(chars, point) : untype_text_space(point);
}

enum { UNTYPE_LEFT = 1, UNTYPE_RIGHT = 2 };

static inline untype_text untype_text_strip(untype_text value, untype_text chars, unsigned side)
{
	if (side & UNTYPE_LEFT) {
		while (value.len) {
			size_t width = untype_text_offset(value, 1);
			if (!untype_text_in_set(chars, (untype_text){value.data, width, value.owner})) break;
			value.data += width;
			value.len -= width;
		}
	}
	if (side & UNTYPE_RIGHT) {
		while (value.len) {
			size_t at = value.len - 1;
			while (!untype_text_start(value.data[at])) --at;
			untype_text point = {value.data + at, value.len - at, value.owner};
			if (!untype_text_in_set(chars, point)) break;
			value.len = at;
		}
	}
	return value;
}

static inline bool untype_text_isspace(untype_text value)
{
	return value.len && !untype_text_strip(value, (untype_text){0}, UNTYPE_LEFT).len;
}

static inline bool untype_text_isascii(untype_text value)
{
	for (size_t i = 0; i < value.len; ++i)
		if ((unsigned char)value.data[i] >= 0x80) return false;
	return true;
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


BIGINT_SUPPORT = """\
#include <gmp.h>

typedef struct {
	mpz_t value;
} untype_int;

static inline untype_int untype_int_new(void)
{
	untype_int out;
	mpz_init(out.value);
	return out;
}

static inline void untype_int_drop(untype_int *value)
{
	mpz_clear(value->value);
}

#define UNTYPE_INT_OWNED __attribute__((cleanup(untype_int_drop)))

static inline bool untype_int_to_i64(const untype_int *value, int64_t *out)
{
	int sign = mpz_sgn(value->value);
	if (!sign) {
		*out = 0;
		return true;
	}
	if (mpz_sizeinbase(value->value, 2) > 64) return false;
	uint64_t magnitude = 0;
	size_t count = 0;
	mpz_export(&magnitude, &count, 1, sizeof magnitude, 0, 0, value->value);
	if (sign > 0) {
		if (magnitude > INT64_MAX) return false;
		*out = (int64_t)magnitude;
	} else {
		if (magnitude > (UINT64_C(1) << 63)) return false;
		*out = magnitude == (UINT64_C(1) << 63) ? INT64_MIN : -(int64_t)magnitude;
	}
	return true;
}


static inline int64_t untype_int_clamp_i64(const untype_int *value)
{
	int64_t out;
	if (untype_int_to_i64(value, &out)) return out;
	return mpz_sgn(value->value) < 0 ? INT64_MIN : INT64_MAX;
}


static inline void untype_int_from_i64(untype_int *out, int64_t value)
{
	uint64_t magnitude = value < 0 ? UINT64_C(0) - (uint64_t)value : (uint64_t)value;
	mpz_import(out->value, 1, 1, sizeof magnitude, 0, 0, &magnitude);
	if (value < 0) mpz_neg(out->value, out->value);
}


static inline bool untype_int_literal(untype_int *out, const char *digits)
{
	return mpz_set_str(out->value, digits, 10) == 0;
}

static inline void untype_int_set(untype_int *out, const untype_int *value)
{
	mpz_set(out->value, value->value);
}

static inline void untype_int_add(untype_int *out, const untype_int *a, const untype_int *b)
{
	mpz_add(out->value, a->value, b->value);
}

static inline void untype_int_sub(untype_int *out, const untype_int *a, const untype_int *b)
{
	mpz_sub(out->value, a->value, b->value);
}

static inline void untype_int_mul(untype_int *out, const untype_int *a, const untype_int *b)
{
	mpz_mul(out->value, a->value, b->value);
}

static inline bool untype_int_div(untype_int *out, const untype_int *a, const untype_int *b)
{
	if (!mpz_sgn(b->value)) return false;
	mpz_fdiv_q(out->value, a->value, b->value);
	return true;
}

static inline bool untype_int_mod(untype_int *out, const untype_int *a, const untype_int *b)
{
	if (!mpz_sgn(b->value)) return false;
	mpz_fdiv_r(out->value, a->value, b->value);
	return true;
}
static inline bool untype_int_text(const untype_int *value, untype_text *out)
{
	size_t digits = mpz_sizeinbase(value->value, 10);
	if (digits > SIZE_MAX - 2) return false;
	untype_text_buffer *buffer = untype_text_new(digits + 2);
	if (!buffer) return false;
	mpz_get_str(buffer->data, 10, value->value);
	untype_text_take(out, buffer, strlen(buffer->data));
	return true;
}


"""

HEADER = "\n\n".join((HEADER, BIGINT_SUPPORT))