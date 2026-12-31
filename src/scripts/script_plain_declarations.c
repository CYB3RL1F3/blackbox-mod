/*
 * SCRIPT's reader, level 1: what a statement declares: variables, objects whose fields are known, enums, functions
 * (2.13, script_plain.h). Bank 2, leaf code, disk task only.
 */
#include "scripts/script_plain.h"

/* ---- a value of its own ---- */
static NEVER_INLINE void own_value(struct symbol *symbol, int is_constant);

/* { a: 1, b }: each field is a variable. */
static NEVER_INLINE void own_object(struct symbol *symbol)
{
    struct symbol *last = 0;
    symbol->fields = 0;
    if (!enter_level())
        return;
    while (reader->word.kind != '}' && reader->word.kind != T_END) {
        const struct bookmark at_name = bookmark_here();
        const int is_text = reader->word.kind == T_TEXT;
        const uint32_t name = is_text ? NAME_OF(reader->word.text)->id : plain_name_here();
        if (is_text)
            next_word();
        last = plain_add_field(symbol, last, name);
        if (!accept(':')) /* { a }: the variable of that name */
            return_to(&at_name);
        own_value(last, 0);
        if (!accept(','))
            break;
    }
    leave_level();
    expect('}');
    symbol->kind = KIND_OBJECT;
    plain->places_kept = plain->places;
}

/* const f = (x) => ..: a function with a name, as if it had been written `function f`. */
static NEVER_INLINE void own_function(struct symbol *symbol)
{
    struct routine *const routine = plain_new_routine();
    if (reader->word.known == W_ASYNC)
        plain_give_up();
    symbol->routine = routine;
    symbol->kind = KIND_FUNCTION; /* known before it is read: one that calls itself is found so */
    plain_function(routine, 0);
    plain->places_kept = plain->places;
}

/* `symbol`, already a name or a field, gets what comes after its = */
static NEVER_INLINE void own_value(struct symbol *symbol, int is_constant)
{
    const struct plain_value *const value = &plain->value;
    const unsigned place = plain_new_place();
    plain->places_kept = 0;
    if (is_function_here()) {
        own_function(symbol);
        return;
    }
    if (accept('{')) {
        own_object(symbol);
        return;
    }
    plain_assignment();
    plain_settle();
    if (value->kind == KIND_ANY)
        plain_becomes(KIND_NUMBER);
    const int is_array = plain_is_array(value->kind);
    /* a constant, or the engine's: nothing to keep */
    const int is_there = value->place >= PLAIN_CONSTANT || value->place < SC_HOSTS;
    symbol->kind = value->kind;
    symbol->place = value->place;
    if (value->symbol) {
        symbol->fields = value->symbol->fields;
        symbol->routine = value->symbol->routine;
        symbol->file = value->symbol->file;
    }
    if (is_constant || is_array)
        symbol->flags |= SYMBOL_FIXED;
    const int is_kept = is_array ? !is_there : value->kind == KIND_NUMBER && !(is_constant && is_there);
    if (is_kept) {
        plain_move_into(place);
        symbol->place = (uint16_t)place;
    }
    if (plain->places_kept < place + 1u) /* the places above are free again, but for an object's fields */
        plain->places = place + 1u;
}

/* ---- names to be filled: { a, b: c, d = 3 }, [a, b] ---- */
/* A name of the pattern gets the value. */
static NEVER_INLINE void own_part(struct symbol *symbol, int is_constant)
{
    const struct plain_value *const value = &plain->value;
    const int is_there = value->place >= PLAIN_CONSTANT || value->place < SC_HOSTS;
    symbol->kind = value->kind;
    symbol->place = value->place;
    if (value->symbol) {
        symbol->fields = value->symbol->fields;
        symbol->routine = value->symbol->routine;
        symbol->file = value->symbol->file;
    }
    if (is_constant)
        symbol->flags |= SYMBOL_FIXED;
    if (value->kind != KIND_NUMBER || (is_constant && is_there))
        return;
    symbol->place = value->flags & IS_TEMPORARY ? value->place : (uint16_t)plain_new_place();
    plain_move_into(symbol->place);
}

/* Is there a field `name` in the object? */
static int has_field(const struct plain_value *object, uint32_t name)
{
    return object->kind != KIND_OBJECT || plain_find_field(object->symbol, name);
}

/* One name of the pattern, out of `from`; index: its place in a list. */
static NEVER_INLINE void pattern_part(const struct plain_value *from, uint32_t index, int is_list, int is_constant)
{
    const uint32_t field = plain_name_here();
    const uint32_t name = !is_list && accept(':') ? plain_name_here() : field;
    const int is_missing = !is_list && !has_field(from, field);
    if (reader->failed)
        return;
    if (is_list) {
        plain_work_out(PLAIN_LDX, from->place, plain_number((double)index));
        plain->value.kind = from->kind == KIND_ARRAYS ? KIND_ARRAY : KIND_NUMBER;
    } else if (!is_missing) {
        plain->value = *from;
        plain_member(field);
    }
    struct symbol *const symbol = plain_declare(name);
    if (accept('=') != is_missing) /* only a field that is known not to be there takes it */
        plain_give_up();
    else if (is_missing)
        own_value(symbol, is_constant);
    else
        own_part(symbol, is_constant);
}

/* The names get the value's parts; ends after the closing bracket. */
void plain_pattern(int is_constant)
{
    const int is_list = reader->word.kind == '[';
    const uint32_t closes = is_list ? ']' : '}';
    if (!enter_level())
        return;
    if (plain->value.kind == KIND_ANY && is_list)
        plain_becomes(KIND_ARRAY);
    const unsigned kind = plain->value.kind;
    const int has_fields = kind >= KIND_ANY && kind <= KIND_FILE && kind != KIND_FUNCTION;
    if (is_list ? !plain_is_array(kind) : !has_fields)
        plain_give_up();
    const struct plain_value from = plain->value;
    next_word();
    for (uint32_t i = 0; reader->word.kind != closes && reader->word.kind != T_END; i++) {
        if (is_list && accept(',')) /* [, b] */
            continue;
        pattern_part(&from, i, is_list, is_constant);
        if (!accept(','))
            break;
    }
    expect(closes);
    leave_level();
}

/* { a, b } = x: what is on the right first, then the names. */
static NEVER_INLINE void pattern_variable(int is_constant)
{
    const struct bookmark names = bookmark_here();
    skip_brackets();
    expect('=');
    plain_assignment();
    if (plain->value.kind == KIND_NUMBER || plain_is_array(plain->value.kind))
        plain_hold();
    const struct bookmark after = bookmark_here();
    return_to(&names);
    plain_pattern(is_constant);
    return_to(&after);
}

/* ---- let, const, var ---- */
/* `var` belongs to the whole function: it is like `let` if it is there for the first time, and in a block only if
   nothing around has the name and no turn of a loop finds the value of the one before. */
static int is_like_let(uint32_t name, int has_value)
{
    const struct symbol *const symbol = plain_find(name);
    if (plain->blocks > (plain->routine ? 1u : 0u))
        return has_value && !symbol;
    return !plain->routine || !symbol || symbol->owner != plain->routine;
}

/* One name of a let, const or var. */
static NEVER_INLINE void variable(int is_constant, int is_var)
{
    const uint32_t name = plain_name_here();
    const int has_value = reader->word.kind == '=';
    if (is_var && !is_like_let(name, has_value))
        plain_give_up();
    struct symbol *const symbol = plain_declare(name);
    if (accept('=')) {
        own_value(symbol, is_constant);
        return;
    }
    symbol->place = (uint16_t)plain_new_place();
    symbol->kind = KIND_NUMBER;
    plain_emit(PLAIN_MOV, symbol->place, CONSTANT_NAN, 0);
}

/* At let, const, var, up to the ; */
void plain_variables(void)
{
    const int is_constant = reader->word.known == W_CONST, is_var = reader->word.known == W_VAR;
    do {
        next_word();
        if (nesting(reader->word.kind) > 0)
            pattern_variable(is_constant);
        else
            variable(is_constant, is_var);
    } while (reader->word.kind == ',');
}

/* ---- enum, function ---- */
/* A = 1, B: numbers known now -> its value. */
static NEVER_INLINE struct symbol *enum_member(struct symbol *object, struct symbol *last, double number)
{
    const uint32_t name = plain_name_here();
    struct symbol *const field = plain_add_field(object, last, name);
    if (accept('=')) {
        plain_assignment();
        if (!plain_is_known(&plain->value))
            plain_give_up();
        else
            number = plain_known(plain->value.place);
    }
    field->place = (uint16_t)plain_number(number);
    field->kind = KIND_NUMBER;
    field->flags = SYMBOL_FIXED;
    plain_add(name, KIND_NUMBER, field->place)->flags = SYMBOL_FIXED; /* the next ones may name it */
    return field;
}

/* At enum, const enum. */
void plain_enum(void)
{
    double next = 0;
    struct symbol *last = 0;
    accept_word(W_CONST);
    next_word();
    struct symbol *const object = plain_declare(plain_name_here());
    const struct symbol *const last_symbol = plain->last_symbol;
    expect('{');
    while (reader->word.kind != '}' && reader->word.kind != T_END) {
        last = enum_member(object, last, next);
        if (reader->failed)
            return;
        next = plain_known(last->place) + 1.0;
        if (!accept(','))
            break;
    }
    plain_forget_names(last_symbol);
    object->kind = KIND_OBJECT;
    expect('}');
}

/* function f(..) { .. }, at `function`. The file's own were found ahead. */
void plain_named_function(void)
{
    const struct bookmark start = bookmark_here();
    next_word();
    const uint32_t name = plain_name_here();
    const int is_files = !plain->routine && !plain->blocks;
    struct symbol *symbol = is_files ? plain_find(name) : 0;
    if (!symbol || symbol->kind != KIND_FUNCTION) {
        symbol = plain_declare(name);
        symbol->kind = KIND_FUNCTION;
        symbol->routine = plain_new_routine();
    }
    if (!symbol->routine || symbol->routine->state >= ROUTINE_BEING_READ) {
        plain_give_up();
        return;
    }
    return_to(&start);
    plain_function(symbol->routine, 0);
}
