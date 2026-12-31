/*
 * SCRIPT's reader: one value and what hangs on it, `a.b[c](d)?.e` (2.13, script_writer.h): literals, lists, objects,
 * templates, Math, audio and clock, calls. Bank 2, leaf code, disk task only.
 */
#include "scripts/script_math.h"
#include "scripts/script_writer.h"

/* The values of a call are in one array: some of them are spread, f(...a). */
#define ALL_IN_ARRAY 0xffffu
#define COUNT_HINT_MAX 1000u

/* ---- lists and objects ---- */
/* One value of a list, in brackets of its own: a : in it is no ? 's, `in` is allowed. */
static NEVER_INLINE void single_value(struct value *value)
{
    const uint8_t in_choice = writer->in_choice, no_in = writer->no_in;
    writer->in_choice = writer->no_in = 0;
    assignment(value);
    writer->in_choice = in_choice;
    writer->no_in = no_in;
}

/* The values of a list, up to `end`, into the array at `place`. */
static NEVER_INLINE void list_items(unsigned place, uint32_t end)
{
    const uint32_t at = emit(FULL_ARR, place, 0, 0);
    const unsigned places = this_function->places;
    uint32_t count = 0;
    while (reader->word.kind != end && reader->word.kind != T_END) {
        struct value item;
        const int is_spread = accept(SIGN_DOTS);
        if (reader->word.kind == ',' && end == ']')
            set_constant(&item, CONST_UNDEFINED); /* [a, , b] */
        else
            single_value(&item);
        emit(is_spread ? FULL_ADDL : FULL_ADDA, place, value_place(&item), 0);
        this_function->places = (uint16_t)places;
        count++;
        if (!accept(','))
            break;
    }
    operation_at(at)->c = (uint16_t)(count > COUNT_HINT_MAX ? COUNT_HINT_MAX : count);
    expect(end);
}

/* [1, ...a, x] */
static NEVER_INLINE void array_literal(struct value *value)
{
    if (!enter_level())
        return;
    const unsigned place = new_place();
    next_word();
    list_items(place, ']');
    leave_level();
    set_value(value, VALUE_PLACE, place, IS_OWN);
}

/* A field's key: a, "a", 1, [x] -> a constant, or a place. */
void property_key(struct value *key)
{
    if (reader->word.kind == T_NAME || reader->word.kind == T_TEXT) {
        set_text(key, id_here());
        next_word();
    } else if (reader->word.kind == T_NUM) {
        set_number(key, reader->word.number);
        next_word();
    } else {
        expect('[');
        single_value(key);
        expect(']');
    }
    value_place(key);
}

/* `get`, `set`, `async` before a method: is it one, or a field of that name? */
static int is_method_modifier(void)
{
    const unsigned known = reader->word.known, after = byte_after();
    if (known != W_GET && known != W_SET && known != W_ASYNC)
        return 0;
    return after >= TK_KNOWN_NAME || (after >= TK_NUM && after <= TK_NAME) || after == TK_BRACKET;
}

/* e() { .. }, get f() { .. }, after its key. */
static NEVER_INLINE void object_method(unsigned object, const struct value *key, unsigned name, unsigned how,
    unsigned flags)
{
    struct value method;
    function_value(&method, FUNCTION_METHOD | flags, name);
    operation_at(emit(FULL_DEF, object, key->place, method.place))->weight = (uint8_t)how;
}

/* a: 1, ["c" + d]: 2, b, after its key. number: how many fields came before -> 1: { a = 1 }, which can only be names
   to be filled. */
static NEVER_INLINE int object_field(unsigned object, struct value *key, unsigned name, int is_plain_name,
    uint32_t number)
{
    struct value value;
    int is_pattern = 0;
    if (accept(':')) {
        protect_value(key);
        writer->next_function_name = (uint16_t)name;
        single_value(&value);
        writer->next_function_name = 0;
    } else if (is_plain_name) { /* { b } */
        refer_to(name, DECL_USED);
        set_named(&value, name);
        is_pattern = reader->first_pass && accept('=');
        if (is_pattern)
            single_value(&value);
    } else {
        refuse_here(SC_E_SYNTAX);
        return 0;
    }
    const unsigned hint = number > 255u ? 255u : number;
    operation_at(emit(FULL_PUT, object, key->place, value_place(&value)))->weight = (uint8_t)hint;
    if (name && !reader->first_pass)
        name_record(name)->hint = (uint8_t)hint;
    return is_pattern;
}

/* One entry of { .. } -> 1: it can only be a name to be filled. */
static NEVER_INLINE int object_entry(unsigned object, uint32_t number)
{
    struct value value;
    unsigned how = 0, flags = 0;
    if (accept(SIGN_DOTS)) {
        single_value(&value);
        emit(FULL_ADDO, object, value_place(&value), 0);
        return 0;
    }
    const int has_modifier = is_method_modifier();
    if (has_modifier) {
        if (reader->word.known == W_ASYNC)
            flags = FUNCTION_ASYNC;
        else
            how = reader->word.known == W_GET ? DEF_GET : DEF_SET;
        writer->has_accessors |= how != 0;
        next_word();
    }
    const uint32_t kind = reader->word.kind;
    const int is_plain_name = kind == T_NAME && !has_modifier && !is_reserved(reader->word.known);
    const uint32_t name = kind == T_NAME || kind == T_TEXT ? id_here() : 0u;
    if (kind == '*') {
        refuse_here(SC_E_NOTSUP);
        return 0;
    }
    property_key(&value);
    if (reader->word.kind != '(' && reader->word.kind != '<')
        return object_field(object, &value, name, is_plain_name, number);
    object_method(object, &value, name, how, flags);
    return 0;
}

/* { a: 1, b, ...c } -> 1: it can only be names to be filled. */
static NEVER_INLINE int object_literal(struct value *value)
{
    int is_pattern = 0;
    uint32_t count = 0;
    if (!enter_level())
        return 0;
    const unsigned object = new_place(), places = this_function->places;
    const uint32_t at = emit(FULL_OBJ, object, 0, 0);
    next_word();
    while (reader->word.kind != '}' && reader->word.kind != T_END) {
        is_pattern |= object_entry(object, count++);
        this_function->places = (uint16_t)places;
        if (!accept(','))
            break;
    }
    operation_at(at)->c = (uint16_t)(count > COUNT_HINT_MAX ? COUNT_HINT_MAX : count);
    expect('}');
    leave_level();
    set_value(value, VALUE_PLACE, object, IS_OWN);
    return is_pattern;
}

/* `a${x}b` */
static NEVER_INLINE void template_literal(struct value *value)
{
    const unsigned first = this_function->places;
    unsigned count = 0;
    if (!enter_level())
        return;
    for (;;) {
        const uint32_t kind = reader->word.kind;
        struct value part;
        if (reader->word.length || !count) {
            set_text(&part, id_here());
            move_to_next_place(&part, first + count++);
        }
        next_word();
        if (kind == T_TAIL || reader->failed)
            break;
        single_value(&part);
        move_to_next_place(&part, first + count++);
        if (reader->word.kind != T_MID && reader->word.kind != T_TAIL)
            refuse_here(SC_E_SYNTAX);
    }
    this_function->places = (uint16_t)(first + 1u);
    emit_into(value, FULL_CAT, 8u * first, 8u * first, count);
    value->first_place = (uint16_t)first;
    leave_level();
}

/* ---- calls ---- */
/* A ... in the brackets the reader is at? */
static NEVER_INLINE int has_spread(void)
{
    const struct bookmark mark = bookmark_here();
    int found = 0, depth = 0;
    do {
        depth += nesting(reader->word.kind);
        found = depth == 1 && reader->word.kind == SIGN_DOTS;
        next_word();
    } while (depth > 0 && !found && reader->word.kind != T_END);
    return_to(&mark);
    return found;
}

/* At (: what a function is given -> how many, in the places from here on; ALL_IN_ARRAY: one array of them. */
static NEVER_INLINE unsigned arguments(void)
{
    unsigned count = 0;
    if (!enter_level())
        return 0;
    if (has_spread()) {
        next_word();
        list_items(new_place(), ')');
        leave_level();
        return ALL_IN_ARRAY;
    }
    expect('(');
    while (reader->word.kind != ')' && reader->word.kind != T_END) {
        struct value value;
        const unsigned place = this_function->places;
        single_value(&value);
        move_to_next_place(&value, place);
        count++;
        if (!accept(','))
            break;
    }
    expect(')');
    leave_level();
    return count;
}

/* The function and its `this` into two places, one after the other; the value is the first one then. */
void prepare_callee(struct value *value)
{
    const unsigned first_place = value->first_place;
    const unsigned owner = value->kind == VALUE_SUPER ? THIS_PLACE : value->place;
    const int is_method = value->kind == VALUE_ELEMENT || value->kind == VALUE_SUPER;
    unsigned place;
    if (value->kind == VALUE_FIELD) {
        place = reuse_place(value);
        new_place();
        emit(FULL_GETM, place, value->place, value->field);
    } else {
        settle_tests(value);
        const int is_in_place = value->kind == VALUE_PLACE && value->flags & IS_OWN && value->place == 8u * first_place;
        if (is_in_place)
            this_function->places = (uint16_t)first_place;
        place = new_place();
        new_place();
        move_into(value, place);
        emit(FULL_MOV, place + 8u, is_method ? owner : PLACE_OF(CONST_UNDEFINED), 0);
    }
    set_value(value, VALUE_PLACE, place, IS_OWN);
    value->first_place = (uint16_t)first_place;
}

/* .. and it runs, with what it is given: at its (. */
static void emit_call(struct value *value, unsigned operation)
{
    const unsigned place = value->place, first_place = value->first_place;
    const unsigned count = reader->word.kind == '(' ? arguments() : 0u;
    if (count == ALL_IN_ARRAY)
        emit(operation + 1u, place, 0, 0);
    else
        emit(operation, place, count, 0);
    this_function->places = (uint16_t)((place >> 3) + 1u);
    set_value(value, VALUE_PLACE, place, IS_OWN);
    value->first_place = (uint16_t)first_place;
}

/* ---- Math ---- */
#define FUNCTIONS_OF_ONE (W_RANDOM - W_SIN) /* sin .. clz32: the first in the list */

/* Math's functions of two numbers that have an operation of their own; 0: by its name. */
static int math_operation(uint32_t id)
{
    switch (id) {
    case W_ATAN2: return FULL_ATAN2;
    case W_POW: return FULL_POW;
    case W_IMUL: return FULL_IMUL;
    case W_MIN: return FULL_MIN;
    case W_MAX: return FULL_MAX;
    }
    return FULL_HYPOT;
}

/* The next value of Math.max(a, b ..): worked out with those before it. */
static NEVER_INLINE void add_math_value(struct value *value, uint32_t id, unsigned count)
{
    struct value next;
    const unsigned first_place = value->first_place;
    protect_value(value);
    single_value(&next);
    const unsigned right = value_place(&next);
    const unsigned left = value_place(value);
    if (count > 1u && id < W_MIN) /* pow, atan2 and imul take two */
        return;
    this_function->places = (uint16_t)first_place;
    const unsigned operation = math_operation(id);
    emit_into(value, operation, new_place(), left, right);
    value->first_place = (uint16_t)first_place;
}

/* Math.sin(x), at its (. */
static NEVER_INLINE void math_call(struct value *value, uint32_t id)
{
    const unsigned first_place = this_function->places;
    const int takes_one = id == W_LOG || id - W_SIN < FUNCTIONS_OF_ONE;
    unsigned count = 0;
    if (!enter_level())
        return;
    next_word();
    set_number(value, math_of_nothing(id));
    while (reader->word.kind != ')' && reader->word.kind != T_END) {
        struct value unused;
        if (!count)
            single_value(value);
        else if (takes_one)
            single_value(&unused);
        else
            add_math_value(value, id, count);
        count++;
        if (!accept(','))
            break;
    }
    expect(')');
    leave_level();
    if (count == 1u || (count && takes_one)) {
        const unsigned place = value_place(value);
        this_function->places = (uint16_t)first_place;
        if (id == W_MIN || id == W_MAX)
            emit_into(value, FULL_NUM, new_place(), place, 0);
        else
            emit_into(value, FULL_FN, new_place(), place, id == W_HYPOT ? (unsigned)W_ABS : id);
    }
    value->first_place = (uint16_t)first_place;
}

/* Math.x, after the name. */
static NEVER_INLINE void math_member(struct value *value, uint32_t id)
{
    double constant;
    if (math_constant(id, &constant)) {
        set_number(value, constant);
    } else if (id != W_LOG && id - W_SIN > W_HYPOT - W_SIN) {
        refuse_id(SC_E_MATH, id);
    } else if (id == W_RANDOM && reader->word.kind == '(') {
        reader->uses |= SC_U_RANDOM;
        skip_brackets();
        set_value(value, VALUE_PLACE, 0, 0);
        emit_into(value, FULL_RAND, new_place(), 0, 0);
    } else if (reader->word.kind == '(' && !has_spread()) {
        math_call(value, id);
    } else {
        reader->uses |= id == W_RANDOM ? SC_U_RANDOM : 0;
        set_value(value, VALUE_PLACE, tagged_constant(id, TAG_NATIVE), IS_FIXED);
    }
}

/* ---- audio, clock, note ---- */
enum { HOST_AUDIO, HOST_CLOCK, HOST_NOTE, HOST_NOBODY };

/* Whose is `clock.beats`, by its place in v[]? */
static unsigned host_owner(uint32_t at)
{
    if (at >= (SC_NOTE ? SC_NOW : SC_NUMBER))
        return HOST_NOBODY;
    if (at >= SC_NUMBER)
        return HOST_NOTE;
    return at < SC_LEVEL ? HOST_CLOCK : HOST_AUDIO;
}

/* points(16), at its number: one of three sizes, one a script. */
static NEVER_INLINE void points_size(void)
{
    struct value size;
    single_value(&size);
    const int is_size = size.flags & IS_KNOWN && is_points_size(size.number);
    const uint32_t count = is_size ? (uint32_t)size.number : 0u;
    if (reader->first_pass)
        return;
    if (!count || (reader->points && reader->points != count))
        refuse_here(SC_E_POINTS);
    reader->points = (uint16_t)count;
}

/* clock.x, audio.x, note.x, after the name. */
static NEVER_INLINE void host_member(struct value *value, uint32_t id)
{
    static const uint8_t errors[] = {SC_E_AUDIO, SC_E_CLOCK, SC_E_NOTE};
    const unsigned host = value->place;
    const uint32_t at = id - W_PLAYING;
    const int is_list = at == SC_SAMPLES || at == SC_POINTS, is_boolean = at == SC_PLAYING || at == SC_GATE;
    const int is_wait = host == HOST_CLOCK && id == W_WAIT;
    if (host_owner(at) != host && !is_wait) {
        refuse_id(errors[host], id);
        return;
    }
    const unsigned atom = atom_of(id);
    if (is_list && accept('(')) {
        if (at == SC_POINTS)
            points_size();
        expect(')');
        set_value(value, VALUE_PLACE, tagged_constant(at == SC_POINTS, TAG_SOUND), IS_FIXED);
    } else if (is_list || is_boolean || is_wait) {
        set_value(value, VALUE_FIELD, tagged_constant(host, TAG_HOST), 0);
        value->field = (uint16_t)atom;
    } else {
        set_value(value, VALUE_PLACE, 8u * at | HOST, IS_FIXED);
    }
}

/* ---- members ---- */
/* shapes.x, of `import * as shapes`. */
static NEVER_INLINE void file_member(struct value *value, uint32_t id)
{
    const struct exported *export = reader->files[value->place].exports;
    while (export && export->public_name != id)
        export = export->next;
    if (export)
        set_global(value, export_place(export), IS_FIXED | CAN_CHANGE);
    else
        refuse_id(SC_E_EXPORT, id);
}

/* .x, after the name. */
static NEVER_INLINE void named_member(struct value *value, uint32_t id)
{
    switch (value->kind) {
    case VALUE_MATH: math_member(value, id); return;
    case VALUE_FILE: file_member(value, id); return;
    case VALUE_HOST: host_member(value, id); return;
    }
    value_place(value);
    value->kind = VALUE_FIELD;
    value->flags &= CAN_CHANGE;
    value->field = (uint16_t)atom_of(id);
    value->field_name = (uint16_t)id;
    value->hint = reader->first_pass ? 0 : name_record(id)->hint;
    value->name = 0;
}

/* At the name after a point. */
static NEVER_INLINE void member_here(struct value *value)
{
    if (reader->word.kind != T_NAME) {
        refuse_here(SC_E_SYNTAX);
        return;
    }
    const uint32_t id = id_here();
    next_word();
    named_member(value, id);
}

/* [x] */
static NEVER_INLINE void element_here(struct value *value)
{
    struct value key;
    if (!enter_level())
        return;
    next_word();
    if (value->kind == VALUE_HOST || value->kind == VALUE_MATH || value->kind == VALUE_FILE) {
        const int is_text = reader->word.kind == T_TEXT && byte_after() == TK_BRACKET_END;
        const uint32_t id = is_text ? id_here() : 0;
        if (is_text) {
            next_word();
            next_word();
            leave_level();
            named_member(value, id);
            return;
        }
    }
    protect_value(value);
    const unsigned first_place = value->first_place;
    expression(&key);
    expect(']');
    leave_level();
    value->field = (uint16_t)value_place(&key);
    value->kind = VALUE_ELEMENT;
    value->flags = (value->flags | key.flags) & CAN_CHANGE;
    value->first_place = (uint16_t)first_place;
    value->name = 0;
}

/* ?. -> the jump that is taken when there is nothing. */
static NEVER_INLINE uint32_t optional_member(struct value *value)
{
    uint32_t jump;
    const uint32_t kind = reader->word.kind;
    if (kind == '(' || kind == '<') {
        generic_arguments();
        prepare_callee(value);
        jump = emit(FULL_JNIL, 0, value->place, 0);
        emit_call(value, FULL_CALL);
        return jump;
    }
    jump = emit(FULL_JNIL, 0, value_place(value), 0);
    value->made_at = 0;
    if (kind != '[')
        member_here(value);
    return jump;
}

/* After a chain with ?.: its value, or undefined. */
static NEVER_INLINE void end_optional_chain(struct value *value, uint32_t jumps, unsigned first_place)
{
    const unsigned place = 8u * first_place;
    move_to_next_place(value, first_place);
    const uint32_t done = emit(FULL_JMP, 0, 0, 0);
    aim_jumps_here(jumps);
    emit(FULL_MOV, place, PLACE_OF(CONST_UNDEFINED), 0);
    aim_jumps_here(done);
    set_value(value, VALUE_PLACE, place, IS_OWN);
}

/* x!: it is there, says TypeScript. */
static void skip_assertion(void)
{
    const uint8_t *const start = reader->word.start;
    next_word();
    erase_words(start);
}

/* Nobody looks at the value: what comes next ends the expression. */
static int ends_here(void)
{
    const uint32_t kind = reader->word.kind;
    return kind == ';' || kind == ')' || kind == '}' || kind == ',' || kind == T_END || reader->word.new_line;
}

/* One more of what may hang on a value -> 0: there was none. */
static NEVER_INLINE int next_member(struct value *value, uint32_t *optional_jumps, int is_unused)
{
    const uint32_t kind = reader->word.kind;
    const int is_same_line = !reader->word.new_line;
    if (kind == '.') {
        next_word();
        member_here(value);
    } else if (kind == SIGN_MAYBE) {
        next_word();
        *optional_jumps = join_jumps(*optional_jumps, optional_member(value));
    } else if (kind == '[') {
        element_here(value);
    } else if (kind == '(') {
        prepare_callee(value);
        emit_call(value, FULL_CALL);
    } else if (kind == '<' && reader->first_pass) {
        generic_arguments();
        return reader->word.kind == '(';
    } else if (kind == '!' && reader->first_pass && is_same_line) {
        skip_assertion();
    } else if ((kind == SIGN_INCREMENT || kind == SIGN_DECREMENT) && is_same_line) {
        next_word();
        step_value(value, kind, 1, is_unused && ends_here());
    } else if (kind == T_HEAD) { /* f`a${x}` */
        refuse_words(SC_E_NOTSUP, "f`..`");
        return 0;
    } else {
        return 0;
    }
    return 1;
}

/* ---- one value ---- */
/* First pass: [ or { was a list or an object, and a = comes after it: it was names to be filled, and is read again. */
static NEVER_INLINE void read_as_pattern(struct value *value, const struct position *start, uint32_t kind)
{
    const unsigned marked = kind == '[' ? T_LIST_PATTERN : T_OBJECT_PATTERN;
    read_again(start);
    mark_bracket(reader->word.start, marked);
    reader->word.kind = marked;
    destructuring(value);
}

/* [ .. ] or { .. }: if a = follows it was a pattern: it is read again as one. */
static NEVER_INLINE void list_or_object(struct value *value)
{
    struct position start;
    const uint32_t kind = reader->word.kind;
    int is_pattern = 0;
    save_position(&start);
    if (kind == '[')
        array_literal(value);
    else
        is_pattern = object_literal(value);
    if (reader->first_pass && reader->word.kind == '=')
        read_as_pattern(value, &start, kind);
    else if (is_pattern)
        refuse_here(SC_E_SYNTAX);
}

static NEVER_INLINE void primary_value(struct value *value);

/* First pass, at <: <T>(x: T) => .., <T>x */
static NEVER_INLINE void after_type_arguments(struct value *value)
{
    const uint8_t *const start = reader->word.start;
    type_arguments();
    erase_words(start);
    assignment(value);
}

/* new A.B(x) */
static NEVER_INLINE void new_object(struct value *value)
{
    if (!has_stack())
        return;
    next_word();
    if (reader->word.kind == '.') {
        refuse_words(SC_E_NOTSUP, "new.target");
        return;
    }
    primary_value(value);
    while (accept('.'))
        member_here(value);
    const uint8_t *const start = reader->word.start;
    if (reader->first_pass && reader->word.kind == '<') {
        type_arguments();
        erase_words(start);
    }
    prepare_callee(value);
    emit_call(value, FULL_NEW);
}

/* super(x), super.x(y) */
static NEVER_INLINE void super_value(struct value *value)
{
    const unsigned flags = this_function->flags;
    next_word();
    if (flags & FUNCTION_ARROW || !(flags & (FUNCTION_CLASS | FUNCTION_METHOD))) {
        refuse_words(SC_E_NOTSUP, "super here");
        return;
    }
    if (reader->word.kind == '(') {
        const unsigned place = new_place();
        new_place();
        emit(FULL_PARENT, place, 0, 0);
        emit(FULL_MOV, place + 8u, THIS_PLACE, 0);
        set_value(value, VALUE_PLACE, place, IS_OWN);
        emit_call(value, FULL_CALL);
        set_first_fields();
        return;
    }
    expect('.');
    this_function->flags |= FUNCTION_NEEDS_HOME;
    set_value(value, VALUE_SUPER, 0, 0);
    if (reader->word.kind == T_NAME)
        value->field = (uint16_t)atom_of(id_here());
    expect(T_NAME);
}

/* A name, noted as read. One with a . or [ after it may get fields. */
static NEVER_INLINE void name_value(struct value *value)
{
    const uint32_t id = id_here();
    const unsigned after = byte_after();
    const unsigned fields = after == TK_POINT || after == TK_BRACKET ? DECL_HAS_FIELDS : 0u;
    refer_to(id, DECL_USED | fields | (after == TK_POINT ? 0u : DECL_AS_VALUE));
    next_word();
    set_named(value, id);
}

/* The words that are values, or begin one. */
static NEVER_INLINE void word_value(struct value *value)
{
    const unsigned known = reader->word.known;
    switch (known) {
    case W_TRUE:
    case W_FALSE:
    case W_NULL:
        next_word();
        set_constant(value, known == W_NULL ? CONST_NULL : CONST_FALSE + (known == W_TRUE));
        return;
    case W_THIS:
        refer_to(W_THIS, DECL_USED);
        next_word();
        set_this(value);
        return;
    case W_CLASS: class_value(value, 0); return;
    case W_NEW: new_object(value); return;
    case W_SUPER: super_value(value); return;
    case W_YIELD:
    case W_IMPORT:
    case W_AWAIT: refuse_here(SC_E_NOTSUP); return;
    }
    if (is_reserved(known) || reader->word.kind != T_NAME)
        refuse_here(SC_E_SYNTAX);
    else
        name_value(value);
}

/* A value, nothing after it. */
static NEVER_INLINE void primary_value(struct value *value)
{
    if (is_function_here()) {
        function_value(value, 0, 0);
        return;
    }
    switch (reader->word.kind) {
    case T_NUM:
        set_number(value, reader->word.number);
        next_word();
        return;
    case T_TEXT:
        set_text(value, id_here());
        next_word();
        return;
    case T_HEAD: template_literal(value); return;
    case '(':
        if (!enter_level())
            return;
        next_word();
        expression(value);
        expect(')');
        leave_level();
        if (value->name && reader->word.kind == '.') /* (f as any).count */
            refer_to(value->name, DECL_HAS_FIELDS);
        return;
    case T_LIST_PATTERN:
    case T_OBJECT_PATTERN: destructuring(value); return;
    case '[':
    case '{': list_or_object(value); return;
    case '/':
    case SIGN2('/', '='):
        reader->word.previous_line = reader->word.line;
        refuse_words(SC_E_NOTSUP, "RegExp");
        return;
    case '<':
        if (reader->first_pass) {
            after_type_arguments(value);
            return;
        }
    }
    word_value(value);
}

/* A value and what hangs on it: a.b[c](d)?.e, x++. is_unused: nobody looks at what x++ gives. */
void postfix_value(struct value *value, int is_unused)
{
    uint32_t optional_jumps = 0;
    set_value(value, VALUE_PLACE, 0, 0); /* (what it is after an error) */
    primary_value(value);
    const unsigned first_place = value->first_place;
    while (!reader->failed && next_member(value, &optional_jumps, is_unused))
        ;
    if (optional_jumps)
        end_optional_chain(value, optional_jumps, first_place);
}
