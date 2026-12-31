/*
 * SCRIPT's reader: files as modules, and the two passes over them (2.13, script_writer.h): import, export, the lines
 * outside any function, and level 2's program put together. Bank 2, leaf code, disk task only.
 */
#include "scripts/script_writer.h"
#include "scripts/script_library.h"

/* ---- exports ---- */
/* What file `file` gives to others as `name`; 0: nothing. */
static struct exported *exported(uint32_t file, uint32_t name)
{
    struct exported *export = reader->files[file].exports;
    uint32_t count = 0;
    while (export && export->public_name != name) {
        export = export->next;
        work_in_loop(++count, 7);
    }
    return export;
}

/* This file gives `name` to others as `public_name`; source: it is another file's. First pass. A type of that name
   makes room for it. */
static NEVER_INLINE struct exported *add_export(uint32_t public_name, uint32_t name, struct exported *source)
{
    struct file *const file = &reader->files[reader->file];
    struct exported *export = exported(reader->file, public_name);
    if (export && !export->is_type) {
        refuse_name(SC_E_TWICE, public_name, reader->word.previous_line);
        return 0;
    }
    if (!export) {
        export = take_room(sizeof *export);
        if (!export)
            return 0;
        export->next = file->exports;
        file->exports = export;
    }
    export->public_name = (uint16_t)public_name;
    export->name = (uint16_t)name;
    export->source = source;
    export->line = reader->word.previous_line;
    export->is_type = 0;
    return export;
}

/* .. as a type, unless there is a value of that name. */
static void add_type_export(uint32_t name)
{
    struct exported *const export = exported(reader->file, name) ? 0 : add_export(name, name, 0);
    if (export)
        export->is_type = 1;
}

/* What another file exports as `name`. */
static NEVER_INLINE struct exported *find_export(uint32_t file, uint32_t name)
{
    struct exported *const export = exported(file, name);
    if (!export)
        refuse_name(SC_E_EXPORT, name, reader->word.previous_line);
    return export;
}

/* At the end of a file, while its names mean their declarations: each export finds its own. */
NEVER_INLINE void settle_exports(void)
{
    for (struct exported *export = reader->files[reader->file].exports; export; export = export->next) {
        const uint32_t meaning = name_record(export->name)->meaning;
        struct declaration *const one = (struct declaration *)(void *)(reader->room + meaning);
        let_others_work(60);
        if (export->source || export->is_type)
            continue;
        if (meaning) {
            export->declaration = one;
            export->source = one->kind == DECL_IMPORT ? one->export : 0;
            one->flags |= DECL_EXPORTED | DECL_AS_VALUE;
        } else if (name_record(export->name)->seen & SEEN_AS_TYPE) {
            export->is_type = 1;
        } else {
            refuse_name(SC_E_NAME, export->name, export->line);
            return;
        }
    }
}

/* The names declared since `before` are for others. */
static NEVER_INLINE void export_since(const struct declaration *before, const struct scope *scope)
{
    for (const struct declaration *one = before ? before->next : scope->first; one && !reader->failed; one = one->next)
        add_export(one->name, one->name, 0);
}

/* ---- import ---- */
uint32_t next_imported_file(void)
{
    const struct file *const file = &reader->files[reader->file];
    const uint32_t number = reader->imports_seen++;
    if (number < file->import_count)
        return reader->imports[file->first_import + number].file;
    refuse_here(SC_E_SYNTAX);
    return 0;
}

/* `import type A ..`, `import type { .. }`: is it that, or a name `type`? */
static int is_type_import(void)
{
    const unsigned after = byte_after();
    if (reader->word.known != W_TYPE)
        return 0;
    if (after == TK_BRACE || after == TK_STAR)
        return 1;
    const struct bookmark mark = bookmark_here();
    next_word();
    const int is_type = reader->word.kind == T_NAME && reader->word.known != W_FROM;
    return_to(&mark);
    return is_type;
}

/* One name of an import: a declaration that stands for the other file's. */
static NEVER_INLINE void import_name(uint32_t file, uint32_t public_name, uint32_t name)
{
    struct exported *const export = find_export(file, public_name);
    struct declaration *const declaration = export ? declare_name(name, DECL_IMPORT) : 0;
    if (declaration)
        declaration->export = export;
}

/* { type A }: a name after the word `type`. */
static int is_type_item(void)
{
    const unsigned after = byte_after();
    return reader->word.known == W_TYPE && is_name_token(after);
}

/* a as b, type T, -> the public name and the file's own; what is only a type goes. */
static NEVER_INLINE void import_item(uint32_t file)
{
    const uint8_t *const start = reader->word.start;
    int is_type = 0;
    if (is_type_item()) {
        next_word();
        is_type = 1;
    }
    const uint32_t public_name = reader->word.kind == T_NAME ? id_here() : 0;
    uint32_t name = public_name;
    expect(T_NAME);
    if (accept_word(W_AS))
        name = new_name();
    if (reader->failed)
        return;
    if (!is_type) {
        struct exported *const export = find_export(file, public_name);
        is_type = export && export->is_type;
    }
    if (reader->word.kind != '}')
        expect(',');
    if (is_type) {
        name_record(name)->seen |= SEEN_AS_TYPE;
        erase_words(start);
    } else {
        import_name(file, public_name, name);
    }
}

/* The rest of an import that has been dealt with: from "./x"; */
void skip_import(void)
{
    while (reader->word.kind != T_TEXT && reader->word.kind != T_END && reader->word.kind != ';')
        next_word();
    expect(T_TEXT);
    end_statement();
}

/* The file is named behind the names: looked up first. */
static NEVER_INLINE void import_statement(void)
{
    const uint8_t *const start = reader->word.start;
    next_word();
    if (is_type_import()) {
        int depth = 0;
        for (; reader->word.kind != T_TEXT && reader->word.kind != T_END && reader->word.kind != ';'; next_word()) {
            depth += nesting(reader->word.kind);
            if (reader->word.kind == T_NAME)
                name_record(id_here())->seen |= SEEN_AS_TYPE;
        }
        if (depth)
            refuse_here(SC_E_SYNTAX);
        skip_import();
        erase_words(start);
        return;
    }
    const uint32_t file = next_imported_file();
    if (reader->word.kind == T_NAME) { /* the default */
        import_name(file, W_DEFAULT, new_name());
        accept(',');
    }
    if (accept('*')) {
        if (!accept_word(W_AS))
            refuse_here(SC_E_SYNTAX);
        struct declaration *const declaration = declare_name(new_name(), DECL_FILE);
        if (declaration)
            declaration->number = file;
    } else if (accept('{')) {
        while (reader->word.kind != '}' && reader->word.kind != T_END)
            import_item(file);
        expect('}');
    }
    skip_import();
}

/* ---- export ---- */
/* { a as b, c } from "./x"; */
static NEVER_INLINE void export_list(void)
{
    const struct bookmark mark = bookmark_here();
    skip_brackets();
    const int is_theirs = reader->word.known == W_FROM;
    const uint32_t file = is_theirs ? next_imported_file() : 0;
    return_to(&mark);
    next_word();
    while (reader->word.kind != '}' && reader->word.kind != T_END) {
        if (is_type_item())
            next_word();
        const uint32_t name = reader->word.kind == T_NAME ? id_here() : 0;
        uint32_t public_name = name;
        expect(T_NAME);
        if (accept_word(W_AS)) {
            public_name = reader->word.kind == T_NAME ? id_here() : 0;
            expect(T_NAME);
        }
        if (reader->failed)
            return;
        if (is_theirs)
            add_export(public_name, name, find_export(file, name));
        else if (!add_export(public_name, name, 0))
            return;
        if (!accept(','))
            break;
    }
    expect('}');
    if (is_theirs)
        skip_import();
    else
        end_statement();
}

/* * from "./x" */
static NEVER_INLINE void export_all(void)
{
    next_word();
    if (reader->word.known == W_AS) {
        refuse_here(SC_E_NOTSUP);
        return;
    }
    const uint32_t file = next_imported_file();
    for (struct exported *one = reader->files[file].exports; one && !reader->failed; one = one->next)
        if (one->public_name != W_DEFAULT)
            add_export(one->public_name, one->name, one);
    skip_import();
}

/* .. it stays that variable. */
int is_name_alone(void)
{
    const struct bookmark mark = bookmark_here();
    if (reader->word.kind != T_NAME || is_reserved(reader->word.known))
        return 0;
    next_word();
    const int is_alone = reader->word.kind == ';' || reader->word.kind == T_END || reader->word.new_line;
    return_to(&mark);
    return is_alone;
}

/* A function or a class with a name of its own? */
static int is_named_declaration(void)
{
    const struct bookmark mark = bookmark_here();
    accept_word(W_ABSTRACT);
    accept_word(W_ASYNC);
    const int is_declaration = reader->word.known == W_FUNCTION || reader->word.known == W_CLASS;
    next_word();
    const int has_name = reader->word.kind == T_NAME && reader->word.known != W_EXTENDS
                         && reader->word.known != W_IMPLEMENTS;
    return_to(&mark);
    return is_declaration && has_name;
}

/* A number, a text: it can't be called. */
static int is_no_function(const struct value *value)
{
    return value->flags & IS_FIXED && value->kind == VALUE_PLACE
           && (value->flags & IS_KNOWN || (value->place & 3u) == CONSTANT);
}

/* export default x, after `default`. */
static NEVER_INLINE void export_default(const struct scope *scope)
{
    struct value value;
    if (is_name_alone()) {
        if (reader->first_pass)
            add_export(W_DEFAULT, id_here(), 0);
        next_word();
        end_statement();
        return;
    }
    if (is_named_declaration()) {
        const struct declaration *const last = scope->last;
        statement();
        const struct declaration *const one = last ? last->next : scope->first;
        if (reader->first_pass && one)
            add_export(W_DEFAULT, one->name, 0);
        return;
    }
    const int is_function = is_function_here();
    writer->next_function_name = W_DEFAULT;
    writer->main_follows = is_function && !reader->file && !reader->first_pass;
    assignment(&value);
    writer->next_function_name = 0;
    if (!reader->file && !reader->first_pass && is_no_function(&value))
        refuse(SC_E_NOFUNC, "", 0);
    declare_name(W_DEFAULT, DECL_CONST);
    if (reader->first_pass)
        add_export(W_DEFAULT, W_DEFAULT, 0);
    if (!reader->failed)
        store_first(W_DEFAULT, &value);
    end_statement();
}

/* export type A = .., export interface A { .. }, export declare .. */
static NEVER_INLINE int export_type(void)
{
    const struct bookmark mark = bookmark_here();
    if (reader->word.known != W_TYPE && reader->word.known != W_INTERFACE && reader->word.known != W_DECLARE)
        return 0;
    next_word();
    while (reader->word.known == W_TYPE || reader->word.known == W_INTERFACE || is_reserved(reader->word.known))
        next_word();
    const uint32_t name = reader->word.kind == T_NAME ? id_here() : 0;
    return_to(&mark);
    if (!name || !skip_type_statement())
        return 0;
    add_type_export(name);
    return 1;
}

/* First pass: export default interface A { .. } */
static NEVER_INLINE int export_default_type(void)
{
    const struct bookmark mark = bookmark_here();
    if (!accept_word(W_DEFAULT))
        return 0;
    if (reader->word.known == W_INTERFACE && skip_type_statement()) {
        add_type_export(W_DEFAULT);
        return 1;
    }
    return_to(&mark);
    return 0;
}

/* First pass: export type { A } from "./x" */
static int skip_type_list(void)
{
    const unsigned after = byte_after();
    if (reader->word.known != W_TYPE || (after != TK_BRACE && after != TK_STAR))
        return 0;
    next_word();
    if (reader->word.kind == '{')
        skip_brackets();
    else
        next_word();
    if (reader->word.known == W_FROM || reader->word.known == W_AS)
        skip_import();
    else
        end_statement();
    return 1;
}

/* .. of an export: { a, b } or *, and its from "./x". */
void skip_export_list(void)
{
    if (reader->word.kind == '{')
        skip_brackets();
    else
        next_word();
    if (reader->word.known == W_FROM)
        skip_import();
    else
        end_statement();
}

/* export .. of any kind. The second pass has only what makes operations left to do. */
static NEVER_INLINE void export_statement(const struct scope *scope)
{
    const uint8_t *const start = reader->word.start;
    next_word();
    if (!reader->first_pass && (reader->word.kind == '{' || reader->word.kind == '*')) {
        skip_export_list();
        return;
    }
    if (reader->first_pass && (skip_type_list() || export_type() || export_default_type())) {
        erase_words(start);
    } else if (reader->word.kind == '{') {
        export_list();
    } else if (reader->word.kind == '*') {
        export_all();
    } else if (accept_word(W_DEFAULT)) {
        export_default(scope);
    } else if (reader->word.kind != T_NAME) {
        refuse_here(SC_E_SYNTAX);
    } else {
        const struct declaration *const last = scope->last;
        statement();
        if (reader->first_pass)
            export_since(last, scope);
    }
}

/* ---- a file ---- */
/* What a file reads and does not declare has to be the language's own. */
static NEVER_INLINE void check_names_left(uint32_t first)
{
    static const uint16_t refused[] = {W_JSON, W_REGEXP, W_SYMBOL, W_DATE, W_EVAL, W_GLOBALTHIS, W_FUNCTION_};
    for (uint32_t i = first; i < writer->reference_count && !reader->failed; i++) {
        const struct reference *const one = &writer->references[i];
        work_in_loop(i, 80);
        if (one->name < W_UNDEFINED || one->name > W_FUNCTION_) {
            refuse_name(one->name == W_THIS ? SC_E_NOTSUP : SC_E_NAME, one->name, one->line);
            return;
        }
        if (one->flags & DECL_CHANGED)
            refuse_name(SC_E_CONST, one->name, one->line);
        for (unsigned k = 0; k < sizeof refused / sizeof *refused; k++)
            if (one->name == refused[k])
                refuse_name(SC_E_NOTSUP, one->name, one->line);
    }
    writer->reference_count = first;
}

/* Second pass: each export's place, once the file's names have theirs. */
static NEVER_INLINE void place_exports(void)
{
    for (struct exported *export = reader->files[reader->file].exports; export; export = export->next) {
        if (export->source || export->is_type)
            continue;
        const uint32_t meaning = name_record(export->name)->meaning;
        const struct binding *const binding = &writer->bindings[meaning - 1u];
        let_others_work(30);
        if (meaning)
            export->place = binding->kind == BIND_FILE ? binding->declaration->place : binding->place;
    }
}

/* All a file says, at its outermost level. */
static NEVER_INLINE void file_statements(const struct scope *scope)
{
    while (reader->word.kind != T_END) {
        const unsigned known = reader->word.known, after = byte_after();
        const int is_other_import = after == TK_ROUND || after == TK_POINT; /* import("./x"), import.meta */
        const int is_import = known == W_IMPORT && !is_other_import;
        if (is_import && reader->first_pass) {
            import_statement();
        } else if (is_import) {
            skip_import();
        } else if (known == W_EXPORT) {
            export_statement(scope);
        } else {
            statement();
        }
    }
}

/* One file, in one of the two passes, in a scope of its own. */
static NEVER_INLINE void read_module(uint32_t file)
{
    struct scope_level level;
    const uint32_t first_reference = writer->reference_count;
    start_file(file);
    open_scope(&level, SCOPE_FILE);
    if (reader->failed)
        return;
    if (!reader->first_pass)
        place_exports();
    file_statements(level.scope);
    close_scope(&level);
    if (reader->first_pass)
        check_names_left(first_reference);
}

/* ---- script_library.h ---- */
/* Its functions, one after the other: name(x) { .. } */
static NEVER_INLINE void read_library(void)
{
    if (!reader->library_count)
        return;
    start_file(reader->file_count);
    while (reader->word.kind != T_END) {
        struct function function;
        struct scope_level level;
        const unsigned name = reader->word.known;
        const uint32_t number = writer->function_count++;
        next_word();
        open_scope(&level, SCOPE_FILE);
        function_code(&function, FUNCTION_METHOD, number, name);
        close_scope(&level);
        writer->library[name - W_MAP_] = (uint16_t)number;
        writer->reference_count = 0;
    }
}

/* The library's functions the script names -> words. One that needs another comes before it. */
static NEVER_INLINE void cut_library_words(void)
{
    static const struct {
        uint16_t word;
        const char *text;
    } functions[] = {

#define LIBRARY_LINE(name, text) {W_##name, text "\0\0"},
        SC_LIBRARY(LIBRARY_LINE)
#undef LIBRARY_LINE
    };
    const int has_promises = name_record(W_ASYNC)->seen || name_record(W_PROMISE)->seen || name_record(W_WAIT)->seen;
    _Static_assert(sizeof functions / sizeof *functions == LIBRARY_COUNT && W_FINALLY_ - W_MAP_ + 1 == LIBRARY_COUNT,
        "one a word");
    for (unsigned i = 0; i < LIBRARY_COUNT; i++) {
        const unsigned word = functions[i].word;
        const int is_finally = word == W_FINALLY_ && name_record(W_FINALLY)->seen && has_promises;
        const int is_from = word == W_FROM_ && name_record(W_FROM)->seen && name_record(W_ARRAY)->seen;
        const int is_join = word == W_JOIN_ && name_record(W_JOIN)->seen && name_record(W_TOSTRING)->seen;
        if (is_finally || is_from || is_join || name_record(word)->seen)
            cut_library(functions[i].text, text_length(functions[i].text));
    }
}

/* ---- the first pass ---- */
/* The names, operations and tables the second pass will need: taken now, above the words. */
static NEVER_INLINE void reserve_tables(void)
{
    const uint32_t lines = 2u * reader->line_count + (reader->line_count >> 2)
                           + 6u * (reader->file_count + writer->function_count);
    const uint32_t language_names = 0xc00; /* the constants that stand for them; a number has its record by now */
    uint32_t bytes = writer->function_count * (uint32_t)sizeof(struct function_record)
                     + writer->try_count * (uint32_t)sizeof(struct try_record);
    bytes += writer->binding_room * (uint32_t)sizeof(struct binding)
             + writer->upvalue_total * TAKEN_FOR(struct upvalue);
    bytes += writer->field_parameter_count * TAKEN_FOR(struct field_parameter);
    writer->lines.room = lines;
    reader->function_count = writer->function_count;
    writer->tables_end = reader->high;
    take_room(bytes + lines + language_names);
    writer->tables = reader->high;
}

/* The function the engine calls: what the script itself exports as its default. */
static NEVER_INLINE void find_main(void)
{
    const struct exported *export = reader->files[0].exports;
    while (export && export->public_name != W_DEFAULT)
        export = export->next;
    if (!export || export->is_type) {
        reader->word.previous_line = 0;
        reader->file = 0;
        refuse(SC_E_NOFUNC, "", 0);
        return;
    }
    reader->main_export = export;
    if (export->declaration && !export->source && !(export->declaration->flags & (DECL_USED | DECL_CHANGED)))
        writer->main = export->declaration;
}

/* What both passes begin with: function 0, the lines outside any function. */
static void begin_pass(void)
{
    writer->scope = 0;
    this_function = 0;
    writer->function_depth = writer->level = 0;
    writer->function_count = 1;
    writer->try_count = writer->reference_count = writer->binding_count = 0;
    begin_function(&writer->files_function, 0, 0, 0);
}

/* All of them, each after those it imports. */
static void read_modules(void)
{
    for (uint32_t i = 0; i < reader->file_count && !reader->failed; i++)
        read_module(reader->file_order[i]);
}

/* The first pass: the script's faults are told here, and what the second needs is counted. */
void first_reading(void)
{
    struct level2 *const state = take_room(sizeof *state);
    if (!state)
        return;
    reader->level2 = state;
    writer->code = &writer->no_operation;
    reader->first_pass = 1;
    cut_library_words();
    char *const words_end = reader->low;
    writer->references = (struct reference *)(void *)(((uintptr_t)words_end + 7u) & ~(uintptr_t)7);
    begin_pass();
    read_modules();
    if (!reader->failed)
        read_library();
    if (!reader->failed)
        find_main();
    reader->low = words_end;
    reader->first_pass = 0;
    if (!reader->failed)
        reserve_tables();
}

/* ---- the second pass ---- */
/* A name's number at level 2 is given when it is first used. */
void forget_names(void)
{
    for (uint32_t id = 1; id <= reader->name_count; id++) {
        struct name *const name = name_record(id);
        work_in_loop(id, 40);
        name->meaning = 0;
        name->atom = name->constant = 0;
        name->hint = 0;
    }
}

/* The second pass's tables: as many of each as the first has counted. */
static NEVER_INLINE void take_tables(void)
{
    reader->floor = writer->tables;
    reader->high = writer->tables_end;
    writer->functions = take_room(writer->function_count * (uint32_t)sizeof(struct function_record));
    writer->tries = take_room(writer->try_count * (uint32_t)sizeof(struct try_record));
    writer->bindings = take_room((writer->binding_room + 1u) * (uint32_t)sizeof(struct binding));
    writer->lines.bytes = take_room(writer->lines.room);
}

/* The lowest word of the files not read yet: the operations may not reach it. */
static void find_unread(uint32_t next)
{
    const uint8_t *lowest = (const uint8_t *)writer->tables;
    for (uint32_t i = next; i < reader->file_count + reader->library_count; i++) {
        const uint8_t *const words = reader->files[reader->file_order[i]].words;
        if (words < lowest)
            lowest = words;
    }
    writer->unread = lowest;
}

/* The second pass: every file again, writing level 2's operations over the words already read. */
void level_2(void)
{
    struct sc_prog *const program = (struct sc_prog *)(void *)reader->room;
    const uint32_t count = reader->file_count;
    forget_names();
    take_tables();
    if (reader->failed)
        return;
    writer->code = (struct operation *)(void *)program->code;
    reader->low = (char *)writer->code;
    writer->next_scope = writer->scopes;
    writer->hold = 0;
    writer->lines.file = NO_FILE;
    writer->unread = (const uint8_t *)reader->high;
    reader->uses = SC_U_STATE;
    reader->points = 0;
    reader->word.next = (const uint8_t *)writer->tables;
    begin_pass();
    emit(FULL_END, 0, 0, 0);
    writer->files_function.start = writer->next_operation;
    for (uint32_t i = 0; i < count && !reader->failed; i++) {
        find_unread(i + 1u);
        read_module(reader->file_order[i]);
    }
    find_unread(count + reader->library_count);
    emit(FULL_RET, 0, PLACE_OF(CONST_UNDEFINED), 0);
    if (!reader->failed)
        read_library();
    end_function(&writer->files_function);
    if (!reader->failed)
        link_program(program, export_place(reader->main_export));
}
