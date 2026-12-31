/*
 * SCRIPT's reader: TypeScript's types, read over and taken out of the words (2.13, script_writer.h). First pass only:
 * level 1 and the second pass never see one. Types are read as the language writes them and not checked: a malformed
 * one is refused with its line. Bank 2, leaf code, disk task only.
 */
#include "scripts/script_writer.h"

/* The reader calls itself for what is inside: too deep is an error, not a crash. */
int has_stack(void)
{
    if (stack_now() > reader->stack_end)
        return 1;
    refuse_here(SC_E_DEEP);
    return 0;
}

/* One bracket or block more around what is read. */
int enter_level(void)
{
    if (writer->level >= SC_DEEP) {
        refuse_here(SC_E_DEEP);
        return 0;
    }
    writer->level++;
    return has_stack();
}

/* .. one less. */
void leave_level(void)
{
    writer->level--;
}

/* The words from `from` up to the one the reader is at become holes; the lines stay. */
static NEVER_INLINE void erase_bytes(uint8_t *from)
{
    for (uint32_t i = 0; from < reader->word.start; i++) {
        work_in_text(i, 65);
        const unsigned token = *from;
        uint8_t *const next = from + token_size(token);
        if (token != TK_LINE && token != TK_LINES)
            while (from < next)
                *from++ = TK_PAD;
        from = next;
    }
}

/* From there to here: TypeScript's own, not there for the passes that follow. */
void erase_words(const uint8_t *from)
{
    if (reader->first_pass && !reader->failed)
        erase_bytes((uint8_t *)(uintptr_t)from);
}

/* The bracket there is one of T_PARAMS, T_LIST_PATTERN, T_OBJECT_PATTERN. */
void mark_bracket(const uint8_t *at, unsigned kind)
{
    if (reader->first_pass && !reader->failed)
        *(uint8_t *)(uintptr_t)at = (uint8_t)(TK_PARAMS + kind - T_PARAMS);
}

/* Over one > of what may be >> or >=. What is left of it is the word the reader is at, and is written so. */
static NEVER_INLINE void close_angle(void)
{
    const uint32_t kind = reader->word.kind;
    if (kind == '>') {
        next_word();
        return;
    }
    if ((kind & 255u) != '>') {
        refuse_here(SC_E_SYNTAX);
        return;
    }
    reader->word.kind = kind >> 8;
    for (unsigned i = 0; i < SIGN_COUNT && !reader->is_trying; i++)
        if (reader->signs[i] == reader->word.kind)
            *(uint8_t *)(uintptr_t)reader->word.start = (uint8_t)(TK_SIGN + i);
}

/* in, out, const: before a parameter's name. */
static void skip_variance(void)
{
    for (;;) {
        const unsigned known = reader->word.known, after = byte_after();
        const int has_name = is_name_token(after);
        if (known != W_CONST && known != W_IN && !(known == W_OUT && has_name))
            return;
        next_word();
    }
}

/* <A, B>: each may have a name, `extends`, `=`. */
void type_arguments(void)
{
    if (reader->word.kind != '<' || !enter_level())
        return;
    next_word();
    while (reader->word.kind != T_END && (reader->word.kind & 255u) != '>') {
        skip_variance();
        any_type();
        if (accept_word(W_EXTENDS))
            any_type();
        if (accept('='))
            any_type();
        if (!accept(','))
            break;
    }
    close_angle();
    leave_level();
}

/* What may stand behind the arguments of a call, or of a function that is not called here. */
static int may_follow_arguments(void)
{
    const uint32_t kind = reader->word.kind;
    return kind == '(' || kind == ')' || kind == ']' || kind == '}' || kind == ',' || kind == ';' || kind == ':'
           || kind == T_END || reader->word.new_line;
}

/* Do the words here read as a type? Over it then: nothing of the words is changed, no error stays. */
int try_type(void (*read_type)(void))
{
    const uint32_t level = writer->level;
    reader->is_trying = 1;
    read_type();
    const int is_type = !reader->failed;
    reader->is_trying = 0;
    writer->level = level;
    if (reader->patience < 0) /* the caller has said stop */
        return 0;
    forget_error();
    return is_type;
}

/* At < after a value: types, or a comparison? */
static int are_type_arguments(void)
{
    const struct bookmark mark = bookmark_here();
    const int are_types = try_type(type_arguments) && may_follow_arguments();
    return_to(&mark);
    return are_types;
}

/* First pass, at < after a value: f<T>(x), new Map<string, number>: the <T> goes. */
void generic_arguments(void)
{
    const uint8_t *const start = reader->word.start;
    if (!are_type_arguments())
        return;
    type_arguments();
    erase_words(start);
}

/* A function type's ( to ). */
void type_parameters(void)
{
    expect('(');
    while (reader->word.kind != ')' && reader->word.kind != T_END) {
        accept(SIGN_DOTS);
        if (reader->word.kind == '{' || reader->word.kind == '[')
            skip_brackets();
        else
            expect(T_NAME);
        accept('?');
        if (accept(':'))
            any_type();
        if (!accept(','))
            break;
    }
    expect(')');
}

/* `: type`, or what a function tells of what it is given: `x is T`, `asserts x`. */
void skip_return_type(void)
{
    if (!accept(':'))
        return;
    if (accept_word(W_ASSERTS) && (reader->word.kind != T_NAME || reader->word.new_line))
        return;
    any_type();
    if (reader->word.known == W_IS && !reader->word.new_line) {
        next_word();
        any_type();
    }
}

/* The words before the name of a type's member. */
static int is_member_modifier(unsigned known)
{
    return known == W_READONLY || known == W_GET || known == W_SET || known == W_NEW || known == W_STATIC;
}

/* readonly, get, new .. before a member's name; a member of that name stays. */
static NEVER_INLINE void skip_member_modifiers(void)
{
    while (is_member_modifier(reader->word.known)) {
        const struct bookmark mark = bookmark_here();
        const int is_new = reader->word.known == W_NEW;
        next_word();
        const uint32_t kind = reader->word.kind;
        const int is_member = kind == ':' || kind == '?' || kind == ',' || kind == ';' || kind == '}';
        if (is_member || (!is_new && (kind == '(' || kind == '<'))) {
            return_to(&mark);
            return;
        }
    }
}

/* [k: string], [K in A as B] */
static NEVER_INLINE void type_member_key(void)
{
    expect('[');
    any_type();
    if (accept(':') || accept_word(W_IN)) {
        any_type();
        if (accept_word(W_AS))
            any_type();
    }
    expect(']');
}

/* The -readonly and -? of a mapped type. */
static void accept_plus_or_minus(void)
{
    if (!accept('+'))
        accept('-');
}

/* a: T; m(x: T): U; [k: string]: T; -readonly [K in A]?: T */
static NEVER_INLINE void type_member(void)
{
    accept_plus_or_minus();
    skip_member_modifiers();
    const uint32_t kind = reader->word.kind;
    if (kind == '[')
        type_member_key();
    else if (kind == T_NAME || kind == T_TEXT || kind == T_NUM)
        next_word();
    accept_plus_or_minus();
    accept('?');
    type_arguments();
    if (reader->word.kind == '(') {
        type_parameters();
        skip_return_type();
    } else if (accept(':')) {
        any_type();
    }
    if (!accept(';') && !accept(',') && !reader->word.new_line && reader->word.kind != '}')
        refuse_here(SC_E_SYNTAX);
}

/* { .. }: an object type's, an interface's. */
void type_members(void)
{
    if (!enter_level())
        return;
    expect('{');
    while (reader->word.kind != '}' && reader->word.kind != T_END) {
        const uint8_t *const start = reader->word.start;
        type_member();
        if (reader->word.start == start)
            break;
    }
    expect('}');
    leave_level();
}

/* The words before a type. */
static int is_type_prefix(unsigned known)
{
    return known == W_KEYOF || known == W_UNIQUE || known == W_READONLY || known == W_INFER || known == W_TYPEOF;
}

/* keyof, typeof, infer .. before a type; a type of that name stays. */
static NEVER_INLINE void skip_type_prefixes(void)
{
    while (is_type_prefix(reader->word.known)) {
        const struct bookmark mark = bookmark_here();
        next_word();
        const uint32_t kind = reader->word.kind;
        const int is_type = kind == T_NAME || kind == T_TEXT || kind == T_HEAD || nesting(kind) > 0;
        if (reader->word.new_line || !is_type) {
            return_to(&mark);
            return;
        }
    }
}

/* (T) */
static NEVER_INLINE void type_in_brackets(void)
{
    if (!enter_level())
        return;
    next_word();
    any_type();
    expect(')');
    leave_level();
}

/* [T, U], [name: T, name?: T, ...U] */
static NEVER_INLINE void tuple_type(void)
{
    if (!enter_level())
        return;
    next_word();
    while (reader->word.kind != T_END && reader->word.kind != ']') {
        accept(SIGN_DOTS);
        any_type();
        accept('?');
        if (accept(':'))
            any_type();
        if (!accept(','))
            break;
    }
    expect(']');
    leave_level();
}

/* `a${T}` */
static NEVER_INLINE void template_type(void)
{
    if (!enter_level())
        return;
    while (reader->word.kind == T_HEAD || reader->word.kind == T_MID) {
        next_word();
        any_type();
    }
    expect(T_TAIL);
    leave_level();
}

/* number and the like take no <T>: in `x as number < 3` it is a comparison. */
static int is_simple_name(unsigned known)
{
    return known == W_NUMBER_ || known == W_STRING_ || known == W_BOOLEAN_ || known == W_ANY || known == W_OBJECT_;
}

/* A, A.B<C>, 1, -1, "a", import("x").A */
static NEVER_INLINE void type_name(void)
{
    const int is_minus = accept('-'), is_simple = is_simple_name(reader->word.known);
    const uint32_t kind = reader->word.kind;
    if (accept_word(W_IMPORT)) {
        skip_brackets();
    } else if (kind == T_NUM || (!is_minus && (kind == T_NAME || kind == T_TEXT))) {
        next_word();
    } else {
        refuse_here(SC_E_SYNTAX);
        return;
    }
    while (accept('.'))
        expect(T_NAME);
    if (!reader->word.new_line && !is_simple)
        type_arguments();
}

/* What stands between | and &, with its []. */
static NEVER_INLINE void simple_type(void)
{
    skip_type_prefixes();
    switch (reader->word.kind) {
    case '{': type_members(); break;
    case '[': tuple_type(); break;
    case '(': type_in_brackets(); break;
    case T_HEAD: template_type(); break;
    default: type_name();
    }
    while (reader->word.kind == '[' && !reader->word.new_line) {
        next_word();
        if (reader->word.kind != ']')
            any_type();
        expect(']');
    }
}

/* At (: is it what a function takes? */
static int is_function_type(void)
{
    const struct bookmark mark = bookmark_here();
    skip_brackets();
    const int is_function = reader->word.kind == SIGN_ARROW;
    return_to(&mark);
    return is_function;
}

/* new, abstract new: before a function type; a type of that name stays. */
static NEVER_INLINE void skip_new(void)
{
    const struct bookmark mark = bookmark_here();
    const int is_abstract = accept_word(W_ABSTRACT);
    const int is_new = accept_word(W_NEW);
    if ((is_abstract || is_new) && reader->word.kind != '(' && reader->word.kind != '<')
        return_to(&mark);
}

/* (a: T) => U */
static NEVER_INLINE void function_type(void)
{
    type_arguments();
    type_parameters();
    if (reader->word.kind == SIGN_ARROW)
        reader->word.kind = ':'; /* read on as after the ) of a function */
    else
        refuse_here(SC_E_SYNTAX);
    skip_return_type();
}

/* A extends B ? C : D, at `extends`. Without a ? it is the caller's: <T extends U>. */
static NEVER_INLINE void conditional_type(void)
{
    const struct bookmark mark = bookmark_here();
    next_word();
    any_type();
    if (!accept('?')) {
        return_to(&mark);
        return;
    }
    any_type();
    expect(':');
    any_type();
}

/* A whole type, up to where it ends: unions, functions, conditions. */
void any_type(void)
{
    if (!has_stack())
        return;
    accept('|');
    do {
        skip_new();
        if (reader->word.kind == '<' || (reader->word.kind == '(' && is_function_type())) {
            function_type();
            break;
        }
        accept('&');
        simple_type();
    } while (accept('|') || accept('&'));
    if (reader->word.known == W_EXTENDS && !reader->word.new_line)
        conditional_type();
}

/* `: type` after a name, out. */
void type_annotation(void)
{
    const uint8_t *const start = reader->word.start;
    if (!reader->first_pass || reader->word.kind != ':')
        return;
    skip_return_type();
    erase_words(start);
}
