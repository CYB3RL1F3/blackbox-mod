/*
 * Level 2: the functions built in: whose they are, and those that work neither on lists nor on text (2.13,
 * script_machine.h). Those that call the script's own functions (map, sort ..) are written as script, in
 * script_library.h: the program has the ones it names. Bank 2, leaf code.
 *
 * A function built in is a word (TAG_NATIVE); one that belongs to Object, Promise .. has its owner in the upper 16
 * bits. What `this` has to be is looked at once, before it runs: [].push can be kept and called with anything.
 */
#include "scripts/script_machine.h"
#include "scripts/script_library.h"

/* ---- whose they are ---- */
enum { /* what a value is; what Object, Array .. are themselves */
    LISTS = 1,
    SOUNDS = 2,
    TEXTS = 4,
    NUMBERS = 8,
    MAPS = 0x10,
    SETS = 0x20,
    PROMISES = 0x40,
    FUNCTIONS = 0x80,
    OBJECTS = 0x100,
    OF_OBJECT = 0x200,
    OF_ARRAY = 0x400,
    OF_NUMBER = 0x800,
    OF_STRING = 0x1000,
    OF_PROMISE = 0x2000,
    OF_CONSOLE = 0x4000,
    OF_PERFORMANCE = 0x8000,
    ROWS = LISTS | SOUNDS,
    TABLES = MAPS | SETS,
    ALL_VALUES = ROWS | TEXTS | NUMBERS | TABLES | PROMISES | FUNCTIONS | OBJECTS
};

static const uint16_t owners[W_COUNT] = {[W_PUSH] = LISTS,
    [W_POP] = LISTS,
    [W_SHIFT] = LISTS,
    [W_UNSHIFT] = LISTS,
    [W_SPLICE] = LISTS,
    [W_REVERSE] = LISTS,
    [W_FILL] = LISTS,
    [W_SORT_] = LISTS,
    [W_SLICE] = ROWS | TEXTS,
    [W_CONCAT] = ROWS | TEXTS,
    [W_AT] = ROWS | TEXTS,
    [W_INDEXOF] = ROWS | TEXTS,
    [W_LASTINDEXOF] = ROWS | TEXTS,
    [W_INCLUDES] = ROWS | TEXTS,
    [W_JOIN] = ROWS,
    [W_KEYS] = ROWS | TABLES | OF_OBJECT,
    [W_VALUES] = ROWS | TABLES | OF_OBJECT,
    [W_ENTRIES] = ROWS | TABLES | OF_OBJECT,
    [W_CHARAT] = TEXTS,
    [W_CHARCODEAT] = TEXTS,
    [W_CODEPOINTAT] = TEXTS,
    [W_SUBSTRING] = TEXTS,
    [W_SUBSTR] = TEXTS,
    [W_TOUPPERCASE] = TEXTS,
    [W_TOLOWERCASE] = TEXTS,
    [W_TRIM] = TEXTS,
    [W_TRIMSTART] = TEXTS,
    [W_TRIMEND] = TEXTS,
    [W_SPLIT] = TEXTS,
    [W_REPEAT] = TEXTS,
    [W_STARTSWITH] = TEXTS,
    [W_ENDSWITH] = TEXTS,
    [W_TOSTRING] = ALL_VALUES,
    [W_VALUEOF] = ALL_VALUES,
    [W_TOFIXED] = NUMBERS,
    [W_HASOWNPROPERTY] = OBJECTS | FUNCTIONS,
    [W_GET] = MAPS,
    [W_SET] = MAPS,
    [W_ADD] = SETS,
    [W_HAS] = TABLES,
    [W_DELETE] = TABLES,
    [W_CLEAR] = TABLES,
    [W_THEN] = PROMISES,
    [W_CATCH] = PROMISES,
    [W_CALL] = FUNCTIONS,
    [W_APPLY] = FUNCTIONS,
    [W_BIND] = FUNCTIONS,
    [W_RESOLVE] = OF_PROMISE,
    [W_REJECT] = OF_PROMISE,
    [W_NOW] = OF_PERFORMANCE,
    [W_LOG] = OF_CONSOLE,
    [W_WARN] = OF_CONSOLE,
    [W_ERROR] = OF_CONSOLE,
    [W_INFO] = OF_CONSOLE,
    [W_ISARRAY] = OF_ARRAY,
    [W_OF] = OF_ARRAY,
    [W_ISINTEGER] = OF_NUMBER,
    [W_ISSAFEINTEGER] = OF_NUMBER,
    [W_ISNAN] = OF_NUMBER,
    [W_ISFINITE] = OF_NUMBER,
    [W_PARSEFLOAT] = OF_NUMBER,
    [W_PARSEINT] = OF_NUMBER,
    [W_FROMCHARCODE] = OF_STRING,
    [W_ASSIGN] = OF_OBJECT,
    [W_FREEZE] = OF_OBJECT,
    [W_HASOWN] = OF_OBJECT,
    [W_IS] = OF_OBJECT,
    [W_CREATE] = OF_OBJECT,
    [W_GETPROTOTYPEOF] = OF_OBJECT,
    /* .. written as script */
    [W_MAP_] = ROWS,
    [W_FILTER] = ROWS,
    [W_REDUCE] = ROWS,
    [W_REDUCERIGHT] = ROWS,
    [W_FOREACH] = ROWS | TABLES,
    [W_SOME] = ROWS,
    [W_EVERY] = ROWS,
    [W_FIND] = ROWS,
    [W_FINDINDEX] = ROWS,
    [W_FINDLAST] = ROWS,
    [W_FINDLASTINDEX] = ROWS,
    [W_FLATMAP] = ROWS,
    [W_FLAT] = ROWS,
    [W_SORT] = LISTS,
    [W_TOSORTED] = ROWS,
    [W_PADSTART] = TEXTS,
    [W_PADEND] = TEXTS,
    [W_REPLACE] = TEXTS,
    [W_REPLACEALL] = TEXTS,
    [W_ALL] = OF_PROMISE,
    [W_RACE] = OF_PROMISE,
    [W_ALLSETTLED] = OF_PROMISE,
    [W_ANY] = OF_PROMISE,
    [W_FROMENTRIES] = OF_OBJECT,
    [W_FROM_] = OF_ARRAY,
    [W_JOIN_] = LISTS,
    [W_FINALLY_] = PROMISES};

/* Whose functions a built-in name of the script's own scope has: Object.keys, Array.from .. */
static unsigned owner_of_word(uint32_t word)
{
    switch (word) {
    case W_OBJECT: return OF_OBJECT | FUNCTIONS;
    case W_ARRAY: return OF_ARRAY | FUNCTIONS;
    case W_NUMBER: return OF_NUMBER | FUNCTIONS;
    case W_STRING: return OF_STRING | FUNCTIONS;
    case W_PROMISE: return OF_PROMISE | FUNCTIONS;
    case W_CONSOLE: return OF_CONSOLE | OBJECTS;
    case W_PERFORMANCE: return OF_PERFORMANCE | OBJECTS;
    case W_MATH: return OBJECTS;
    }
    return FUNCTIONS;
}

/* Which functions and fields built in a value has: the bits owners[] is written in. */
static unsigned kind_of(cell value)
{
    switch (tag_of(value)) {
    case TAG_LIST: return LISTS;
    case TAG_SOUND: return SOUNDS;
    case TAG_ATOM:
    case TAG_TEXT: return TEXTS;
    case TAG_MAP: return MAPS;
    case TAG_SET: return SETS;
    case TAG_PROMISE: return PROMISES;
    case TAG_FUNCTION:
    case TAG_CLOSURE:
    case TAG_BOUND: return FUNCTIONS;
    case TAG_NATIVE: return owner_of_word(low_of(value));
    case TAG_UNDEFINED:
    case TAG_NULL:
    case TAG_NONE:
    case TAG_HOST: return 0;
    }
    return is_number(value) ? NUMBERS : OBJECTS;
}

/* What made a value of this kind: Array, String .. */
unsigned type_word(cell value)
{
    static const uint16_t words[] = {
        W_ARRAY, W_ARRAY, W_STRING, W_NUMBER, W_MAP, W_SET_, W_PROMISE, W_FUNCTION_, W_OBJECT};
    const unsigned kind = kind_of(value);
    for (unsigned i = 0; i < sizeof words / sizeof *words; i++)
        if (kind & 1u << i)
            return words[i];
    if (tag_of(value) == TAG_HOST)
        return W_OBJECT;
    return tag_of(value) == TAG_NULL ? W_NULL : W_UNDEFINED;
}

/* ---- members ---- */
/* audio.level, clock.playing: `whose` is 0 audio, 1 clock, 2 note. */
static cell host_member(const struct machine *machine, uint32_t whose, uint32_t word)
{
    static const uint8_t first[] = {SC_LEVEL, SC_PLAYING, SC_NUMBER},
                         after[] = {SC_NUMBER, SC_LEVEL, SC_NOTE ? SC_NOW : SC_NUMBER};
    const uint32_t at = word - W_PLAYING;
    if (whose == 1u && word == W_WAIT)
        return NATIVE_VALUE(word);
    if (whose > 2u || word < W_PLAYING || at < first[whose] || at >= after[whose])
        return UNDEFINED;
    if (at == SC_SAMPLES || at == SC_POINTS)
        return NATIVE_VALUE(word);
    const double value = machine->instance->v[at];
    return at == SC_PLAYING || at == SC_GATE ? from_boolean(value != 0) : from_number(value);
}

/* Number.EPSILON .. */
static cell number_member(uint32_t word)
{
    const double most = 9007199254740991.0;
    switch (word) {
    case W_EPSILON: return from_number(2.220446049250313e-16);
    case W_MAX_SAFE: return from_number(most);
    case W_MIN_SAFE: return from_number(-most);
    case W_MAX_VALUE: return from_number(1.7976931348623157e308);
    case W_MIN_VALUE: return from_number(SMALLEST_NUMBER);
    case W_POSITIVE: return from_number(__builtin_inf());
    case W_NEGATIVE: return from_number(-__builtin_inf());
    }
    return UNDEFINED;
}

/* Math[name], for one of Math's: a number or a function. */
static cell math_field(uint32_t word)
{
    double constant;
    if (math_constant(word, &constant))
        return from_number(constant);
    return word == W_LOG || word - W_SIN <= W_HYPOT - W_SIN ? NATIVE_VALUE(word) : UNDEFINED;
}

/* The function of script_library.h for this word, if the program has it. */
static cell library_function(const struct machine *machine, uint32_t word)
{
    const uint16_t number = LIBRARY_OF(machine->program)[word - W_MAP_];
    return number ? tagged(TAG_FUNCTION, number) : UNDEFINED; /* (number 0 is the files' own lines) */
}

/* f.name, f.length */
static cell function_member(const struct machine *machine, cell function, uint32_t word)
{
    const uint32_t tag = tag_of(function);
    const int is_script = tag == TAG_FUNCTION || tag == TAG_CLOSURE;
    if (!is_script)
        return word == W_NAME ? WORD_VALUE(low_of(function) & 0xffffu) : from_number(1);
    const uint32_t number = tag == TAG_FUNCTION ? low_of(function) : block_of(machine, function)->aux >> 16;
    const struct function_record *const record = &machine->functions[number];
    return word == W_NAME ? WORD_VALUE(record->name) : from_number(record->parameter_count);
}

/* list.push, text.length, Math-like owners' functions: what a value has without having been given it. */
cell native_member(const struct machine *machine, cell owner, cell key)
{
    const unsigned kind = kind_of(owner);
    uint32_t word = low_of(key) & ~ATOM;
    if (tag_of(owner) == TAG_HOST && tag_of(key) == TAG_ATOM)
        return host_member(machine, low_of(owner), word);
    if (tag_of(key) != TAG_ATOM || word >= W_COUNT)
        return UNDEFINED;
    if (owner == NATIVE_VALUE(W_MATH))
        return math_field(word);
    if (word == W_LENGTH && kind & (ROWS | TEXTS))
        return from_number(length_of(machine, owner));
    if (word == W_SIZE && kind & TABLES)
        return block_of(machine, owner)->slot[MAP_COUNT];
    if ((word == W_NAME || word == W_LENGTH) && kind & FUNCTIONS && tag_of(owner) != TAG_BOUND)
        return function_member(machine, owner, word);
    if (kind & OF_NUMBER && number_member(word) != UNDEFINED)
        return number_member(word);
    if (word == W_FINALLY)
        word = W_FINALLY_;
    if (word == W_FROM)
        word = W_FROM_;
    if (word == W_JOIN && library_function(machine, W_JOIN_) != UNDEFINED && kind & LISTS)
        word = W_JOIN_;
    if (!(owners[word] & kind))
        return UNDEFINED;
    if (word >= W_MAP_ && word < W_MAP_ + LIBRARY_COUNT)
        return library_function(machine, word);
    if (owners[word] & kind & ~(unsigned)ALL_VALUES)
        return NATIVE_VALUE(word | low_of(owner) << 16);
    return NATIVE_VALUE(word);
}

/* ---- text and numbers ---- */
/* parseFloat(x), parseInt(x, base) */
static int parse_native(struct machine *machine, unsigned word, const struct native_call *call)
{
    if (!to_text(machine, &call->given[0]))
        return 0;
    const struct text text = letters_of(machine, call->given[0]);
    const double base = given_number(machine, call, 1, 0);
    if (!take_quarters(machine, QUARTERS_TO_READ_NUMBER + QUARTERS_A_LETTER * text.length))
        return 0;
    *call->to = from_number(word == W_PARSEFLOAT ? parse_number(text, 0) : parse_whole_number(text, base));
    return 1;
}

/* Neither infinite nor NaN. */
static int is_finite(double number)
{
    return number - number == 0;
}

#define EXACT_WHOLE 9007199254740992.0 /* 2 ** 53: from there on not every whole number is one a double can be */

/* isNaN(x), Number.isInteger(x) ..; is_strict: only a number is one. */
static int test_number(struct machine *machine, unsigned word, const struct native_call *call, int is_strict)
{
    const cell value = call->given[0];
    const double number = is_strict && !is_number(value) ? NO_NUMBER : to_number(machine, value);
    int is_so = is_finite(number);
    if (word == W_ISNAN)
        is_so = number != number && (!is_strict || is_number(value));
    else if (word == W_ISINTEGER || word == W_ISSAFEINTEGER)
        is_so = is_so && math_of_one(W_FLOOR, number) == number;
    if (word == W_ISSAFEINTEGER)
        is_so = is_so && number > -EXACT_WHOLE && number < EXACT_WHOLE;
    *call->to = from_boolean(is_so);
    return 1;
}

/* What was written to machine->letters. */
static int give_letters(struct machine *machine, const struct native_call *call, int length)
{
    if (!reserve(machine, TEXT_BYTES((uint32_t)length)))
        return 0;
    *call->to = new_text(machine, machine->letters, (uint32_t)length);
    return 1;
}

/* number.toFixed(decimals). Past 1e21 it is the number's usual text, as a computer has it. */
static int to_fixed(struct machine *machine, const struct native_call *call)
{
    const double number = as_number(call->given[-1]), decimals = given_number(machine, call, 0, 0);
    char *const letters = machine->letters;
    if (!is_finite(number) || number >= 1e21 || number <= -1e21 || decimals < 0 || decimals > 100.0) {
        *call->to = call->given[-1];
        return to_text(machine, call->to);
    }
    int length = number_to_fixed(machine, number < 0 ? -number : number, (unsigned)decimals);
    if (number < 0) {
        for (int i = length; i; i--)
            letters[i] = letters[i - 1];
        letters[0] = '-';
        length++;
    }
    return give_letters(machine, call, length);
}

/* value.toString(), number.toString(base). */
static int value_to_text(struct machine *machine, const struct native_call *call)
{
    const cell value = call->given[-1];
    const double base = given_number(machine, call, 0, 10.0);
    if (is_number(value) && base >= 2.0 && base <= 36.0 && base != 10.0)
        return give_letters(machine, call, number_to_base(machine, as_number(value), (unsigned)base));
    *call->to = value;
    return to_text(machine, call->to);
}

/* String.fromCharCode(65, 66). A letter this unit does not have is a ?. */
static int from_letters(struct machine *machine, const struct native_call *call)
{
    if (!reserve(machine, TEXT_BYTES(call->count)) || !take_quarters(machine, QUARTERS_A_CHARACTER_CODE * call->count))
        return 0;
    *call->to = new_text(machine, 0, call->count);
    char *const letters = (char *)block_of(machine, *call->to)->slot;
    for (unsigned i = 0; i < call->count; i++) {
        const uint32_t letter = (uint16_t)whole_bits(given_number(machine, call, i, 0));
        letters[i] = (char)(letter > 0xffu ? '?' : letter);
    }
    return 1;
}

/* ---- maps ---- */
static int map_native(struct machine *machine, unsigned word, const struct native_call *call)
{
    const cell *const map = &call->given[-1];
    cell key = to_map_key(machine, call->given[0]);
    const cell *found;
    switch (word) {
    case W_HAS: *call->to = from_boolean(map_find(machine, *map, key) != 0); return 1;
    case W_DELETE: *call->to = from_boolean(map_delete(machine, *map, key)); return 1;
    case W_GET:
        found = map_find(machine, *map, key);
        *call->to = found ? *found : UNDEFINED;
        return 1;
    case W_CLEAR:
        block_of(machine, *map)->aux = 0;
        block_of(machine, *map)->slot[MAP_COUNT] = from_number(0);
        *call->to = UNDEFINED;
        return 1;
    }
    call->given[0] = key;
    if (!map_set(machine, map, &call->given[0], word == W_ADD ? &call->given[0] : &call->given[1]))
        return 0;
    *call->to = *map;
    return 1;
}

/* new Map([[a, 1], [b, 2]]), new Set([a, b]) */
static int new_map(struct machine *machine, unsigned word, const struct native_call *call)
{
    struct held *const held = &machine->held;
    count_quarters(machine, QUARTERS_TO_MAKE_MAP);
    if (!reserve(machine, BLOCK_BYTES(MAP_SLOTS)))
        return 0;
    held->made = new_values(machine, word == W_MAP ? TAG_MAP : TAG_SET, MAP_SLOTS, 0);
    block_of(machine, held->made)->slot[MAP_COUNT] = from_number(0);
    *call->to = held->made;
    if (is_nothing(call->given[0]))
        return 1;
    if (!can_be_walked(call->given[0]))
        return throw_error(machine, SC_E_NOTLIST, WORD_VALUE(type_word(call->given[0])));
    if (!new_list(machine, 0, &held->list)
        || !add_entries(machine, &held->list, &call->given[0], walk_takes(call->given[0])))
        return 0;
    for (uint32_t i = 0; i < length_of(machine, held->list); i++) {
        if (!take_quarters(machine, QUARTERS_A_MAP_ITEM))
            return 0;
        const cell item = item_of(machine, held->list, i);
        held->other = held->item = item;
        if (word == W_MAP
            && (!get_member(machine, item, from_number(0), &held->other)
                || !get_member(machine, item, from_number(1), &held->item)))
            return 0;
        held->other = to_map_key(machine, held->other);
        if (!map_set(machine, call->to, &held->other, &held->item))
            return 0;
    }
    return 1;
}

/* ---- objects ---- */
/* Object.keys(x), .values(x), .entries(x) */
static int object_entries(struct machine *machine, unsigned word, const struct native_call *call)
{
    struct held *const held = &machine->held;
    unsigned what = TAKE_VALUES;
    if (word != W_VALUES)
        what = (word == W_KEYS ? TAKE_KEYS : TAKE_PAIRS) | TAKE_NAMES;
    if (is_nothing(call->given[0]))
        return throw_error(machine, SC_E_NOTHING, WORD_VALUE(word));
    if (!new_list(machine, 0, &held->list) || !add_entries(machine, &held->list, &call->given[0], what))
        return 0;
    *call->to = held->list;
    return 1;
}

/* Object.assign(to, from ..). */
static int assign(struct machine *machine, const struct native_call *call)
{
    for (unsigned i = 1; i < call->count; i++)
        if (!copy_fields(machine, &call->given[0], &call->given[i]))
            return 0;
    *call->to = call->given[0];
    return 1;
}

/* Object.hasOwn(owner, name), owner.hasOwnProperty(name). */
static int has_own(struct machine *machine, cell owner, const cell *name, cell *to)
{
    machine->held.other = *name;
    if (!to_key(machine, &machine->held.other))
        return 0;
    count_quarters(machine, QUARTERS_TO_ASK_OWN);
    const cell key = machine->held.other;
    const int is_list = tag_of(owner) != TAG_OBJECT && tag_of(owner) != TAG_CLOSURE;
    *to = from_boolean(is_list ? has_member(machine, owner, key) : own_field(machine, owner, key) != 0);
    return 1;
}

/* Object.is: NaN is itself, 0 is not -0. */
static int is_same(struct machine *machine, cell one, cell other)
{
    const double number = as_number(one), second = as_number(other);
    if (!is_number(one) || !is_number(other))
        return is_equal(machine, one, other);
    return one == other || (number != number && second != second);
}

/* Object's own, given[0] is the object. */
static int object_native(struct machine *machine, unsigned word, const struct native_call *call)
{
    const cell object = call->given[0];
    if (word != W_CREATE && tag_of(object) != TAG_OBJECT && word >= W_ASSIGN && word <= W_CREATE
        && tag_of(object) != TAG_LIST)
        return throw_error(machine, SC_E_NOTFUNC, WORD_VALUE(word));
    switch (word) {
    case W_ASSIGN: return assign(machine, call);
    case W_HASOWN: return has_own(machine, object, &call->given[1], call->to);
    case W_IS: *call->to = from_boolean(is_same(machine, object, call->given[1])); return 1;
    case W_GETPROTOTYPEOF: *call->to = prototype_of(machine, object); return 1;
    case W_FREEZE:
        freeze(machine, object);
        *call->to = object;
        return 1;
    case W_CREATE:
        if (is_nothing(call->given[0]))
            call->given[0] = UNDEFINED;
        return new_object(machine, &call->given[0], 0, call->to);
    }
    return object_entries(machine, word, call);
}

/* Error("x"), new TypeError("x"), super("x") of a class that extends one: then `this` is there already. */
static int new_error(struct machine *machine, unsigned word, const struct native_call *call, int is_new)
{
    const cell prototype = NATIVE_VALUE(word), key = WORD_VALUE(W_MESSAGE);
    if (!is_new && is_instance(machine, call->given[-1], NATIVE_VALUE(W_ERROR_)))
        machine->held.made = call->given[-1];
    else if (!new_object(machine, &prototype, 1, &machine->held.made))
        return 0;
    note_place(machine);
    if (tag_of(call->given[0]) != TAG_UNDEFINED) {
        if (!to_text(machine, &call->given[0]) || !put_field(machine, &machine->held.made, &key, &call->given[0], 0))
            return 0;
    }
    *call->to = machine->held.made;
    return 1;
}

/* Array(8): eight places; Array(1, 2), Array.of(3): a list of those. */
static int new_array(struct machine *machine, const struct native_call *call, int is_of)
{
    if (!take_quarters(machine, QUARTERS_TO_MAKE_ARRAY) || !new_list(machine, call->count, &machine->held.made))
        return 0;
    if (!is_of && call->count == 1u && is_number(call->given[0])) {
        if (!set_length(machine, &machine->held.made, as_number(call->given[0])))
            return 0;
    } else {
        for (unsigned i = 0; i < call->count; i++)
            if (!push_item(machine, &machine->held.made, &call->given[i]))
                return 0;
    }
    *call->to = machine->held.made;
    return 1;
}

/* new Map(..) and the others there are; the rest can't be made. */
int new_native(struct machine *machine, unsigned word, const struct native_call *call)
{
    if (is_error_word(word))
        return new_error(machine, word, call, 1);
    if (word == W_MAP || word == W_SET_)
        return new_map(machine, word, call);
    if (word == W_ARRAY)
        return new_array(machine, call, 0);
    if (word == W_OBJECT) {
        const cell nothing = UNDEFINED;
        return new_object(machine, &nothing, 0, call->to);
    }
    return throw_error(machine, SC_E_NOTNEW, WORD_VALUE(word));
}

/* ---- time ---- */
static int timer_native(struct machine *machine, unsigned word, const struct native_call *call)
{
    const double least = 0.001, wait = given_number(machine, call, 1, 0) * 0.001, seconds = wait > least ? wait : least;
    if (word == W_CLEARTIMEOUT || word == W_CLEARINTERVAL) {
        drop_timer(machine, to_number(machine, call->given[0]));
        *call->to = UNDEFINED;
        return 1;
    }
    if (!is_function(call->given[0]))
        return throw_error(machine, SC_E_NOTFUNC, WORD_VALUE(type_word(call->given[0])));
    if (!add_timer(machine, TIMER_SECONDS, seconds, word == W_SETINTERVAL ? seconds : 0, &call->given[0]))
        return 0;
    *call->to = from_number(machine->timer_count);
    return 1;
}

/* clock.wait(beats) */
static int wait_beats(struct machine *machine, const struct native_call *call)
{
    const double beats = given_number(machine, call, 0, 0);
    if (!new_promise(machine, &machine->held.list)
        || !add_timer(machine, TIMER_BEATS, beats > 0 ? beats : 0, 0, &machine->held.list))
        return 0;
    *call->to = machine->held.list;
    return 1;
}

/* Math.max(...list), and the others that take two numbers or more, when only the run tells how many they are given. */
static double math_of_many(struct machine *machine, unsigned word, const struct native_call *call)
{
    count_quarters(machine, QUARTERS_A_NUMBER_GIVEN * call->count);
    if (word < W_MIN) /* pow, atan2 and imul take two */
        return math_of_two(word, to_number(machine, call->given[0]), to_number(machine, call->given[1]));
    double value = math_of_nothing(word);
    for (unsigned i = 0; i < call->count; i++)
        value = math_of_two(word, value, to_number(machine, call->given[i]));
    return value;
}

/* ---- all of them ---- */
/* Those that belong to nobody, and Number's, Array's .. */
static int free_native(struct machine *machine, unsigned word, const struct native_call *call, int is_owned)
{
    switch (word) {
    case W_STRING: *call->to = call->count ? call->given[0] : EMPTY_TEXT; return to_text(machine, call->to);
    case W_NUMBER: *call->to = from_number(call->count ? to_number(machine, call->given[0]) : 0); return 1;
    case W_BOOLEAN: *call->to = from_boolean(is_true(machine, call->given[0])); return 1;
    case W_PARSEFLOAT:
    case W_PARSEINT: return parse_native(machine, word, call);
    case W_ISNAN:
    case W_ISFINITE:
    case W_ISINTEGER:
    case W_ISSAFEINTEGER: return test_number(machine, word, call, is_owned);
    case W_FROMCHARCODE: return from_letters(machine, call);
    case W_ARRAY: return new_array(machine, call, 0);
    case W_OF: return new_array(machine, call, 1);
    case W_ISARRAY: *call->to = from_boolean(kind_of(call->given[0]) & ROWS); return 1;
    case W_SETTIMEOUT:
    case W_SETINTERVAL:
    case W_CLEARTIMEOUT:
    case W_CLEARINTERVAL: return timer_native(machine, word, call);
    case W_QUEUEMICROTASK: return add_job(machine, &call->given[0]);
    case W_WAIT: return wait_beats(machine, call);
    case W_SAMPLES:
    case W_POINTS: *call->to = tagged(TAG_SOUND, word == W_POINTS); return 1;
    case W_NOW: *call->to = from_number(machine->now[TIMER_SECONDS] * 1000.0); return 1;
    case W_RANDOM: *call->to = from_number(next_random(&machine->instance->random)); return 1;
    case W_THEN:
    case W_CATCH:
    case W_RESOLVE:
    case W_REJECT: return promise_native(machine, word, call);
    }
    if (is_error_word(word))
        return new_error(machine, word, call, 0);
    const int takes_many = word >= W_ATAN2 && word <= W_HYPOT;
    *call->to = from_number(takes_many ? math_of_many(machine, word, call)
                                       : math_of_one(word, to_number(machine, call->given[0])));
    return 1;
}

/* A function that belongs to what `this` is. */
static int member_native(struct machine *machine, unsigned word, const struct native_call *call)
{
    const cell owner = call->given[-1];
    const unsigned kind = kind_of(owner);
    count_quarters(machine, QUARTERS_TO_FIND_MEMBER);
    if (word == W_TOSTRING)
        return value_to_text(machine, call);
    if (word == W_VALUEOF) {
        *call->to = owner;
        return 1;
    }
    if (!(owners[word] & kind))
        return throw_error(machine, SC_E_NOTFUNC, WORD_VALUE(word));
    if (word == W_TOFIXED)
        return to_fixed(machine, call);
    if (word == W_HASOWNPROPERTY)
        return has_own(machine, owner, &call->given[0], call->to);
    if (word == W_KEYS || word == W_VALUES || word == W_ENTRIES)
        return entries_native(machine, word, call);
    if (kind & TABLES)
        return map_native(machine, word, call);
    if (kind & PROMISES)
        return promise_native(machine, word, call);
    return kind & TEXTS ? text_native(machine, word, call) : list_native(machine, word, call);
}

/* A function built in is called: to the file of its kind. */
int call_native(struct machine *machine, cell native, const struct native_call *call)
{
    const unsigned word = low_of(native) & 0xffffu, owner = low_of(native) >> 16;
    if (owner == W_CONSOLE) {
        *call->to = UNDEFINED;
        return 1;
    }
    if (owner == W_OBJECT)
        return object_native(machine, word, call);
    if (!owner && owners[word] & ALL_VALUES)
        return member_native(machine, word, call);
    return free_native(machine, word, call, owner != 0);
}
