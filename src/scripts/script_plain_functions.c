/*
 * SCRIPT's reader, level 1: functions, and a file's names found before it is read (2.13, script_plain.h). A function's
 * places are its own, whoever calls it: it is written once, where it is read, with a jump over it. Bank 2, leaf code,
 * disk task only.
 */
#include "scripts/script_plain.h"

/* The record of one more function. There are as many as the first pass has counted. */
struct routine *plain_new_routine(void)
{
    if (plain->routine_count >= plain->routine_room) {
        plain_give_up();
        return &plain->spare_routine;
    }
    struct routine *const routine = &plain->routines[plain->routine_count++];
    routine->result_kind = KIND_ANY;
    return routine;
}

/* Where it leaves its value and keeps the way back. */
static void place_result(struct routine *routine)
{
    routine->result = (uint16_t)plain_new_place();
    routine->way_back = (uint16_t)plain_new_place();
}

/* One more, of a kind that its first use tells. */
static void add_parameter(struct routine *routine)
{
    const unsigned number = routine->parameter_count;
    if (number >= PARAMETER_MAX) {
        plain_give_up();
        return;
    }
    routine->places[number] = (uint16_t)plain_new_place();
    routine->kinds[number] = KIND_ANY;
    routine->parameter_count++;
}

/* ---- parameters ---- */
/* = 3, after a parameter's name: its value when it is left out. */
static NEVER_INLINE void default_value(struct routine *routine, struct symbol *symbol, unsigned number)
{
    const unsigned place = routine->places[number];
    plain_work_out(PLAIN_EQ, symbol->place, symbol->place);
    const unsigned is_given = plain_jump_if(1);
    plain_assignment();
    plain_use_any();
    symbol->kind = routine->kinds[number] = plain->value.kind;
    plain_move_into(place);
    plain_aim_here(is_given);
}

/* a, b = 3, { c } */
static NEVER_INLINE void read_parameter(struct routine *routine, unsigned number)
{
    const int is_pattern = nesting(reader->word.kind) > 0;
    const uint32_t name = is_pattern ? 0 : plain_name_here();
    struct symbol *const symbol = plain_add(name, routine->kinds[number], routine->places[number]);
    if (is_pattern) {
        plain_set_symbol(symbol);
        plain_pattern(0);
    }
    if (accept('='))
        default_value(routine, symbol, number);
}

/* known_count: so many were found ahead, and have their places. */
static NEVER_INLINE void read_parameters(struct routine *routine, uint32_t known_count, int is_main)
{
    if (reader->word.kind == T_NAME) { /* x => */
        add_parameter(routine);
        if (is_main)
            routine->kinds[0] = KIND_AUDIO;
        read_parameter(routine, 0);
        return;
    }
    next_word();
    for (unsigned i = 0; reader->word.kind != ')' && reader->word.kind != T_END; i++) {
        if (i >= known_count)
            add_parameter(routine);
        if (is_main && i >= ENGINE_GIVES)
            plain_give_up();
        if (reader->failed)
            return;
        if (is_main)
            routine->kinds[i] = (uint8_t)(KIND_AUDIO + i);
        read_parameter(routine, i);
        if (!accept(','))
            break;
    }
    expect(')');
}

/* ---- the body ---- */
/* x => value: as if it said return. */
static void body_value(void)
{
    plain_assignment();
    plain_return_value();
}

/* { .. }, or an arrow function's one value. */
static NEVER_INLINE void function_body(struct routine *routine, int is_arrow)
{
    if (is_arrow)
        expect(SIGN_ARROW);
    if (is_arrow && reader->word.kind != '{') {
        body_value();
        return;
    }
    plain_block();
    if (!plain_goes_on())
        return;
    if (routine->result_kind == KIND_NUMBER) /* some ways out give a value: this one none */
        plain_emit(PLAIN_MOV, routine->result, CONSTANT_NAN, 0);
    plain_emit(PLAIN_RET, 0, routine->way_back, 0);
}

/* A function's operations stand where it is written; a jump leads over them. */
struct routine *plain_function(struct routine *known, int is_main)
{
    const int is_arrow = !accept_word(W_FUNCTION);
    struct routine *const outer = plain->routine, *const routine = known ? known : plain_new_routine();
    const struct symbol *const last = plain->last_symbol;
    const struct loop_state loop = plain->loop;
    const struct callback_state callback = plain->callback;
    const uint32_t blocks = plain->blocks, known_count = routine->parameter_count;
    const unsigned over = plain_emit(PLAIN_SKIP, 0, 0, 0);
    if (!is_arrow && reader->word.kind == T_NAME)
        next_word();
    plain->loop.allowed = 0;
    plain->callback.is_on = 0;
    plain->blocks = 0;
    plain->places = plain->most_places;
    if (!routine->result)
        place_result(routine);
    routine->is_inside = outer != 0;
    routine->state = ROUTINE_BEING_READ;
    routine->start = plain->count;
    routine->read_before = plain->last_read;
    plain->last_read = plain->routine = routine;
    plain_start_label();
    read_parameters(routine, known_count, is_main);
    function_body(routine, is_arrow);
    routine->state = ROUTINE_READ;
    routine->length = plain->count - routine->start;
    plain->routine = outer;
    plain->blocks = blocks;
    plain->loop = loop;
    plain->callback = callback;
    plain_forget_names(last);
    plain->places = plain->most_places;
    if (!reader->failed)
        plain->code[over].a = (uint16_t)plain->count;
    plain_start_label();
    return routine;
}

/* ---- the file's own names ---- */
/* A function may be called above its line: its places are given now, and its parameters'. */
static NEVER_INLINE void declare_function(struct symbol *symbol)
{
    struct routine *const routine = plain_new_routine();
    symbol->kind = KIND_FUNCTION;
    symbol->routine = routine;
    place_result(routine);
    if (!accept('('))
        return;
    while (reader->word.kind != ')' && reader->word.kind != T_END) {
        add_parameter(routine);
        plain_skip_value();
        if (!accept(','))
            break;
    }
    accept(')');
}

/* The names a file declares are known before its first line is read: a function may use what comes further down. */
void plain_look_ahead(void)
{
    const struct bookmark first = bookmark_here();
    int depth = 0;
    while (reader->word.kind != T_END) {
        const unsigned known = reader->word.known;
        const int is_function = known == W_FUNCTION;
        const int is_variable = known == W_LET || known == W_CONST || known == W_VAR || known == W_ENUM;
        depth += nesting(reader->word.kind);
        next_word();
        const int is_name = reader->word.kind == T_NAME && reader->word.known != W_ENUM;
        if (depth || !(is_function || is_variable) || !is_name)
            continue;
        const uint32_t name = plain_name_here();
        if (plain_find(name))
            plain_give_up();
        struct symbol *const symbol = plain_add(name, KIND_LATER, 0);
        if (is_function)
            declare_function(symbol);
    }
    return_to(&first);
}
