/*
 * SCRIPT's reader, level 1: calls of the script's functions, of Math's, and what the engine gives (2.13,
 * script_plain.h). Bank 2, leaf code, disk task only.
 */
#include "scripts/script_math.h"
#include "scripts/script_plain.h"

/* ---- functions of the script ---- */
/* The value is given as a parameter of this kind (ANY: nobody has used it yet) -> the parameter's kind. */
static NEVER_INLINE unsigned give_value(unsigned kind)
{
    const struct plain_value *const value = &plain->value;
    if (value->kind == KIND_ANY)
        plain_becomes(kind == KIND_ANY ? KIND_NUMBER : kind);
    plain_settle();
    if (kind == KIND_ANY)
        kind = value->kind;
    if (value->kind > KIND_NOTE || kind == KIND_NUMBER)
        plain_use();
    else if (kind != value->kind)
        plain_give_up();
    return kind;
}

/* ( a, b ) after the (: they wait in plain->waiting -> how many. */
static NEVER_INLINE uint32_t read_given(struct routine *routine)
{
    uint32_t count = 0;
    while (reader->word.kind != ')' && reader->word.kind != T_END) {
        plain_assignment();
        if (count >= routine->parameter_count) {
            plain_give_up();
            break;
        }
        routine->kinds[count] = (uint8_t)give_value(routine->kinds[count]);
        count++;
        const unsigned last = plain_last_operation();
        struct waiting *const waiting = plain_push(0);
        waiting->jump = (uint16_t)last; /* its operation could leave it in the parameter's place itself */
        waiting->left.made_at = (uint16_t)plain->count;
        if (!accept(','))
            break;
    }
    expect(')');
    return count;
}

/* .. as no call since could write there: is it so -> 1, it is where it has to be. */
static int is_given_directly(const struct waiting *waiting, unsigned place)
{
    uint32_t at = waiting->left.made_at;
    while (waiting->jump && at < plain->count && plain->code[at].kind != PLAIN_CALL)
        at++;
    if (!waiting->jump || at < plain->count)
        return 0;
    plain->code[waiting->left.made_at - 1u].a = (uint16_t)place;
    return 1;
}

/* Each waiting value to its parameter's place. The last one first: copies put in further up move nothing an earlier
   one counts on. */
static NEVER_INLINE void give_parameters(const struct routine *routine, struct waiting *given, uint32_t count)
{
    for (uint32_t i = count; i--;) {
        plain_protect(&given[i].left);
        if (is_given_directly(&given[i], routine->places[i]))
            given[i].left.kind = KIND_LATER;
    }
    for (uint32_t i = 0; i < routine->parameter_count; i++) {
        if (i >= count)
            plain_emit(PLAIN_MOV, routine->places[i], CONSTANT_NAN, 0);
        else if (given[i].left.kind <= KIND_ARRAYS)
            plain_emit(PLAIN_MOV, routine->places[i], given[i].left.place, 0);
    }
}

/* A list the function made: its next call makes it again, so a copy. */
static NEVER_INLINE void copy_list(const struct routine *routine)
{
    struct turns turns;
    if (!routine->list_length)
        plain_give_up();
    plain_new_array(routine->list_length, 0);
    const unsigned copy = plain->value.place;
    plain_begin_turns(&turns, routine->result, CONSTANT_ZERO, 1);
    plain_emit(PLAIN_STX, turns.item, copy, turns.index);
    plain_end_turns(&turns);
    plain->value.kind = routine->result_kind;
}

/* After the ( of a call: the value is what the function gives. */
NEVER_INLINE void plain_call(struct routine *routine)
{
    const uint32_t waiting_before = plain->waiting_count;
    if (routine->state == ROUTINE_BEING_READ) { /* it calls itself */
        plain_give_up();
        return;
    }
    const uint32_t count = read_given(routine);
    if (!reader->failed)
        give_parameters(routine, &plain->waiting[waiting_before], count);
    plain->waiting_count = waiting_before;
    if (reader->failed)
        return;
    plain_emit(PLAIN_CALL, (unsigned)(routine - plain->routines), 0, routine->way_back);
    plain_start_label();
    if (routine->result_kind == KIND_ANY && routine->state != ROUTINE_READ)
        routine->result_kind = KIND_NUMBER;
    if (routine->makes_list)
        copy_list(routine);
    else
        plain_set(routine->result_kind == KIND_ANY ? KIND_NUMBER : routine->result_kind, routine->result, IS_RESULT);
}

/* ---- Math ---- */
/* How many values a function takes; MANY: one or more, max(a, b, c) is max(max(a, b), c). */
enum { TAKES_NONE = 4, TAKES_MANY = 0 };

static const struct {
    uint8_t operation, takes;
} math_functions[] = {
    [W_SIN - W_SIN] = {PLAIN_SIN, 1},
    [W_COS - W_SIN] = {PLAIN_COS, 1},
    [W_TAN - W_SIN] = {PLAIN_FN, 1},
    [W_ASIN - W_SIN] = {PLAIN_FN, 1},
    [W_ACOS - W_SIN] = {PLAIN_FN, 1},
    [W_ATAN - W_SIN] = {PLAIN_FN, 1},
    [W_EXP - W_SIN] = {PLAIN_FN, 1},
    [W_LOG2 - W_SIN] = {PLAIN_FN, 1},
    [W_LOG10 - W_SIN] = {PLAIN_FN, 1},
    [W_TANH - W_SIN] = {PLAIN_FN, 1},
    [W_SQRT - W_SIN] = {PLAIN_SQRT, 1},
    [W_ABS - W_SIN] = {PLAIN_ABS, 1},
    [W_FLOOR - W_SIN] = {PLAIN_FLOOR, 1},
    [W_CEIL - W_SIN] = {PLAIN_CEIL, 1},
    [W_ROUND - W_SIN] = {PLAIN_ROUND, 1},
    [W_TRUNC - W_SIN] = {PLAIN_TRUNC, 1},
    [W_SIGN - W_SIN] = {PLAIN_SIGN, 1},
    [W_FROUND - W_SIN] = {PLAIN_FN, 1},
    [W_CLZ32 - W_SIN] = {PLAIN_FN, 1},
    [W_RANDOM - W_SIN] = {PLAIN_RAND, TAKES_NONE},
    [W_ATAN2 - W_SIN] = {PLAIN_ATAN2, 2},
    [W_POW - W_SIN] = {PLAIN_POW, 2},
    [W_IMUL - W_SIN] = {PLAIN_IMUL, 2},
    [W_MIN - W_SIN] = {PLAIN_MIN, TAKES_MANY},
    [W_MAX - W_SIN] = {PLAIN_MAX, TAKES_MANY},
    [W_HYPOT - W_SIN] = {PLAIN_END, 2}, /* put together of others */
};

/* The one that waits, with the value. */
static NEVER_INLINE void join_given(unsigned operation)
{
    const unsigned right = plain_use();
    struct plain_value *const left = plain_pop();
    plain_protect(left);
    if (operation != PLAIN_END) {
        plain_work_out(operation, left->place, right);
        return;
    }
    const unsigned first = plain_work_out(PLAIN_MUL, left->place, left->place);
    const unsigned second = plain_work_out(PLAIN_MUL, right, right);
    plain_work_out(PLAIN_SQRT, plain_work_out(PLAIN_ADD, first, second), 0);
}

/* Math.max(a, b, c): the operation, once for each value past the first. */
static NEVER_INLINE void math_call(unsigned operation, unsigned takes, uint32_t name)
{
    uint32_t count = 0;
    expect('(');
    while (reader->word.kind != ')' && reader->word.kind != T_END) {
        if (count)
            plain_push(0);
        plain_assignment();
        plain_use();
        if (count++)
            join_given(operation);
        if (!accept(','))
            break;
    }
    expect(')');
    if (takes == TAKES_MANY ? !count : count != takes % TAKES_NONE)
        plain_give_up();
    if (takes == TAKES_NONE) {
        plain_note_uses(SC_U_RANDOM);
        plain_work_out(operation, 0, 0);
    } else if (takes == 1u) {
        plain_work_out(operation, plain->value.place, operation == PLAIN_FN ? name : 0u);
    }
}

/* Math.x, after the name. */
void plain_math(uint32_t name)
{
    double constant;
    if (math_constant(name, &constant))
        plain_set_number(constant);
    else if (name == W_LOG)
        math_call(PLAIN_FN, 1, name);
    else if (name - W_SIN < sizeof math_functions / sizeof *math_functions)
        math_call(math_functions[name - W_SIN].operation, math_functions[name - W_SIN].takes, name);
    else
        plain_give_up();
}

/* ---- audio, clock, note ---- */
static const struct {
    uint16_t uses;
    uint8_t kind;
} host_members[] = {

#define HOST_MEMBER(whose, name, at, uses) [at] = {uses, KIND_##whose},
    SC_HOST(HOST_MEMBER)
#undef HOST_MEMBER
};

/* points(16), at its number: one of three sizes, one a script. */
static NEVER_INLINE void points_size(void)
{
    plain_assignment();
    const double size = plain_is_known(&plain->value) ? plain_known(plain->value.place) : 0;
    if (!is_points_size(size) || (reader->points && size != (double)reader->points))
        plain_give_up();
    else
        reader->points = (uint16_t)size;
}

/* clock.beats, audio.samples(), after the name. The words are in the order of the places (script_known_words.h,
   SC_HOST). */
void plain_host_member(uint32_t name)
{
    const uint32_t at = name - W_PLAYING;
    const int is_list = at == SC_SAMPLES || at == SC_POINTS;
    if (at < sizeof host_members / sizeof *host_members && plain->value.kind == KIND_ANY)
        plain_becomes(host_members[at].kind);
    if (at >= sizeof host_members / sizeof *host_members || plain->value.kind != host_members[at].kind) {
        plain_give_up();
        return;
    }
    plain_note_uses(host_members[at].uses);
    if (is_list) {
        expect('(');
        if (at == SC_POINTS)
            points_size();
        expect(')');
    }
    plain_set(is_list ? KIND_ARRAY : KIND_NUMBER, at, IS_CONSTANT);
}
