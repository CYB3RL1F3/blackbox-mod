/*
 * Level 2: text (2.13, script_machine.h): letters of 8 bits. A text the script writes is an atom, its letters in the
 * program; one of the reader's words has them here; one made while it runs is a block. Bank 2, leaf code.
 */
#include "scripts/script_machine.h"

/* ---- letters ---- */
static const struct {
    char none[1];
#define SC_LETTERS(text, name) char letters_##name[sizeof #text];
    KNOWN_WORDS(SC_LETTERS)
#undef SC_LETTERS
    char end;
} word_letters = {"",

#define SC_LETTERS(text, name) #text,
    KNOWN_WORDS(SC_LETTERS)
#undef SC_LETTERS
        0};

#define WORDS_END (sizeof word_letters - 1u)
static const uint16_t word_starts[] = {0,
#define SC_START(text, name) __builtin_offsetof(__typeof__(word_letters), letters_##name),
    KNOWN_WORDS(SC_START)
#undef SC_START
        WORDS_END};

/* The first one is no word: none is number 0. */
const char *known_word_list(void)
{
    return (const char *)&word_letters + sizeof word_letters.none;
}

/* Where a text's letters are, and how many: in the program or in the instance. */
struct text letters_of(const struct machine *machine, cell value)
{
    const struct sc_prog *const program = machine->program;
    const uint32_t number = low_of(value) & ~ATOM;
    if (tag_of(value) == TAG_TEXT) {
        const struct block *const block = block_of(machine, value);
        return (struct text){(const char *)block->slot, block->aux};
    }
    if (tag_of(value) != TAG_ATOM)
        return (struct text){"", 0};
    if (number < W_COUNT) {
        const uint32_t start = word_starts[number], next = word_starts[number + 1u];
        return (struct text){(const char *)&word_letters + start, next - start - 1u};
    }
    const struct atom_record *const atom = &ATOMS_OF(program)[number - W_COUNT];
    return (struct text){LETTERS_OF(program) + atom->at, atom->length};
}

/* Four letters as one number, wherever they are (the unit reads them so in all its memory but the disk's). */
struct four_letters {
    uint32_t bits;
} __attribute__((packed, may_alias));

/* .. read. */
static uint32_t four_at(const char *letters)
{
    return ((const struct four_letters *)(const void *)letters)->bits;
}

/* A plain loop: bank 2 has no memcpy. */
static void copy_letters(char *to, const char *from, uint32_t length)
{
    uint32_t i = 0;
    for (; i + 4u <= length; i += 4u)
        ((struct four_letters *)(void *)(to + i))->bits = four_at(from + i);
    for (; i < length; i++)
        to[i] = from[i];
}

/* How many of `length` letters are the same from the start on. It ends where the budget does. */
static uint32_t same_start(struct machine *machine, const char *one, const char *other, uint32_t length)
{
    uint32_t i = 0;
    count_quarters(machine, QUARTERS_TO_COMPARE_TEXT);
    while (i + 4u <= length && four_at(one + i) == four_at(other + i)) {
        i += 4u;
        if (i % PART_COMPARED == 0 && !take_quarters(machine, QUARTERS_A_PART_COMPARED))
            return i;
    }
    while (i < length && one[i] == other[i])
        i++;
    return i;
}

/* A text of these letters, or (0) of letters written afterwards. Its space has been reserved. */
cell new_text(struct machine *machine, const char *letters, uint32_t length)
{
    const uint32_t offset = machine->heap_free;
    struct block *const block = block_at(machine, offset);
    char *const to = (char *)block->slot;
    machine->heap_free = offset + TEXT_BYTES(length);
    block->kind_slots = BLOCK_TEXT;
    block->aux = length;
    if (letters)
        copy_letters(to, letters, length);
    return tagged(TAG_TEXT, offset);
}

/* Letter for letter. */
int is_same_letters(struct machine *machine, struct text one, struct text other)
{
    return one.length == other.length && same_start(machine, one.letters, other.letters, one.length) == one.length;
}

/* Two different atoms are two different texts: only one made while it runs has to be compared. */
int is_same_text(struct machine *machine, cell one, cell other)
{
    if (one == other)
        return 1;
    const int may_be_empty = one == EMPTY_TEXT || other == EMPTY_TEXT; /* (the script's own '' is another atom) */
    if (tag_of(one) == TAG_ATOM && tag_of(other) == TAG_ATOM && !may_be_empty)
        return 0;
    return is_same_letters(machine, letters_of(machine, one), letters_of(machine, other));
}

/* Below 0, 0, above 0: which comes first. */
int compare_text(struct machine *machine, cell one, cell other)
{
    const struct text a = letters_of(machine, one), b = letters_of(machine, other);
    const uint32_t shorter = a.length < b.length ? a.length : b.length;
    const uint32_t i = same_start(machine, a.letters, b.letters, shorter);
    if (i < shorter)
        return (int)(uint8_t)a.letters[i] - (int)(uint8_t)b.letters[i];
    return (int)a.length - (int)b.length;
}

/* A text made while it runs that the script also writes somewhere: that atom. Any other: itself. */
cell known_text(struct machine *machine, cell text)
{
    const struct sc_prog *const program = machine->program;
    const struct text letters = letters_of(machine, text);
    if (tag_of(text) != TAG_TEXT && text != EMPTY_TEXT)
        return text;
    count_quarters(machine, QUARTERS_TO_KNOW_TEXT);
    uint32_t number = ATOM_HEADS_OF(program)[text_head(letters.letters, letters.length)];
    while (number != NO_ATOM) {
        const struct atom_record *const atom = &ATOMS_OF(program)[number];
        const uint32_t name = number < program->atom_count ? W_COUNT + number : atom->at & ~ATOM_OWN;
        const cell value = tagged(TAG_ATOM, ATOM | name);
        if (atom->length == letters.length && is_same_letters(machine, letters, letters_of(machine, value)))
            return value;
        number = atom->next;
        count_quarters(machine, QUARTERS_A_LINK);
    }
    return text;
}

/* `length` letters of *from -> *to. */
int part_of_text(struct machine *machine, const cell *from, uint32_t start, uint32_t length, cell *to)
{
    if (!length) {
        *to = EMPTY_TEXT;
        return 1;
    }
    if (!reserve(machine, TEXT_BYTES(length))
        || !take_quarters(machine, QUARTERS_TO_CUT_TEXT + length / LETTERS_COPIED))
        return 0;
    const struct text text = letters_of(machine, *from);
    if (length != text.length)
        *to = new_text(machine, text.letters + start, length);
    else
        *to = *from;
    return 1;
}

/* ---- a text being written: the last block of the memory, held.text ---- */
#define LISTS_DEEP (sizeof(((struct held *)0)->lists) / sizeof(cell))
static int write_list(struct machine *machine, const cell *list, const cell *between, unsigned depth);

/* An empty text that the next ones write on: held.text. */
static int begin_text(struct machine *machine)
{
    if (!reserve(machine, TEXT_BYTES(0)))
        return 0;
    machine->held.text = new_text(machine, 0, 0);
    return 1;
}

/* `length` letters more -> where they go; 0: there is no space. */
static NEVER_INLINE char *extend_text(struct machine *machine, uint32_t length)
{
    const uint32_t before = block_of(machine, machine->held.text)->aux;
    if (length > SC_HEAP || !reserve(machine, TEXT_BYTES(before + length))) {
        stop_run(machine, SC_E_MEMORY);
        return 0;
    }
    uint32_t offset = low_of(machine->held.text);
    if (offset + TEXT_BYTES(before) != machine->heap_free) { /* the collector has moved it: to the end again */
        const cell again = new_text(machine, (const char *)block_at(machine, offset)->slot, before);
        machine->held.text = again;
        offset = low_of(again);
    }
    struct block *const block = block_at(machine, offset);
    block->aux = before + length;
    machine->heap_free = offset + TEXT_BYTES(before + length);
    return (char *)block->slot + before;
}

/* Letters of the interpreter's own at its end. */
static int write_letters(struct machine *machine, const char *letters)
{
    const uint32_t length = text_length(letters);
    char *const to = extend_text(machine, length);
    if (to)
        copy_letters(to, letters, length);
    return to != 0;
}

/* The text at a place the collector knows. */
static NEVER_INLINE int write_text(struct machine *machine, const cell *text)
{
    const uint32_t length = letters_of(machine, *text).length;
    char *const to = extend_text(machine, length);
    const char *const from = letters_of(machine, *text).letters;
    if (!to || !take_quarters(machine, length / LETTERS_COPIED))
        return 0;
    copy_letters(to, from, length);
    return 1;
}

/* An error: its name, its words. */
static NEVER_INLINE int write_error(struct machine *machine, const cell *error)
{
    cell part;
    count_quarters(machine, QUARTERS_TO_WRITE_ERROR);
    get_member(machine, *error, WORD_VALUE(W_NAME), &part);
    machine->held.lists[0] = is_text(part) ? part : WORD_VALUE(W_ERROR_);
    if (!write_text(machine, &machine->held.lists[0]))
        return 0;
    get_member(machine, *error, WORD_VALUE(W_MESSAGE), &part);
    if (!is_text(part) || !letters_of(machine, part).length)
        return 1;
    machine->held.lists[0] = part;
    return write_letters(machine, ": ") && write_text(machine, &machine->held.lists[0]);
}

/* What a value says it is, if it has no toString of its own. */
static const char *kind_text(cell value)
{
    switch (tag_of(value)) {
    case TAG_UNDEFINED: return "undefined";
    case TAG_NULL: return "null";
    case TAG_BOOLEAN: return low_of(value) ? "true" : "false";
    case TAG_FUNCTION:
    case TAG_CLOSURE:
    case TAG_BOUND:
    case TAG_NATIVE: return "function";
    case TAG_MAP: return "[object Map]";
    case TAG_SET: return "[object Set]";
    case TAG_PROMISE: return "[object Promise]";
    }
    return "[object Object]";
}

/* The value at a place the collector knows, as text; depth: how many lists it is in. */
static int write_value(struct machine *machine, const cell *value, unsigned depth)
{
    const cell comma = NO_VALUE;
    if (!take_quarters(machine, QUARTERS_A_VALUE_WRITTEN))
        return 0;
    if (is_text(*value))
        return write_text(machine, value);
    if (tag_of(*value) == TAG_LIST || tag_of(*value) == TAG_SOUND)
        return write_list(machine, value, &comma, depth);
    if (tag_of(*value) == TAG_OBJECT && is_instance(machine, *value, NATIVE_VALUE(W_ERROR_)))
        return write_error(machine, value);
    if (!is_number(*value))
        return write_letters(machine, kind_text(*value));
    machine->letters[number_to_text(machine, as_number(*value), machine->letters)] = 0;
    return write_letters(machine, machine->letters);
}

/* The items of a list with the text `between` (NO_VALUE: a comma) between them. More than three lists in each other:
   nothing. */
static int write_list(struct machine *machine, const cell *list, const cell *between, unsigned depth)
{
    const uint32_t length = length_of(machine, *list);
    if (depth >= LISTS_DEEP)
        return 1;
    for (uint32_t i = 0; i < length; i++) {
        const int is_comma = *between == NO_VALUE;
        if (!take_quarters(machine, QUARTERS_AN_ITEM_WRITTEN))
            return 0;
        if (i && !(is_comma ? write_letters(machine, ",") : write_text(machine, between)))
            return 0;
        cell *const item = &machine->held.lists[depth];
        *item = item_of(machine, *list, i);
        if (!is_nothing(*item) && !write_value(machine, item, depth + 1u))
            return 0;
    }
    return 1;
}

/* String(value). */
int to_text(struct machine *machine, cell *value)
{
    if (is_text(*value))
        return 1;
    if (!begin_text(machine) || !write_value(machine, value, 0))
        return 0;
    *value = machine->held.text;
    return 1;
}

/* The items with a text between them. */
int join_list(struct machine *machine, const cell *list, const cell *between, cell *to)
{
    if (!begin_text(machine) || !write_list(machine, list, between, 0))
        return 0;
    *to = machine->held.text;
    return 1;
}

/* `a${b}c`: values one after the other. */
int join_texts(struct machine *machine, const cell *first, unsigned count, cell *to)
{
    if (!begin_text(machine))
        return 0;
    for (unsigned i = 0; i < count; i++)
        if (!write_value(machine, &first[i], 0))
            return 0;
    *to = machine->held.text;
    return 1;
}

/* a + b, one of which is text. */
int add_texts(struct machine *machine, const cell *one, const cell *other, cell *to)
{
    if (!begin_text(machine) || !write_value(machine, one, 0) || !write_value(machine, other, 0))
        return 0;
    *to = machine->held.text;
    return 1;
}
