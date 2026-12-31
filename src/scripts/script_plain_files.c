/*
 * SCRIPT's reader, level 1: the files, what they import and export, and level_1(), which leads the rest (2.13,
 * script_plain.h). All the files end up in one program: what a file imports is a name for the same place, so an import
 * costs nothing while it plays. Bank 2, leaf code, disk task only.
 */
#include "scripts/script_plain.h"

/* ---- import, export ---- */
/* What file `file` gives as `name` is `own_name` here. */
static NEVER_INLINE void import_name(uint32_t file, uint32_t name, uint32_t own_name)
{
    const struct symbol *const theirs = plain_exported(file, name);
    if (!theirs || theirs->kind == KIND_LATER || !own_name) {
        plain_give_up();
        return;
    }
    struct symbol *const symbol = plain_add(own_name, theirs->kind, theirs->place);
    symbol->fields = theirs->fields;
    symbol->routine = theirs->routine;
    symbol->file = theirs->file;
    symbol->flags = theirs->flags | SYMBOL_THEIRS;
}

/* { a, b as c } */
static NEVER_INLINE void import_names(uint32_t file)
{
    while (reader->word.kind != '}' && reader->word.kind != T_END) {
        const uint32_t name = plain_name_here();
        import_name(file, name, accept_word(W_AS) ? plain_name_here() : name);
        if (!accept(','))
            break;
    }
    expect('}');
}

/* import shapes, { sine as wave } from "./shapes"; import * as shapes from "./shapes"; */
static NEVER_INLINE void import_statement(void)
{
    next_word();
    const uint32_t file = next_imported_file();
    if (reader->word.kind == T_NAME) {
        import_name(file, W_DEFAULT, plain_name_here());
        accept(',');
    }
    if (accept('*')) {
        if (!accept_word(W_AS))
            plain_give_up();
        plain_add(plain_name_here(), KIND_FILE, 0)->file = (uint8_t)file;
    } else if (accept('{')) {
        import_names(file);
    }
    skip_import();
}

/* After `export default x`: x is read last, when all it may name is known. A new line ends it, if it can't go on
   with that word. */
static NEVER_INLINE void skip_default(void)
{
    int may_end = 0;
    if (reader->word.known == W_FUNCTION) {
        while (reader->word.kind != '(' && reader->word.kind != T_END)
            next_word();
        skip_brackets();
        skip_brackets();
        return;
    }
    while (reader->word.kind != T_END) {
        const uint32_t kind = reader->word.kind;
        const int begins = kind == T_NAME || kind == T_TEXT || kind == T_NUM || kind == '{' || kind == T_OBJECT_PATTERN;
        if (accept(';'))
            return;
        if (nesting(kind) < 0 || (may_end && reader->word.new_line && begins))
            return;
        may_end = kind == T_NAME || kind == T_NUM || kind == T_TEXT || nesting(kind) > 0;
        if (nesting(kind) > 0)
            skip_brackets();
        else
            next_word();
    }
}

/* What `export default` gives, at its value. `export default function lfo() {}`: found ahead by its name. */
static NEVER_INLINE void read_default(void)
{
    const int is_main = !reader->file;
    if (!is_function_here() || reader->word.known == W_ASYNC) {
        plain_give_up();
        return;
    }
    const struct bookmark start = bookmark_here();
    const int is_function = accept_word(W_FUNCTION);
    struct symbol *symbol = 0;
    if (is_function && reader->word.kind == T_NAME)
        symbol = plain_find(plain_name_here());
    if (!symbol)
        symbol = plain_add(W_DEFAULT, KIND_FUNCTION, 0);
    return_to(&start);
    symbol->routine = plain_function(symbol->routine, is_main);
}

/* At export -> 1: it was `default` and what it gives is still to be read, at *later. */
static NEVER_INLINE int export_statement(struct bookmark *later)
{
    next_word();
    if (reader->word.kind == '{' || reader->word.kind == '*') {
        skip_export_list();
        return 0;
    }
    if (!accept_word(W_DEFAULT)) {
        plain_statement();
        return 0;
    }
    if (is_name_alone()) {
        next_word();
        end_statement();
        return 0;
    }
    *later = bookmark_here();
    skip_default();
    return 1;
}

/* ---- a file ---- */
/* The names it gives to others: what they are, before they are forgotten. */
static void settle_exports(uint32_t file)
{
    for (struct exported *export = reader->files[file].exports; export; export = export->next)
        if (!export->source && !export->is_type)
            export->symbol = plain_find(export->name);
}

/* One file: its imports, its names, its lines. */
static NEVER_INLINE void read_file(uint32_t file)
{
    struct bookmark later = {0, 0, 0};
    int has_default = 0;
    start_file(file);
    while (reader->word.known == W_IMPORT)
        import_statement();
    plain_look_ahead();
    while (reader->word.kind != T_END) {
        if (reader->word.known == W_EXPORT)
            has_default |= export_statement(&later);
        else
            plain_statement();
    }
    if (has_default) {
        return_to(&later);
        read_default();
    }
    if (reader->failed)
        return;
    settle_exports(file);
    plain_forget_names(0);
}

/* ---- the function the engine calls ---- */
/* It may name fewer than the engine gives, and use them as nothing else. */
static int is_engines(const struct routine *routine)
{
    if (routine->parameter_count > ENGINE_GIVES || routine->result_kind == KIND_ANY)
        return 0;
    for (unsigned i = 0; i < routine->parameter_count; i++)
        if (routine->kinds[i] != KIND_ANY && routine->kinds[i] != KIND_AUDIO + i)
            return 0;
    return 1;
}

/* What the script exports as its default, if the engine can call it. */
static const struct routine *main_routine(void)
{
    const struct symbol *const symbol = plain_exported(0, W_DEFAULT);
    const struct routine *const routine = symbol && symbol->kind == KIND_FUNCTION ? symbol->routine : 0;
    return routine && is_engines(routine) ? routine : 0;
}

/* ---- all of it ---- */
static NEVER_INLINE int take_state(void)
{
    struct level1 *const state = take_room(sizeof *state);
    if (!state)
        return 0;
    plain = state;
    plain->code = OPERATIONS_OF((struct sc_prog *)(void *)reader->room);
    plain->places = plain->most_places = SC_HOSTS;
    plain->routine_room = reader->function_count;
    plain->routines = take_room(plain->routine_room * (uint32_t)sizeof(struct routine));
    reader->low = (char *)plain->code;
    reader->points = 0;
    plain_constant_of_bits(0, 0);
    plain_number(1.0);
    plain_constant_of_bits(0, NAN_HIGH);
    return !reader->failed;
}

/* Tries the script at level 1: every file, then the program put together. */
int level_1(void)
{
    forget_names();
    if (!take_state())
        return 0;
    plain_emit(PLAIN_END, 0, 0, 0); /* where the function goes back to when the engine calls it */
    for (uint32_t i = 0; i < reader->file_count && !reader->failed; i++)
        read_file(reader->file_order[i]);
    plain_emit(PLAIN_END, 0, 0, 0);
    const struct routine *const main = reader->failed ? 0 : main_routine();
    if (main)
        plain_link(main);
    return main && !reader->failed;
}
