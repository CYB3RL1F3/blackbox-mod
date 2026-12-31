/*
 * SCRIPT's reader: what a statement declares: variables, functions, classes, enums, namespaces, and TypeScript's types,
 * which go (2.13, script_writer.h). Bank 2, leaf code, disk task only.
 */
#include "scripts/script_writer.h"

/* ---- variables ---- */
/* { a, b } = x, [a, b] = x: the value first, then the names. */
static NEVER_INLINE void pattern_variable(unsigned kind)
{
    struct value value;
    const struct bookmark names = bookmark_here();
    const uint8_t *const held = hold_words(&names);
    skip_brackets();
    type_annotation();
    expect('=');
    assignment(&value);
    value_place(&value);
    const struct bookmark after = bookmark_here();
    return_to(&names);
    fill_pattern(&value, (int)kind);
    return_to(&after);
    writer->hold = held;
}

/* Second pass: is this variable the function the engine calls, and a function comes next? */
static int is_main_here(uint32_t name)
{
    return !reader->first_pass && !reader->failed && writer->main && declare_name(name, DECL_CONST) == writer->main
           && is_function_here();
}

/* a: T = x */
static NEVER_INLINE void variable(unsigned kind)
{
    struct value value;
    const uint32_t name = new_name();
    const uint8_t *const start = reader->word.start;
    if (reader->first_pass && accept('!'))
        erase_words(start);
    type_annotation();
    const int has_value = accept('=');
    if (has_value) {
        writer->next_function_name = (uint16_t)name;
        writer->main_follows = (uint8_t)is_main_here(name);
        assignment(&value);
        writer->next_function_name = 0;
    } else if (kind == DECL_CONST) {
        refuse_here(SC_E_SYNTAX);
    }
    declare_name(name, kind);
    if (!has_value)
        set_constant(&value, CONST_UNDEFINED);
    if (!reader->failed && (has_value || kind == DECL_LET))
        store_first(name, &value);
}

/* After let, const or var: a = 1, { b, c } = d */
void variables(unsigned kind)
{
    const unsigned places = this_function->places;
    do {
        if (reader->word.kind == '[' || reader->word.kind == '{')
            pattern_variable(kind);
        else
            variable(kind);
        this_function->places = (uint16_t)places;
    } while (accept(','));
}

/* ---- functions, classes ---- */
static uint32_t function_statement_name(void)
{
    const struct bookmark mark = bookmark_here();
    accept_word(W_ASYNC);
    next_word();
    if (reader->word.kind == '*')
        refuse_here(SC_E_NOTSUP);
    const uint32_t name = new_name();
    return_to(&mark);
    return name;
}

/* function f(x) { .. }: it is there from its block's start on. */
void function_statement(void)
{
    struct position start;
    struct function function;
    save_position(&start);
    const uint32_t name = function_statement_name();
    if (reader->failed)
        return;
    const uint32_t number = writer->function_count++, over = emit(FULL_JMP, 0, 0, 0);
    writer->main_follows = !reader->first_pass && writer->main && declare_name(name, DECL_FUNCTION) == writer->main;
    if (!function_code(&function, FUNCTION_DECLARED | FUNCTION_LOOSE, number, name)) {
        forget_overload(&start);
        return;
    }
    aim_jumps_here(over);
    struct declaration *const declaration = declare_name(name, DECL_FUNCTION);
    if (!declaration)
        return;
    if (reader->first_pass)
        declaration->number = number;
    else if (declaration->flags & DECL_HAS_FIELDS)
        writer->functions[number].flags |= FUNCTION_HAS_FIELDS;
}

/* class X { .. }: a variable of that name. */
void class_statement(void)
{
    struct value value;
    const struct bookmark mark = bookmark_here();
    next_word();
    const uint32_t name = new_name();
    return_to(&mark);
    if (reader->failed)
        return;
    class_value(&value, 0);
    declare_name(name, DECL_LET);
    if (!reader->failed)
        store_first(name, &value);
}

/* ---- enum ---- */
/* A member without a value: one more than the one before. A text has none after it. */
static NEVER_INLINE void next_enum_value(unsigned object, const struct value *previous, struct value *value)
{
    const int is_known = previous->flags & IS_KNOWN || reader->first_pass;
    set_number(value, previous->number + 1.0);
    if (is_known)
        return;
    if ((previous->place & 3u) == CONSTANT) {
        refuse(SC_E_FIXED, "", 0);
        return;
    }
    const unsigned place = new_place();
    emit(FULL_GET, place, object, atom_of(previous->field_name));
    emit(FULL_ADD, place, place, number_constant(1));
    set_value(value, VALUE_PLACE, place, IS_OWN);
}

/* A[1] is "B" too, unless the member is a text; what is only known while it runs is looked at then. */
static NEVER_INLINE void add_enum_name(unsigned object, unsigned place, unsigned name, int is_number)
{
    uint32_t is_text = 0;
    if (!is_number && (place & 3u) == CONSTANT)
        return;
    if (!is_number) {
        const unsigned type = new_place();
        emit(FULL_TYPE, type, place, 0);
        is_text = emit(FULL_JNE, 0, type, text_constant(W_NUMBER_));
    }
    emit(FULL_SETX, object, place, name);
    aim_jumps_here(is_text);
}

/* A = 1, B, "c" = "d": the names are known in the values after them. previous: the member before. */
static NEVER_INLINE void enum_member(unsigned object, struct value *previous)
{
    struct value value, key;
    const uint32_t kind = reader->word.kind, name = kind == T_NAME || kind == T_TEXT ? id_here() : 0;
    if (!name) {
        refuse_here(SC_E_SYNTAX);
        return;
    }
    next_word();
    if (accept('='))
        assignment(&value);
    else
        next_enum_value(object, previous, &value);
    *previous = value;
    previous->field_name = (uint16_t)name;
    const int is_number = value.flags & IS_KNOWN;
    const unsigned place = value_place(&value);
    set_text(&key, name);
    emit(FULL_PUT, object, key.place, place);
    add_enum_name(object, place, key.place, is_number);
    if (kind == T_NAME)
        declare_name(name, DECL_CONST);
    if (kind == T_NAME && !reader->failed)
        store_first(name, &value);
}

/* enum X { .. }: an object, made where it is written. */
void enum_statement(void)
{
    struct scope_level level;
    struct value previous, value;
    next_word();
    const uint32_t name = new_name();
    const unsigned object = new_place();
    emit(FULL_OBJ, object, 0, 0);
    open_scope(&level, SCOPE_BLOCK);
    set_number(&previous, -1.0);
    expect('{');
    while (reader->word.kind != '}' && reader->word.kind != T_END) {
        const unsigned places = this_function->places;
        enum_member(object, &previous);
        this_function->places = (uint16_t)places;
        if (!accept(','))
            break;
    }
    expect('}');
    close_scope(&level);
    declare_name(name, DECL_CONST);
    set_value(&value, VALUE_PLACE, object, IS_OWN);
    if (!reader->failed)
        store_first(name, &value);
}

/* ---- namespace ---- */
/* The names declared since `before`, in the scope being read, are for others. */
static void export_names(struct declaration *before)
{
    struct scope *const scope = writer->scope->scope;
    if (!scope || !reader->first_pass)
        return;
    for (struct declaration *one = before ? before->next : scope->first; one; one = one->next) {
        one->flags |= DECL_EXPORTED;
        if (one->kind == DECL_LET || one->kind == DECL_VAR) /* what is exported is a copy: it may not change */
            refuse_name(SC_E_NOTSUP, one->name, one->line);
    }
}

/* namespace A { export const b = 1 }: a block whose exported names become an object's fields. */
void namespace_statement(void)
{
    struct scope_level level;
    struct value value;
    next_word();
    const uint32_t name = new_name();
    const unsigned object = new_place();
    emit(FULL_OBJ, object, 0, 0);
    if (!enter_level())
        return;
    open_scope(&level, SCOPE_BLOCK);
    expect('{');
    while (reader->word.kind != '}' && reader->word.kind != T_END) {
        struct declaration *const last = level.scope ? level.scope->last : 0;
        const int is_exported = accept_word(W_EXPORT);
        statement();
        if (is_exported)
            export_names(last);
    }
    expect('}');
    for (const struct declaration *one = level.scope ? level.scope->first : 0; one && !reader->first_pass;
        one = one->next) {
        if (!(one->flags & DECL_EXPORTED) || reader->failed)
            continue;
        set_named(&value, one->name);
        const unsigned place = value_place(&value);
        emit(FULL_PUT, object, text_constant(one->name), place);
        this_function->places = value.first_place;
    }
    close_scope(&level);
    leave_level();
    declare_name(name, DECL_CONST);
    set_value(&value, VALUE_PLACE, object, IS_OWN);
    if (!reader->failed)
        store_first(name, &value);
}

/* ---- types ---- */
static void note_type_name(void)
{
    if (reader->word.kind == T_NAME)
        name_record(id_here())->seen |= SEEN_AS_TYPE;
    expect(T_NAME);
}

/* type A<T> = B; */
static NEVER_INLINE void type_alias(void)
{
    next_word();
    note_type_name();
    type_arguments();
    expect('=');
    any_type();
    end_statement();
}

/* interface A<T> extends B, C { .. } */
static NEVER_INLINE void interface(void)
{
    next_word();
    note_type_name();
    type_arguments();
    if (accept_word(W_EXTENDS))
        do
            any_type();
        while (accept(','));
    type_members();
}

/* What `declare` stands before: nothing of it is there. Up to its { .. }, or its line's end. */
static NEVER_INLINE void declared_thing(void)
{
    const unsigned known = reader->word.known;
    const int is_named_block = known == W_CLASS || known == W_NAMESPACE || known == W_MODULE || known == W_ENUM
                               || known == W_ABSTRACT;
    next_word();
    const int has_block = is_named_block || reader->word.kind == '{'; /* `global` has no name */
    if (reader->word.kind == T_NAME)
        name_record(id_here())->seen |= SEEN_AS_TYPE;
    while (reader->word.kind != T_END && reader->word.kind != ';' && (has_block || !reader->word.new_line)) {
        const int is_block = reader->word.kind == '{';
        if (nesting(reader->word.kind) <= 0)
            next_word();
        else if (!skip_brackets())
            refuse_here(SC_E_SYNTAX);
        if (is_block && has_block)
            break;
    }
    accept(';');
}

/* type, interface, declare: nothing of them is left. `abstract class` is a class. */
int skip_type_statement(void)
{
    const unsigned known = reader->word.known, after = byte_after();
    const uint8_t *const start = reader->word.start;
    const int has_name = is_name_token(after);
    if (!reader->first_pass || !has_name)
        return 0;
    if (known == W_ABSTRACT) {
        next_word();
        erase_words(start);
        class_statement();
        return 1;
    }
    if (known == W_TYPE) {
        type_alias();
    } else if (known == W_INTERFACE) {
        interface();
    } else if (known == W_DECLARE) {
        next_word();
        if (reader->word.known == W_TYPE)
            type_alias();
        else if (reader->word.known == W_INTERFACE)
            interface();
        else
            declared_thing();
    } else {
        return 0;
    }
    erase_words(start);
    return 1;
}
