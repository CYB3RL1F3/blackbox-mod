/*
 * SCRIPT's reader: functions (2.13, script_writer.h). A function's operations are written where it stands, and what is
 * around them jumps over; after them comes the list of what it sees from around it. Bank 2, leaf code, disk task only.
 */
#include "scripts/script_writer.h"

/* ---- reading words once more ---- */
void save_position(struct position *position)
{
    position->word = bookmark_here();
    position->last_scope = writer->last_scope;
    position->function_count = writer->function_count;
    position->reference_count = writer->reference_count;
    position->try_count = writer->try_count;
}

/* First pass only: all that has been noted since then is forgotten. */
void read_again(const struct position *position)
{
    if (reader->failed)
        return;
    writer->last_scope = position->last_scope;
    if (writer->last_scope)
        writer->last_scope->next = 0;
    else
        writer->scopes = 0;
    writer->function_count = position->function_count;
    writer->reference_count = position->reference_count;
    writer->try_count = position->try_count;
    return_to(&position->word);
}

/* ---- is it a function? ---- */

/* At (: is what is in it a function's parameters, whatever comes behind? (), (...x), (x: T), (x?: T) */
static int is_typed(void)
{
    const struct bookmark mark = bookmark_here();
    next_word();
    int is_typed = reader->word.kind == ')' || reader->word.kind == SIGN_DOTS;
    if (reader->word.kind == T_NAME) {
        next_word();
        accept('?');
        is_typed = reader->word.kind == ':';
    }
    return_to(&mark);
    return is_typed;
}

/* At (: the parameters of an arrow function? The first pass finds out and marks the bracket. */
int is_arrow_ahead(void)
{
    const struct bookmark mark = bookmark_here();
    const int may_have_type = !writer->in_choice || is_typed(); /* a ? (b) : c */
    skip_brackets();
    const int is_readable = reader->word.kind != ':' || (may_have_type && try_type(skip_return_type));
    const int is_arrow = is_readable && reader->word.kind == SIGN_ARROW;
    return_to(&mark);
    if (!is_arrow)
        return 0;
    mark_bracket(reader->word.start, T_PARAMS);
    reader->word.kind = T_PARAMS;
    return 1;
}

/* Is this an arrow function's beginning? The first pass finds out and marks it. */
static int begins_parameters(void)
{
    if (reader->word.kind == T_PARAMS || (reader->word.kind == T_NAME && byte_after() == TK_ARROW))
        return 1;
    return reader->first_pass && reader->word.kind == '(' && is_arrow_ahead();
}

/* .. `function`, x =>, (x) =>, async .. */
int is_function_here(void)
{
    if (reader->word.known == W_FUNCTION || begins_parameters())
        return 1;
    if (reader->word.known != W_ASYNC)
        return 0;
    const struct bookmark mark = bookmark_here();
    next_word();
    if (reader->first_pass && reader->word.kind == '<')
        generic_arguments();
    const int is_function = !reader->word.new_line && (reader->word.known == W_FUNCTION || begins_parameters());
    return_to(&mark);
    return is_function;
}

/* ---- parameters ---- */
/* constructor(private x): which words make it a field. */
static int accept_field_words(void)
{
    int is_field = 0;
    for (;;) {
        const unsigned known = reader->word.known, after = byte_after();
        const int is_word = known == W_PRIVATE || known == W_PUBLIC || known == W_PROTECTED || known == W_READONLY
                            || known == W_OVERRIDE;
        if (!is_word || !is_name_token(after))
            return is_field;
        writer->field_parameter_count += reader->first_pass && !is_field;
        is_field = 1;
        next_word();
    }
}

/* constructor(private x): x is a field too, set before the first line. */
static NEVER_INLINE void add_field_parameter(const struct declaration *declaration, unsigned place)
{
    struct field_parameter *const field = take_room(sizeof *field);
    if (!field)
        return;
    field->name = declaration->name;
    field->place = (uint16_t)place;
    field->is_boxed = declaration->flags & DECL_CAPTURED;
    struct field_parameter **last = &this_function->field_parameters;
    while (*last)
        last = &(*last)->next;
    *last = field;
}

/* Second pass: the parameter `name` is there from here on. audio, clock and note need no place if nobody changes
   them. */
static NEVER_INLINE void bind_parameter(uint32_t name, unsigned number, int is_main, int is_field)
{
    struct declaration *one = writer->scope->scope->first;
    const unsigned place = 8u * (FIRST_PARAMETER + number);
    while (one && (one->name != name || one->kind != DECL_PARAM))
        one = one->next;
    if (!one)
        return;
    if (is_main && number < ENGINE_GIVES && !(one->flags & DECL_CHANGED)) {
        bind_name(one, BIND_HOST, number);
        return;
    }
    if (one->flags & DECL_CAPTURED)
        emit(FULL_BOX, place, place, 0);
    bind_name(one, one->flags & DECL_CAPTURED ? BIND_BOX : BIND_PLACE, place);
    if (is_field)
        add_field_parameter(one, place);
}

/* x?: : the ? goes, and the type. */
static void skip_parameter_type(void)
{
    const uint8_t *const start = reader->word.start;
    if (reader->first_pass && accept('?'))
        erase_words(start);
    type_annotation();
}

/* { a, b }: T = x, a parameter's names to be filled. */
static NEVER_INLINE void pattern_parameter(struct value *value)
{
    const struct bookmark names = bookmark_here();
    const uint8_t *const held = hold_words(&names);
    skip_brackets();
    skip_parameter_type();
    value->flags = IS_OWN;
    default_value(value);
    const struct bookmark after = bookmark_here();
    return_to(&names);
    fill_pattern(value, DECL_VAR);
    return_to(&after);
    writer->hold = held;
}

/* What the engine calls: { number } where its note would be, in a version that has none; a fourth parameter. */
static NEVER_INLINE void check_main_parameter(unsigned number)
{
    if (number >= ENGINE_GIVES)
        refuse(SC_E_DEFAULT, "", 0);
    if (SC_NOTE || number + 1u != ENGINE_GIVES || nesting(reader->word.kind) <= 0)
        return;
    next_word();
    refuse_here(SC_E_NOTE);
}

/* One parameter: a name, a pattern or the rest, with its type and what it is if it is not given. */
static NEVER_INLINE void parameter(unsigned number, int is_main)
{
    struct value value;
    const int is_field = accept_field_words(), is_rest = accept(SIGN_DOTS);
    struct scope *const scope = writer->scope->scope;
    if (reader->first_pass && scope) {
        scope->parameter_count = (uint16_t)(number + 1u);
        scope->has_rest = (uint8_t)is_rest;
    }
    set_value(&value, VALUE_PLACE, 8u * (FIRST_PARAMETER + number), IS_OWN);
    if (is_main)
        check_main_parameter(number);
    if (nesting(reader->word.kind) > 0) {
        pattern_parameter(&value);
        return;
    }
    const uint32_t name = new_name();
    skip_parameter_type();
    default_value(&value);
    if (reader->first_pass)
        declare_name(name, DECL_PARAM);
    else
        bind_parameter(name, number, is_main, is_field);
}

/* function f(this: T, x): it is no parameter. */
static void skip_this_parameter(void)
{
    const uint8_t *const start = reader->word.start;
    if (!reader->first_pass || !accept_word(W_THIS))
        return;
    skip_parameter_type();
    accept(',');
    erase_words(start);
}

/* All of them, in their brackets or, for x => .., without. */
static NEVER_INLINE void parameters(int is_main)
{
    unsigned count = 0;
    if (reader->word.kind == T_NAME) { /* x => */
        parameter(0, is_main);
        return;
    }
    if (!accept(T_PARAMS))
        expect('(');
    skip_this_parameter();
    while (reader->word.kind != ')' && reader->word.kind != T_END) {
        parameter(count++, is_main);
        if (!accept(','))
            break;
    }
    expect(')');
    type_annotation();
}

/* ---- a function's operations ---- */
/* From here on operations are this function's. */
void begin_function(struct function *function, unsigned flags, uint32_t number, unsigned name)
{
    uint32_t *half = (uint32_t *)(void *)function;
    for (uint32_t i = 0; i < sizeof *function / 4u; i++)
        half[i] = 0;
    function->outer = this_function;
    function->flags = (uint16_t)flags;
    function->number = number;
    function->name = (uint16_t)name;
    function->start = writer->next_operation;
    function->places = function->most_places = FIRST_PARAMETER;
    this_function = function;
    writer->function_depth++;
    if (flags & FUNCTION_CLASS && writer->scope->scope)
        function->has_fields = writer->scope->scope->mark;
    start_label();
}

/* What it sees from around it, four to an operation's 8 bytes -> where they are. */
static NEVER_INLINE uint32_t emit_upvalues(const struct function *function)
{
    const uint32_t first = writer->next_operation;
    struct operation *four = 0;
    unsigned number = 0;
    for (const struct upvalue *one = function->upvalues; one; one = one->next, number++) {
        if (!(number & 3u))
            four = operation_at(emit(FULL_END, 0, 0, 0));
        if (!reader->failed)
            ((uint16_t *)(void *)four)[number & 3u] = one->source;
    }
    return first;
}

/* .. up to here: its record, and the function around goes on. */
void end_function(struct function *function)
{
    this_function = function->outer;
    writer->function_depth--;
    if (reader->first_pass || reader->failed)
        return;
    struct function_record *const record = &writer->functions[function->number];
    record->start = function->start;
    record->captures = emit_upvalues(function);
    record->place_count = function->most_places;
    record->parameter_count = function->parameter_count;
    record->quarters = (uint16_t)(function->quarters > 0xffffu ? 0xffffu : function->quarters);
    record->capture_count = (uint8_t)function->upvalue_count;
    record->flags = function->flags;
    record->name = (uint16_t)atom_of(function->name);
    record->file = function->number ? (uint8_t)reader->file : 0; /* (function 0 is all the files' own lines) */
    start_label();
}

/* `return x`, or the function's end. */
static void emit_return(unsigned place)
{
    emit(this_function->flags & FUNCTION_ASYNC ? FULL_RETA : FULL_RET, 0, place, 0);
}

/* What is between a function's brackets; after an arrow, one value will do. */
static NEVER_INLINE void function_body(void)
{
    if (this_function->flags & FUNCTION_ARROW) {
        expect(SIGN_ARROW);
        if (reader->word.kind != '{') {
            struct value value;
            assignment(&value);
            this_function->returns_value = 1;
            emit_return(value_place(&value));
            return;
        }
    }
    if ((this_function->flags & (FUNCTION_CLASS | FUNCTION_DERIVED)) == FUNCTION_CLASS)
        set_first_fields();
    if (!enter_level())
        return;
    expect('{');
    statements_until('}');
    expect('}');
    leave_level();
    emit_return(PLACE_OF(CONST_UNDEFINED));
}

/* async, function f: before the parameters. The function's own name is a variable inside it, if it is an expression. */
static NEVER_INLINE void function_head(struct function *function)
{
    if (function->flags & FUNCTION_METHOD)
        return;
    if (accept_word(W_ASYNC))
        function->flags |= FUNCTION_ASYNC;
    if (!accept_word(W_FUNCTION)) {
        function->flags |= FUNCTION_ARROW;
        return;
    }
    if (reader->word.kind == '*')
        refuse_here(SC_E_NOTSUP);
    if (reader->word.kind != T_NAME)
        return;
    function->name = (uint16_t)new_name();
    if (!(function->flags & FUNCTION_DECLARED))
        function->own_name = function->name;
}

/* The <T> of f<T>(..): the first pass takes it out. */
static void skip_type_arguments(void)
{
    const uint8_t *const start = reader->word.start;
    if (!reader->first_pass || reader->word.kind != '<')
        return;
    type_arguments();
    erase_words(start);
}

/* A whole function, from its parameters on, in a scope of its own. */
int function_code(struct function *function, unsigned flags, uint32_t number, unsigned name)
{
    struct scope_level level;
    const int is_main = writer->main_follows;
    const uint8_t in_choice = writer->in_choice, no_in = writer->no_in;
    writer->main_follows = writer->in_choice = writer->no_in = 0;
    begin_function(function, flags & ~FUNCTION_LOOSE, number, name);
    function_head(function);
    skip_type_arguments();
    open_scope(&level, SCOPE_FUNCTION);
    parameters(is_main);
    const int has_body = function->flags & FUNCTION_ARROW || reader->word.kind == '{' || !(flags & FUNCTION_LOOSE);
    if (has_body) {
        function_body();
        close_scope(&level);
    }
    if (is_main && !reader->first_pass && !function->returns_value)
        refuse(SC_E_NOVALUE, "", 0);
    writer->scope = level.outer;
    end_function(function);
    writer->in_choice = in_choice;
    writer->no_in = no_in;
    return has_body;
}

/* f.count = 1, where f is a variable this function is given to: it needs an object for its fields. */
static unsigned needs_fields(uint32_t name)
{
    const uint32_t meaning = name && !reader->first_pass ? name_record(name)->meaning : 0;
    const struct declaration *const declaration = meaning ? writer->bindings[meaning - 1u].declaration : 0;
    return declaration && declaration->flags & DECL_HAS_FIELDS ? FUNCTION_HAS_FIELDS : 0u;
}

/* A function here, as a value. name: what it is called, 0: what it is given to -> 0: it has no body. */
int function_value(struct value *value, unsigned flags, unsigned name)
{
    struct function function;
    const unsigned place = new_place();
    const uint32_t number = writer->function_count++;
    const uint32_t at = emit(FULL_FUNC, place, number, 0);
    if (!name) {
        name = writer->next_function_name;
        flags |= needs_fields(name);
    }
    writer->next_function_name = 0;
    const int has_body = function_code(&function, flags, number, name);
    const uint32_t size = writer->next_operation - at - 1u;
    if (size > 0xffffu && at)
        refuse(SC_E_BIG, "", 0);
    operation_at(at)->c = (uint16_t)size;
    start_label();
    set_value(value, VALUE_PLACE, place, IS_OWN);
    return has_body;
}
