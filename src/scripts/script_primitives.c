/*
 * Level 2: what an object of the script's own stands for, where a number or a text is wanted: what its valueOf() or its
 * toString() gives (2.13, script_machine.h). That function runs first, and then the operation that asked comes once
 * more. What it gave is kept on the stack until then: in the object's own place if that is only what a call is given,
 * else in one of two places above the function's own (call->state says which are taken). Bank 2, leaf code.
 */
#include "scripts/script_machine.h"

enum { ASKED_PLACES = 2, HAS_BOTH = CALL_HAS_LEFT | CALL_HAS_RIGHT };

/* ---- the script's own valueOf, toString ---- */
/* The function called `name` that the script has written for this object -> *function. */
static int own_function(struct machine *machine, cell value, unsigned name, cell *function)
{
    if (tag_of(value) != TAG_OBJECT)
        return 0;
    count_quarters(machine, QUARTERS_TO_FIND_OWN);
    if (!get_member(machine, value, WORD_VALUE(name), function))
        return 0;
    return tag_of(*function) == TAG_FUNCTION || tag_of(*function) == TAG_CLOSURE;
}

/* What gives this object's text. */
int own_text_function(struct machine *machine, cell value, cell *function)
{
    return own_function(machine, value, W_TOSTRING, function);
}

/* .. its number: what it gives may be a text all the same. */
static int own_number_function(struct machine *machine, cell value, cell *function)
{
    return own_function(machine, value, W_VALUEOF, function) || own_text_function(machine, value, function);
}

/* ---- operations ---- */
/* Does the operation work with its c as well? Those of one value have b only. */
static int takes_two(unsigned operation)
{
    return operation != FULL_NEG && operation != FULL_NUM && operation != FULL_FN;
}

/* a == b: only an object beside a number or a text is asked. */
static int compares_as_is(const struct machine *machine, const struct operation *op)
{
    if (op->kind != FULL_LQ && op->kind != FULL_LN)
        return 0;
    const cell left = *place_of(machine, op->b), right = *place_of(machine, op->c);
    return is_nothing(left) || is_nothing(right) || tag_of(left) == tag_of(right);
}

/* Is there an object among its operands, or one that has been asked? */
static int has_object(const struct machine *machine, const struct operation *op)
{
    return machine->call->state & HAS_BOTH || tag_of(*place_of(machine, op->b)) == TAG_OBJECT
           || (takes_two(op->kind) && tag_of(*place_of(machine, op->c)) == TAG_OBJECT);
}

/* The function runs; its result goes to the place for operand `which`. */
static int ask_operand(struct machine *machine, unsigned which, const cell *function, const cell *object)
{
    struct call *const call = machine->call;
    if (!(call->state & HAS_BOTH)) {
        machine->stack[call->top] = machine->stack[call->top + 1u] = UNDEFINED;
        call->top += ASKED_PLACES;
        machine->top = call->top;
    }
    call->state |= (uint8_t)(CALL_HAS_LEFT << which);
    call->next--;
    return begin_member_call(machine, function, object, 0, call->top - ASKED_PLACES + which, CALL_PLAIN);
}

/* a + b, a < b, -a .. with an object: *plain is the same operation on what its objects stand for. DONE: it is ready;
   else a function runs first. */
int ask_operands(struct machine *machine, const struct operation *op, struct operation *plain)
{
    const struct call *const call = machine->call;
    uint16_t *const operands[ASKED_PLACES] = {&plain->b, &plain->c};
    const unsigned count = takes_two(op->kind) ? 2u : 1u;
    *plain = *op;
    if (!has_object(machine, op) || compares_as_is(machine, op))
        return DONE;
    for (unsigned i = 0; i < count; i++) {
        cell function;
        const cell value = *place_of(machine, *operands[i]);
        if (call->state & CALL_HAS_LEFT << i)
            *operands[i] = (uint16_t)(8u * (call->top - ASKED_PLACES + i - call->frame) | FRAME);
        else if (own_number_function(machine, value, &function))
            return ask_operand(machine, i, &function, &value);
    }
    return DONE;
}

/* The operation is done, or an error came between: the two places are free again. */
void forget_operands(struct machine *machine)
{
    struct call *const call = machine->call;
    if (!(call->state & HAS_BOTH))
        return;
    call->state &= (uint8_t)~HAS_BOTH;
    call->top -= ASKED_PLACES;
    machine->top = call->top;
}

/* ---- functions built in ---- */
enum { WANTS_ANYTHING, WANTS_NUMBERS, WANTS_TEXT };

/* What this function takes. */
static unsigned wanted_values(cell native, cell owner)
{
    const unsigned word = low_of(native);
    const int is_math = (word >= W_SIN && word <= W_HYPOT) || word == W_LOG;
    if (is_text(owner) || word == W_STRING || word == W_PARSEFLOAT || word == W_PARSEINT)
        return WANTS_TEXT;
    return is_math || word == W_NUMBER || word == W_ISNAN || word == W_ISFINITE ? WANTS_NUMBERS : WANTS_ANYTHING;
}

/* String(x), "a".concat(x), Math.sin(x): the function at stack[at] is given an object. DONE: there is none to ask. */
int ask_given(struct machine *machine, uint32_t at, uint32_t count)
{
    const cell *const places = &machine->stack[at];
    const unsigned wanted = wanted_values(places[0], places[1]);
    for (uint32_t i = 2; i < count + 2u && wanted; i++) {
        cell function;
        const cell value = places[i];
        if (tag_of(value) != TAG_OBJECT)
            continue;
        const int is_asked = wanted == WANTS_TEXT ? own_text_function(machine, value, &function)
                                                  : own_number_function(machine, value, &function);
        if (!is_asked)
            continue;
        machine->call->next--;
        return begin_member_call(machine, &function, &value, 0, at + i, CALL_PLAIN);
    }
    return DONE;
}
