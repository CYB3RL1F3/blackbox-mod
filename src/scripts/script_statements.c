/*
 * SCRIPT's reader: statements (2.13, script_writer.h). Loops are written with the test at their top and one jump back;
 * `finally` takes all that leaves its block and sends it on. Bank 2, leaf code, disk task only.
 */
#include "scripts/script_writer.h"

/* .. a } or a new line. */
void end_statement(void)
{
    if (!accept(';') && reader->word.kind != '}' && reader->word.kind != T_END && !reader->word.new_line)
        refuse_here(SC_E_SYNTAX);
}

/* The lines of a block. */
void statements_until(uint32_t end)
{
    while (reader->word.kind != end && reader->word.kind != T_END)
        statement();
}

/* { .. } */
static NEVER_INLINE void block(void)
{
    struct scope_level level;
    if (!enter_level())
        return;
    open_scope(&level, SCOPE_BLOCK);
    expect('{');
    statements_until('}');
    expect('}');
    close_scope(&level);
    leave_level();
}

/* ( .. ) of if, while: the jumps taken when it is false. */
static NEVER_INLINE uint32_t condition(void)
{
    struct value value;
    expect('(');
    expression(&value);
    expect(')');
    const uint32_t otherwise = jump_if(&value, 0);
    this_function->places = value.first_place;
    return otherwise;
}

/* An expression nobody looks at. */
static NEVER_INLINE void unused_expression(void)
{
    struct value value;
    writer->value_unused = 1;
    expression(&value);
    if (value.kind != VALUE_PLACE || value.if_false || value.if_true)
        value_place(&value);
    this_function->places = value.first_place;
}

/* if (x) .. else .. */
static NEVER_INLINE void if_statement(void)
{
    next_word();
    const uint32_t otherwise = condition();
    statement();
    if (!accept_word(W_ELSE)) {
        aim_jumps_here(otherwise);
        return;
    }
    const uint32_t done = emit(FULL_JMP, 0, 0, 0);
    aim_jumps_here(otherwise);
    statement();
    aim_jumps_here(done);
}

/* ---- leaving a block ---- */
static NEVER_INLINE void begin_loop(struct loop *loop, unsigned kind)
{
    loop->outer = this_function->loop;
    loop->finally = this_function->finally;
    loop->breaks = loop->continues = 0;
    loop->label = writer->next_label;
    loop->kind = (uint8_t)kind;
    writer->next_label = 0;
    this_function->loop = loop;
}

/* `break` leads here; the loop around is the one that counts again. */
static void end_loop(const struct loop *loop)
{
    aim_jumps_here(loop->breaks);
    this_function->loop = loop->outer;
}

/* The number of a way out of `finally`; a new one if it was not there. */
static NEVER_INLINE unsigned exit_number(struct finally_block *finally, struct loop *loop, int is_break)
{
    unsigned i = 0;
    while (i < finally->exit_count && (finally->exit_loop[i] != loop || finally->exit_breaks[i] != is_break))
        i++;
    if (i == EXIT_MAX) {
        refuse(SC_E_BIG, "", 0);
        return 0;
    }
    if (i == finally->exit_count) {
        finally->exit_loop[i] = loop;
        finally->exit_breaks[i] = (uint8_t)is_break;
        finally->exit_count++;
    }
    return i;
}

/* Out of `loop` (0: out of the function, with `value`), through every `finally` on the way. */
static NEVER_INLINE void leave_block(struct loop *loop, int is_break, struct value *value)
{
    struct finally_block *const finally = this_function->finally;
    if (finally && (!loop || loop->finally != finally)) {
        const unsigned number = exit_number(finally, loop, is_break);
        if (!loop)
            move_into(value, finally->value_place);
        emit(FULL_MOV, finally->way_place, number_constant(LEFT_FIRST_EXIT + number), 0);
        finally->jumps = join_jumps(finally->jumps, emit(FULL_JMP, 0, 0, 0));
    } else if (!loop) {
        emit(this_function->flags & FUNCTION_ASYNC ? FULL_RETA : FULL_RET, 0, value_place(value), 0);
    } else if (is_break) {
        loop->breaks = join_jumps(loop->breaks, emit(FULL_JMP, 0, 0, 0));
    } else {
        loop->continues = join_jumps(loop->continues, emit(FULL_JMP, 0, 0, 0));
    }
}

/* return, return x: through any `finally` on the way. */
static NEVER_INLINE void return_statement(void)
{
    struct value value;
    if (!this_function->outer) {
        refuse_here(SC_E_SYNTAX);
        return;
    }
    next_word();
    set_constant(&value, CONST_UNDEFINED);
    if (reader->word.kind != ';' && reader->word.kind != '}' && !reader->word.new_line && reader->word.kind != T_END) {
        expression(&value);
        this_function->returns_value = 1;
    }
    leave_block(0, 0, &value);
    end_statement();
}

/* Is this the loop (or the block) that `break` or `continue` means? */
static int is_meant(const struct loop *loop, uint32_t label, unsigned kind)
{
    return label ? loop->label == label : (loop->kind & kind) != 0;
}

/* break, continue, with a label or without. */
static NEVER_INLINE void break_or_continue(void)
{
    const int is_break = reader->word.known == W_BREAK;
    struct loop *loop = this_function->loop;
    const struct bookmark start = bookmark_here();
    next_word();
    const uint32_t label = reader->word.kind == T_NAME && !reader->word.new_line ? id_here() : 0;
    while (loop && !is_meant(loop, label, is_break ? LOOP_BREAKS : LOOP_CONTINUES))
        loop = loop->outer;
    if (!loop || (!is_break && !(loop->kind & LOOP_CONTINUES))) {
        if (!label)
            return_to(&start);
        refuse_here(SC_E_SYNTAX);
        return;
    }
    if (label)
        next_word();
    leave_block(loop, is_break, 0);
    end_statement();
}

/* ---- loops ---- */
static NEVER_INLINE void while_statement(void)
{
    struct loop loop;
    const uint32_t before = this_function->quarters, top = writer->next_operation;
    next_word();
    start_label();
    begin_loop(&loop, LOOP_BREAKS | LOOP_CONTINUES);
    const uint32_t otherwise = condition();
    statement();
    aim_jumps_here(loop.continues);
    emit_loop_end(top, before);
    aim_jumps_here(otherwise);
    end_loop(&loop);
}

/* do .. while (x). */
static NEVER_INLINE void do_statement(void)
{
    struct loop loop;
    const uint32_t before = this_function->quarters, top = writer->next_operation;
    next_word();
    start_label();
    begin_loop(&loop, LOOP_BREAKS | LOOP_CONTINUES);
    statement();
    aim_jumps_here(loop.continues);
    if (!accept_word(W_WHILE))
        refuse_here(SC_E_SYNTAX);
    const uint32_t otherwise = condition();
    emit_loop_end(top, before);
    aim_jumps_here(otherwise);
    end_loop(&loop);
    accept(';');
}

/* let, const, var -> what it declares; NOT_DECLARED: none of them. */
static int declaring_kind(void)
{
    const unsigned after = byte_after();
    const int has_name = is_name_token(after) || after == TK_BRACKET || after == TK_BRACE;
    switch (reader->word.known) {
    case W_VAR: return DECL_VAR;
    case W_CONST: return DECL_CONST;
    case W_LET: return has_name ? DECL_LET : NOT_DECLARED;
    }
    return NOT_DECLARED;
}

/* After `for (`: is it `x of list`, `x in object`? */
static int is_walk(int kind)
{
    const struct bookmark mark = bookmark_here();
    if (kind != NOT_DECLARED)
        next_word();
    if (nesting(reader->word.kind) > 0)
        skip_brackets();
    else
        next_word();
    while (reader->word.kind == '.' || reader->word.kind == '[') {
        if (reader->word.kind == '[') {
            skip_brackets();
        } else {
            next_word();
            next_word();
        }
    }
    const int is_one = reader->word.known == W_OF || reader->word.known == W_IN;
    return_to(&mark);
    return is_one;
}

/* The next one of the walk goes to what is declared, at its name, or is set. */
static NEVER_INLINE uint32_t next_of_walk(unsigned walk, int kind)
{
    struct value item, name;
    const unsigned place = new_place();
    unsigned to = place;
    if (kind != NOT_DECLARED)
        next_word();
    const int is_name = kind != NOT_DECLARED && reader->word.kind == T_NAME && !reader->first_pass;
    if (is_name) {
        set_named(&name, id_here());
        if (name.kind == VALUE_PLACE && (name.place & 3u) == FRAME)
            to = name.place;
    }
    const uint32_t at_end = emit(FULL_NEXT, 0, to, walk);
    if (to == place) {
        set_value(&item, VALUE_PLACE, place, IS_OWN);
        fill_target(&item, kind);
    } else {
        next_word();
    }
    this_function->places--;
    return at_end;
}

/* x of list) .., x in object) .. */
static NEVER_INLINE void walk_loop(int kind)
{
    struct loop loop;
    struct scope_level level;
    struct value list;
    const struct bookmark names = bookmark_here();
    const uint8_t *const held = hold_words(&names);
    if (kind != NOT_DECLARED)
        next_word();
    while (reader->word.known != W_OF && reader->word.known != W_IN && reader->word.kind != T_END) {
        if (nesting(reader->word.kind) > 0)
            skip_brackets();
        else
            next_word();
    }
    const int takes_keys = reader->word.known == W_IN;
    const unsigned walk = new_place();
    new_place();
    next_word();
    expression(&list);
    if (takes_keys) {
        const unsigned object = value_place(&list);
        emit_into(&list, FULL_KEYS, reuse_place(&list), object, 0);
    }
    emit(FULL_ITER, walk, value_place(&list), 0);
    this_function->places = (uint16_t)((walk >> 3) + 2u);
    expect(')');
    const struct bookmark body = bookmark_here();
    const uint32_t before = this_function->quarters, top = writer->next_operation;
    start_label();
    begin_loop(&loop, LOOP_BREAKS | LOOP_CONTINUES);
    open_scope(&level, SCOPE_BLOCK);
    return_to(&names);
    const uint32_t at_end = next_of_walk(walk, kind);
    return_to(&body);
    writer->hold = held;
    statement();
    close_scope(&level);
    aim_jumps_here(loop.continues);
    emit_loop_end(top, before);
    aim_jumps_here(at_end);
    end_loop(&loop);
}

/* Functions made in a turn of the loop keep that turn's variables: the next turn has boxes of its own. */
static NEVER_INLINE void renew_boxes(const struct scope_level *level)
{
    for (uint32_t i = level->first_binding; i < writer->binding_count; i++) {
        const struct binding *const binding = &writer->bindings[i];
        if (binding->kind != BIND_BOX)
            continue;
        const unsigned place = new_place();
        emit(FULL_GETB, place, binding->place, 0);
        emit(FULL_BOX, binding->place, place, 0);
        this_function->places--;
    }
}

/* A part of a `for` that is written later, or has been. */
static void skip_to_semicolon(void)
{
    while (reader->word.kind != ';' && reader->word.kind != T_END) {
        if (nesting(reader->word.kind) > 0)
            skip_brackets();
        else if (reader->word.kind == ')')
            break;
        else
            next_word();
    }
}

/* let i = 0; i < 9; i++) .. What is done after a turn is written before the test: one jump a turn. */
static NEVER_INLINE void counting_loop(int kind)
{
    struct loop loop;
    struct scope_level level;
    struct value test;
    uint32_t otherwise = 0;
    open_scope(&level, SCOPE_BLOCK);
    writer->no_in = 1;
    if (kind != NOT_DECLARED) {
        next_word();
        variables((unsigned)kind);
    } else if (reader->word.kind != ';') {
        unused_expression();
    }
    writer->no_in = 0;
    expect(';');
    const struct bookmark condition_mark = bookmark_here();
    const uint8_t *const held = hold_words(&condition_mark);
    skip_to_semicolon();
    expect(';');
    const uint32_t enter = emit(FULL_JMP, 0, 0, 0), top = writer->next_operation, before = this_function->quarters;
    start_label();
    renew_boxes(&level);
    if (reader->word.kind != ')')
        unused_expression();
    expect(')');
    const struct bookmark body = bookmark_here();
    aim_jumps_here(enter);
    return_to(&condition_mark);
    if (reader->word.kind != ';') {
        expression(&test);
        otherwise = jump_if(&test, 0);
        this_function->places = test.first_place;
    }
    expect(';');
    return_to(&body);
    writer->hold = held;
    begin_loop(&loop, LOOP_BREAKS | LOOP_CONTINUES);
    statement();
    aim_jumps_here(loop.continues);
    emit_loop_end(top, before);
    aim_jumps_here(otherwise);
    end_loop(&loop);
    close_scope(&level);
}

/* Any of the four: of, in, three parts, await (refused). */
static NEVER_INLINE void for_statement(void)
{
    next_word();
    if (reader->word.known == W_AWAIT) {
        refuse_here(SC_E_NOTSUP);
        return;
    }
    expect('(');
    const int kind = declaring_kind();
    if (is_walk(kind))
        walk_loop(kind);
    else
        counting_loop(kind);
}

/* ---- switch ---- */
struct switch_reading {
    unsigned place;         /* what is looked for */
    uint32_t next_test;     /* the jumps of the tests that failed, */
    uint32_t default_start; /* .. at the end they go here; 0: there is no default */
};

/* case x: a row of tests that jump on, the statements between them. From the case before it goes on behind the test. */
static NEVER_INLINE void switch_case(struct switch_reading *all, int is_first)
{
    struct value value;
    const uint32_t go_on = is_first ? 0 : emit(FULL_JMP, 0, 0, 0);
    aim_jumps_here(all->next_test);
    expression(&value);
    all->next_test = emit(FULL_JNE, 0, all->place, value_place(&value));
    this_function->places = value.first_place;
    aim_jumps_here(go_on);
}

/* The cases' tests jump from one to the next; the blocks run into each other. */
static NEVER_INLINE void switch_statement(void)
{
    struct loop loop;
    struct scope_level level;
    struct value value;
    struct switch_reading all = {0, 0, 0};
    int is_first = 1;
    next_word();
    expect('(');
    expression(&value);
    expect(')');
    move_to_next_place(&value, value.first_place);
    all.place = value.place;
    begin_loop(&loop, LOOP_BREAKS);
    if (!enter_level())
        return;
    open_scope(&level, SCOPE_BLOCK);
    expect('{');
    while (reader->word.kind != '}' && reader->word.kind != T_END) {
        if (accept_word(W_CASE)) {
            switch_case(&all, is_first);
        } else if (accept_word(W_DEFAULT)) {
            if (is_first)
                all.next_test = emit(FULL_JMP, 0, 0, 0);
            start_label();
            all.default_start = writer->next_operation;
        } else {
            refuse_here(SC_E_SYNTAX);
        }
        expect(':');
        is_first = 0;
        while (reader->word.kind != '}' && reader->word.kind != T_END && reader->word.known != W_CASE
               && reader->word.known != W_DEFAULT)
            statement();
    }
    expect('}');
    if (all.default_start)
        loop.breaks = join_jumps(loop.breaks, emit(FULL_JMP, 0, 0, 0));
    if (all.default_start)
        aim_jumps_at(all.next_test, all.default_start);
    else
        aim_jumps_here(all.next_test);
    close_scope(&level);
    leave_level();
    end_loop(&loop);
}

/* ---- try, throw ---- */
/* An error in the operations from `from` on goes on here, itself in `place`. */
static NEVER_INLINE void note_try(uint32_t from, uint32_t to, unsigned place)
{
    if (reader->first_pass) {
        writer->try_count++;
        return;
    }
    if (reader->failed)
        return;
    struct try_record *const record = &writer->tries[writer->try_count++];
    record->from = from;
    record->to = to;
    record->at = writer->next_operation;
    record->place = (uint16_t)place;
    record->function = (uint16_t)this_function->number;
    start_label();
}

/* catch (error) { .. }, after the block. */
static NEVER_INLINE void catch_block(uint32_t from)
{
    struct scope_level level;
    struct value error;
    const uint32_t to = writer->next_operation;
    const unsigned places = this_function->places;
    next_word();
    const uint32_t done = emit(FULL_JMP, 0, 0, 0);
    const unsigned place = new_place();
    note_try(from, to, place);
    open_scope(&level, SCOPE_BLOCK);
    if (accept('(')) {
        set_value(&error, VALUE_PLACE, place, IS_OWN);
        if (nesting(reader->word.kind) > 0) {
            fill_target(&error, DECL_LET);
            type_annotation();
        } else {
            const uint32_t name = new_name();
            type_annotation();
            declare_name(name, DECL_LET);
            if (!reader->failed)
                store_first(name, &error);
        }
        expect(')');
    }
    block();
    close_scope(&level);
    this_function->places = (uint16_t)places;
    aim_jumps_here(done);
}

/* After finally { .. }: on to where each way out was going. */
static NEVER_INLINE void take_exits(const struct finally_block *finally)
{
    for (unsigned i = 0; i < finally->exit_count; i++) {
        struct value value;
        const uint32_t other = emit(FULL_JNE, 0, finally->way_place, number_constant(LEFT_FIRST_EXIT + i));
        set_value(&value, VALUE_PLACE, finally->value_place, 0);
        leave_block(finally->exit_loop[i], finally->exit_breaks[i], &value);
        aim_jumps_here(other);
    }
}

/* finally { .. }: all that leaves the blocks before it comes here. */
static NEVER_INLINE void finally_code(struct finally_block *finally, uint32_t from)
{
    const uint32_t to = writer->next_operation;
    if (!accept_word(W_FINALLY)) {
        refuse_here(SC_E_SYNTAX);
        return;
    }
    emit(FULL_MOV, finally->way_place, number_constant(LEFT_NORMALLY), 0);
    finally->jumps = join_jumps(finally->jumps, emit(FULL_JMP, 0, 0, 0));
    note_try(from, to, finally->value_place);
    emit(FULL_MOV, finally->way_place, number_constant(LEFT_WITH_ERROR), 0);
    aim_jumps_here(finally->jumps);
    this_function->finally = finally->outer;
    block();
    emit(FULL_ENDF, 0, finally->way_place, finally->value_place);
    take_exits(finally);
}

/* try { .. } catch (e) { .. } finally { .. }. Whether there is a `finally` is noted by the first pass, in a scope
   that holds nothing else. */
static NEVER_INLINE void try_statement(void)
{
    struct finally_block finally;
    struct scope_level level;
    const unsigned places = this_function->places;
    next_word();
    open_scope(&level, SCOPE_BLOCK);
    const int has_finally = level.scope && level.scope->mark;
    finally.outer = this_function->finally;
    finally.jumps = 0;
    finally.exit_count = 0;
    finally.way_place = finally.value_place = 0;
    if (has_finally) {
        finally.way_place = (uint16_t)new_place();
        finally.value_place = (uint16_t)new_place();
        this_function->finally = &finally;
    }
    const uint32_t from = writer->next_operation;
    start_label();
    block();
    const int has_catch = reader->word.known == W_CATCH;
    if (has_catch)
        catch_block(from);
    if (reader->word.known == W_FINALLY && level.scope)
        level.scope->mark = 1;
    if (reader->word.known == W_FINALLY || !has_catch)
        finally_code(&finally, from);
    this_function->finally = finally.outer;
    close_scope(&level);
    this_function->places = (uint16_t)places;
}

/* throw x. */
static NEVER_INLINE void throw_statement(void)
{
    struct value value;
    next_word();
    if (reader->word.new_line)
        refuse_here(SC_E_SYNTAX);
    expression(&value);
    emit(FULL_THROW, 0, value_place(&value), 0);
    end_statement();
}

/* ---- all of them ---- */
/* a: for (..) .., a: { .. } */
static NEVER_INLINE void labelled_statement(void)
{
    struct loop loop;
    const uint32_t label = id_here();
    next_word();
    next_word();
    writer->next_label = (uint16_t)label;
    const unsigned known = reader->word.known;
    if (known == W_FOR || known == W_WHILE || known == W_DO) {
        statement();
        return;
    }
    begin_loop(&loop, 0);
    statement();
    end_loop(&loop);
}

/* The statements that begin with a word of the language -> 0: it is none of them. */
static NEVER_INLINE int word_statement(void)
{
    switch (reader->word.known) {
    case W_IF: if_statement(); return 1;
    case W_FOR: for_statement(); return 1;
    case W_WHILE: while_statement(); return 1;
    case W_DO: do_statement(); return 1;
    case W_SWITCH: switch_statement(); return 1;
    case W_RETURN: return_statement(); return 1;
    case W_BREAK:
    case W_CONTINUE: break_or_continue(); return 1;
    case W_TRY: try_statement(); return 1;
    case W_THROW: throw_statement(); return 1;
    case W_FUNCTION: function_statement(); return 1;
    case W_CLASS: class_statement(); return 1;
    case W_ENUM: enum_statement(); return 1;
    case W_DEBUGGER:
        next_word();
        end_statement();
        return 1;
    }
    return 0;
}

/* async function, const enum, namespace .. : words that mean something only before another one. */
static NEVER_INLINE int two_word_statement(void)
{
    const unsigned known = reader->word.known, after = byte_after();
    const int has_name = is_name_token(after);
    if (!has_name || (known != W_ASYNC && known != W_CONST && known != W_NAMESPACE && known != W_MODULE))
        return 0;
    if (known == W_NAMESPACE || known == W_MODULE) {
        namespace_statement();
        return 1;
    }
    const struct bookmark mark = bookmark_here();
    next_word();
    const unsigned second = reader->word.known;
    if (known == W_CONST && second == W_ENUM) {
        enum_statement();
        return 1;
    }
    return_to(&mark);
    if (known != W_ASYNC || second != W_FUNCTION)
        return 0;
    function_statement();
    return 1;
}

/* One statement of any kind. Whatever places it needed between are free after it. */
void statement(void)
{
    const unsigned places = this_function->places;
    if (!has_stack())
        return;
    const int is_name = reader->word.kind == T_NAME;
    const int kind = declaring_kind();
    if (reader->word.kind == '{') {
        block();
    } else if (accept(';') || (is_name && (two_word_statement() || word_statement() || skip_type_statement()))) {
        /* (it is read) */
    } else if (kind != NOT_DECLARED) {
        next_word();
        variables((unsigned)kind);
        end_statement();
    } else if (is_name && !is_reserved(reader->word.known) && byte_after() == TK_COLON) {
        labelled_statement();
    } else {
        unused_expression();
        end_statement();
    }
    this_function->places = (uint16_t)places;
}
