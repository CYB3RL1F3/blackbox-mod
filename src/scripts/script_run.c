/*
 * SCRIPT's calls (2.13, script.h) and level 1's interpreter, which runs what script_plain_link.c put together. Bank 2,
 * leaf code. It runs in the audio task, once a block for each script that can not be made ahead.
 *
 * Nothing is looked for, asked for or given back while a level 1 script runs: every value has its place in the instance
 * (script_op.h). An operation costs 12 instructions, of which 8 fetch it, find its places and go to the next. What
 * keeps the unit safe:
 *  - STEPS. Every way back in a loop and every call takes its weight from the steps left; at none left the run stops
 *    (SC_E_LONG). Between two of those the code only goes forward: a script can not hang, whatever it does.
 *  - ARRAYS. Read outside one: no number (NaN). Written outside: stopped (SC_E_PLACE).
 *  - A DAMAGED PROGRAM (RAM written over). Of the number of an operation 6 bits count, and the table has a line for
 *    each: what is no operation stops the run (SC_E_DAMAGED), none leads out of this file, and the check costs nothing.
 */
#include "scripts/script_machine.h"
#include "scripts/script_math.h"

/* Small, but for the interpreter itself: run_plain. */
#pragma GCC optimize("Os", "no-tree-loop-distribute-patterns", "fp-contract=off")

#define NOT_A_NUMBER_HIGH 0x7ff80000u /* a NaN's higher word; its lower one 0: read as an array, an empty one */
#define SAMPLE_RATE 48000.0

/* ---- level 1's operations ---- */
/* The operation being run is in two words: `first` has its number, its weight and a, `second` b and c. */
#ifdef __arm__
#define IN_REGISTER(name) __asm__(name) /* (left to itself the compiler moves them about in every operation) */
#define FETCH() \
    __asm__("ldrd %0, %1, [%2], #8" : "=r"(first), "=r"(second), "+r"(next) : "m"(*(const uint32_t (*)[2])next))
#else /* (the tests run this file on a computer too) */
#define IN_REGISTER(name)
#define FETCH() (first = next[0], second = next[1], next += 2)
#endif
#define NUMBER_AT(place) (*(double *)(void *)(values + (place)))
#define WORDS_AT(place) ((const uint32_t *)(const void *)(values + (place)))
#define PLACE_A (first >> 16)
#define PLACE_B (second & 0xffffu)
#define PLACE_C (second >> 16)
#define NUMBER_B NUMBER_AT(PLACE_B)
#define NUMBER_C NUMBER_AT(PLACE_C)
#define OPERATION_BITS 63u
#define WEIGHT (first >> 8 & 0xffu)
#define NEXT() \
    do { \
        FETCH(); \
        goto *labels[first & OPERATION_BITS]; \
    } while (0)
/* a's place gets the number, and the next operation. (Fetched before the store: the two overlap) */
#define SET(number) \
    do { \
        const double result = (number); \
        double *const to = &NUMBER_AT(PLACE_A); \
        FETCH(); \
        const void *const label = labels[first & OPERATION_BITS]; \
        *to = result; \
        goto *label; \
    } while (0)
#define IS_FALSE(x) ((x) == 0 || (x) != (x))
#define JUMP() (next = code + 2u * PLACE_A)
/* Back to a, if there are steps left for a turn. */
#define GO_BACK() \
    do { \
        JUMP(); \
        left -= (int32_t)WEIGHT; \
        if (left < 0) \
            goto late; \
    } while (0)

/* Where number `index` of an array is; 0: outside of it. half: how many it has, or how many may be written. */
INLINE double *item_at(char *values, const uint32_t *array, uint32_t half, double index)
{
    const uint32_t number = as_index(index);
    if (number >= half || (double)number != index)
        return 0;
    return (double *)(void *)(values + (int32_t)array[1]) + number;
}

/* An array written in a function is a new one each time: its first numbers again. */
INLINE void reset_array(const struct sc_prog *program, struct sc_inst *instance, uint32_t number)
{
    const struct array_record *const array = ARRAYS_OF(program) + number;
    double *const to = &instance->v[SC_HOSTS + program->constant_count + program->variable_count + array->first];
    const double *const from = (const double *)(const void *)(INITIAL_NUMBERS_OF(program) + 2u * array->initial);
    for (uint32_t i = 0; i < array->length; i++)
        to[i] = array->initial == ALL_ZERO ? 0 : from[i];
}

/* & | ^ << >> >>> imul */
INLINE double work_bits(unsigned operation, double left, double right)
{
    const int32_t x = whole_bits(left), y = whole_bits(right);
    const uint32_t places = (uint32_t)y & 31u;
    switch (operation) {
    case PLAIN_AND: return x & y;
    case PLAIN_OR: return x | y;
    case PLAIN_XOR: return x ^ y;
    case PLAIN_SHL: return (int32_t)((uint32_t)x << places);
    case PLAIN_SHR: return x >> places;
    case PLAIN_USHR: return (uint32_t)x >> places;
    }
    return (int32_t)((uint32_t)x * (uint32_t)y);
}

#pragma GCC push_options
#pragma GCC optimize("O2", "no-crossjumping")

/* From operation `at` (bytes from the first one) to an END. A level 2 program's first operation goes to its own
   interpreter. */
static __attribute__((noinline)) int run_plain(const struct sc_prog *program, struct sc_inst *instance, uint32_t at,
    int32_t limit)
{
#define SC_LABEL(name, steps, operands) [PLAIN_##name] = &&do_##name,
    static const void *const labels[OPERATION_BITS + 1u] = {
        PLAIN_OPERATIONS(SC_LABEL)[PLAIN_COUNT... PLAIN_LEVEL_2 - 1] = &&damaged, [PLAIN_LEVEL_2] = &&level_2};
#undef SC_LABEL
    char *const values = (char *)instance->v;
    const uint32_t *const code = program->code;
    const uint32_t *next = code + at / sizeof *code;
    int32_t left = limit;
    register uint32_t first IN_REGISTER("r8"), second IN_REGISTER("r9");
    int result;
    if (left < 0)
        goto late;
    NEXT();
do_MOV:
    SET(NUMBER_B);
do_ADD:
    SET(NUMBER_B + NUMBER_C);
do_SUB:
    SET(NUMBER_B - NUMBER_C);
do_MUL:
    SET(NUMBER_B * NUMBER_C);
do_DIV:
    SET(NUMBER_B / NUMBER_C);
do_MOD: {
    const union number_bits x = {NUMBER_B}, y = {NUMBER_C};
    const double quotient = round_to_zero(x.number / y.number);
    union number_bits rest = {__builtin_fma(-quotient, y.number, x.number)}; /* exact */
    /* x and the rest not below 0, the rest below y without its sign: read off the higher words, in one test (what is
       below 0 is the biggest); if not, or not sure: the long way */
    const uint32_t highest = rest.half[1] | (uint32_t)((int32_t)x.half[1] >> 31);
    if (__builtin_expect(highest >= (y.half[1] & 0x7fffffffu), 0)) {
        NUMBER_AT(PLACE_A) = remainder_of(x.number, y.number);
        left -= remainder_quarters(x.number, y.number) / QUARTERS;
        if (left < 0)
            goto late;
        NEXT();
    }
    NUMBER_AT(PLACE_A) = rest.number;
    NEXT();
}
do_POW:
    SET(power_of(NUMBER_B, NUMBER_C));
do_NEG:
    SET(-NUMBER_B);
do_NOT: {
    const double x = NUMBER_B;
    SET(IS_FALSE(x) ? 1.0 : 0.0);
}
do_LT:
    SET(NUMBER_B < NUMBER_C ? 1.0 : 0.0);
do_LE:
    SET(NUMBER_B <= NUMBER_C ? 1.0 : 0.0);
do_EQ:
    SET(NUMBER_B == NUMBER_C ? 1.0 : 0.0);
do_NE:
    SET(NUMBER_B != NUMBER_C ? 1.0 : 0.0);
do_ABS:
    SET(without_sign(NUMBER_B));
do_MIN: {
    const double x = NUMBER_B, y = NUMBER_C;
    SET(x < y || x != x ? x : y);
}
do_MAX: {
    const double x = NUMBER_B, y = NUMBER_C;
    SET(x > y || x != x ? x : y);
}
do_FLOOR:
    SET(round_down(NUMBER_B));
do_CEIL:
    SET(round_up_to(NUMBER_B));
do_ROUND:
    SET(round_half_up(NUMBER_B));
do_TRUNC:
    SET(round_to_zero(NUMBER_B));
do_SQRT:
    SET(square_root(NUMBER_B));
do_SIGN:
    SET(sign_of(NUMBER_B));
do_SIN:
do_COS: {
    double turns = NUMBER_B * TURNS_A_RADIAN;
    if ((first & OPERATION_BITS) == PLAIN_COS)
        turns += 0.25;
    SET(sine_of_turns(turns));
}
do_FN:
    SET(math_of_one(PLACE_C, NUMBER_B));
do_ATAN2:
    SET(angle_of(NUMBER_B, NUMBER_C));
do_RAND:
    NUMBER_AT(PLACE_A) = next_random(&instance->random);
    NEXT();
do_AND:
do_OR:
do_XOR:
do_SHL:
do_SHR:
do_USHR:
do_IMUL:
    SET(work_bits(first & OPERATION_BITS, NUMBER_B, NUMBER_C));
do_LEN:
    SET((double)(WORDS_AT(PLACE_B)[0] & 0xffffu));
do_LDX: {
    const uint32_t *const array = WORDS_AT(PLACE_B);
    const double *const item = item_at(values, array, array[0] & 0xffffu, NUMBER_C);
    if (__builtin_expect(!item, 0))
        SET(__builtin_nan(""));
    SET(*item);
}
do_MADD: {
    const double product = NUMBER_B * NUMBER_C;
    NUMBER_AT(PLACE_A) += product;
    NEXT();
}
do_STX: {
    const uint32_t *const array = WORDS_AT(PLACE_B);
    double *const item = item_at(values, array, array[0] >> 16, NUMBER_C);
    if (!item)
        goto outside;
    *item = NUMBER_AT(PLACE_A);
    NEXT();
}
do_RESET:
    left -= (int32_t)PLACE_B;
    if (left < 0)
        goto late_here;
    reset_array(program, instance, PLACE_A);
    NEXT();
do_CALL:
    left -= (int32_t)PLACE_B;
    if (left < 0)
        goto late_here;
    *(const uint32_t **)(void *)(values + PLACE_C) = next;
    JUMP();
    NEXT();
do_RET:
    next = *(const uint32_t *const *)(const void *)(values + PLACE_B);
    NEXT();
do_SKIP:
do_JMP:
    JUMP();
    NEXT();
do_JF: {
    const double x = NUMBER_B;
    if (IS_FALSE(x))
        JUMP();
    NEXT();
}
do_JT: {
    const double x = NUMBER_B;
    if (!IS_FALSE(x))
        JUMP();
    NEXT();
}
do_JLT:
    if (NUMBER_B < NUMBER_C)
        JUMP();
    NEXT();
do_JNLT:
    if (!(NUMBER_B < NUMBER_C))
        JUMP();
    NEXT();
do_JLE:
    if (NUMBER_B <= NUMBER_C)
        JUMP();
    NEXT();
do_JNLE:
    if (!(NUMBER_B <= NUMBER_C))
        JUMP();
    NEXT();
do_JEQ:
    if (NUMBER_B == NUMBER_C)
        JUMP();
    NEXT();
do_JNE:
    if (NUMBER_B != NUMBER_C)
        JUMP();
    NEXT();
do_BACK:
    GO_BACK();
    NEXT();
do_BT: {
    const double x = NUMBER_B;
    if (!IS_FALSE(x))
        GO_BACK();
    NEXT();
}
do_BLT:
    if (NUMBER_B < NUMBER_C)
        GO_BACK();
    NEXT();
do_BLE:
    if (NUMBER_B <= NUMBER_C)
        GO_BACK();
    NEXT();
do_LOOP: {
    const double x = NUMBER_B + 1.0;
    NUMBER_B = x;
    if (x < NUMBER_C)
        GO_BACK();
    NEXT();
}
do_BACK_16:
do_BT_16:
do_BLT_16:
do_BLE_16:
do_LOOP_16: /* a long loop: 15 more for each, then as above */
    left -= (int32_t)(WEIGHT * 15u);
    goto *labels[(first & OPERATION_BITS) - 1u];
level_2:
    return run_full(program, instance, limit);
do_END:
    result = SC_OK;
    goto stop;
outside:
    result = SC_E_PLACE;
    next -= 2;
    goto stop;
damaged:
    result = SC_E_DAMAGED;
    goto stop;
late_here: /* this operation is still to be done */
    next -= 2;
late:
    result = SC_E_LONG;
stop:
    instance->used = (uint32_t)(limit - left);
    instance->at = (uint32_t)((const char *)next - (const char *)code);
    return result;
}

#pragma GCC pop_options

/* ---- an instance's beginning ---- */
#define STEPS_AT_ONCE 3000 /* about 60,000 cycles */

/* A plain loop: bank 2 has no memcpy. */
static void copy_halves(uint32_t *to, const uint32_t *from, uint32_t count)
{
    while (count--)
        *to++ = *from++;
}

/* All its values: the constants, variables that are `undefined`, the arrays' first numbers. */
static void set_first_values(const struct sc_prog *program, struct sc_inst *instance)
{
    double *place = instance->v + SC_HOSTS;
    const struct array_record *const arrays = ARRAYS_OF(program);
    copy_halves((uint32_t *)(void *)place, CONSTANTS_OF(program), 2u * program->constant_count);
    place += program->constant_count;
    for (uint32_t i = 0; i < program->variable_count; i++)
        *place++ = (union number_bits){.half = {0, NOT_A_NUMBER_HIGH}}.number;
    for (uint32_t i = 0; i < program->item_count; i++)
        place[i] = 0;
    for (uint32_t i = 0; i < program->record_count; i++) {
        const uint32_t *const from = INITIAL_NUMBERS_OF(program) + 2u * arrays[i].initial;
        if (arrays[i].initial != ALL_ZERO)
            copy_halves((uint32_t *)(void *)(place + arrays[i].first), from, 2u * arrays[i].length);
    }
}

/* What the operation at `at` takes before it begins: a call and a RESET, stopped for want of steps, are done from
   their start. */
static int32_t price_at(const struct sc_prog *program, uint32_t at)
{
    const struct operation *const operation = OPERATIONS_OF(program) + at / sizeof(struct operation);
    return operation->kind == PLAIN_CALL || operation->kind == PLAIN_RESET ? operation->b : 0;
}

/* The files' own lines, some at a time: the other tasks have their turn in between. */
static int run_lines(const struct sc_prog *program, struct sc_inst *instance, int32_t limit, const struct sc_card *card)
{
    int result = SC_E_LONG;
    uint32_t used = 0;
    instance->at = sizeof(struct operation); /* the first one is an END: where the function itself goes back to */
    while (result == SC_E_LONG && limit > 0) {
        const int32_t some = limit < STEPS_AT_ONCE ? limit : STEPS_AT_ONCE;
        result = run_plain(program, instance, instance->at, some + price_at(program, instance->at));
        used += instance->used;
        limit -= (int32_t)instance->used;
        const int stop = result == SC_E_LONG && card ? card->work(card->ctx) : SC_OK;
        if (stop)
            result = stop;
    }
    instance->used = used;
    return result;
}

/* Everything an instance starts with, then the files' own lines. */
int sc_init(const struct sc_prog *program, struct sc_inst *instance, uint32_t seed, int32_t limit,
    const struct sc_card *card)
{
    const uint32_t some_seed = 0x1234567u; /* 0 would stay 0 */
    if (program->magic != SC_MAGIC)
        return SC_E_DAMAGED;
    instance->random = seed ? seed : some_seed;
    instance->used = instance->at = instance->unused = 0;
    for (uint32_t i = 0; i < SC_HOSTS; i++)
        instance->v[i] = 0;
    instance->v[SC_RATE] = SAMPLE_RATE;
    if (program->level == 2)
        return init_full(program, instance, limit, card);
    set_first_values(program, instance);
    return run_lines(program, instance, limit, card);
}

/* ---- a call ---- */
/* The function returns an array: its last number. */
static double last_number(const struct sc_prog *program, const struct sc_inst *instance)
{
    const char *const values = (const char *)instance->v;
    const uint32_t *const array = WORDS_AT(program->result);
    const uint32_t length = array[0] & 0xffffu;
    return length ? ((const double *)(const void *)(values + (int32_t)array[1]))[length - 1u] : __builtin_nan("");
}

/* One call. It goes back to the program's first operation, an END. */
int sc_call(const struct sc_prog *program, struct sc_inst *instance, int32_t limit, float *value)
{
    char *const values = (char *)instance->v;
    *(const uint32_t **)(void *)(values + program->way_back) = program->code;
    const int result = run_plain(program, instance, program->entry, limit - (int32_t)program->steps);
    instance->used += program->steps;
    *value = (float)(__builtin_expect(program->array, 0) ? last_number(program, instance) : NUMBER_AT(program->result));
    return result;
}

/* Where a run stopped, for the message. */
void sc_where(const struct sc_prog *program, const struct sc_inst *instance, int result, struct sc_err *error)
{
    error->code = (uint8_t)result;
    error->unused = 0;
    error->line = 0;
    error->file[0] = 0;
    error->name[0] = 0;
    if (result == SC_E_DAMAGED || program->magic != SC_MAGIC)
        return;
    if (program->level == 2)
        where_full(program, instance, result, error);
    else
        find_line(program, PLAIN_LINES_OF(program), PLAIN_FILE_NAMES_OF(program),
            instance->at / sizeof(struct operation), error);
}
