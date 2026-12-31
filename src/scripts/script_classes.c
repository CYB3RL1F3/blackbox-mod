/*
 * SCRIPT's reader: classes (2.13, script_writer.h).
 *
 * A class is its constructor, a function whose fields hold the methods' object (its prototype) and, hidden, the
 * function that gives an object's fields their first values and the class it extends. The object is made where `new`
 * is, with the prototype of the class named there; super() is a plain call of the parent's constructor with the same
 * `this`.
 *
 * Three functions belong to a class: the constructor; `init`, the values of its fields; `statics`, those of the class's
 * own. The last two are written in pieces, each where its field stands, one piece jumping to the next. Bank 2, leaf
 * code, disk task only.
 */
#include "scripts/script_writer.h"

enum { CLASS_CONSTRUCTOR, CLASS_INIT, CLASS_STATICS, CLASS_FUNCTIONS };

struct class_reading {
    struct function init, statics;
    uint32_t init_end, statics_end; /* their last piece's jump to the next one */
    uint32_t number;                /* the first of its three functions */
    unsigned place, name;
    uint8_t is_derived, has_constructor;
};

/* What stands before a member's name. */
struct member_words {
    uint8_t is_static, is_type; /* abstract, declare: nothing of it is there while it runs */
    uint8_t flags, how;         /* FUNCTION_ASYNC; DEF_GET, DEF_SET */
};

/* A constructor's first lines: its private x are set, its fields get their first values. */
void set_first_fields(void)
{
    const unsigned places = this_function->places;
    for (const struct field_parameter *one = this_function->field_parameters; one; one = one->next) {
        unsigned place = one->place;
        if (one->is_boxed) {
            place = new_place();
            emit(FULL_GETB, place, one->place, 0);
        }
        emit(FULL_SET, THIS_PLACE, atom_of(one->name), place);
        this_function->places = (uint16_t)places;
    }
    if (!this_function->has_fields)
        return;
    const unsigned place = new_place();
    new_place();
    emit(FULL_INIT, place, 0, 0);
    emit(FULL_CALL, place, 0, 0);
    this_function->places = (uint16_t)places;
}

/* ---- the words before a member ---- */
static int is_erased_modifier(unsigned known)
{
    return known == W_PUBLIC || known == W_PRIVATE || known == W_PROTECTED || known == W_READONLY || known == W_OVERRIDE
           || known == W_ABSTRACT || known == W_DECLARE;
}

/* The word here is before a member's name, and is not the name itself? */
static int is_member_modifier(void)
{
    const unsigned known = reader->word.known, after = byte_after();
    const int is_modifier = is_erased_modifier(known) || known == W_STATIC || known == W_ASYNC || known == W_GET
                            || known == W_SET || known == W_ACCESSOR;
    const int is_name = is_name_token(after) || after == TK_SMALL || after == TK_NUM || after == TK_TEXT;
    const int is_star = after == TK_STAR, is_block = after == TK_BRACE && known == W_STATIC;
    return is_modifier && (is_name || is_star || is_block || after == TK_BRACKET);
}

/* public static async get ..: the words before a member's name. Those of TypeScript go. */
static NEVER_INLINE void read_member_words(struct member_words *words)
{
    words->is_static = words->is_type = words->flags = words->how = 0;
    while (is_member_modifier()) {
        const unsigned known = reader->word.known;
        const uint8_t *const start = reader->word.start;
        if (known == W_ACCESSOR)
            refuse_here(SC_E_NOTSUP);
        next_word();
        if (is_erased_modifier(known))
            erase_words(start);
        words->is_type |= known == W_ABSTRACT || known == W_DECLARE;
        words->is_static |= known == W_STATIC;
        if (known == W_ASYNC)
            words->flags = FUNCTION_ASYNC;
        if (known == W_GET || known == W_SET)
            words->how = known == W_GET ? DEF_GET : DEF_SET;
    }
    writer->has_accessors |= words->how;
}

/* [key: string]: T */
static int is_index_signature(void)
{
    const struct bookmark mark = bookmark_here();
    if (!reader->first_pass || !accept('['))
        return 0;
    const int is_signature = reader->word.kind == T_NAME && byte_after() == TK_COLON;
    return_to(&mark);
    return is_signature;
}

/* First pass: a member that is only a type, out. */
static NEVER_INLINE void skip_type_member(const uint8_t *start)
{
    if (reader->word.kind == '[')
        skip_brackets();
    else
        next_word();
    if (!accept('?'))
        accept('!');
    type_arguments();
    if (reader->word.kind == '(')
        type_parameters();
    skip_return_type();
    end_statement();
    erase_words(start);
}

/* ---- fields ---- */
/* One piece of `init` or of `statics` begins here -> the jump over it. */
static NEVER_INLINE uint32_t begin_piece(struct function *function, uint32_t *end, struct scope_level *level)
{
    const uint32_t over = emit(FULL_JMP, 0, 0, 0);
    function->outer = this_function;
    this_function = function;
    writer->function_depth++;
    function->places = FIRST_PARAMETER;
    if (*end)
        aim_jumps_here(*end);
    else
        function->start = writer->next_operation;
    start_label();
    open_scope(level, SCOPE_FUNCTION);
    return over;
}

/* The end of a piece of a class's hidden functions, and the jump that will lead to the next piece. */
static NEVER_INLINE void end_piece(uint32_t over, uint32_t *end, struct scope_level *level)
{
    close_scope(level);
    *end = emit(FULL_JMP, 0, 0, 0);
    this_function = this_function->outer;
    writer->function_depth--;
    aim_jumps_here(over);
}

/* x = 1; after its key. */
static NEVER_INLINE void class_field(struct class_reading *class, int is_static, const struct value *key, unsigned name)
{
    struct scope_level level;
    struct value value;
    struct function *const function = is_static ? &class->statics : &class->init;
    uint32_t *const end = is_static ? &class->statics_end : &class->init_end;
    const uint8_t *const start = reader->word.start;
    if (key->flags & IS_OWN) {
        refuse_words(SC_E_NOTSUP, "a [ ] field");
        return;
    }
    if (reader->first_pass && (accept('?') || accept('!')))
        erase_words(start);
    type_annotation();
    if (reader->first_pass && !is_static && writer->scope->scope)
        writer->scope->scope->mark = 1;
    const uint32_t over = begin_piece(function, end, &level);
    set_constant(&value, CONST_UNDEFINED);
    if (accept('=')) {
        writer->next_function_name = (uint16_t)name;
        assignment(&value);
        writer->next_function_name = 0;
    }
    emit(FULL_SETX, THIS_PLACE, key->place, value_place(&value));
    end_piece(over, end, &level);
    end_statement();
}

/* static { .. } */
static NEVER_INLINE void static_block(struct class_reading *class)
{
    struct scope_level level;
    const uint32_t over = begin_piece(&class->statics, &class->statics_end, &level);
    statement();
    end_piece(over, &class->statics_end, &level);
}

/* ---- methods ---- */
/* First pass: a function without a body is only a type. */
void forget_overload(const struct position *start)
{
    const struct bookmark end = bookmark_here();
    read_again(start);
    return_to(&end);
    end_statement();
    erase_words(start->word.start);
}

/* constructor(..) { .. } */
static NEVER_INLINE int class_constructor(struct class_reading *class)
{
    struct function function;
    const unsigned derived = class->is_derived ? FUNCTION_DERIVED : 0u;
    const uint32_t over = emit(FULL_JMP, 0, 0, 0);
    const uint32_t number = class->number + CLASS_CONSTRUCTOR;
    writer->next_function_name = 0;
    if (!function_code(&function, FUNCTION_METHOD | FUNCTION_CLASS | FUNCTION_LOOSE | derived, number, class->name))
        return 0;
    aim_jumps_here(over);
    class->has_constructor = 1;
    return 1;
}

/* f(x) { .. }, get f() { .. }: into the prototype, or the class itself. */
static NEVER_INLINE int class_method(const struct class_reading *class, const struct member_words *words,
    const struct value *key, unsigned name)
{
    struct value method;
    const unsigned object = words->is_static ? class->place : class->place + 8u;
    if (!function_value(&method, FUNCTION_METHOD | FUNCTION_LOOSE | words->flags, name))
        return 0;
    operation_at(emit(FULL_DEF, object, key->place, method.place))->weight = words->how;
    return 1;
}

/* First pass: grow?(by: number): the ? goes. */
static void skip_optional_mark(void)
{
    const uint8_t *const start = reader->word.start;
    if (!reader->first_pass || reader->word.kind != '?' || byte_after() != TK_ROUND)
        return;
    next_word();
    erase_words(start);
}

/* One field, method, `get`, `set` or `static { }` of a class. */
static NEVER_INLINE void class_member(struct class_reading *class)
{
    struct member_words words;
    struct position start;
    struct value key;
    const unsigned places = this_function->places;
    if (accept(';'))
        return;
    save_position(&start);
    read_member_words(&words);
    if (reader->first_pass && (words.is_type || is_index_signature())) {
        skip_type_member(start.word.start);
        return;
    }
    if (words.is_static && reader->word.kind == '{') {
        static_block(class);
        return;
    }
    if (reader->word.kind == '*') {
        refuse_here(SC_E_NOTSUP);
        return;
    }
    const int is_constructor = reader->word.known == W_CONSTRUCTOR && !words.is_static;
    const int has_name = reader->word.kind == T_NAME || reader->word.kind == T_TEXT;
    const unsigned name = has_name ? id_here() : 0u;
    property_key(&key);
    skip_optional_mark();
    if (reader->word.kind != '(' && reader->word.kind != '<') {
        class_field(class, words.is_static, &key, name);
    } else {
        const int has_body = is_constructor ? class_constructor(class) : class_method(class, &words, &key, name);
        if (!has_body)
            forget_overload(&start);
    }
    this_function->places = (uint16_t)places;
}

/* ---- the class ---- */
/* No constructor is written: the one that hands all it is given to its parent's. */
static NEVER_INLINE void default_constructor(struct class_reading *class)
{
    struct function function;
    const uint32_t over = emit(FULL_JMP, 0, 0, 0);
    const unsigned flags = FUNCTION_METHOD | FUNCTION_CLASS | (class->is_derived ? FUNCTION_DERIVED : 0u);
    begin_function(&function, flags, class->number + CLASS_CONSTRUCTOR, class->name);
    if (class->is_derived) {
        const unsigned parent = new_place(), that = new_place(), given = new_place();
        emit(FULL_PARENT, parent, 0, 0);
        emit(FULL_MOV, that, THIS_PLACE, 0);
        emit_given(given, 0);
        emit(FULL_CALLV, parent, 0, 0);
    }
    set_first_fields();
    emit(FULL_RET, 0, PLACE_OF(CONST_UNDEFINED), 0);
    end_function(&function);
    aim_jumps_here(over);
}

/* The pieces of `init` or `statics` end here. */
static NEVER_INLINE void end_pieces(struct function *function, uint32_t end)
{
    const uint32_t over = emit(FULL_JMP, 0, 0, 0);
    function->outer = this_function;
    this_function = function;
    writer->function_depth++;
    aim_jumps_here(end);
    emit(FULL_RET, 0, PLACE_OF(CONST_UNDEFINED), 0);
    end_function(function);
    aim_jumps_here(over);
}

/* super.x in a field's value: the function has to know whose it is. */
static void give_home(const struct function *function, unsigned place, unsigned home)
{
    if (function->flags & FUNCTION_NEEDS_HOME)
        emit(FULL_DEF, home, text_constant(W_HOME_), place);
}

/* The fields' functions, once all of the class is read: `init` is kept, `statics` runs. */
static NEVER_INLINE void finish_fields(struct class_reading *class)
{
    if (class->init_end) {
        const unsigned init = new_place();
        end_pieces(&class->init, class->init_end);
        emit(FULL_FUNC, init, class->number + CLASS_INIT, 0);
        give_home(&class->init, init, class->place + 8u);
        const uint32_t at = emit(FULL_DEF, class->place, text_constant(W_INIT_), init);
        operation_at(at)->weight = DEF_HIDDEN;
    }
    if (class->statics_end) {
        const unsigned statics = new_place(), that = new_place();
        end_pieces(&class->statics, class->statics_end);
        emit(FULL_FUNC, statics, class->number + CLASS_STATICS, 0);
        give_home(&class->statics, statics, class->place);
        emit(FULL_MOV, that, class->place, 0);
        emit(FULL_CALL, statics, 0, 0);
    }
}

/* extends Base<T> implements Shape, Other<T>: the parent into the place after the class's. */
static NEVER_INLINE void class_parent(struct class_reading *class)
{
    struct value parent;
    const uint8_t *start;
    set_constant(&parent, CONST_NONE);
    if (accept_word(W_EXTENDS)) {
        class->is_derived = 1;
        postfix_value(&parent, 0);
        start = reader->word.start;
        if (reader->first_pass) {
            type_arguments();
            erase_words(start);
        }
    }
    move_into(&parent, class->place + 8u);
    start = reader->word.start;
    if (!accept_word(W_IMPLEMENTS))
        return;
    do
        any_type();
    while (accept(','));
    erase_words(start);
}

/* The name of a class is known inside it. */
static uint32_t class_own_name(void)
{
    const unsigned known = reader->word.known;
    if (reader->word.kind != T_NAME || known == W_EXTENDS || known == W_IMPLEMENTS)
        return 0;
    return new_name();
}

/* class A<T> extends B { .. }, as a value. name: what it is given to, if it has no name of its own. */
void class_value(struct value *value, unsigned name)
{
    struct class_reading class;
    struct scope_level level;
    const uint8_t *start;
    if (!enter_level())
        return;
    next_word();
    const uint32_t own_name = class_own_name();
    class.place = new_place();
    new_place();
    class.name = own_name ? own_name : name;
    writer->next_function_name = 0;
    class.number = writer->function_count;
    writer->function_count += CLASS_FUNCTIONS;
    class.is_derived = class.has_constructor = 0;
    class.init_end = class.statics_end = 0;
    start = reader->word.start;
    if (reader->first_pass) {
        type_arguments();
        erase_words(start);
    }
    open_scope(&level, SCOPE_BLOCK);
    begin_function(&class.init, FUNCTION_METHOD, class.number + CLASS_INIT, class.name);
    this_function = class.init.outer;
    begin_function(&class.statics, FUNCTION_METHOD, class.number + CLASS_STATICS, class.name);
    this_function = class.statics.outer;
    writer->function_depth -= 2u;
    if (own_name)
        declare_name(own_name, DECL_CONST);
    class_parent(&class);
    emit(FULL_FUNC, class.place, class.number + CLASS_CONSTRUCTOR, 0);
    emit(FULL_CLASS, class.place, 0, 0);
    if (own_name) {
        set_value(value, VALUE_PLACE, class.place, 0);
        store_first(own_name, value);
    }
    expect('{');
    while (reader->word.kind != '}' && reader->word.kind != T_END)
        class_member(&class);
    expect('}');
    if (!class.has_constructor)
        default_constructor(&class);
    finish_fields(&class);
    close_scope(&level);
    this_function->places = (uint16_t)((class.place >> 3) + 1u);
    set_value(value, VALUE_PLACE, class.place, IS_OWN);
    leave_level();
}
