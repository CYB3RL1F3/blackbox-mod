/*
 * Level 2: lists, and the functions built in that work on them (2.13, script_machine.h). A list grows by half when it
 * is full. What the engine gives as a list (audio.samples()) can only be read. Bank 2, leaf code.
 */
#include "scripts/script_machine.h"

/* ---- items ---- */
/* The whole number that a key is; -1: none. */
int32_t item_number(cell key)
{
    const double number = as_number(key);
    const int32_t whole = number >= 0 && number < NUMBER_KEYS ? (int32_t)number : -1;
    return (double)whole == number ? whole : -1;
}

/* Where the engine's numbers are, for samples and points. */
static const double *sound_of(const struct machine *machine, cell value, uint32_t *length)
{
    const double *const place = &machine->instance->v[SC_SAMPLES + low_of(value)];
    const uint32_t *const list = (const uint32_t *)(const void *)place;
    *length = list[0] & 0xffffu;
    return (const double *)(const void *)((const char *)machine->instance->v + (int32_t)list[1]);
}

/* How long a list, a text or the engine's sound is; 0 for the rest. */
uint32_t length_of(const struct machine *machine, cell value)
{
    uint32_t length = 0;
    switch (tag_of(value)) {
    case TAG_LIST: return block_of(machine, value)->aux;
    case TAG_ATOM:
    case TAG_TEXT: return letters_of(machine, value).length;
    case TAG_SOUND: sound_of(machine, value, &length); break;
    }
    return length;
}

/* number < length_of; not of a text. */
cell item_of(const struct machine *machine, cell value, uint32_t number)
{
    uint32_t length;
    if (tag_of(value) == TAG_LIST)
        return inside_of(machine, block_of(machine, value))[number];
    return from_number(sound_of(machine, value, &length)[number]);
}

/* Some of a list's items, or of the engine's numbers, to `to`. */
void copy_items(struct machine *machine, cell *to, cell from, uint32_t start, uint32_t length)
{
    const int is_list = tag_of(from) == TAG_LIST;
    const cell *const items = is_list && length ? inside_of(machine, block_of(machine, from)) : 0;
    for (uint32_t i = 0; i < length; i++)
        to[i] = is_list ? items[start + i] : item_of(machine, from, start + i);
    count_quarters(machine, is_list ? length : QUARTERS_A_SOUND_ITEM * length);
}

/* Empty, with space for `room`. */
int new_list(struct machine *machine, uint32_t room, cell *to)
{
    if (room > SC_HEAP / sizeof(cell))
        return stop_run(machine, SC_E_MEMORY);
    if (!reserve(machine, BLOCK_BYTES(LIST_SLOTS) + BLOCK_BYTES(room)) || !take_quarters(machine, room))
        return 0;
    const cell list = new_values(machine, TAG_LIST, LIST_SLOTS, 0);
    if (room)
        block_of(machine, list)->slot[INSIDE] = new_values(machine, TAG_BLOCK, room, 0);
    *to = list;
    return 1;
}

/* One more item at a list's end. */
int push_item(struct machine *machine, const cell *list, const cell *value)
{
    const uint32_t length = block_of(machine, *list)->aux;
    if (!grow_inside(machine, list, length + 1u))
        return 0;
    struct block *const block = block_of(machine, *list);
    inside_of(machine, block)[length] = *value;
    block->aux = length + 1u;
    return 1;
}

/* list.length = 3: what is new is undefined. */
int set_length(struct machine *machine, const cell *list, double length)
{
    const uint32_t before = block_of(machine, *list)->aux;
    if (!(length >= 0 && length <= (double)(SC_HEAP / sizeof(cell))))
        return stop_run(machine, SC_E_MEMORY);
    const uint32_t after = (uint32_t)length;
    if (after > before && !grow_inside(machine, list, after))
        return 0;
    struct block *const block = block_of(machine, *list);
    for (uint32_t i = before; i < after; i++)
        inside_of(machine, block)[i] = UNDEFINED;
    block->aux = after;
    return take_quarters(machine, after > before ? after - before : 0);
}

/* list[number] = value: past its end the list grows. */
int set_item(struct machine *machine, const cell *list, uint32_t number, const cell *value)
{
    const uint32_t length = block_of(machine, *list)->aux;
    count_quarters(machine, QUARTERS_TO_SET_ITEM);
    if (number >= length && !set_length(machine, list, (double)number + 1.0))
        return 0;
    inside_of(machine, block_of(machine, *list))[number] = *value;
    return 1;
}

/* ---- lists made of other things ---- */
int can_be_walked(cell value)
{
    const uint32_t tag = tag_of(value);
    return is_text(value) || tag == TAG_LIST || tag == TAG_SOUND || tag == TAG_MAP || tag == TAG_SET;
}

/* All items of `from` at the end of `list`: [...from], list.concat(from). */
static int append_items(struct machine *machine, const cell *list, const cell *from)
{
    const uint32_t before = length_of(machine, *list), length = length_of(machine, *from);
    if (!grow_inside(machine, list, before + length))
        return 0;
    struct block *const block = block_of(machine, *list);
    if (length)
        copy_items(machine, inside_of(machine, block) + before, *from, 0, length);
    block->aux = before + length;
    return 1;
}

/* What one turn of `for (x of value)` gives. */
unsigned walk_takes(cell value)
{
    return tag_of(value) == TAG_MAP ? TAKE_PAIRS : TAKE_VALUES;
}

/* The key in held.other, the value in held.item: what is wanted of them goes to the list. */
static int add_entry(struct machine *machine, const cell *list, unsigned what)
{
    struct held *const held = &machine->held;
    if (what & TAKE_NAMES && !to_text(machine, &held->other))
        return 0;
    if (!(what & TAKE_VALUES))
        return push_item(machine, list, &held->other);
    if (!(what & TAKE_KEYS))
        return push_item(machine, list, &held->item);
    if (!new_list(machine, 2, &held->made))
        return 0;
    struct block *const pair = block_of(machine, held->made);
    inside_of(machine, pair)[0] = held->other;
    inside_of(machine, pair)[1] = held->item;
    pair->aux = 2;
    return push_item(machine, list, &held->made);
}

/* An object's fields whose key is a number come first, the lowest before the others -> which is next after `last`;
   `count`: none. */
static uint32_t next_numbered(const cell *pairs, uint32_t count, double last)
{
    uint32_t found = count;
    for (uint32_t i = 0; i < count; i++) {
        const double key = as_number(pairs[2u * i]);
        if (key > last && (found == count || key < as_number(pairs[2u * found])))
            found = i;
    }
    return found;
}

/* One field of an object or a pair of a map, as it is asked for, goes to the list. */
static int add_pair(struct machine *machine, const cell *list, const cell *pair, unsigned what)
{
    count_quarters(machine, QUARTERS_AN_ENTRY);
    machine->held.other = pair[0];
    machine->held.item = tag_of(pair[1]) == TAG_ACCESSOR ? UNDEFINED : pair[1];
    return add_entry(machine, list, what);
}

/* An object's, a class's, a map's. The memory may move after each one: all is looked up again. */
static int add_pairs(struct machine *machine, const cell *list, const cell *from, unsigned what)
{
    const int is_map = tag_of(*from) == TAG_MAP || tag_of(*from) == TAG_SET;
    const uint32_t count = block_of(machine, *from)->aux & 0xffffu;
    double last = -1.0;
    for (uint32_t done = 0; !is_map && done < count; done++) {
        if (!take_quarters(machine, QUARTERS_A_NUMBER_KEY * count))
            return 0;
        const cell *const pairs = inside_of(machine, block_of(machine, *from));
        const uint32_t at = next_numbered(pairs, count, last);
        if (at == count)
            break;
        last = as_number(pairs[2u * at]);
        if (!add_pair(machine, list, &pairs[2u * at], what))
            return 0;
    }
    for (uint32_t i = 0; i < count; i++) {
        if (!take_quarters(machine, QUARTERS_A_PAIR_SEEN))
            return 0;
        const cell *const pair = &inside_of(machine, block_of(machine, *from))[2u * i];
        const int is_left_out = is_map ? pair[0] == NO_VALUE : is_number(pair[0]) || is_hidden(machine, pair[0]);
        if (!is_left_out && !add_pair(machine, list, pair, what))
            return 0;
    }
    return !machine->error;
}

/* The keys, values or pairs of a value go to a list. The value may be any kind of thing. */
int add_entries(struct machine *machine, const cell *list, const cell *from, unsigned what)
{
    const uint32_t tag = tag_of(*from);
    if (tag == TAG_MAP || tag == TAG_SET || tag == TAG_OBJECT || tag == TAG_CLOSURE)
        return add_pairs(machine, list, from, what);
    if (what == TAKE_VALUES && (tag == TAG_LIST || tag == TAG_SOUND))
        return append_items(machine, list, from);
    for (uint32_t i = 0; i < length_of(machine, *from); i++) {
        if (!take_quarters(machine, QUARTERS_AN_ENTRY))
            return 0;
        machine->held.other = from_number(i);
        if (!get_member(machine, *from, from_number(i), &machine->held.item) || !add_entry(machine, list, what))
            return 0;
    }
    return 1;
}

/* `length` items from number `start` on. */
int list_part(struct machine *machine, const cell *from, uint32_t start, uint32_t length, cell *to)
{
    if (!take_quarters(machine, QUARTERS_TO_CUT_LIST) || !new_list(machine, length, &machine->held.made))
        return 0;
    struct block *const block = block_of(machine, machine->held.made);
    if (length)
        copy_items(machine, inside_of(machine, block), *from, start, length);
    block->aux = length;
    *to = machine->held.made;
    return 1;
}

/* ---- the functions built in ---- */
/* The items from `start` on move to `to`, up or down; there is space. */
static void move_items(struct machine *machine, cell list, uint32_t start, uint32_t to)
{
    struct block *const block = block_of(machine, list);
    cell *const items = inside_of(machine, block);
    const uint32_t end = block->aux;
    for (uint32_t i = end; to > start && i > start; i--)
        items[to + i - 1u - start] = items[i - 1u];
    for (uint32_t i = start; to < start && i < end; i++)
        items[to + i - start] = items[i];
    count_quarters(machine, QUARTERS_TO_MOVE_ITEMS + end - start);
    block->aux = end - start + to;
}

/* list.push(a, b ..). */
static int push(struct machine *machine, const struct native_call *call)
{
    count_quarters(machine, QUARTERS_AN_ITEM_PUSHED * call->count);
    for (unsigned i = 0; i < call->count; i++)
        if (!push_item(machine, &call->given[-1], &call->given[i]))
            return 0;
    *call->to = from_number(length_of(machine, call->given[-1]));
    return 1;
}

/* pop(), shift(): the last item, the first. */
static int take_out(struct machine *machine, const struct native_call *call, int is_first)
{
    const cell list = call->given[-1];
    const uint32_t length = length_of(machine, list);
    cell value = UNDEFINED;
    if (length) {
        value = item_of(machine, list, is_first ? 0 : length - 1u);
        if (is_first)
            move_items(machine, list, 1, 0);
        else
            block_of(machine, list)->aux--;
    }
    *call->to = value;
    return 1;
}

/* `count` values from given[first] on go in at `at`, where `gone` items were. */
static int replace_items(struct machine *machine, const struct native_call *call, uint32_t at, uint32_t gone,
    unsigned first)
{
    const cell *const list = &call->given[-1];
    const uint32_t count = call->count > first ? call->count - first : 0;
    if (!grow_inside(machine, list, length_of(machine, *list) + count - gone))
        return 0;
    if (count != gone)
        move_items(machine, *list, at + gone, at + count);
    for (uint32_t i = 0; i < count; i++)
        inside_of(machine, block_of(machine, *list))[at + i] = call->given[first + i];
    return 1;
}

/* list.splice(start, count, ..): what is taken out is the result. */
static int splice(struct machine *machine, const struct native_call *call)
{
    const cell *const list = &call->given[-1];
    const uint32_t length = length_of(machine, *list);
    const uint32_t start = place_in(given_number(machine, call, 0, 0), length);
    const double most = given_number(machine, call, 1, call->count > 1u ? 0 : (double)length);
    const uint32_t left = length - start, gone = most < (double)left ? place_in(most > 0 ? most : 0, left) : left;
    count_quarters(machine, QUARTERS_TO_SPLICE);
    if (!list_part(machine, list, start, gone, &machine->held.item) || !replace_items(machine, call, start, gone, 2))
        return 0;
    *call->to = machine->held.item;
    return 1;
}

/* list.slice(start, end). */
static int slice(struct machine *machine, const struct native_call *call)
{
    uint32_t end;
    const uint32_t start = part_bounds(machine, call, length_of(machine, call->given[-1]), &end);
    return list_part(machine, &call->given[-1], start, end - start, call->to);
}

/* a.concat(b, 3, [4]) */
static int concat(struct machine *machine, const struct native_call *call)
{
    cell *const list = &machine->held.list;
    if (!list_part(machine, &call->given[-1], 0, length_of(machine, call->given[-1]), list))
        return 0;
    for (unsigned i = 0; i < call->count; i++) {
        const cell *const value = &call->given[i];
        const int is_list = tag_of(*value) == TAG_LIST || tag_of(*value) == TAG_SOUND;
        count_quarters(machine, QUARTERS_A_CONCAT);
        if (!(is_list ? add_entries(machine, list, value, TAKE_VALUES) : push_item(machine, list, value)))
            return 0;
    }
    *call->to = *list;
    return 1;
}

/* How many of `length` items lastIndexOf(x, from) looks at. */
static uint32_t count_before(double from, uint32_t length)
{
    const double last = from < 0 ? from + (double)length : from;
    if (last >= (double)length)
        return length;
    return last >= 0 ? (uint32_t)last + 1u : 0;
}

/* indexOf, lastIndexOf, includes -> which item is given[0]; -1: none. Only includes finds NaN. */
static int32_t find_item(struct machine *machine, unsigned word, const struct native_call *call)
{
    const cell list = call->given[-1], wanted = call->given[0];
    const int is_last = word == W_LASTINDEXOF, has_nan = word == W_INCLUDES && wanted == NOT_A_NUMBER;
    const uint32_t length = length_of(machine, list);
    const double from = given_number(machine, call, 1, is_last ? (double)length : 0);
    const uint32_t start = is_last ? 0 : place_in(from, length);
    const uint32_t end = is_last ? count_before(from, length) : length;
    const uint32_t quarters_an_item = is_text(wanted) ? QUARTERS_A_TEXT_SOUGHT : QUARTERS_AN_ITEM_SOUGHT;
    for (uint32_t i = start; i < end; i++) {
        const uint32_t at = is_last ? end - 1u - i : i;
        if (!take_quarters(machine, quarters_an_item))
            return -1;
        const cell item = item_of(machine, list, at);
        if (has_nan ? item == wanted : is_equal(machine, item, wanted))
            return (int32_t)at;
    }
    return -1;
}

/* list.reverse(), in place. */
static int reverse(struct machine *machine, const struct native_call *call)
{
    const cell list = call->given[-1];
    const uint32_t length = length_of(machine, list);
    cell *const items = length ? inside_of(machine, block_of(machine, list)) : 0;
    for (uint32_t i = 0; i < length / 2u; i++) {
        const cell item = items[i];
        items[i] = items[length - 1u - i];
        items[length - 1u - i] = item;
    }
    *call->to = list;
    return take_quarters(machine, length);
}

/* list.fill(value, start, end). */
static int fill(struct machine *machine, const struct native_call *call)
{
    const cell list = call->given[-1], value = call->count ? call->given[0] : UNDEFINED;
    const struct native_call bounds = {call->given + 1, call->count ? call->count - 1u : 0u, 0};
    uint32_t end;
    const uint32_t start = part_bounds(machine, &bounds, length_of(machine, list), &end);
    cell *const items = end ? inside_of(machine, block_of(machine, list)) : 0;
    for (uint32_t i = start; i < end; i++)
        items[i] = value;
    *call->to = list;
    return take_quarters(machine, end - start);
}

/* list.at(-1). */
static int item_at(struct machine *machine, const struct native_call *call)
{
    const double length = (double)length_of(machine, call->given[-1]), given = given_number(machine, call, 0, 0);
    const double number = given < 0 ? given + length : given;
    *call->to = number >= 0 && number < length ? item_of(machine, call->given[-1], (uint32_t)number) : UNDEFINED;
    return 1;
}

/* list.join(between). */
static int join(struct machine *machine, const struct native_call *call)
{
    const int is_given = call->count && !is_nothing(call->given[0]);
    if (is_given && !to_text(machine, &call->given[0]))
        return 0;
    const cell comma = NO_VALUE;
    return join_list(machine, &call->given[-1], is_given ? &call->given[0] : &comma, call->to);
}

/* keys(), values(), entries() of anything that has them: a list, not something to be walked through once. */
int entries_native(struct machine *machine, unsigned word, const struct native_call *call)
{
    cell *const list = &machine->held.list;
    unsigned what = word == W_KEYS ? TAKE_KEYS : TAKE_VALUES;
    if (word == W_ENTRIES)
        what = TAKE_PAIRS;
    count_quarters(machine, QUARTERS_TO_LIST);
    if (!new_list(machine, 0, list) || !add_entries(machine, list, &call->given[-1], what))
        return 0;
    *call->to = *list;
    return 1;
}

/* ---- list.sort(f) without a call ---- */
enum { SORT_BY_CALLS, SORT_UP, SORT_DOWN, SORT_TEXTS };

/* What a list is sorted by if no function has to run for it: (a, b) => a - b, b - a, or nothing and all are texts. */
static unsigned sort_order(const struct machine *machine, cell function)
{
    if (tag_of(function) == TAG_UNDEFINED)
        return SORT_TEXTS;
    if (tag_of(function) != TAG_FUNCTION && tag_of(function) != TAG_CLOSURE)
        return SORT_BY_CALLS;
    const struct function_record *const record = &machine->functions[function_number(machine, function)];
    const struct operation *const op = OPERATIONS_OF(machine->program) + record->start;
    const uint16_t first = 8u * FIRST_GIVEN | FRAME, second = first + 8u;
    const int is_plain = !(record->flags & (FUNCTION_ASYNC | FUNCTION_CLASS));
    if (!is_plain || op[0].kind != FULL_SUB || op[1].kind != FULL_RET || op[1].b != (op[0].a | FRAME))
        return SORT_BY_CALLS;
    if (op[0].b == first && op[0].c == second)
        return SORT_UP;
    return op[0].b == second && op[0].c == first ? SORT_DOWN : SORT_BY_CALLS;
}

/* Does `one` belong after `other`? */
static int is_after(struct machine *machine, cell one, cell other, unsigned order)
{
    if (order == SORT_TEXTS)
        return compare_text(machine, one, other) > 0;
    const double over = as_number(one) - as_number(other);
    return order == SORT_UP ? over > 0 : over < 0;
}

/* Runs of `width` items that are in order become runs of twice as many. */
static int merge_runs(struct machine *machine, const cell *from, cell *to, uint32_t length, uint32_t width,
    unsigned order)
{
    for (uint32_t start = 0; start < length; start += 2u * width) {
        const uint32_t middle = start + width < length ? start + width : length;
        const uint32_t end = middle + width < length ? middle + width : length;
        uint32_t left = start, right = middle;
        if (!take_quarters(machine, QUARTERS_AN_ITEM_SORTED * (end - start)))
            return 0;
        for (uint32_t i = start; i < end; i++) {
            const int is_right = right < end && (left >= middle || is_after(machine, from[left], from[right], order));
            to[i] = from[is_right ? right++ : left++];
        }
    }
    return 1;
}

/* list.sort_(f), what the library's sort() asks first -> is the list sorted? */
static int sort_numbers(struct machine *machine, const struct native_call *call)
{
    const cell *const list = &call->given[-1];
    const uint32_t length = length_of(machine, *list);
    const unsigned order = sort_order(machine, call->given[0]);
    int can_sort = order != SORT_BY_CALLS;
    for (uint32_t i = 0; i < length && can_sort; i++) {
        const cell item = item_of(machine, *list, i);
        can_sort = order == SORT_TEXTS ? is_text(item) : is_number(item);
    }
    *call->to = from_boolean(can_sort);
    if (!can_sort || length < 2u)
        return take_quarters(machine, length);
    if (!new_list(machine, length, &machine->held.made))
        return 0;
    cell *from = inside_of(machine, block_of(machine, *list)), *const items = from;
    cell *to = inside_of(machine, block_of(machine, machine->held.made));
    for (uint32_t width = 1; width < length; width *= 2u) {
        if (!merge_runs(machine, from, to, length, width, order))
            return 0;
        cell *const sorted = to;
        to = from;
        from = sorted;
    }
    for (uint32_t i = 0; from != items && i < length; i++)
        items[i] = from[i];
    return take_quarters(machine, length);
}

/* A list's own functions, by name. */
int list_native(struct machine *machine, unsigned word, const struct native_call *call)
{
    const struct native_call all = {call->given, 0, call->to};
    switch (word) {
    case W_PUSH: return push(machine, call);
    case W_POP: return take_out(machine, call, 0);
    case W_SHIFT: return take_out(machine, call, 1);
    case W_UNSHIFT:
        if (!replace_items(machine, call, 0, 0, 0))
            return 0;
        *call->to = from_number(length_of(machine, call->given[-1]));
        return 1;
    case W_SLICE: return slice(machine, call);
    case W_SPLICE: return splice(machine, call);
    case W_CONCAT: return concat(machine, call);
    case W_INDEXOF:
    case W_LASTINDEXOF: *call->to = from_number(find_item(machine, word, call)); return 1;
    case W_INCLUDES: *call->to = from_boolean(find_item(machine, word, call) >= 0); return 1;
    case W_JOIN: return join(machine, call);
    case W_REVERSE: return reverse(machine, call);
    case W_AT: return item_at(machine, call);
    case W_FILL: return fill(machine, call);
    case W_SORT_: return sort_numbers(machine, call);
    }
    return join(machine, &all); /* toString */
}
