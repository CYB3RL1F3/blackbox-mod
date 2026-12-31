/*
 * Level 2: objects, classes and maps (2.13, script_machine.h). What an object holds is pairs of a key and a value, in
 * the order they came; they are looked for from the first on, a few at a time in a script's objects, and each GET and
 * SET remembers where its field was. Bank 2, leaf code.
 *
 * A KEY is a number (a[3], a["3"]), a text the script writes somewhere (an atom: one comparison), or any other text
 * (its letters are compared). A class is a function with fields: `prototype`, "%init" (what gives an object its first
 * fields), "%parent". Names that begin with % or # are never listed.
 */
#include "scripts/script_machine.h"

#define FIELD_COUNT 0xffffu /* of a block's aux: its fields */
#define FROZEN 0x10000u     /* .. an object's: nothing of it can be set */

/* The block of a value that has fields; 0: it has none. */
static struct block *fields_of(const struct machine *machine, cell owner)
{
    const uint32_t tag = tag_of(owner);
    return tag == TAG_OBJECT || tag == TAG_CLOSURE ? block_of(machine, owner) : 0;
}

/* ---- keys ---- */
/* "12" -> 12: the same field. */
static cell key_of_text(const struct machine *machine, cell text)
{
    const struct text digits = letters_of(machine, text);
    double value = 0;
    if (!digits.length || digits.length > 9u || (digits.letters[0] == '0' && digits.length > 1u))
        return text;
    for (uint32_t i = 0; i < digits.length; i++) {
        if (digits.letters[i] < '0' || digits.letters[i] > '9')
            return text;
        value = value * 10.0 + (double)(digits.letters[i] - '0');
    }
    return from_number(value);
}

/* What names a field: a whole number stays one, all the rest is text. */
int to_key(struct machine *machine, cell *value)
{
    const double number = is_number(*value) ? as_number(*value) : -1.0;
    count_quarters(machine, QUARTERS_TO_MAKE_KEY);
    if (number >= 0 && number < NUMBER_KEYS && (double)(int32_t)number == number) {
        *value = from_number(number + 0.0); /* (-0 is 0) */
        return 1;
    }
    if (!to_text(machine, value))
        return 0;
    *value = key_of_text(machine, known_text(machine, *value));
    return 1;
}

/* #x, and the reader's own %init: no loop, no list of keys has them. */
int is_hidden(const struct machine *machine, cell key)
{
    const struct text name = letters_of(machine, key);
    return name.length && (name.letters[0] == '%' || name.letters[0] == '#');
}

/* .. a key that the script writes nowhere: its letters. */
static uint32_t find_text_pair(struct machine *machine, const cell *pairs, uint32_t count, struct text wanted)
{
    uint32_t i = 0;
    for (; i < count; i++) {
        const cell key = pairs[2u * i];
        if (is_text(key) && is_same_letters(machine, letters_of(machine, key), wanted))
            break;
    }
    count_quarters(machine, i * QUARTERS_A_TEXT_PAIR);
    return i;
}

/* Which of `count` pairs has this key; `count`: none. */
uint32_t find_pair(struct machine *machine, const cell *pairs, uint32_t count, cell key)
{
    const cell *pair = pairs, *const end = pairs + 2u * count;
    if (tag_of(key) == TAG_TEXT)
        return find_text_pair(machine, pairs, count, letters_of(machine, key));
    while (pair != end && *pair != key)
        pair += 2;
    const uint32_t number = (uint32_t)(pair - pairs) / 2u;
    count_quarters(machine, QUARTERS_TO_FIND_PAIR + number + number / 4u);
    return number;
}

/* ---- reading ---- */
/* A field of the value's own -> where its value is; 0: there is none. */
cell *own_field(struct machine *machine, cell owner, cell key)
{
    const struct block *const block = fields_of(machine, owner);
    const uint32_t count = block ? block->aux & FIELD_COUNT : 0;
    if (!count)
        return 0;
    cell *const pairs = inside_of(machine, block);
    const uint32_t at = find_pair(machine, pairs, count, key);
    return at < count ? &pairs[2u * at + 1u] : 0;
}

/* Where a field is looked for next; undefined: nowhere. The parent of a class built in is that function. */
cell prototype_of(struct machine *machine, cell value)
{
    if (tag_of(value) == TAG_OBJECT)
        return block_of(machine, value)->slot[OBJECT_PROTOTYPE];
    const cell *const parent = tag_of(value) == TAG_CLOSURE ? own_field(machine, value, WORD_VALUE(W_PARENT_)) : 0;
    return parent ? *parent : UNDEFINED;
}

/* The field from `start` on, along its prototypes; `at` is where the chain ends if it is not there. */
static cell *find_field(struct machine *machine, cell start, cell key, cell *at)
{
    for (*at = start; fields_of(machine, *at); *at = prototype_of(machine, *at)) {
        cell *const field = own_field(machine, *at, key);
        if (field || !take_quarters(machine, QUARTERS_A_PROTOTYPE))
            return field;
    }
    return 0;
}

/* A field's value, or its `get`, which has to run. */
static int read_field(const struct machine *machine, const cell *field, cell *value)
{
    *value = *field;
    if (tag_of(*field) != TAG_ACCESSOR)
        return DONE;
    *value = block_of(machine, *field)->slot[ACCESSOR_GET];
    return is_nothing(*value) ? DONE : CALLS_FUNCTION;
}

/* From `start` on; owner: whose field it is to be. */
static int read_along(struct machine *machine, cell start, cell owner, cell key, cell *value)
{
    cell at;
    const cell *const field = find_field(machine, start, key, &at);
    if (field)
        return read_field(machine, field, value);
    const int is_error = tag_of(at) == TAG_NATIVE && tag_of(start) != TAG_CLOSURE;
    if (is_error && key == WORD_VALUE(W_NAME))
        *value = WORD_VALUE(low_of(at));
    else if (is_error && key == WORD_VALUE(W_MESSAGE))
        *value = EMPTY_TEXT;
    else
        *value = native_member(machine, owner, key);
    return DONE;
}

/* owner.key -> *value, a place the collector knows. */
int get_member(struct machine *machine, cell owner, cell key, cell *value)
{
    const int32_t number = item_number(key);
    if (is_nothing(owner))
        return throw_error(machine, SC_E_NOTHING, key);
    if (fields_of(machine, owner))
        return read_along(machine, owner, owner, key, value);
    if (number < 0) {
        *value = native_member(machine, owner, key);
        return DONE;
    }
    if ((uint32_t)number >= length_of(machine, owner)) {
        *value = UNDEFINED;
        return DONE;
    }
    if (!is_text(owner)) {
        *value = item_of(machine, owner, (uint32_t)number);
        return DONE;
    }
    *value = owner;
    return part_of_text(machine, value, (uint32_t)number, 1, value);
}

/* super.x. */
int get_super_member(struct machine *machine, cell home, cell key, cell *value)
{
    return read_along(machine, prototype_of(machine, home), home, key, value);
}

/* key in owner. */
int has_member(struct machine *machine, cell owner, cell key)
{
    cell at;
    if (fields_of(machine, owner))
        return find_field(machine, owner, key, &at) != 0;
    const int32_t number = item_number(key);
    return number >= 0 && (uint32_t)number < length_of(machine, owner);
}

/* ---- writing ---- */
int put_field(struct machine *machine, const cell *owner, const cell *key, const cell *value, unsigned hint)
{
    struct block *block = block_of(machine, *owner);
    const uint32_t count = block->aux & FIELD_COUNT;
    uint32_t at = hint;
    if (hint >= count || inside_of(machine, block)[2u * hint] != *key)
        at = count ? find_pair(machine, inside_of(machine, block), count, *key) : 0;
    if (at == count) {
        if (!grow_inside(machine, owner, 2u * (count + 1u)))
            return FAILED;
        block = block_of(machine, *owner);
        block->aux++;
        inside_of(machine, block)[2u * at] = *key;
    }
    inside_of(machine, block)[2u * at + 1u] = *value;
    return DONE;
}

/* Is this field a `set`, or one that has only a `get`? -> what set_member gives; -1: it is neither. */
static int find_setter(struct machine *machine, const cell *field, cell key, cell *setter)
{
    if (!field || tag_of(*field) != TAG_ACCESSOR)
        return -1;
    *setter = block_of(machine, *field)->slot[ACCESSOR_SET];
    return is_nothing(*setter) ? throw_error(machine, SC_E_CONST, key) : CALLS_FUNCTION;
}

/* owner[key] = value, whatever owner is; a `set` has to run. */
int set_member(struct machine *machine, const cell *owner, const cell *key, const cell *value, cell *setter)
{
    const uint32_t tag = tag_of(*owner);
    if (is_nothing(*owner))
        return throw_error(machine, SC_E_NOTHING, *key);
    if (tag == TAG_LIST && item_number(*key) >= 0)
        return set_item(machine, owner, (uint32_t)item_number(*key), value);
    if (tag == TAG_LIST && *key == WORD_VALUE(W_LENGTH))
        return set_length(machine, owner, to_number(machine, *value));
    if (!fields_of(machine, *owner) || (tag == TAG_OBJECT && block_of(machine, *owner)->aux & FROZEN))
        return throw_error(machine, SC_E_CONST, *key);
    cell at;
    cell *const field = find_field(machine, *owner, *key, &at);
    const int found = find_setter(machine, field, *key, setter);
    if (found >= 0)
        return found;
    if (!field || at != *owner)
        return put_field(machine, owner, key, value, 0);
    *field = *value;
    return DONE;
}

/* super.x = value: the `set` of the class above, or a field of `that`. */
int set_super_member(struct machine *machine, cell home, const cell *that, const cell *key, const cell *value,
    cell *setter)
{
    cell at;
    const cell *const field = find_field(machine, prototype_of(machine, home), *key, &at);
    const int found = find_setter(machine, field, *key, setter);
    return found >= 0 ? found : put_field(machine, that, key, value, 0);
}

/* get x() { .. }, set x(value) { .. }: slot ACCESSOR_GET, ACCESSOR_SET. */
int define_accessor(struct machine *machine, const cell *owner, const cell *key, const cell *function, unsigned slot)
{
    const cell *const field = own_field(machine, *owner, *key);
    if (field && tag_of(*field) == TAG_ACCESSOR) {
        block_of(machine, *field)->slot[slot] = *function;
        return DONE;
    }
    if (!reserve(machine, BLOCK_BYTES(ACCESSOR_SLOTS)))
        return FAILED;
    machine->held.made = new_values(machine, TAG_ACCESSOR, ACCESSOR_SLOTS, 0);
    block_of(machine, machine->held.made)->slot[slot] = *function;
    return put_field(machine, owner, key, &machine->held.made, 0);
}

/* delete owner[key]. A list's item is undefined after that, its length the same. */
int delete_member(struct machine *machine, cell owner, cell key)
{
    struct block *const block = fields_of(machine, owner);
    const int32_t number = item_number(key);
    if (tag_of(owner) == TAG_LIST && number >= 0 && (uint32_t)number < length_of(machine, owner))
        inside_of(machine, block_of(machine, owner))[number] = UNDEFINED;
    const uint32_t count = block ? block->aux & FIELD_COUNT : 0;
    if (!count)
        return 1;
    if (tag_of(owner) == TAG_OBJECT && block->aux & FROZEN)
        return throw_error(machine, SC_E_CONST, key);
    cell *const pairs = inside_of(machine, block);
    const uint32_t at = find_pair(machine, pairs, count, key);
    if (at == count)
        return 1;
    count_quarters(machine, QUARTERS_A_PAIR_MOVED * (count - at));
    for (uint32_t i = 2u * at; i < 2u * count - 2u; i++)
        pairs[i] = pairs[i + 2u];
    block->aux--;
    return 1;
}

/* Object.freeze: its fields can't be set, added or taken out any more. */
void freeze(struct machine *machine, cell owner)
{
    if (tag_of(owner) == TAG_OBJECT)
        block_of(machine, owner)->aux |= FROZEN;
}

/* ---- objects and classes ---- */
/* {}, with space for `fields`. */
int new_object(struct machine *machine, const cell *prototype, uint32_t fields, cell *to)
{
    if (!reserve(machine, BLOCK_BYTES(OBJECT_SLOTS) + BLOCK_BYTES(2u * fields)))
        return 0;
    const cell object = new_values(machine, TAG_OBJECT, OBJECT_SLOTS, 0);
    struct block *const block = block_of(machine, object);
    block->slot[OBJECT_PROTOTYPE] = *prototype;
    if (fields)
        block->slot[INSIDE] = new_values(machine, TAG_BLOCK, 2u * fields, 0);
    *to = object;
    return 1;
}

/* All fields of `from` into `to`: { ...from }, Object.assign. A list's and a text's are their items. */
int copy_fields(struct machine *machine, const cell *to, const cell *from)
{
    struct held *const held = &machine->held;
    if (!fields_of(machine, *from)) {
        for (uint32_t i = 0; i < length_of(machine, *from); i++) {
            if (!take_quarters(machine, QUARTERS_A_FIELD_COPY))
                return 0;
            held->other = from_number(i);
            if (!get_member(machine, *from, held->other, &held->item)
                || !put_field(machine, to, &held->other, &held->item, i))
                return 0;
        }
        return 1;
    }
    for (uint32_t i = 0; i < (block_of(machine, *from)->aux & FIELD_COUNT); i++) {
        if (!take_quarters(machine, QUARTERS_A_FIELD_COPY))
            return 0;
        const cell *const pair = &inside_of(machine, block_of(machine, *from))[2u * i];
        held->other = pair[0];
        held->item = pair[1];
        if (tag_of(held->item) == TAG_ACCESSOR)
            return throw_error(machine, SC_E_NOTSUP, held->other);
        if (!is_hidden(machine, held->other) && !put_field(machine, to, &held->other, &held->item, i))
            return 0;
    }
    return 1;
}

/* What the objects of a class made from `parent` get their fields from. 0: nothing can be made from it. */
static int parent_prototype(struct machine *machine, cell parent, cell *prototype)
{
    const cell *const field = own_field(machine, parent, WORD_VALUE(W_PROTOTYPE));
    *prototype = UNDEFINED;
    if (parent == NO_VALUE)
        return 1;
    if (tag_of(parent) == TAG_NATIVE && is_error_word(low_of(parent)))
        *prototype = parent;
    else if (field)
        *prototype = *field;
    else
        return throw_error(machine, SC_E_NOTNEW, WORD_VALUE(type_word(parent)));
    return 1;
}

/* class: the function of its constructor and its parent, two places -> the class and its prototype. */
int make_class(struct machine *machine, cell *class_and_parent)
{
    static const uint32_t first_fields = 4;
    cell *const class = class_and_parent, *const parent = class_and_parent + 1;
    struct held *const held = &machine->held;
    held->other = *parent;
    if (!parent_prototype(machine, *parent, &held->item) || !new_object(machine, &held->item, first_fields, parent))
        return 0;
    const cell prototype_key = WORD_VALUE(W_PROTOTYPE), parent_key = WORD_VALUE(W_PARENT_),
               own_key = WORD_VALUE(W_CONSTRUCTOR);
    block_of(machine, *class)->slot[CLOSURE_HOME] = *parent;
    if (held->other != NO_VALUE && !put_field(machine, class, &parent_key, &held->other, 0))
        return 0;
    return put_field(machine, class, &prototype_key, parent, 0) && put_field(machine, parent, &own_key, class, 0);
}

/* end: where the chain of prototypes ends. */
static int is_native_instance(cell value, cell end, unsigned word)
{
    if (tag_of(end) == TAG_NATIVE && (word == low_of(end) || word == W_ERROR_))
        return 1;
    if (word == W_OBJECT)
        return !is_number(value) && !is_text(value) && !is_nothing(value) && tag_of(value) != TAG_BOOLEAN;
    return type_word(value) == word && !is_text(value) && !is_number(value) && tag_of(value) != TAG_BOOLEAN;
}

/* value instanceof of */
int is_instance(struct machine *machine, cell value, cell of)
{
    const cell *const field = own_field(machine, of, WORD_VALUE(W_PROTOTYPE));
    const cell prototype = field ? *field : NO_VALUE;
    cell at = value;
    while (tag_of(at) == TAG_OBJECT && take_quarters(machine, QUARTERS_A_LINK)) {
        at = prototype_of(machine, at);
        if (at == prototype)
            return 1;
    }
    if (tag_of(of) != TAG_NATIVE)
        return 0;
    return is_native_instance(value, tag_of(value) == TAG_OBJECT ? at : UNDEFINED, low_of(of));
}

/* ---- maps and sets ---- */
/* The same key for all that a map takes for the same. */
cell to_map_key(struct machine *machine, cell value)
{
    const double number = as_number(value);
    if (is_number(value))
        return number == number ? from_number(number + 0.0) : NOT_A_NUMBER;
    return is_text(value) ? known_text(machine, value) : value;
}

/* The pairs that were taken out give their space back. */
static void close_gaps(struct machine *machine, struct block *map)
{
    cell *const pairs = inside_of(machine, map);
    uint32_t left = 0;
    for (uint32_t i = 0; i < map->aux; i++) {
        if (pairs[2u * i] == NO_VALUE)
            continue;
        pairs[2u * left] = pairs[2u * i];
        pairs[2u * left + 1u] = pairs[2u * i + 1u];
        left++;
    }
    count_quarters(machine, QUARTERS_A_PAIR_MOVED * map->aux);
    map->aux = left;
}

/* The key is one of to_map_key's. */
int map_set(struct machine *machine, const cell *map, const cell *key, const cell *value)
{
    struct block *block = block_of(machine, *map);
    uint32_t at = block->aux ? find_pair(machine, inside_of(machine, block), block->aux, *key) : 0;
    if (at < block->aux) {
        inside_of(machine, block)[2u * at + 1u] = *value;
        return 1;
    }
    const double count = as_number(block->slot[MAP_COUNT]);
    if (2u * at == room_inside(machine, block) && count < (double)at)
        close_gaps(machine, block);
    at = block->aux;
    if (!grow_inside(machine, map, 2u * at + 2u))
        return 0;
    block = block_of(machine, *map);
    inside_of(machine, block)[2u * at] = *key;
    inside_of(machine, block)[2u * at + 1u] = *value;
    block->aux = at + 1u;
    block->slot[MAP_COUNT] = from_number(count + 1.0);
    return 1;
}

/* -> where the key's value is; 0: it is not there. */
cell *map_find(struct machine *machine, cell map, cell key)
{
    const struct block *const block = block_of(machine, map);
    const uint32_t at = block->aux ? find_pair(machine, inside_of(machine, block), block->aux, key) : 0;
    return at < block->aux ? &inside_of(machine, block)[2u * at + 1u] : 0;
}

/* map.delete(key). Its place stays, empty: a walk through the map does not lose its way. */
int map_delete(struct machine *machine, cell map, cell key)
{
    struct block *const block = block_of(machine, map);
    cell *const value = map_find(machine, map, key);
    if (!value)
        return 0;
    value[-1] = NO_VALUE;
    value[0] = UNDEFINED;
    block->slot[MAP_COUNT] = from_number(as_number(block->slot[MAP_COUNT]) - 1.0);
    if (as_number(block->slot[MAP_COUNT]) == 0)
        block->aux = 0;
    return 1;
}
