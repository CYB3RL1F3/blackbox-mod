/*
 * SCRIPT's reader: signs between values, ? :, what sets something, names to be filled (2.13, script_writer.h).
 *
 * The values that wait for the one on their right are in writer->pending, not on the stack: a long line of sums costs
 * no depth. Bank 2, leaf code, disk task only.
 */
#include "scripts/script_writer.h"

/* ---- the signs ---- */
/* The weakest first. SWAPPED: the operation with its two values changed over, a > b is b < a. */
#define SWAPPED 64u

static const struct {
    uint32_t kind;
    uint8_t strength, operation;
} signs[] = {
    {SIGN2('?', '?'), 1, 0},
    {SIGN2('|', '|'), 2, 0},
    {SIGN2('&', '&'), 3, 0},
    {'|', 4, FULL_OR},
    {'^', 5, FULL_XOR},
    {'&', 6, FULL_AND},
    {SIGN2('=', '='), 7, FULL_EQ},
    {SIGN2('!', '='), 7, FULL_NE},
    {SIGN2('=', '=') | SIGN_LOOSE, 7, FULL_LQ},
    {SIGN2('!', '=') | SIGN_LOOSE, 7, FULL_LN},
    {'<', 8, FULL_LT},
    {'>', 8, FULL_LT + SWAPPED},
    {SIGN2('<', '='), 8, FULL_LE},
    {SIGN2('>', '='), 8, FULL_LE + SWAPPED},
    {SIGN2('<', '<'), 9, FULL_SHL},
    {SIGN2('>', '>'), 9, FULL_SHR},
    {SIGN3('>', '>', '>'), 9, FULL_USHR},
    {'+', 10, FULL_ADD},
    {'-', 10, FULL_SUB},
    {'*', 11, FULL_MUL},
    {'/', 11, FULL_DIV},
    {'%', 11, FULL_MOD},
    {SIGN2('*', '*'), 13, FULL_POW},
};

enum { STRENGTH_COMPARE = 8, STRENGTH_EQUAL = 7, STRENGTH_PREFIX = 12, STRENGTH_POWER = 13 };

_Static_assert(FULL_COUNT < 128 && FULL_LE < SWAPPED, "an operation and SWAPPED in one byte");

/* What a pending value waits for: a line of the table (the first three are ??, ||, &&), a word, or a sign before a
   value. */
enum { SIGN_NULLISH, SIGN_OR, SIGN_AND };

enum { SIGN_LINES = sizeof signs / sizeof *signs, SIGN_IN = SIGN_LINES, SIGN_INSTANCEOF, SIGN_NONE, SIGN_PREFIX };

#define PREFIX_WORD 0x10000u

/* Which of two signs is worked out first. */
static unsigned strength_of(uint32_t sign)
{
    if (sign < SIGN_LINES)
        return signs[sign].strength;
    return sign < SIGN_NONE ? STRENGTH_COMPARE : STRENGTH_PREFIX;
}

/* The sign's line in signs[]; SIGN_NONE: it is no sign between two values. */
static uint32_t sign_of(uint32_t kind)
{
    uint32_t line = 0;
    while (line < SIGN_LINES && signs[line].kind != kind)
        line++;
    return line == SIGN_LINES ? (uint32_t)SIGN_NONE : line;
}

/* The one the reader is at, between two values. */
static uint32_t sign_here(void)
{
    const unsigned known = reader->word.known;
    if (reader->failed)
        return SIGN_NONE;
    if (reader->word.kind != T_NAME)
        return sign_of(reader->word.kind);
    if (known == W_IN && !writer->no_in)
        return SIGN_IN;
    return known == W_INSTANCEOF ? SIGN_INSTANCEOF : SIGN_NONE;
}

/* .. before a value: -x, typeof x, await x. */
static uint32_t prefix_here(void)
{
    const uint32_t kind = reader->word.kind;
    const unsigned known = reader->word.known;
    if (kind == '-' || kind == '+' || kind == '!' || kind == '~' || kind == SIGN_INCREMENT || kind == SIGN_DECREMENT)
        return SIGN_PREFIX + kind;
    const int is_await = known == W_AWAIT && this_function->flags & FUNCTION_ASYNC;
    if (known == W_TYPEOF || known == W_VOID || known == W_DELETE || is_await)
        return SIGN_PREFIX + PREFIX_WORD + known;
    return SIGN_NONE;
}

/* ---- the pending values ---- */
static unsigned logical_jump(uint32_t sign)
{
    if (sign == SIGN_NULLISH)
        return FULL_JNNIL;
    return sign == SIGN_OR ? FULL_JT : FULL_JF;
}

/* a && : the jump over what is on the right. A test needs no value: only its jumps wait. */
static NEVER_INLINE void begin_logical(struct value *value, uint32_t sign)
{
    const unsigned first_place = value->first_place;
    if (sign != SIGN_NULLISH && is_test(value)) {
        const uint32_t jump = jump_if(value, sign == SIGN_OR);
        set_value(value, VALUE_JUMPS, 0, 0);
        value->if_true = sign == SIGN_OR ? jump : 0;
        value->if_false = sign == SIGN_OR ? 0 : jump;
        this_function->places = (uint16_t)first_place;
    } else {
        move_to_next_place(value, first_place);
        value->if_false = emit(logical_jump(sign), 0, value->place, 0);
    }
    value->first_place = (uint16_t)first_place;
    start_label();
}

/* A value and the sign after it wait for the value on the right. */
static NEVER_INLINE void push_pending(struct value *value, uint32_t sign)
{
    if (writer->pending_count >= PENDING_MAX) {
        refuse_here(SC_E_DEEP);
        return;
    }
    if (sign <= SIGN_AND)
        begin_logical(value, sign);
    else if (sign < SIGN_NONE)
        protect_value(value);
    struct pending *const pending = &writer->pending[writer->pending_count++];
    pending->left = *value;
    pending->sign = sign;
    pending->strength = (uint8_t)strength_of(sign);
}

/* Both numbers are known: worked out now. */
static int is_worked_out(struct value *left, const struct value *right, unsigned operation)
{
    const double a = left->number, b = right->number;
    if (!(left->flags & right->flags & IS_KNOWN) || operation < FULL_ADD || operation > FULL_DIV)
        return 0;
    switch (operation) {
    case FULL_ADD: left->number = a + b; break;
    case FULL_SUB: left->number = a - b; break;
    case FULL_MUL: left->number = a * b; break;
    default: left->number = a / b;
    }
    return 1;
}

/* left = left sign right */
static NEVER_INLINE void emit_operator(struct value *left, struct value *right, uint32_t sign)
{
    const unsigned first_place = left->first_place;
    unsigned operation = sign == SIGN_IN ? FULL_HAS : FULL_INST;
    if (sign < SIGN_LINES)
        operation = signs[sign].operation;
    if (is_worked_out(left, right, operation))
        return;
    const unsigned b = value_place(right), a = value_place(left);
    this_function->places = (uint16_t)first_place;
    if (operation & SWAPPED)
        emit_into(left, operation & ~SWAPPED, new_place(), b, a);
    else
        emit_into(left, operation, new_place(), a, b);
    left->first_place = (uint16_t)first_place;
}

/* left && value: the jumps meet. */
static NEVER_INLINE void end_logical(const struct value *left, struct value *value)
{
    if (left->kind == VALUE_JUMPS) {
        if (value->kind != VALUE_PLACE)
            value_place(value);
        value->first_place = left->first_place;
        value->if_false = join_jumps(left->if_false, value->if_false);
        value->if_true = join_jumps(left->if_true, value->if_true);
        return;
    }
    move_to_next_place(value, left->first_place);
    value->first_place = left->first_place;
    aim_jumps_here(left->if_false);
    value->made_at = 0;
}

/* delete x.y, delete x[y]; nothing else can be. */
static NEVER_INLINE void emit_delete(struct value *value)
{
    if (value->kind == VALUE_FIELD)
        value->field = (uint16_t)text_constant(value->field_name);
    else if (value->kind != VALUE_ELEMENT)
        refuse_words(SC_E_CONST, "it");
    emit_into(value, FULL_DEL, reuse_place(value), value->place, value->field);
}

/* await x: the places in use are put away while it waits. */
static NEVER_INLINE void emit_await(struct value *value)
{
    const unsigned place = value_place(value);
    this_function->places = value->first_place;
    const unsigned to = new_place();
    emit_into(value, FULL_AWAIT, to, place, 8u * this_function->places);
    value->made_at = 0;
    start_label();
}

/* !x, -x, +x, ~x, typeof x */
static void emit_one(struct value *value, uint32_t prefix)
{
    const unsigned minus_one_high = 0xbff00000u;
    const unsigned place = value_place(value);
    unsigned operation = FULL_TYPE;
    switch (prefix) {
    case '!': operation = FULL_NOT; break;
    case '-': operation = FULL_NEG; break;
    case '+': operation = FULL_NUM; break;
    case '~': operation = FULL_XOR; break;
    }
    const unsigned right = prefix == '~' ? tagged_constant(0, minus_one_high) : 0;
    emit_into(value, operation, reuse_place(value), place, right);
}

/* -x, !x, typeof x, await x ..: the value is there, its prefix is written. */
static NEVER_INLINE void emit_prefix(struct value *value, uint32_t prefix)
{
    const unsigned first_place = value->first_place;
    if (prefix == SIGN_INCREMENT || prefix == SIGN_DECREMENT) {
        step_value(value, prefix, 0, 0);
    } else if (prefix == PREFIX_WORD + W_DELETE) {
        emit_delete(value);
    } else if (prefix == PREFIX_WORD + W_AWAIT) {
        emit_await(value);
    } else if (prefix == PREFIX_WORD + W_VOID) {
        value_place(value);
        set_constant(value, CONST_UNDEFINED);
    } else if (prefix == '-' && value->kind == VALUE_PLACE && value->flags & IS_KNOWN) {
        value->number = -value->number;
    } else {
        emit_one(value, prefix);
    }
    value->first_place = (uint16_t)first_place;
}

/* The last one waiting, with `value` on its right. */
static NEVER_INLINE void reduce_pending(struct value *value)
{
    struct pending *const pending = &writer->pending[--writer->pending_count];
    if (pending->sign >= SIGN_PREFIX) {
        emit_prefix(value, pending->sign - SIGN_PREFIX);
    } else if (pending->sign <= SIGN_AND) {
        end_logical(&pending->left, value);
    } else {
        emit_operator(&pending->left, value, pending->sign);
        *value = pending->left;
    }
}

/* Does what waits take the value before a sign of this strength does? ** goes from right to left. */
static int is_pending_stronger(unsigned strength)
{
    const unsigned before = writer->pending[writer->pending_count - 1u].strength;
    return before > strength || (before == strength && strength != STRENGTH_POWER);
}

/* -x ** 2 is neither (-x) ** 2 nor -(x ** 2): JavaScript refuses it. */
static int is_power_of_prefix(uint32_t floor, unsigned strength)
{
    const uint32_t count = writer->pending_count;
    return strength == STRENGTH_POWER && count > floor && writer->pending[count - 1u].sign >= SIGN_PREFIX;
}

/* x as T, x satisfies T, x as const: out. */
static NEVER_INLINE void skip_type_assertions(void)
{
    while ((reader->word.known == W_AS || reader->word.known == W_SATISFIES) && !reader->word.new_line) {
        const uint8_t *const start = reader->word.start;
        next_word();
        if (!accept_word(W_CONST))
            any_type();
        erase_words(start);
    }
}

/* Values and the signs between them, up to one that is none of the table. */
static NEVER_INLINE void operators(struct value *value, int is_unused)
{
    const uint32_t floor = writer->pending_count;
    for (;;) {
        const uint32_t prefix = prefix_here();
        if (prefix != SIGN_NONE) {
            set_value(value, VALUE_PLACE, 0, 0);
            push_pending(value, prefix);
            next_word();
            continue;
        }
        postfix_value(value, is_unused && writer->pending_count == floor);
        if (reader->first_pass)
            skip_type_assertions();
        const uint32_t sign = sign_here();
        const unsigned strength = sign == SIGN_NONE ? 0u : strength_of(sign);
        if (is_power_of_prefix(floor, strength))
            refuse_here(SC_E_SYNTAX);
        while (writer->pending_count > floor && is_pending_stronger(strength))
            reduce_pending(value);
        if (sign == SIGN_NONE)
            return;
        next_word();
        push_pending(value, sign);
    }
}

/* ---- setting ---- */
/* What `to` stands for, read into a place above all that is needed to set it, and what is worked out of it stays up
   there. */
static void read_target(struct value *value, const struct value *to)
{
    *value = *to;
    if (value->kind == VALUE_PLACE)
        return;
    const unsigned place = new_place();
    load_value(value, place);
    value->first_place = (uint16_t)(place >> 3);
}

/* x++, ++x: `value` is what x stands for. x - -1 is a number whatever x was; is_postfix: the old value is what
   counts. */
void step_value(struct value *value, uint32_t sign, int is_postfix, int is_unused)
{
    const unsigned one_high = 0x3ff00000u, minus_one_high = 0xbff00000u;
    const struct value to = *value;
    const int needs_old = is_postfix && !is_unused;
    struct value next;
    refuse_unless_settable(value, !is_unused);
    const unsigned step = tagged_constant(0, sign == SIGN_INCREMENT ? minus_one_high : one_high);
    read_target(&next, &to);
    unsigned old = next.place;
    if (needs_old) {
        old = new_place();
        emit(FULL_NUM, old, next.place, 0);
    }
    emit_into(&next, FULL_SUB, new_place(), old, step);
    next.first_place = to.first_place;
    struct value target = to;
    store_value(&target, &next);
    *value = next;
    if (needs_old)
        set_value(value, VALUE_PLACE, old, IS_OWN);
    value->first_place = to.first_place;
}

/* =, or an operator with a = after it -> its line in the table; SIGN_NONE: it sets nothing. */
enum { SIGN_SETS = SIGN_PREFIX };

/* = and the like: which operation comes with it; none: this is no assignment. */
static uint32_t assignment_sign(void)
{
    const uint32_t kind = reader->word.kind;
    unsigned top = 24;
    if (kind == '=')
        return SIGN_SETS;
    while (top && !(kind >> top))
        top -= 8;
    if (kind < 256u || kind >> top != '=')
        return SIGN_NONE;
    const uint32_t sign = sign_of(kind & ((1u << top) - 1u));
    const unsigned strength = sign == SIGN_NONE ? STRENGTH_COMPARE : strength_of(sign);
    return strength == STRENGTH_COMPARE || strength == STRENGTH_EQUAL ? (uint32_t)SIGN_NONE : sign;
}

/* Whose field, and which, as they are now: what is read next may change them. */
static NEVER_INLINE void protect_owner(struct value *to)
{
    const int has_owner = to->kind == VALUE_FIELD || to->kind == VALUE_ELEMENT;
    if (!has_owner || !(to->flags & CAN_CHANGE) || is_plain_next())
        return;
    const unsigned owner = new_place();
    emit(FULL_MOV, owner, to->place, 0);
    to->place = (uint16_t)owner;
    if (to->kind == VALUE_FIELD)
        return;
    const unsigned key = new_place();
    emit(FULL_MOV, key, to->field, 0);
    to->field = (uint16_t)key;
}

/* a ||= b: it is set only if .. */
static NEVER_INLINE void assign_if(struct value *to, struct value *value, uint32_t sign)
{
    struct value old;
    const unsigned place = new_place();
    read_target(&old, to);
    move_into(&old, place);
    const uint32_t jump = emit(logical_jump(sign), 0, place, 0);
    assignment(value);
    move_into(value, place);
    set_value(&old, VALUE_PLACE, place, IS_OWN);
    store_value(to, &old);
    aim_jumps_here(jump);
    set_value(value, VALUE_PLACE, place, IS_OWN);
}

/* a = b, a += b: `value` is what a stands for, the reader at the sign. */
static NEVER_INLINE void assign_here(struct value *value, uint32_t sign, int is_unused)
{
    struct value to = *value;
    next_word();
    refuse_unless_settable(value, !is_unused);
    protect_owner(&to);
    if (sign == SIGN_SETS) {
        writer->next_function_name = to.name;
        assignment(value);
        writer->next_function_name = 0;
        store_value(&to, value);
    } else if (sign <= SIGN_AND) {
        assign_if(&to, value, sign);
    } else {
        struct value old;
        read_target(&old, &to);
        protect_value(&old);
        assignment(value);
        emit_operator(&old, value, sign);
        store_value(&to, &old);
        *value = old;
    }
    value->first_place = to.first_place;
}

/* ---- all of it ---- */
/* a ? b : c, at the ?. A row of them, a ? b : c ? d : e, is read here too. */
static NEVER_INLINE void choice(struct value *value, unsigned first_place)
{
    const uint8_t in_choice = writer->in_choice;
    uint32_t done = 0;
    while (reader->word.kind == '?') {
        const uint32_t otherwise = jump_if(value, 0);
        next_word();
        this_function->places = (uint16_t)first_place;
        writer->in_choice = 1;
        assignment(value);
        writer->in_choice = in_choice;
        move_to_next_place(value, first_place);
        done = join_jumps(done, emit(FULL_JMP, 0, 0, 0));
        aim_jumps_here(otherwise);
        expect(':');
        this_function->places = (uint16_t)first_place;
        operators(value, 0);
    }
    const uint32_t sign = assignment_sign();
    if (sign != SIGN_NONE)
        assign_here(value, sign, 0);
    move_to_next_place(value, first_place);
    aim_jumps_here(done);
    set_value(value, VALUE_PLACE, 8u * first_place, IS_OWN);
}

/* One value, whatever it is made of: a ? b : c, x = y, f(x). */
void assignment(struct value *value)
{
    const unsigned first_place = this_function->places;
    const int is_unused = writer->value_unused;
    writer->value_unused = 0;
    set_value(value, VALUE_PLACE, 0, 0); /* (what it is after an error) */
    if (!has_stack())
        return;
    operators(value, is_unused);
    const uint32_t sign = assignment_sign();
    if (reader->word.kind == '?')
        choice(value, first_place);
    else if (sign != SIGN_NONE)
        assign_here(value, sign, is_unused);
}

/* a, b, c: the last one counts. */
void expression(struct value *value)
{
    const uint8_t in_choice = writer->in_choice;
    writer->in_choice = 0;
    assignment(value);
    while (accept(',')) {
        value_place(value);
        this_function->places = value->first_place;
        assignment(value);
    }
    writer->in_choice = in_choice;
}

/* ---- names to be filled ---- */
/* `= x` after a name to be filled: the value gets x if it is undefined. */
void default_value(struct value *value)
{
    struct value other;
    if (reader->word.kind != '=')
        return;
    if (!(value->flags & IS_OWN))
        emit_into(value, FULL_MOV, reuse_place(value), value->place, 0);
    next_word();
    const uint32_t jump = emit(FULL_JDEF, 0, value->place, 0);
    assignment(&other);
    move_into(&other, value->place);
    aim_jumps_here(jump);
    value->made_at = 0;
}

/* [a, b] = 1: what is on the right first, then the names. */
static NEVER_INLINE void fill_inner_pattern(struct value *value, int kind)
{
    const struct bookmark names = bookmark_here();
    const uint8_t *const held = hold_words(&names);
    skip_brackets();
    default_value(value);
    const struct bookmark after = bookmark_here();
    return_to(&names);
    fill_pattern(value, kind);
    return_to(&after);
    writer->hold = held;
}

/* What is in `value` goes to the next thing written: a name, a field, a pattern inside the pattern. */
void fill_target(struct value *value, int kind)
{
    struct value to;
    if (nesting(reader->word.kind) > 0 && reader->word.kind != '(') {
        fill_inner_pattern(value, kind);
        return;
    }
    if (kind == NOT_DECLARED) {
        postfix_value(&to, 0);
        refuse_unless_settable(&to, 1);
        default_value(value);
        store_value(&to, value);
        return;
    }
    const uint32_t name = new_name();
    default_value(value);
    declare_name(name, (unsigned)kind);
    if (!reader->failed)
        store_first(name, value);
}

/* [a, , b = 1, ...c] */
static NEVER_INLINE void fill_list(struct value *value, int kind)
{
    const unsigned list = new_place(), places = this_function->places;
    emit(FULL_LIST, list, value->place, 0);
    for (unsigned i = 0; reader->word.kind != ']' && reader->word.kind != T_END; i++) {
        struct value item;
        if (accept(','))
            continue;
        const int is_rest = accept(SIGN_DOTS);
        set_value(&item, VALUE_PLACE, new_place(), IS_OWN);
        if (is_rest)
            emit_into(&item, FULL_REST, item.place, list, i);
        else
            emit_into(&item, FULL_GETX, item.place, list, number_constant(i));
        fill_target(&item, kind);
        this_function->places = (uint16_t)places;
        if (!accept(','))
            break;
    }
}

/* { ...rest }: all but the fields named before it. */
#define REST_KEYS_MAX 16u

/* {a, ...rest}: a copy of the object without the fields already taken. */
static NEVER_INLINE void take_rest(struct value *rest, const struct value *value, const uint16_t *keys, unsigned count)
{
    const unsigned place = new_place(), unused = new_place();
    emit(FULL_OBJ, place, 0, 0);
    emit(FULL_ADDO, place, value->place, 0);
    for (unsigned i = 0; i < count; i++)
        emit(FULL_DEL, unused, place, keys[i]);
    this_function->places--;
    set_value(rest, VALUE_PLACE, place, IS_OWN);
}

/* { a, b: c, [d]: e = 1, ...f } */
static NEVER_INLINE void fill_object(struct value *value, int kind)
{
    uint16_t keys[REST_KEYS_MAX];
    unsigned count = 0;
    while (reader->word.kind != '}' && reader->word.kind != T_END) {
        const unsigned places = this_function->places;
        struct value item, key;
        if (accept(SIGN_DOTS)) {
            if (count > REST_KEYS_MAX)
                refuse_here(SC_E_BIG);
            take_rest(&item, value, keys, count);
            fill_target(&item, kind);
            break;
        }
        const struct bookmark mark = bookmark_here();
        property_key(&key);
        if (count < REST_KEYS_MAX)
            keys[count] = key.place;
        count++;
        if (!accept(':'))
            return_to(&mark); /* { a }: the field's name is the variable's */
        set_value(&item, VALUE_PLACE, new_place(), IS_OWN);
        emit_into(&item, FULL_GETX, item.place, value->place, key.place);
        fill_target(&item, kind);
        const int is_worked_out = key.flags & IS_OWN; /* [d]: a ...rest needs it once more */
        this_function->places = (uint16_t)(is_worked_out ? (key.place >> 3) + 1u : places);
        if (!accept(','))
            break;
    }
}

/* [a, b] or {a, b} filled from `value`. */
void fill_pattern(struct value *value, int kind)
{
    const uint32_t bracket = reader->word.kind;
    const int is_list = bracket == '[' || bracket == T_LIST_PATTERN;
    const unsigned places = this_function->places;
    if (!enter_level())
        return;
    next_word();
    value_place(value);
    if (is_list)
        fill_list(value, kind);
    else
        fill_object(value, kind);
    expect(is_list ? ']' : '}');
    leave_level();
    this_function->places = (uint16_t)places;
}

/* [a, b] = [b, a], at its first bracket. */
void destructuring(struct value *value)
{
    const struct bookmark names = bookmark_here();
    const uint8_t *const held = hold_words(&names);
    skip_brackets();
    expect('=');
    assignment(value);
    value_place(value);
    if (!(value->flags & IS_OWN))
        emit_into(value, FULL_MOV, reuse_place(value), value->place, 0);
    const struct bookmark after = bookmark_here();
    return_to(&names);
    fill_pattern(value, NOT_DECLARED);
    return_to(&after);
    writer->hold = held;
    value->made_at = 0;
}
