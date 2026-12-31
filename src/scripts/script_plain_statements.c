/*
 * SCRIPT's reader, level 1: statements (2.13, script_plain.h). A loop's test is written twice, before the loop and at
 * its end: a turn has one jump. Bank 2, leaf code, disk task only.
 */
#include "scripts/script_plain.h"

/* { .. }: its names and places are free after it. */
void plain_block(void)
{
    const struct symbol *const last = plain->last_symbol;
    const uint32_t places = plain->places;
    plain->blocks++;
    expect('{');
    while (reader->word.kind != '}' && reader->word.kind != T_END)
        plain_statement();
    expect('}');
    plain->blocks--;
    plain_forget_names(last);
    plain->places = places;
}

/* ( .. ) of if, while, switch. */
static void condition(void)
{
    expect('(');
    plain_expression();
    expect(')');
}

/* Can the next line be reached from the one before it? */
int plain_goes_on(void)
{
    const unsigned last = plain->code[plain->count - 1u].kind;
    return plain->label == plain->count || (last != PLAIN_JMP && last != PLAIN_RET && last != PLAIN_BACK);
}

/* ---- loops ---- */
/* i++, then i < n: one operation. */
static int is_counting(const struct operation *jump, unsigned at)
{
    const struct operation *const before = jump - 1;
    const int is_step = before->kind == PLAIN_ADD && before->a == before->b && before->c == CONSTANT_ONE;
    return is_step && jump->kind == PLAIN_JLT && before->a == jump->b && plain->label != at;
}

/* The test's jump goes back to `top`. */
static NEVER_INLINE void turn_back(unsigned at, unsigned top)
{
    struct operation *const jump = &plain->code[at];
    if (is_counting(jump, at)) {
        jump[-1] = (struct operation){PLAIN_LOOP, 0, (uint16_t)top, jump->b, jump->c};
        plain->count--;
        reader->low -= sizeof(struct operation);
    } else if (jump->kind == PLAIN_JLT || jump->kind == PLAIN_JLE || jump->kind == PLAIN_JT) {
        jump->kind = jump->kind == PLAIN_JT ? PLAIN_BT : PLAIN_BLT + (jump->kind - PLAIN_JLT);
        jump->a = (uint16_t)top;
    } else {
        jump->kind ^= 1u;
        jump->a = (uint16_t)(at + 2u);
        plain_emit(PLAIN_BACK, top, 0, 0);
    }
}

/* Back to `top` while the value is true. */
static NEVER_INLINE void loop_while(unsigned top)
{
    struct plain_value *const value = &plain->value;
    if (plain_is_known(value)) {
        const double known = plain_known(value->place);
        if (known != 0 && known == known)
            plain_emit(PLAIN_BACK, top, 0, 0);
        return;
    }
    if (value->if_true) {
        const unsigned leaves = plain_jump_if(0);
        plain_emit(PLAIN_BACK, top, 0, 0);
        plain_aim_here(leaves);
        return;
    }
    const unsigned leaves = value->if_false;
    value->if_false = 0;
    const unsigned back = plain_jump_if(1);
    if (reader->failed)
        return;
    turn_back(back, top);
    plain_start_label();
    plain_aim_here(leaves);
}

/* A loop's body: break and continue are its own until end_loop() -> what they were. */
static NEVER_INLINE struct loop_state loop_body(void)
{
    const struct loop_state outer = plain->loop;
    plain->loop = (struct loop_state){0, 0, LOOP_BREAKS | LOOP_CONTINUES};
    plain_statement();
    plain_aim_here(plain->loop.continues);
    plain_start_label();
    return outer;
}

/* `break` leads here; the loop around is the one that counts again. */
static void end_loop(const struct loop_state *outer)
{
    plain_aim_here(plain->loop.breaks);
    plain->loop = *outer;
}

/* while (true). */
static int is_always_true(void)
{
    const struct plain_value *const value = &plain->value;
    return plain_is_known(value) && plain_known(value->place) != 0
           && plain_known(value->place) == plain_known(value->place);
}

/* The test stands before the loop, and once more at its end, where it jumps back. */
static NEVER_INLINE void while_statement(void)
{
    const struct bookmark test = bookmark_here();
    condition();
    const unsigned leaves = is_always_true() ? 0u : plain_jump_if(0), top = plain->count;
    plain_start_label();
    const struct loop_state outer = loop_body();
    const struct bookmark after = bookmark_here();
    return_to(&test);
    condition();
    loop_while(top);
    return_to(&after);
    plain_aim_here(leaves);
    end_loop(&outer);
}

/* do .. while (x). */
static NEVER_INLINE void do_statement(void)
{
    const unsigned top = plain->count;
    plain_start_label();
    const struct loop_state outer = loop_body();
    if (!accept_word(W_WHILE))
        plain_give_up();
    condition();
    loop_while(top);
    end_loop(&outer);
    accept(';');
}

/* for (const x of list), after `of`. */
static NEVER_INLINE void for_of(uint32_t name)
{
    struct turns turns;
    plain_expression();
    expect(')');
    if (plain->value.kind == KIND_ANY)
        plain_becomes(KIND_ARRAY);
    if (!plain_is_array(plain->value.kind)) {
        plain_give_up();
        return;
    }
    plain_hold();
    const unsigned kind = plain->value.kind == KIND_ARRAYS ? KIND_ARRAY : KIND_NUMBER;
    plain_begin_turns(&turns, plain->value.place, CONSTANT_ZERO, 1);
    plain_add(name, kind, turns.item);
    const struct loop_state outer = loop_body();
    plain_end_turns(&turns);
    end_loop(&outer);
}

/* `let i = 0; i < 4;`: the first test is known to pass, and goes. leaves: its jump -> 0, or that jump. */
static unsigned drop_first_test(unsigned leaves)
{
    const struct operation *const jump = &plain->code[plain->count - 1u], *const start = jump - 1;
    const int is_less = jump->kind == PLAIN_JNLT, is_last = leaves == plain->count - 1u && !jump->a;
    const int is_alone = is_last && plain->label + 1u < plain->count;
    if (!is_alone || (!is_less && jump->kind != PLAIN_JNLE) || start->kind != PLAIN_MOV || start->a != jump->b)
        return leaves;
    if (start->b < PLAIN_CONSTANT || jump->c < PLAIN_CONSTANT)
        return leaves;
    const double first = plain_known(start->b), end = plain_known(jump->c);
    if (is_less ? !(first < end) : !(first <= end))
        return leaves;
    plain->count--;
    reader->low -= sizeof(struct operation);
    return 0;
}

/* for (;;), at what is before the first ; */
static NEVER_INLINE void for_first(void)
{
    const unsigned known = reader->word.known;
    if (known == W_LET || known == W_CONST || known == W_VAR) {
        reader->word.known = known == W_CONST ? W_LET : known; /* (const i = 0: odd, but its place has to be one) */
        plain_variables();
    } else if (reader->word.kind != ';') {
        plain_expression();
        plain_unused();
    }
    expect(';');
}

/* The step and the test come after the body, at the end of a turn. */
static NEVER_INLINE void for_turns(void)
{
    const struct bookmark test = bookmark_here();
    const int has_test = reader->word.kind != ';';
    unsigned leaves = 0;
    if (has_test) {
        plain_expression();
        leaves = drop_first_test(plain_jump_if(0));
    }
    expect(';');
    const struct bookmark step = bookmark_here();
    do
        plain_skip_value();
    while (accept(','));
    expect(')');
    const unsigned top = plain->count;
    plain_start_label();
    const struct loop_state outer = loop_body();
    const struct bookmark after = bookmark_here();
    return_to(&step);
    if (reader->word.kind != ')') {
        plain_expression();
        plain_unused();
    }
    return_to(&test);
    if (has_test) {
        plain_expression();
        loop_while(top);
    } else {
        plain_emit(PLAIN_BACK, top, 0, 0);
    }
    return_to(&after);
    plain_aim_here(leaves);
    end_loop(&outer);
}

/* for (x of list), or the one with three parts. */
static NEVER_INLINE void for_statement(void)
{
    expect('(');
    const struct bookmark first = bookmark_here();
    next_word();
    const uint32_t name = reader->word.kind == T_NAME ? NAME_OF(reader->word.text)->id : 0;
    next_word();
    if (name && accept_word(W_OF)) {
        for_of(name);
        return;
    }
    return_to(&first);
    for_first();
    for_turns();
}

/* ---- if, switch ---- */
/* else if .. else if ..: a loop, for a long row of them costs no depth. */
static NEVER_INLINE void if_statement(void)
{
    unsigned done = 0;
    do {
        const uint32_t places = plain->places;
        condition();
        const unsigned otherwise = plain_jump_if(0);
        plain->places = places;
        plain_statement();
        const int has_else = accept_word(W_ELSE);
        if (has_else && plain_goes_on())
            done = plain_emit(PLAIN_JMP, done, 0, 0);
        plain_aim_here(otherwise);
        plain_start_label();
        if (!has_else)
            break;
        if (reader->word.known != W_IF) {
            plain_statement();
            break;
        }
    } while (accept_word(W_IF));
    plain_aim_here(done);
}

/* case x: a test, which the one before it goes to when it fails -> its own jump. over: from the body before it, past
   the test. */
static NEVER_INLINE unsigned switch_case(unsigned value, unsigned missed, int is_first)
{
    const unsigned over = !is_first && plain_goes_on() ? plain_emit(PLAIN_JMP, 0, 0, 0) : 0u;
    plain_aim_here(missed);
    plain_expression();
    expect(':');
    plain_work_out(PLAIN_EQ, value, plain_use());
    missed = plain_jump_if(0);
    plain_aim_here(over);
    return missed;
}

/* Each case is a test that jumps to the next one. */
static NEVER_INLINE void switch_statement(void)
{
    const struct loop_state outer = plain->loop;
    unsigned missed = 0, otherwise = 0; /* the last test failed; where `default` is */
    int is_first = 1;
    condition();
    plain_hold();
    const unsigned value = plain_use();
    plain->loop.breaks = 0;
    plain->loop.allowed |= LOOP_BREAKS;
    expect('{');
    for (; reader->word.kind != '}' && reader->word.kind != T_END; is_first = 0) {
        if (accept_word(W_CASE)) {
            missed = switch_case(value, missed, is_first);
        } else if (accept_word(W_DEFAULT)) {
            expect(':');
            if (is_first)
                missed = plain_emit(PLAIN_JMP, 0, 0, 0);
            otherwise = plain->count;
            plain_start_label();
        } else {
            plain_statement();
        }
    }
    expect('}');
    if (otherwise) /* back to it, at most once: a body never leads to a test */
        plain_aim_at(missed, otherwise);
    else
        plain_aim_here(missed);
    plain_aim_here(plain->loop.breaks);
    plain->loop.breaks = outer.breaks;
    plain->loop.allowed = outer.allowed;
}

/* ---- return, break, continue ---- */
void plain_return_value(void)
{
    struct routine *const routine = plain->routine;
    const unsigned operand = plain_use_any(), kind = plain->value.kind;
    struct array *const array = plain_array_of(operand);
    const uint16_t length = (uint16_t)plain_array_length(operand);
    if (routine->result_kind == KIND_ANY) {
        routine->result_kind = (uint8_t)kind;
        routine->list_length = length;
    }
    if (routine->result_kind != kind)
        plain_give_up();
    if (routine->list_length != length)
        routine->list_length = 0;
    if (array && array->owner) {
        array->is_given = 1;
        routine->makes_list |= array->is_filled_later | array->is_written;
        if (array->owner != routine)
            plain_give_up();
    }
    plain_move_into(routine->result);
    plain_emit(PLAIN_RET, 0, routine->way_back, 0);
}

/* return, return x. */
static NEVER_INLINE void return_statement(void)
{
    const uint32_t kind = reader->word.kind;
    const int is_bare = kind == ';' || kind == '}' || kind == T_END || reader->word.new_line;
    struct routine *const routine = plain->routine;
    if (!routine) {
        plain_give_up();
        return;
    }
    if (is_bare)
        plain_set_number(__builtin_nan(""));
    else
        plain_expression();
    if (plain->callback.is_on) {
        plain_use();
        plain_move_into(plain->callback.result);
        plain->callback.returns = (uint16_t)plain_emit(PLAIN_JMP, plain->callback.returns, 0, 0);
    } else if (!is_bare) {
        plain_return_value();
    } else {
        if (!plain_is_array(routine->result_kind))
            plain_move_into(routine->result);
        plain_emit(PLAIN_RET, 0, routine->way_back, 0);
    }
    end_statement();
}

/* break, continue. */
static NEVER_INLINE void leave_loop(int is_break)
{
    uint16_t *const chain = is_break ? &plain->loop.breaks : &plain->loop.continues;
    if (!(plain->loop.allowed & (is_break ? LOOP_BREAKS : LOOP_CONTINUES)))
        plain_give_up();
    *chain = (uint16_t)plain_emit(PLAIN_JMP, *chain, 0, 0);
    end_statement();
}

/* ---- all of them ---- */
/* An expression, or a text alone ("use strict"). */
static NEVER_INLINE void expression_statement(void)
{
    if (reader->word.kind == T_TEXT) {
        next_word();
    } else if (reader->word.kind != ';') {
        plain_expression();
        plain_unused();
    }
    end_statement();
}

/* console.log(..): there is no console. */
static NEVER_INLINE void console_statement(void)
{
    while (reader->word.kind != '(' && reader->word.kind != T_END)
        next_word();
    skip_brackets();
    end_statement();
}

/* A statement that leaves no name behind. */
static NEVER_INLINE void inner_statement(unsigned known)
{
    switch (known) {
    case W_IF:
        next_word();
        if_statement();
        return;
    case W_WHILE:
        next_word();
        while_statement();
        return;
    case W_DO:
        next_word();
        do_statement();
        return;
    case W_FOR:
        next_word();
        for_statement();
        return;
    case W_SWITCH:
        next_word();
        switch_statement();
        return;
    case W_RETURN:
        next_word();
        return_statement();
        return;
    case W_BREAK:
    case W_CONTINUE:
        next_word();
        leave_loop(known == W_BREAK);
        return;
    case W_CONSOLE: console_statement(); return;
    }
    if (reader->word.kind == '{')
        plain_block();
    else
        expression_statement();
}

/* enum, const enum */
static int is_enum_here(void)
{
    if (reader->word.known != W_CONST)
        return reader->word.known == W_ENUM;
    const struct bookmark mark = bookmark_here();
    next_word();
    const int is_enum = reader->word.known == W_ENUM;
    return_to(&mark);
    return is_enum;
}

/* let, const, var, enum, function -> 1. */
static NEVER_INLINE int declaration(unsigned known)
{
    if (is_enum_here()) {
        plain_enum();
    } else if (known == W_CONST || known == W_LET || known == W_VAR) {
        plain_variables();
        end_statement();
    } else if (known == W_FUNCTION) {
        plain_named_function();
    } else {
        return 0;
    }
    return 1;
}

/* One statement of any kind. Whatever it needed between is free after it. */
NEVER_INLINE void plain_statement(void)
{
    const struct symbol *const last = plain->last_symbol;
    const uint32_t places = plain->places;
    const unsigned known = reader->word.known;
    if (!enter_level())
        return;
    if (!declaration(known)) {
        plain->blocks++;
        inner_statement(known);
        plain->blocks--;
        plain_forget_names(last);
        plain->places = places; /* free again */
    }
    leave_level();
}
