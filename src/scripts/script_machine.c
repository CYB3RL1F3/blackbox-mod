/*
 * Level 2's interpreter (2.13, script_machine.h, script_op.h): its loop, an instance's beginning, and a call of the
 * engine's. Bank 2, leaf code: it calls nobody but SCRIPT's own files. It runs in the audio task.
 *
 * The loop does by itself what the common operations are most of the time: numbers, places, a field that is where it
 * was before, an item of a list. All other cases, and all other operations, are run_operation()'s: what is here is only
 * quicker, never different (SLOW_ONLY: the tests run it without).
 *
 * What keeps the unit safe: every way back in a loop and every call takes its weight from the run's budget
 * (machine->quarters), what costs more than its operation takes more (script_costs.h); the memory is the instance's
 * own, and full it is an error; functions that wait for each other are not on the stack in C.
 */
#include "scripts/script_machine.h"

/* ---- the loop ---- */
#define KIND_BITS 127u /* of an operation's first half: what is no operation is run_operation()'s too, which says so \
                        */

#ifdef __arm__
/* The next operation: its two halves. */
#define FETCH() \
    __asm__("ldrd %0, %1, [%2], #8" : "=r"(first), "=r"(second), "+r"(next) : "m"(*(const uint32_t (*)[2])next))
#else
#define FETCH() \
    do { \
        first = next[0]; \
        second = next[1]; \
        next += 2; \
    } while (0)
#endif
#ifdef SLOW_ONLY
#define NEXT \
    do { \
        FETCH(); \
        goto slowly; \
    } while (0)
#else
#define NEXT \
    do { \
        FETCH(); \
        goto *labels[first & KIND_BITS]; \
    } while (0)
#endif
#define OPERAND_A (first >> 16)
#define OPERAND_B (second & 0xffffu)
#define OPERAND_C (second >> 16)
#define HINT (first >> 8 & 0xffu)

/* An operand, as a value or as a number. */
#define PLACE(operand) (machine->bases[(operand) & 3u] + ((operand) & ~3u))
#define VALUE(operand) (*(const cell *)(const void *)PLACE(operand))
#define NUMBER(operand) (*(const number_cell *)(const void *)PLACE(operand))
#define RESULT (*(cell *)(void *)(frame + OPERAND_A))
#define RESULT_NUMBER (*(number_cell *)(void *)(frame + OPERAND_A))

/* A number that comes out as a number; if it does not, something was a text or the like: the long way. */
#define GIVE_NUMBER(expression) \
    do { \
        const double result = (expression); \
        if (__builtin_expect(result != result, 0)) \
            goto slowly; \
        RESULT_NUMBER = result; \
        NEXT; \
    } while (0)

#define JUMP() (next += 2 * (int32_t)(int16_t)OPERAND_A)
#define STAY() ((void)0)
#define GIVE_TRUE() (RESULT = from_boolean(1))
#define GIVE_FALSE() (RESULT = from_boolean(0))

/* is_so, is_not: both false if one of the two is no number: the long way. */
#define COMPARE(is_so, is_not, when_so, when_not) \
    do { \
        const double left = NUMBER(OPERAND_B), right = NUMBER(OPERAND_C); \
        if (is_so) { \
            when_so(); \
            NEXT; \
        } \
        if (!(is_not)) \
            goto slowly; \
        when_not(); \
        NEXT; \
    } while (0)
#define LESS(when_so, when_not) COMPARE(left < right, left >= right, when_so, when_not)
#define LESS_OR_EQUAL(when_so, when_not) COMPARE(left <= right, left > right, when_so, when_not)
#define EQUAL(when_so, when_not) COMPARE(left == right, left < right || left > right, when_so, when_not)

/* A test of one value: a boolean or a number here. */
#define TEST(when_so, when_not) \
    do { \
        const cell value = VALUE(OPERAND_B); \
        const double number = as_number(value); \
        const int is_boolean = tag_of(value) == TAG_BOOLEAN; \
        if (!is_boolean && number != number) \
            goto slowly; \
        if (is_boolean ? low_of(value) != 0 : number != 0) \
            when_so(); \
        else \
            when_not(); \
        NEXT; \
    } while (0)
#define JUMP_IF(test) \
    do { \
        const cell value = VALUE(OPERAND_B); \
        if (test) \
            JUMP(); \
        NEXT; \
    } while (0)

/* A list, or what the engine gives as one. */
INLINE int is_row(cell value)
{
    return tag_of(value) == TAG_LIST || tag_of(value) == TAG_SOUND;
}

/* The place of a list's item; 0: it is no list, or no item of it. */
INLINE cell *quick_item(const struct machine *machine, cell list, double number)
{
    const uint32_t at = as_index(number);
    if (tag_of(list) != TAG_LIST)
        return 0;
    const struct block *const block = block_of(machine, list);
    return at < block->aux && (double)at == number ? &inside_of(machine, block)[at] : 0;
}

/* The place of an object's field, if it is the one the operation found it in last time; 0: it is not, or it is a
   `get`. */
INLINE cell *quick_field(const struct machine *machine, cell object, uint32_t hint, uint32_t name)
{
    if (tag_of(object) != TAG_OBJECT)
        return 0;
    const struct block *const block = block_of(machine, object);
    if (hint >= block->aux) /* (a frozen one has a higher bit there: it may be read here, never set) */
        return 0;
    cell *const pair = &inside_of(machine, block)[2u * hint];
    return pair[0] == WORD_VALUE(name) && tag_of(pair[1]) != TAG_ACCESSOR ? &pair[1] : 0;
}

#pragma GCC push_options
#pragma GCC optimize("O2", "no-crossjumping")

/* From where machine->call is until the function a job began has ended. */
int run_machine(struct machine *machine)
{
#define SC_LABEL(name, weight) &&do_##name,
    static const void *const labels[KIND_BITS + 1u] = {FULL_OPERATIONS(SC_LABEL)[FULL_COUNT... KIND_BITS] = &&slowly};
#undef SC_LABEL
    char *frame;
    const uint32_t *next;
    uint32_t first, second;
    int result;
again:
    frame = machine->bases[FRAME];
    next = (const uint32_t *)(const void *)machine->call->next;
    NEXT;

do_MOV:
    RESULT = VALUE(OPERAND_B);
    NEXT;
do_STO:
    *(cell *)(void *)PLACE(OPERAND_A) = VALUE(OPERAND_B);
    NEXT;
do_GETB:
    RESULT = block_of(machine, VALUE(OPERAND_B))->slot[0];
    NEXT;
do_SETB:
    block_of(machine, VALUE(OPERAND_A))->slot[0] = VALUE(OPERAND_B);
    NEXT;
do_GETU: {
    const struct block *const function = block_of(machine, *(const cell *)(const void *)frame);
    RESULT = block_of(machine, function->slot[CLOSURE_SEES + OPERAND_B])->slot[0];
    NEXT;
}
do_SETU: {
    const struct block *const function = block_of(machine, *(const cell *)(const void *)frame);
    block_of(machine, function->slot[CLOSURE_SEES + OPERAND_A])->slot[0] = VALUE(OPERAND_B);
    NEXT;
}

do_ADD:
    GIVE_NUMBER(NUMBER(OPERAND_B) + NUMBER(OPERAND_C));
do_SUB:
    GIVE_NUMBER(NUMBER(OPERAND_B) - NUMBER(OPERAND_C));
do_MUL:
    GIVE_NUMBER(NUMBER(OPERAND_B) * NUMBER(OPERAND_C));
do_DIV:
    GIVE_NUMBER(NUMBER(OPERAND_B) / NUMBER(OPERAND_C));
do_MOD: {
    const double left = NUMBER(OPERAND_B), right = NUMBER(OPERAND_C);
    if (__builtin_expect(remainder_quarters(left, right), 0))
        goto slowly;
    GIVE_NUMBER(remainder_of(left, right));
}
do_MIN: {
    const double left = NUMBER(OPERAND_B), right = NUMBER(OPERAND_C);
    if (left != left || right != right)
        goto slowly;
    GIVE_NUMBER(left < right ? left : right);
}
do_MAX: {
    const double left = NUMBER(OPERAND_B), right = NUMBER(OPERAND_C);
    if (left != left || right != right)
        goto slowly;
    GIVE_NUMBER(left > right ? left : right);
}
do_NEG:
    GIVE_NUMBER(-NUMBER(OPERAND_B));
do_NUM:
    GIVE_NUMBER(NUMBER(OPERAND_B));
do_FN: {
    const double number = NUMBER(OPERAND_B);
    if (number != number)
        goto slowly;
    GIVE_NUMBER(math_of_one(OPERAND_C, number));
}
do_RAND:
    RESULT_NUMBER = next_random(&machine->instance->random);
    NEXT;

do_NOT:
    TEST(GIVE_FALSE, GIVE_TRUE);
do_LT:
    LESS(GIVE_TRUE, GIVE_FALSE);
do_LE:
    LESS_OR_EQUAL(GIVE_TRUE, GIVE_FALSE);
do_EQ:
    EQUAL(GIVE_TRUE, GIVE_FALSE);
do_NE:
    EQUAL(GIVE_FALSE, GIVE_TRUE);
do_JF:
    TEST(STAY, JUMP);
do_JT:
    TEST(JUMP, STAY);
do_JLT:
    LESS(JUMP, STAY);
do_JNLT:
    LESS(STAY, JUMP);
do_JLE:
    LESS_OR_EQUAL(JUMP, STAY);
do_JNLE:
    LESS_OR_EQUAL(STAY, JUMP);
do_JEQ:
    EQUAL(JUMP, STAY);
do_JNE:
    EQUAL(STAY, JUMP);
do_JDEF:
    JUMP_IF(tag_of(value) != TAG_UNDEFINED);
do_JUNDEF:
    JUMP_IF(tag_of(value) == TAG_UNDEFINED);
do_JNIL:
    JUMP_IF(is_nothing(value));
do_JNNIL:
    JUMP_IF(!is_nothing(value));
do_JMP:
    JUMP();
    NEXT;
do_TURN:
    if (machine->quarters < (int32_t)OPERAND_B)
        goto slowly;
    count_quarters(machine, OPERAND_B);
    JUMP();
    NEXT;

do_GET: {
    const cell *const field = quick_field(machine, VALUE(OPERAND_B), HINT, OPERAND_C);
    if (!field)
        goto list_length;
    RESULT = *field;
    NEXT;
}
list_length: {
    const cell list = VALUE(OPERAND_B);
    if (OPERAND_C != W_LENGTH || !is_row(list))
        goto slowly;
    GIVE_NUMBER((double)length_of(machine, list));
}
do_SET: {
    cell *const field = quick_field(machine, VALUE(OPERAND_A), HINT, OPERAND_B);
    if (!field || block_of(machine, VALUE(OPERAND_A))->aux > 0xffffu)
        goto slowly;
    *field = VALUE(OPERAND_C);
    NEXT;
}
do_GETX: {
    const cell *const item = quick_item(machine, VALUE(OPERAND_B), NUMBER(OPERAND_C));
    if (!item)
        goto sound_item;
    RESULT = *item;
    NEXT;
}
sound_item: {
    const cell list = VALUE(OPERAND_B);
    const double number = NUMBER(OPERAND_C);
    const uint32_t at = as_index(number);
    if (!is_row(list) || (double)at != number || at >= length_of(machine, list))
        goto slowly;
    count_quarters(machine, QUARTERS_A_SOUND_ITEM);
    RESULT = item_of(machine, list, at);
    NEXT;
}
do_SETX: {
    cell *const item = quick_item(machine, VALUE(OPERAND_A), NUMBER(OPERAND_B));
    if (!item)
        goto slowly;
    *item = VALUE(OPERAND_C);
    NEXT;
}

do_CALL: {
    const uint32_t at = machine->call->frame + (OPERAND_A >> 3), tag = tag_of(machine->stack[at]);
    if (tag != TAG_FUNCTION && tag != TAG_CLOSURE)
        goto slowly;
    machine->call->next = (const struct operation *)(const void *)next;
    result = begin_script_function(machine, at, OPERAND_B, at, CALL_PLAIN);
    goto go_on;
}
do_RET: {
    const cell value = VALUE(OPERAND_B);
    result = end_call(machine, &value);
    goto go_on;
}

do_END:
do_LDK:
do_GETG:
do_SETG:
do_BOX:
do_POW:
do_AND:
do_OR:
do_XOR:
do_SHL:
do_SHR:
do_USHR:
do_IMUL:
do_LQ:
do_LN:
do_ATAN2:
do_HYPOT:
do_GETM:
do_DEL:
do_HAS:
do_INST:
do_TYPE:
do_CALLV:
do_NEW:
do_NEWV:
do_RETA:
do_AWAIT:
do_ARR:
do_OBJ:
do_ADDA:
do_ADDL:
do_ADDO:
do_PUT:
do_LIST:
do_REST:
do_ARGS:
do_FUNC:
do_CLASS:
do_DEF:
do_SUPER:
do_SETSUP:
do_PARENT:
do_INIT:
do_ITER:
do_NEXT:
do_KEYS:
do_CAT:
do_THROW:
do_ENDF:
slowly:
    machine->call->next = (const struct operation *)(const void *)next;
    result = run_operation(machine, machine->call->next - 1);
    if (result == DONE)
        NEXT;
go_on:
    if (result == FAILED)
        result = find_catch(machine);
    if (result == CALL_BEGUN)
        goto again;
    return result;
}

#pragma GCC pop_options

/* ---- an instance's beginning ---- */
static struct machine *machine_of(struct sc_inst *instance)
{
    return (struct machine *)(void *)((char *)instance + MACHINE_AT);
}

/* Every byte that is ever read is written here first. */
static void clear_machine(const struct sc_prog *program, struct sc_inst *instance)
{
    struct machine *const machine = machine_of(instance);
    cell *const held = &machine->held.thrown;
    machine->result = machine->spare = NOT_A_NUMBER;
    machine->bases[FRAME] = (char *)machine->stack;
    machine->bases[GLOBAL] = (char *)machine->globals;
    machine->bases[CONSTANT] = (char *)CONSTANTS_OF(program);
    machine->bases[HOST] = (char *)instance->v;
    machine->program = program;
    machine->functions = FUNCTIONS_OF(program);
    machine->instance = instance;
    machine->call = machine->calls;
    machine->error = machine->error_at = machine->top = machine->timer_count = 0;
    machine->beats = 0;
    machine->last_beats = machine->start = NO_NUMBER;
    machine->now[TIMER_SECONDS] = machine->now[TIMER_BEATS] = 0;
    machine->error_words[0] = 0;
    for (uint32_t i = 0; i < sizeof machine->held / sizeof(cell); i++)
        held[i] = UNDEFINED;
    for (uint32_t i = 0; i < STACK_PLACES; i++)
        machine->stack[i] = UNDEFINED;
    for (uint32_t i = 0; i < program->variable_count; i++)
        machine->globals[i] = UNDEFINED;
    machine->calls[0].promise = NO_VALUE;
    machine->calls[0].next = OPERATIONS_OF(program);
    machine->calls[0].frame = machine->calls[0].top = machine->calls[0].function = 0;
    clear_heap(machine);
}

/* An error that got as far as here is the script's end. `given`: the quarters it had. */
static int end_run(struct machine *machine, int32_t given, int is_done)
{
    if (!is_done && !machine->error)
        stop_with_words(machine);
    machine->instance->used = TO_STEPS((uint32_t)(given - machine->quarters - machine->quarters_later));
    return (int)machine->error;
}

/* export default x: is x a function? */
static int has_main(struct machine *machine)
{
    const cell main = machine->globals[machine->program->main_place];
    const int is_class = tag_of(main) == TAG_CLOSURE
                         && machine->functions[function_number(machine, main)].flags & FUNCTION_CLASS;
    return (is_function(main) && !is_class) || stop_run(machine, SC_E_NOFUNC);
}

/* The files' own lines: function 0. */
int init_full(const struct sc_prog *program, struct sc_inst *instance, int32_t limit, const struct sc_card *card)
{
    struct machine *const machine = machine_of(instance);
    clear_machine(program, instance);
    machine->quarters = 0;
    machine->quarters_later = limit * QUARTERS;
    machine->card = card;
    int is_done = put_frame(machine, 0, 0, 0);
    if (is_done) {
        machine->call->result = 0;
        machine->call->kind = CALL_ENTRY;
        is_done = run_machine(machine);
    }
    is_done = is_done && run_jobs(machine) && refuse_unheard(machine) && has_main(machine);
    machine->card = 0;
    return end_run(machine, limit * QUARTERS, is_done);
}

/* ---- a call of the engine's ---- */
/* The time that went by: seconds from the first call on; beats only forwards, while it plays. */
static void note_time(struct machine *machine)
{
    const double *const given = machine->instance->v;
    const double beats = given[SC_BEATS], passed = beats - machine->last_beats;
    if (machine->start != machine->start)
        machine->start = given[SC_NOW];
    if (passed > 0)
        machine->beats += passed;
    machine->last_beats = beats;
    machine->now[TIMER_SECONDS] = given[SC_NOW] - machine->start;
    machine->now[TIMER_BEATS] = machine->beats;
}

/* What the script's function gave, as the number the engine asks for; 0: it is none. */
static int take_result(struct machine *machine, cell value)
{
    if (tag_of(value) == TAG_LIST || tag_of(value) == TAG_SOUND) { /* as at level 1: the last of its numbers */
        const uint32_t length = length_of(machine, value);
        value = length ? item_of(machine, value, length - 1u) : NOT_A_NUMBER;
    }
    if (is_nothing(value))
        value = NOT_A_NUMBER;
    if (!is_number(value) && tag_of(value) != TAG_BOOLEAN)
        return stop_with_type(machine, value);
    machine->result = from_number(to_number(machine, value));
    return 1;
}

/* export default (audio, clock, note) => .. */
static int call_main(struct machine *machine)
{
    cell *const places = machine->stack;
    const uint32_t given = 3;
    places[0] = machine->globals[machine->program->main_place];
    places[1] = UNDEFINED;
    for (uint32_t i = 0; i < given; i++)
        places[2u + i] = tagged(TAG_HOST, i);
    if (!call_from_job(machine, given))
        return 0;
    if (tag_of(places[0]) != TAG_PROMISE)
        return take_result(machine, places[0]);
    machine->held.pending = places[0];
    return 1;
}

/* The promise the function gave: once it is done its value is the result, and the function's turn comes again. */
static int look_at_pending(struct machine *machine)
{
    const cell pending = machine->held.pending;
    if (is_nothing(pending) || (block_of(machine, pending)->aux & PROMISE_STATE) != PROMISE_DONE)
        return 1;
    machine->held.pending = UNDEFINED;
    return take_result(machine, block_of(machine, pending)->slot[PROMISE_VALUE]);
}

/* Level 2's sc_call: the timers and promises that are due, then the function, or the promise it has given. */
int run_full(const struct sc_prog *program, struct sc_inst *instance, int32_t limit)
{
    struct machine *const machine = machine_of(instance);
    if (machine->program != program)
        return SC_E_DAMAGED;
    machine->quarters = limit * QUARTERS;
    machine->quarters_later = 0;
    machine->error = 0;
    note_time(machine);
    int is_done = run_timers(machine) && run_jobs(machine);
    if (is_done && is_nothing(machine->held.pending))
        is_done = call_main(machine) && run_jobs(machine);
    is_done = is_done && look_at_pending(machine) && refuse_unheard(machine);
    return end_run(machine, limit * QUARTERS, is_done);
}
