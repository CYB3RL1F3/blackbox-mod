/*
 * Level 2: functions that begin and end (2.13, script_machine.h). Those that wait for each other are machine->calls[];
 * their values are on one stack, each one's right where its caller put what it is given. Nothing here calls the
 * interpreter but call_from_job(), and that one is called while no function runs: however deep a script goes, the stack
 * in C does not grow. Bank 2, leaf code.
 */
#include "scripts/script_machine.h"

#define SPARE_PLACES 6u /* .. there are always so many above them: for a `get`, a valueOf, for a native's values */

/* ---- begin ---- */
/* The function's places begin at stack[at], where it, `this` and `given` values are. */
int put_frame(struct machine *machine, uint32_t at, unsigned function, uint32_t given)
{
    const struct function_record *const record = &machine->functions[function];
    const uint32_t kept = record->flags & FUNCTION_WANTS_LIST ? given : 0, top = at + record->place_count + kept;
    struct call *const call = machine->call + 1;
    if (call > &machine->calls[SC_DEPTH] || top + SPARE_PLACES > STACK_PLACES)
        return stop_run(machine, SC_E_CALLS);
    cell *const places = &machine->stack[at];
    for (uint32_t i = kept; i--;) /* all it is given once more, after its own places: for a list of them */
        places[record->place_count + i] = places[FIRST_GIVEN + i];
    for (uint32_t i = given; i < record->parameter_count; i++)
        places[FIRST_GIVEN + i] = UNDEFINED;
    call->promise = NO_VALUE;
    call->next = OPERATIONS_OF(machine->program) + record->start;
    call->frame = (uint16_t)at;
    call->top = (uint16_t)top;
    call->function = (uint16_t)function;
    call->given = (uint16_t)given;
    call->state = 0;
    machine->call = call;
    machine->top = top;
    machine->bases[FRAME] = (char *)places;
    return take_quarters(machine, record->quarters + QUARTERS_A_GIVEN * kept) ? CALL_BEGUN : FAILED;
}

/* One of the script's own functions begins. A class may only be called by `new` or `super`. */
int begin_script_function(struct machine *machine, uint32_t at, uint32_t count, uint32_t to, unsigned kind)
{
    const cell function = machine->stack[at], that = machine->stack[at + 1u];
    const uint32_t number = function_number(machine, function);
    if (machine->functions[number].flags & FUNCTION_CLASS && tag_of(that) != TAG_OBJECT)
        return throw_error(machine, SC_E_NOTFUNC, WORD_VALUE(machine->functions[number].name));
    if (!put_frame(machine, at, number, count))
        return FAILED;
    machine->call->result = (uint16_t)to;
    machine->call->kind = (uint8_t)kind;
    return CALL_BEGUN;
}

/* f(...list): its items take its place on the stack. */
int32_t spread_given(struct machine *machine, uint32_t at)
{
    const cell list = machine->stack[at + FIRST_GIVEN];
    const uint32_t count = length_of(machine, list);
    if (at + FIRST_GIVEN + count + SPARE_PLACES > STACK_PLACES) {
        stop_run(machine, SC_E_CALLS);
        return -1;
    }
    copy_items(machine, &machine->stack[at + FIRST_GIVEN], list, 0, count);
    return (int32_t)count;
}

/* f.bind(x, 1): x and 1 come before what it is given now. -> how many it is given then; -1: too many */
static int32_t take_bound(struct machine *machine, uint32_t at, uint32_t count)
{
    cell *const places = &machine->stack[at];
    const struct block *const bound = block_of(machine, places[0]);
    const uint32_t first = slots_of(bound) - BOUND_SLOTS;
    if (at + FIRST_GIVEN + count + first + SPARE_PLACES > STACK_PLACES) {
        stop_run(machine, SC_E_CALLS);
        return -1;
    }
    count_quarters(machine, QUARTERS_A_GIVEN * (count + first));
    for (uint32_t i = count; i--;)
        places[FIRST_GIVEN + first + i] = places[FIRST_GIVEN + i];
    for (uint32_t i = 0; i < first; i++)
        places[FIRST_GIVEN + i] = bound->slot[BOUND_SLOTS + i];
    places[1] = bound->slot[BOUND_THIS];
    places[0] = bound->slot[BOUND_FUNCTION];
    return (int32_t)(count + first);
}

/* f.call(x, 1, 2), f.apply(x, [1, 2]): f, x and the values move to where f.call was -> how many; -1: too many */
static int32_t take_called(struct machine *machine, uint32_t at, uint32_t count)
{
    cell *const places = &machine->stack[at];
    const int is_apply = low_of(places[0]) == W_APPLY;
    places[0] = places[1];
    places[1] = count ? places[FIRST_GIVEN] : UNDEFINED;
    for (uint32_t i = 1; i < count; i++)
        places[FIRST_GIVEN + i - 1u] = places[FIRST_GIVEN + i];
    if (is_apply)
        return count > 1u ? spread_given(machine, at) : 0;
    return count ? (int32_t)count - 1 : 0;
}

/* f.bind(x, 1) */
static int bind_function(struct machine *machine, uint32_t at, uint32_t count, cell *to)
{
    const uint32_t first = count > 1u ? count - 1u : 0;
    if (!reserve(machine, BLOCK_BYTES(BOUND_SLOTS + first)))
        return 0;
    const cell *const places = &machine->stack[at];
    const cell bound = new_values(machine, TAG_BOUND, BOUND_SLOTS + first, BOUND_CALL);
    struct block *const block = block_of(machine, bound);
    block->slot[BOUND_FUNCTION] = places[1];
    block->slot[BOUND_THIS] = count ? places[FIRST_GIVEN] : UNDEFINED;
    for (uint32_t i = 0; i < first; i++)
        block->slot[BOUND_SLOTS + i] = places[FIRST_GIVEN + 1u + i];
    *to = bound;
    return 1;
}

/* A function built in: it runs here and now. */
static int run_native(struct machine *machine, uint32_t at, uint32_t count, uint32_t to, unsigned kind)
{
    cell *const places = &machine->stack[at];
    const uint32_t top = machine->top, needed = at + FIRST_GIVEN + (count > GIVEN_AT_LEAST ? count : GIVEN_AT_LEAST);
    const struct native_call call = {places + FIRST_GIVEN, count, places};
    const cell function = places[0];
    int is_done;
    for (uint32_t i = count; i < GIVEN_AT_LEAST; i++)
        places[FIRST_GIVEN + i] = UNDEFINED;
    if (needed > top)
        machine->top = needed;
    if (tag_of(function) == TAG_BOUND)
        is_done = call_resolver(machine, function, call.given);
    else if (function == NATIVE_VALUE(W_BIND))
        is_done = bind_function(machine, at, count, places);
    else
        is_done = call_native(machine, function, &call);
    if (is_done && kind != CALL_SETTER && kind != CALL_EXECUTOR)
        machine->stack[to] = places[0];
    machine->top = top;
    if (!is_done)
        return FAILED;
    return kind == CALL_ENTRY ? RUN_ENDED : DONE;
}

/* A value is called, whatever it is. f.call, f.apply and a bound function are first turned into what they stand for. */
int begin_call(struct machine *machine, uint32_t at, uint32_t count, uint32_t to, unsigned kind)
{
    for (;;) {
        const cell function = machine->stack[at];
        const uint32_t tag = tag_of(function);
        int32_t given = 0;
        if (tag == TAG_FUNCTION || tag == TAG_CLOSURE)
            return begin_script_function(machine, at, count, to, kind);
        if (function == NATIVE_VALUE(W_CALL) || function == NATIVE_VALUE(W_APPLY))
            given = take_called(machine, at, count);
        else if (tag == TAG_BOUND && block_of(machine, function)->aux == BOUND_CALL)
            given = take_bound(machine, at, count);
        else if (tag == TAG_NATIVE || tag == TAG_BOUND)
            return run_native(machine, at, count, to, kind);
        else
            return throw_error(machine, SC_E_NOTFUNC, called_name(machine, function));
        if (given < 0 || !take_quarters(machine, QUARTERS_TO_CALL_OTHER))
            return FAILED;
        count = (uint32_t)given;
    }
}

/* ---- new ---- */
/* new Promise(f): f runs with the two functions that settle it; the promise is the result, whatever f gives. */
static int begin_executor(struct machine *machine, uint32_t at, uint32_t count)
{
    cell *const promise = &machine->stack[at], *const places = &machine->stack[machine->top];
    const cell executor = count ? machine->stack[at + FIRST_GIVEN] : UNDEFINED;
    if (!is_function(executor))
        return throw_error(machine, SC_E_NOTFUNC, WORD_VALUE(type_word(executor)));
    machine->held.list = executor;
    if (!new_promise(machine, promise) || !bind_resolver(machine, promise, BOUND_RESOLVE, &machine->held.item)
        || !bind_resolver(machine, promise, BOUND_REJECT, &machine->held.other))
        return FAILED;
    places[0] = machine->held.list;
    places[1] = UNDEFINED;
    places[FIRST_GIVEN] = machine->held.item;
    places[FIRST_GIVEN + 1u] = machine->held.other;
    return begin_call(machine, machine->top, 2, at, CALL_EXECUTOR);
}

/* new X(..): the object is made here, X fills it. An error for what can't be made. */
int begin_new(struct machine *machine, uint32_t at, uint32_t count)
{
    cell *const places = &machine->stack[at];
    const cell class = places[0];
    const uint32_t tag = tag_of(class), likely_fields = 4;
    const struct native_call call = {places + FIRST_GIVEN, count, places};
    if (class == NATIVE_VALUE(W_PROMISE))
        return begin_executor(machine, at, count);
    if (tag == TAG_NATIVE && low_of(class) >= W_COUNT) /* Object.keys and the like, with their owner */
        return throw_error(machine, SC_E_NOTNEW, WORD_VALUE(low_of(class) & 0xffffu));
    if (tag == TAG_NATIVE) {
        for (uint32_t i = count; i < GIVEN_AT_LEAST; i++)
            places[FIRST_GIVEN + i] = UNDEFINED;
        return new_native(machine, low_of(class), &call);
    }
    if (tag != TAG_FUNCTION && tag != TAG_CLOSURE)
        return throw_error(machine, SC_E_NOTNEW, called_name(machine, class));
    const uint32_t number = tag == TAG_FUNCTION ? low_of(class) : block_of(machine, class)->aux >> 16;
    const unsigned flags = machine->functions[number].flags;
    if (flags & (FUNCTION_ARROW | FUNCTION_ASYNC) || (flags & FUNCTION_METHOD && !(flags & FUNCTION_CLASS)))
        return throw_error(machine, SC_E_NOTNEW, WORD_VALUE(machine->functions[number].name));
    const cell *const prototype = own_field(machine, class, WORD_VALUE(W_PROTOTYPE));
    machine->held.item = prototype ? *prototype : UNDEFINED;
    if (!new_object(machine, &machine->held.item, likely_fields, &places[1]))
        return FAILED;
    return begin_script_function(machine, at, count, at, CALL_NEW);
}

/* A `get`, a `set` or a toString of the script's own runs, on places above all that are in use. */
int begin_member_call(struct machine *machine, const cell *function, const cell *owner, const cell *value, uint32_t to,
    unsigned kind)
{
    cell *const places = &machine->stack[machine->top];
    const cell one = *function, that = *owner, given = value ? *value : UNDEFINED;
    count_quarters(machine, QUARTERS_TO_CALL_MEMBER);
    places[0] = one;
    places[1] = that;
    places[FIRST_GIVEN] = given;
    return begin_call(machine, machine->top, value != 0, to, kind);
}

/* ---- end ---- */
static int is_object(cell value)
{
    return tag_of(value) == TAG_FUNCTION || (tag_of(value) >= TAG_HEAP && tag_of(value) != TAG_TEXT);
}

/* The function that runs is over: its caller goes on, with its result where it wants it. */
int end_call(struct machine *machine, const cell *value)
{
    const struct call *const call = machine->call;
    const unsigned kind = call->kind;
    const uint32_t to = call->result;
    cell result = value ? *value : UNDEFINED;
    if (kind == CALL_NEW && !is_object(result))
        result = machine->stack[call->frame + 1u];
    machine->call--;
    machine->top = machine->call->top;
    machine->bases[FRAME] = (char *)&machine->stack[machine->call->frame];
    if (value && kind != CALL_SETTER && kind != CALL_EXECUTOR)
        machine->stack[to] = result;
    return kind == CALL_ENTRY ? RUN_ENDED : CALL_BEGUN;
}

/* An async function has its value, or an error nobody in it wants: that goes to its promise. */
int end_async_call(struct machine *machine, const cell *value, unsigned state)
{
    struct call *const call = machine->call;
    const int is_answered = call->state & CALL_IS_ANSWERED;
    machine->held.item = *value;
    if (call->promise == NO_VALUE && !new_promise(machine, &call->promise))
        return FAILED;
    machine->held.list = call->promise;
    if (state == PROMISE_REJECTED)
        machine->held.thrown = UNDEFINED;
    if (!settle(machine, &machine->held.list, &machine->held.item, state))
        return FAILED;
    return end_call(machine, is_answered ? 0 : &machine->held.list);
}

/* A call that comes from no line of the script: the engine's, a timer's, a promise's. It runs to its end. */
int call_from_job(struct machine *machine, uint32_t count)
{
    const int begun = begin_call(machine, 0, count, 0, CALL_ENTRY);
    if (begun != CALL_BEGUN)
        return begun;
    return run_machine(machine);
}
