/*
 * SCRIPT's reader, level 1: the value being read, and what waits for it (2.13, script_plain.h). Bank 2, leaf code, disk
 * task only.
 */
#include "scripts/script_plain.h"

/* ---- what it is ---- */
NEVER_INLINE void plain_set(unsigned kind, unsigned operand, unsigned flags)
{
    struct plain_value *const value = &plain->value;
    value->symbol = 0;
    value->kind = (uint8_t)kind;
    value->flags = (uint8_t)flags;
    value->place = (uint16_t)operand;
    value->index = 0;
    value->made_at = (uint16_t)plain->count;
    value->if_false = value->if_true = 0;
}

/* The value is a number the reader knows. */
NEVER_INLINE void plain_set_number(double number)
{
    plain_set(KIND_NUMBER, plain_number(number), IS_CONSTANT);
}

/* b operation c, in a place of its own. */
NEVER_INLINE unsigned plain_work_out(unsigned operation, unsigned b, unsigned c)
{
    const unsigned place = plain_new_place();
    plain_emit(operation, place, b, c);
    plain_set(KIND_NUMBER, place, IS_TEMPORARY);
    return place;
}

/* A list, or a list of lists. */
int plain_is_array(unsigned kind)
{
    return kind == KIND_ARRAY || kind == KIND_ARRAYS;
}

/* A number known now. */
int plain_is_known(const struct plain_value *value)
{
    return value->kind == KIND_NUMBER && value->place >= PLAIN_CONSTANT && !(value->if_false | value->if_true);
}

/* The last operation written is the one that worked the value out, and nobody jumps past it: which operation; 0: no. */
NEVER_INLINE unsigned plain_last_operation(void)
{
    const struct plain_value *const value = &plain->value;
    if (value->kind != KIND_NUMBER || !(value->flags & IS_TEMPORARY) || plain->label == plain->count)
        return 0;
    const struct operation *const last = &plain->code[plain->count - 1u];
    const unsigned changes = plain_operands[last->kind] & (A_SET | A_GET);
    return last->a == value->place && changes == A_SET ? last->kind : 0u;
}

/* .. and it was a comparison. */
int plain_is_test(void)
{
    const unsigned operation = plain_last_operation();
    return (operation >= PLAIN_LT && operation <= PLAIN_NE) || operation == PLAIN_NOT;
}

/* A parameter turns out to be of this kind. */
NEVER_INLINE void plain_becomes(unsigned kind)
{
    struct plain_value *const value = &plain->value;
    const struct symbol *const symbol = value->symbol;
    value->kind = (uint8_t)kind;
    if (!symbol)
        return;
    ((struct symbol *)(uintptr_t)symbol)->kind = (uint8_t)kind;
    struct routine *const routine = symbol->owner;
    for (uint32_t i = 0; routine && i < routine->parameter_count; i++)
        if (routine->places[i] == value->place)
            routine->kinds[i] = (uint8_t)kind;
}

/* ---- as a number ---- */
/* An array's number: read now. */
NEVER_INLINE void plain_load(void)
{
    const struct plain_value *const value = &plain->value;
    const unsigned kind = value->kind;
    if (!(value->flags & IS_ELEMENT))
        return;
    plain_work_out(PLAIN_LDX, value->place, value->index);
    plain->value.kind = (uint8_t)kind;
}

/* A number is needed -> its operand. */
NEVER_INLINE unsigned plain_use(void)
{
    plain_settle();
    if (plain->value.kind == KIND_ANY)
        plain_becomes(KIND_NUMBER);
    if (plain->value.kind == KIND_NUMBER)
        return plain->value.place;
    plain_give_up();
    return CONSTANT_ZERO;
}

/* A number or an array -> its operand. */
NEVER_INLINE unsigned plain_use_any(void)
{
    plain_settle();
    return plain_is_array(plain->value.kind) ? plain->value.place : plain_use();
}

/* The value goes to that place: the operation that made it writes there at once, if it is the last one. */
NEVER_INLINE void plain_move_into(unsigned place)
{
    plain_settle();
    if (plain_last_operation()) {
        plain->code[plain->count - 1u].a = (uint16_t)place;
        return;
    }
    const unsigned from = plain_use_any();
    if (from != place)
        plain_emit(PLAIN_MOV, place, from, 0);
}

/* The jumps that wait for the value: they get it, 0 or 1. */
NEVER_INLINE void plain_settle(void)
{
    struct plain_value *const value = &plain->value;
    plain_load();
    const unsigned if_false = value->if_false, if_true = value->if_true;
    if (!(if_false | if_true))
        return;
    value->if_false = value->if_true = 0;
    const unsigned place = plain_new_place();
    plain_move_into(place);
    unsigned done = plain_emit(PLAIN_JMP, 0, 0, 0);
    if (if_false) {
        plain_aim_here(if_false);
        plain_emit(PLAIN_MOV, place, CONSTANT_ZERO, 0);
        if (if_true)
            done = plain_emit(PLAIN_JMP, done, 0, 0);
    }
    if (if_true) {
        plain_aim_here(if_true);
        plain_emit(PLAIN_MOV, place, CONSTANT_ONE, 0);
    }
    plain_aim_here(done);
    plain_set(KIND_NUMBER, place, IS_TEMPORARY);
}

/* ---- as a test ---- */
/* The comparison just written becomes the jump, taken when it is true (on) or false. */
static unsigned test_into_jump(unsigned on)
{
    const unsigned at = plain->count - 1u;
    struct operation *const test = &plain->code[at];
    const unsigned otherwise = !on; /* a jump and its opposite: number ^ 1 */
    if (test->kind == PLAIN_NOT)    /* x is false when !x is true */
        test->kind = (uint8_t)(PLAIN_JT ^ on);
    else if (test->kind == PLAIN_NE)
        test->kind = (uint8_t)(PLAIN_JNE ^ otherwise);
    else
        test->kind = (uint8_t)((PLAIN_JLT + (test->kind - PLAIN_LT) * 2u) ^ otherwise);
    return at;
}

/* A jump when it is true (on) or false -> a chain, to be placed; what makes it the other way comes here. */
NEVER_INLINE unsigned plain_jump_if(unsigned on)
{
    struct plain_value *const value = &plain->value;
    const unsigned if_false = value->if_false, if_true = value->if_true;
    unsigned jump;
    plain_load();
    if (plain_is_test()) {
        jump = test_into_jump(on);
    } else {
        value->if_false = value->if_true = 0;
        const unsigned tested = plain_use();
        jump = plain_emit(on ? PLAIN_JT : PLAIN_JF, 0, tested, 0);
    }
    if (reader->failed)
        return 0;
    plain->code[jump].a = (uint16_t)(on ? if_true : if_false);
    plain_aim_here(on ? if_false : if_true);
    return jump;
}

/* ---- keeping it ---- */
/* May this operation, written after `value` was named, have changed it? */
static int changes_value(const struct operation *operation, const struct plain_value *value)
{
    if (operation->kind == PLAIN_CALL)
        return value->flags & (IS_RESULT | IS_GLOBAL) || plain->changes_outer;
    if (operation->kind == PLAIN_LOOP)
        return operation->b == value->place;
    return plain_operands[operation->kind] & A_SET && operation->a == value->place;
}

/* .. then it needs a copy, made where it was named. */
NEVER_INLINE void plain_protect(struct plain_value *value)
{
    const int is_variable = value->place >= SC_HOSTS && value->place < PLAIN_CONSTANT;
    uint32_t at = value->made_at;
    if (value->flags & (IS_TEMPORARY | IS_CONSTANT) || !is_variable || reader->failed)
        return;
    while (at < plain->count && !changes_value(&plain->code[at], value))
        at++;
    if (at == plain->count)
        return;
    const unsigned place = plain_new_place();
    plain_insert(value->made_at, &(struct operation){PLAIN_MOV, 0, (uint16_t)place, value->place, 0});
    value->place = (uint16_t)place;
    value->flags = IS_TEMPORARY;
    value->made_at = (uint16_t)plain->count;
}

/* The value has to outlive the next statements: a place nobody else writes. */
NEVER_INLINE void plain_hold(void)
{
    const struct plain_value *const value = &plain->value;
    plain_settle();
    if (value->flags & (IS_TEMPORARY | IS_CONSTANT) || value->place >= PLAIN_CONSTANT)
        return;
    const unsigned place = plain_new_place(), from = plain_use_any(), kind = value->kind;
    plain_emit(PLAIN_MOV, place, from, 0);
    plain_set(kind, place, IS_TEMPORARY);
}

/* The value waits for the one after `sign`. What is waiting does not move: the pointer is good until it is taken
   off. */
NEVER_INLINE struct waiting *plain_push(uint32_t sign)
{
    if (plain->waiting_count >= WAITING_MAX) {
        plain_give_up();
        plain->waiting_count--;
    }
    struct waiting *const waiting = &plain->waiting[plain->waiting_count++];
    waiting->left = plain->value;
    waiting->sign = sign;
    waiting->jump = 0;
    waiting->strength = 0;
    return waiting;
}

/* The last value put aside is wanted. */
struct plain_value *plain_pop(void)
{
    return &plain->waiting[--plain->waiting_count].left;
}
