/*
 * SCRIPT's reader, level 1: expressions (2.13, script_plain.h). The values that wait for the one on their right are in
 * plain->waiting, not on the stack: a long line of sums costs no depth. Bank 2, leaf code, disk task only.
 */
#include "scripts/script_plain.h"

/* ---- the signs between two values ---- */
/* The strongest first: how strongly each holds them, its operation (PLAIN_END: comparisons, && || ??). */
enum { STRENGTH_OR = 1, STRENGTH_AND = 2, STRENGTH_COMPARE = 7, STRENGTH_POWER = 11 };

static const struct {
    uint32_t kind;
    uint8_t strength, operation;
} signs[] = {
    {SIGN2('*', '*'), STRENGTH_POWER, PLAIN_POW},
    {'*', 10, PLAIN_MUL},
    {'/', 10, PLAIN_DIV},
    {'%', 10, PLAIN_MOD},
    {'+', 9, PLAIN_ADD},
    {'-', 9, PLAIN_SUB},
    {SIGN2('<', '<'), 8, PLAIN_SHL},
    {SIGN2('>', '>'), 8, PLAIN_SHR},
    {SIGN3('>', '>', '>'), 8, PLAIN_USHR},
    {'<', STRENGTH_COMPARE, PLAIN_END},
    {'>', STRENGTH_COMPARE, PLAIN_END},
    {SIGN2('<', '='), STRENGTH_COMPARE, PLAIN_END},
    {SIGN2('>', '='), STRENGTH_COMPARE, PLAIN_END},
    {SIGN2('=', '='), 6, PLAIN_END},
    {SIGN2('!', '='), 6, PLAIN_END},
    {'&', 5, PLAIN_AND},
    {'^', 4, PLAIN_XOR},
    {'|', 3, PLAIN_OR},
    {SIGN2('&', '&'), STRENGTH_AND, PLAIN_END},
    {SIGN2('|', '|'), STRENGTH_OR, PLAIN_END},
    {SIGN2('?', '?'), STRENGTH_OR, PLAIN_END},
    {0, 0, PLAIN_END}, /* no such sign */
};

/* == is === here: there are only numbers. */
static uint32_t without_loose(uint32_t kind)
{
    const uint32_t strict = kind & ~SIGN_LOOSE;
    return strict == SIGN2('=', '=') || strict == SIGN2('!', '=') ? strict : kind;
}

/* Its line; the last one: it is no such sign. */
static NEVER_INLINE uint32_t line_of(uint32_t kind)
{
    uint32_t line = 0;
    while (signs[line].kind && signs[line].kind != kind)
        line++;
    return line;
}

/* Which of two signs is worked out first. */
static unsigned strength_of(uint32_t kind)
{
    return signs[line_of(kind)].strength;
}

#define SETS 1u /* what assigned_sign() says of a plain = */

/* The + of +=; SETS: a plain =; 0: this is no assignment. */
static NEVER_INLINE uint32_t assigned_sign(uint32_t kind)
{
    if (kind == '=')
        return SETS;
    unsigned last = 24; /* its last letter: so many bits up */
    while (last && !(kind >> last))
        last -= 8u;
    const uint32_t sign = kind & ((1u << last) - 1u);
    const unsigned strength = strength_of(sign);
    return kind >> last == '=' && strength && strength != STRENGTH_COMPARE ? sign : 0;
}

/* ---- two values and their sign ---- */
/* Is it `undefined`, written as such? */
static int is_undefined(unsigned operand)
{
    return operand >= PLAIN_CONSTANT && plain_constant(operand)->half[1] == UNDEFINED_HIGH;
}

/* left == right, != .. as a value. */
static NEVER_INLINE void compare(uint32_t sign, unsigned left, unsigned right)
{
    const int is_swapped = sign == '>' || sign == SIGN2('>', '='); /* a > b is b < a */
    const unsigned first = is_swapped ? right : left;
    const unsigned second = is_swapped ? left : right;
    const int is_equal = sign == SIGN2('=', '='), is_unequal = sign == SIGN2('!', '=');
    if (!is_equal && !is_unequal) {
        plain_work_out(sign == '<' || sign == '>' ? PLAIN_LT : PLAIN_LE, first, second);
        return;
    }
    if (!is_undefined(first) && !is_undefined(second)) {
        plain_work_out(is_equal ? PLAIN_EQ : PLAIN_NE, first, second);
        return;
    }
    /* x == undefined: only what is no number is not its own equal */
    const unsigned asked = first >= PLAIN_CONSTANT ? second : first;
    plain_work_out(is_equal ? PLAIN_NE : PLAIN_EQ, asked, asked);
}

/* `left`, and then the value: left sign value. */
static NEVER_INLINE void work_sign(struct plain_value *left, uint32_t sign)
{
    const unsigned operation = signs[line_of(sign)].operation, right = plain_use();
    if (plain_is_known(left) && plain_is_known(&plain->value) && operation >= PLAIN_ADD && operation <= PLAIN_DIV) {
        const double first = plain_known(left->place), second = plain_known(right);
        switch (operation) {
        case PLAIN_ADD: plain_set_number(first + second); return;
        case PLAIN_SUB: plain_set_number(first - second); return;
        case PLAIN_MUL: plain_set_number(first * second); return;
        default: plain_set_number(first / second); return;
        }
    }
    plain_protect(left);
    if (operation == PLAIN_END)
        compare(sign, left->place, right);
    else
        plain_work_out(operation, left->place, right);
}

/* The value is on the left of && || ??: what follows is only worked out if it has to be. */
static NEVER_INLINE void begin_logical(uint32_t sign)
{
    struct plain_value *const value = &plain->value;
    const unsigned is_or = sign == SIGN2('|', '|'), is_nullish = sign == SIGN2('?', '?');
    unsigned jump;
    if (!is_nullish && ((value->if_false | value->if_true) || plain_is_test())) {
        jump = plain_jump_if(is_or); /* a comparison: chains */
        value->if_false = value->if_true = 0;
        value->kind = KIND_LATER;
    } else {
        const unsigned place = plain_new_place();
        plain_move_into(place);
        if (is_nullish) {
            plain_work_out(PLAIN_EQ, place, place);
            jump = plain_jump_if(1);
        } else {
            jump = plain_emit(is_or ? PLAIN_JT : PLAIN_JF, 0, place, 0);
        }
        plain_set(KIND_NUMBER, place, IS_TEMPORARY);
    }
    plain_push(sign)->jump = (uint16_t)jump;
}

/* The sign on top has both its values: the value is its right one. */
static NEVER_INLINE void join_waiting(void)
{
    struct waiting *const waiting = &plain->waiting[--plain->waiting_count];
    struct plain_value *const value = &plain->value;
    const unsigned place = waiting->left.place;
    if (waiting->strength > STRENGTH_AND) {
        work_sign(&waiting->left, waiting->sign);
    } else if (waiting->left.kind != KIND_LATER) {
        plain_move_into(place);
        plain_aim_here(waiting->jump);
        plain_set(KIND_NUMBER, place, IS_TEMPORARY);
    } else {
        if (value->kind != KIND_NUMBER)
            plain_use();
        uint16_t *const chain = waiting->sign == SIGN2('|', '|') ? &value->if_true : &value->if_false;
        *chain = (uint16_t)plain_join(waiting->jump, *chain);
    }
}

/* ---- what is set ---- */
/* The value is about to be written, by = or ++ -> 0: it may not be. */
static NEVER_INLINE int may_be_set(void)
{
    const struct plain_value *const value = &plain->value;
    if (value->flags & IS_ELEMENT && value->kind == KIND_NUMBER) {
        plain_array_written(value->place);
    } else if (!(value->flags & IS_ELEMENT) && value->flags & IS_SETTABLE) {
        plain_use();
        plain_note_write();
    } else {
        plain_give_up();
    }
    return !reader->failed;
}

/* ++x, x--, a[i]++; is_after: the value is the one before. */
static NEVER_INLINE void step(uint32_t sign, int is_after)
{
    struct plain_value *const value = &plain->value;
    const unsigned operation = sign == SIGN_INCREMENT ? PLAIN_ADD : PLAIN_SUB, place = value->place,
                   index = value->index;
    if (!may_be_set())
        return;
    if (value->flags & IS_ELEMENT) {
        plain_load();
        const unsigned old = value->place, now = plain_work_out(operation, old, CONSTANT_ONE);
        plain_emit(PLAIN_STX, now, place, index);
        plain_set(KIND_NUMBER, is_after ? old : now, IS_TEMPORARY);
        return;
    }
    if (is_after)
        plain_work_out(PLAIN_MOV, place, 0);
    plain_emit(operation, place, place, CONSTANT_ONE);
    if (is_after)
        value->flags = IS_TEMPORARY | IS_COPY;
    value->flags &= (uint8_t)~IS_SETTABLE;
    value->made_at = (uint16_t)plain->count;
}

/* x += a * b: one operation. */
static int becomes_multiply_add(unsigned operation, const struct plain_value *old, const struct plain_value *to)
{
    return operation == PLAIN_ADD && old->place == to->place && !(to->flags & IS_ELEMENT)
           && plain_last_operation() == PLAIN_MUL;
}

/* After x sign=: what x becomes, x having been read. */
static NEVER_INLINE void work_assigned(const struct waiting *to, uint32_t sign)
{
    const unsigned operation = signs[line_of(sign)].operation;
    struct plain_value *const old = &plain_push(0)->left;
    plain_assignment();
    plain->waiting_count--;
    const unsigned right = plain_use();
    if (sign == SETS)
        return;
    plain_protect(old);
    if (becomes_multiply_add(operation, old, &to->left)) {
        struct operation *const last = &plain->code[plain->count - 1u];
        last->kind = PLAIN_MADD;
        last->a = old->place;
        plain_set(KIND_NUMBER, old->place, 0);
    } else {
        plain_work_out(operation, old->place, right);
    }
}

/* A place the array does not have, known now: it would grow, level 2's work. (Known only while it runs, it stops the
   script.) */
static int is_outside(unsigned array, unsigned index)
{
    const uint32_t length = plain_array_length(array);
    return length && index >= PLAIN_CONSTANT && !(plain_known(index) >= 0 && plain_known(index) < (double)length);
}

/* The value goes to a[i], the place that waits. */
static NEVER_INLINE void set_element(const struct waiting *to)
{
    const unsigned value = plain_use();
    struct plain_value index = to->left;
    index.place = to->left.index;
    if (is_outside(to->left.place, index.place))
        plain_give_up();
    if (!(index.flags & (IS_TEMPORARY | IS_CONSTANT)))
        index.flags = IS_GLOBAL; /* any call may have changed it */
    plain_protect(&index);
    plain_emit(PLAIN_STX, value, to->left.place, index.place);
}

/* The value is on the left of a sign that sets it: it = .., it += .. */
static NEVER_INLINE void set_value(void)
{
    struct plain_value *const value = &plain->value;
    const uint32_t sign = assigned_sign(reader->word.kind);
    const unsigned strength = strength_of(sign);
    if (!may_be_set())
        return;
    next_word();
    const struct waiting *const to = plain_push(0);
    if (sign != SETS)
        plain_load();
    if (strength && strength <= STRENGTH_AND) { /* &&= ||= ??= */
        begin_logical(sign);
        plain_assignment();
        join_waiting();
    } else {
        work_assigned(to, sign);
    }
    plain->waiting_count--;
    if (to->left.flags & IS_ELEMENT) {
        set_element(to);
    } else {
        plain_move_into(to->left.place);
        *value = to->left;
    }
    value->made_at = (uint16_t)plain->count;
    value->flags &= (uint8_t)~IS_SETTABLE;
}

/* ---- a value ---- */
/* The field `name` of the value. */
NEVER_INLINE void plain_member(uint32_t name)
{
    struct plain_value *const value = &plain->value;
    const struct symbol *found = 0;
    plain_load();
    if (value->kind == KIND_ANY && name - W_PLAYING > SC_AGE)
        plain_becomes(KIND_ARRAY);
    if (plain_is_array(value->kind)) {
        plain_array_member(name);
        return;
    }
    switch (value->kind) {
    case KIND_ANY:
    case KIND_AUDIO:
    case KIND_CLOCK:
    case KIND_NOTE: plain_host_member(name); return;
    case KIND_MATH: plain_math(name); return;
    case KIND_OBJECT: found = plain_find_field(value->symbol, name); break;
    case KIND_FILE: found = plain_exported(value->symbol->file, name); break;
    }
    if (!found || found->kind == KIND_LATER) {
        plain_give_up();
        return;
    }
    const int is_theirs = value->kind == KIND_FILE;
    plain_set_symbol(found);
    if (is_theirs)
        value->flags &= (uint8_t)~IS_SETTABLE;
}

/* A name that nobody declared. */
static NEVER_INLINE void set_own_word(unsigned known)
{
    switch (known) {
    case W_TRUE:
    case W_FALSE: plain_set_number(known == W_TRUE); return;
    case W_INFINITY: plain_set_number(__builtin_inf()); return;
    case W_NAN: plain_set_number(__builtin_nan("")); return;
    case W_UNDEFINED:
    case W_NULL: plain_set(KIND_NUMBER, plain_constant_of_bits(0, UNDEFINED_HIGH), IS_CONSTANT); return;
    case W_MATH: plain_set(KIND_MATH, 0, 0); return;
    case W_NEW:
        if (accept_word(W_ARRAY))
            plain_array_of_length();
        else
            plain_give_up();
        return;
    case W_ARRAY: plain_array_of_length(); return;
    }
    plain_give_up();
}

/* A number, a name, a list, a bracket: what the signs work on. */
static NEVER_INLINE void primary_value(void)
{
    const uint32_t kind = reader->word.kind;
    if (kind == T_NUM) {
        plain_set_number(reader->word.number);
        next_word();
    } else if (kind == '(') {
        next_word();
        plain_expression();
        expect(')');
        plain->value.flags &= (uint8_t)~IS_COPY;
    } else if (kind == '[') {
        plain_list();
    } else if (kind == T_NAME) {
        const unsigned known = reader->word.known;
        const struct symbol *const symbol = plain_find(plain_name_here());
        if (!symbol)
            set_own_word(known);
        else if (symbol->kind == KIND_LATER)
            plain_give_up();
        else
            plain_set_symbol(symbol);
    } else {
        plain_give_up();
    }
}

/* a[i], after the [: not read yet. */
static NEVER_INLINE void element(void)
{
    struct plain_value *const value = &plain->value;
    if (value->kind == KIND_ANY)
        plain_becomes(KIND_ARRAY);
    if (!plain_is_array(value->kind)) {
        plain_give_up();
        return;
    }
    if (value->flags & IS_RESULT)
        plain_hold();
    plain_push(0);
    plain_expression();
    expect(']');
    plain_use();
    const struct plain_value *const array = plain_pop();
    value->symbol = 0;
    value->kind = array->kind == KIND_ARRAYS ? KIND_ARRAY : KIND_NUMBER;
    value->index = value->place;
    value->place = array->place;
    value->flags = (uint8_t)(IS_ELEMENT | (value->flags & (IS_TEMPORARY | IS_CONSTANT))); /* those of the place in it */
    value->made_at = (uint16_t)plain->count;
}

/* A value, then .x, [i], ( .. ) as many as there are. */
static NEVER_INLINE void postfix_value(void)
{
    primary_value();
    while (!reader->failed) {
        const uint32_t kind = reader->word.kind;
        if (kind == '.' || kind == SIGN_MAYBE) { /* a?.b: a is always there */
            next_word();
            if (kind == SIGN_MAYBE && (reader->word.kind == '[' || reader->word.kind == '('))
                continue;
            plain_member(plain_name_here());
        } else if (kind == '[') {
            next_word();
            plain_load();
            element();
        } else if (kind == '(' && plain->value.kind == KIND_FUNCTION) {
            next_word();
            plain_call(plain->value.symbol->routine);
        } else {
            if (kind == '(')
                plain_give_up();
            return;
        }
    }
}

/* ---- signs before and after a value ---- */
static int is_step(uint32_t kind)
{
    return kind == SIGN_INCREMENT || kind == SIGN_DECREMENT;
}

/* Signs that stand before their value. */
static int is_prefix(uint32_t kind)
{
    return kind == '-' || kind == '+' || kind == '!' || kind == '~' || is_step(kind);
}

/* -x, !x, ~x, +x */
static NEVER_INLINE void work_prefix(uint32_t sign)
{
    const unsigned operand = plain_use();
    const int is_known = plain_is_known(&plain->value) && sign != '~';
    const double known = is_known ? plain_known(operand) : 0;
    if (sign == '+')
        return;
    if (is_known && sign == '-')
        plain_set_number(-known);
    else if (is_known)
        plain_set_number(known == 0 || known != known);
    else if (sign == '~')
        plain_work_out(PLAIN_XOR, operand, plain_number(-1.0));
    else
        plain_work_out(sign == '-' ? PLAIN_NEG : PLAIN_NOT, operand, 0);
}

/* A value with its signs before and after: -x, !a[i], x++ */
static NEVER_INLINE void operand(void)
{
    const uint32_t waiting_before = plain->waiting_count;
    for (; is_prefix(reader->word.kind); next_word())
        plain_push(reader->word.kind);
    postfix_value();
    if (is_step(reader->word.kind) && !reader->word.new_line) {
        step(reader->word.kind, 1);
        next_word();
    }
    while (plain->waiting_count > waiting_before && !reader->failed) {
        const uint32_t sign = plain->waiting[--plain->waiting_count].sign;
        if (is_step(sign))
            step(sign, 0);
        else
            work_prefix(sign);
    }
    plain->waiting_count = waiting_before;
}

/* ---- expressions ---- */
/* Those that wait and hold their value as strongly as `strength`: worked out. (** goes from right to left) */
static void join_stronger(uint32_t waiting_before, unsigned strength)
{
    while (plain->waiting_count > waiting_before) {
        const unsigned waits = plain->waiting[plain->waiting_count - 1u].strength;
        if (waits < strength || (waits == strength && strength == STRENGTH_POWER))
            return;
        join_waiting();
    }
}

/* Values and the signs between them: up to a sign that is none of these. */
static NEVER_INLINE void binary_value(void)
{
    const uint32_t waiting_before = plain->waiting_count;
    for (;;) {
        operand();
        if (plain->waiting_count == waiting_before && assigned_sign(reader->word.kind))
            set_value();
        else
            plain_load();
        const uint32_t sign = without_loose(reader->word.kind);
        const unsigned strength = strength_of(sign);
        if (reader->word.known == W_IN || reader->word.known == W_INSTANCEOF)
            plain_give_up();
        join_stronger(waiting_before, strength);
        if (reader->failed || !strength)
            return;
        next_word();
        if (strength > STRENGTH_AND) {
            plain_settle();
            if (plain->value.kind != KIND_NUMBER)
                plain_use();
            plain_push(sign);
        } else {
            begin_logical(sign);
        }
        plain->waiting[plain->waiting_count - 1u].strength = (uint8_t)strength;
    }
}

/* One side of ? : goes to `place`. */
static void move_side(unsigned kind, unsigned place)
{
    if (kind == KIND_NUMBER)
        plain_use();
    else if (plain->value.kind != kind)
        plain_give_up();
    plain_move_into(place);
}

/* An expression without commas. a ? b : c, where c may be another: a loop, for a long row of them costs no depth. */
NEVER_INLINE void plain_assignment(void)
{
    const uint32_t waiting_before = plain->waiting_count;
    unsigned done = 0, place = 0, kind = KIND_NUMBER;
    if (!enter_level())
        return;
    binary_value();
    while (!reader->failed && accept('?')) {
        const unsigned otherwise = plain_jump_if(0);
        if (!place)
            place = plain_new_place();
        plain_assignment();
        if (!done && plain_is_array(plain->value.kind))
            kind = plain->value.kind;
        move_side(kind, place);
        done = plain_emit(PLAIN_JMP, done, 0, 0);
        expect(':');
        plain_aim_here(otherwise);
        plain_start_label();
        binary_value();
    }
    plain->waiting_count = waiting_before;
    if (place) {
        move_side(kind, place);
        plain_aim_here(done);
        plain_set(kind, place, IS_TEMPORARY);
    }
    leave_level();
}

/* Nobody wants the value: x++ needs no copy of what x was. */
NEVER_INLINE void plain_unused(void)
{
    struct operation *const last = &plain->code[plain->count - 1u];
    const int is_copy = plain->value.flags & IS_COPY && plain->label + 1u < plain->count && !reader->failed;
    if (!is_copy || last[-1].kind != PLAIN_MOV || last[-1].a != plain->value.place)
        return;
    last[-1] = last[0];
    plain->count--;
    reader->low -= sizeof(struct operation);
}

/* .. and with commas: the last one counts. */
NEVER_INLINE void plain_expression(void)
{
    plain_assignment();
    while (accept(',')) {
        plain_unused();
        plain_assignment();
    }
}

/* Over an expression, to the , ; or closing bracket after it. */
NEVER_INLINE void plain_skip_value(void)
{
    for (int depth = 0; reader->word.kind != T_END; next_word()) {
        const uint32_t kind = reader->word.kind;
        const int change = nesting(kind);
        if (!depth && (change < 0 || kind == ',' || kind == ';'))
            return;
        depth += change;
    }
}
