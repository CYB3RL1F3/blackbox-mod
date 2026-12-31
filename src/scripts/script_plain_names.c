/*
 * SCRIPT's reader, level 1: names, objects' fields, what other files export (2.13, script_plain.h). A name's record
 * knows what it stands for just now (name->meaning: where its struct symbol is, in bytes from the room's start). Bank
 * 2, leaf code, disk task only.
 */
#include "scripts/script_plain.h"

/* A symbol as the number a name's record keeps. */
static uint32_t meaning_of(const struct symbol *symbol)
{
    return (uint32_t)((const char *)symbol - reader->room);
}

/* The number of the name the reader is at, over it; 0: there is none. */
uint32_t plain_name_here(void)
{
    const uint32_t name = reader->word.kind == T_NAME ? NAME_OF(reader->word.text)->id : 0;
    expect(T_NAME);
    return reader->failed ? 0 : name;
}

/* What it stands for here; 0: nothing. */
struct symbol *plain_find(uint32_t name)
{
    const uint32_t meaning = name ? name_record(name)->meaning : 0;
    return meaning ? (struct symbol *)(void *)(reader->room + meaning) : 0;
}

/* From here on `name` is this. 0: a parameter without a name, { a, b }. */
NEVER_INLINE struct symbol *plain_add(uint32_t name, unsigned kind, unsigned place)
{
    struct symbol *const symbol = take_room(sizeof *symbol);
    if (!symbol)
        return &plain->spare_symbol;
    symbol->before = plain->last_symbol;
    symbol->owner = plain->routine;
    symbol->name = (uint16_t)name;
    symbol->place = (uint16_t)place;
    symbol->kind = (uint8_t)kind;
    plain->last_symbol = symbol;
    if (name) {
        symbol->outer = name_record(name)->meaning;
        name_record(name)->meaning = meaning_of(symbol);
    }
    return symbol;
}

/* A block ends: the names after `last` mean what they did around it. */
void plain_forget_names(const struct symbol *last)
{
    struct symbol *symbol = plain->last_symbol;
    if (reader->failed)
        return;
    for (; symbol != last; symbol = symbol->before) {
        let_others_work(25);
        if (symbol->name)
            name_record(symbol->name)->meaning = symbol->outer;
    }
    plain->last_symbol = symbol;
}

/* A name declared here; the file's own were found ahead. */
struct symbol *plain_declare(uint32_t name)
{
    struct symbol *const symbol = plain_find(name);
    if (plain->routine || plain->blocks || !symbol)
        return plain_add(name, KIND_LATER, 0);
    if (symbol->kind != KIND_LATER)
        plain_give_up();
    return symbol;
}

/* The function being read reaches these (SC_U_*). */
void plain_note_uses(unsigned uses)
{
    if (plain->routine)
        plain->routine->uses |= (uint16_t)uses;
}

/* The value is what `symbol` stands for. */
NEVER_INLINE void plain_set_symbol(const struct symbol *symbol)
{
    const int is_array = plain_is_array(symbol->kind);
    const int is_variable = symbol->kind == KIND_NUMBER || symbol->kind == KIND_ANY;
    unsigned flags = symbol->flags & SYMBOL_FIXED || is_array ? IS_CONSTANT : 0u;
    if (!symbol->owner)
        flags |= IS_GLOBAL;
    else if (symbol->owner != plain->routine)
        flags |= IS_OF_OUTER;
    if (!symbol->flags && is_variable)
        flags |= IS_SETTABLE;
    plain_set(symbol->kind, symbol->place, flags);
    plain->value.symbol = symbol;
}

/* The variable that is the value is set. */
void plain_note_write(void)
{
    if (plain->value.flags & IS_GLOBAL)
        plain_note_uses(SC_U_STATE);
    else if (plain->value.flags & IS_OF_OUTER)
        plain->changes_outer = 1;
}

/* ---- objects ---- */
/* A field more of `object`, after `last`. */
struct symbol *plain_add_field(struct symbol *object, struct symbol *last, uint32_t name)
{
    struct symbol *const field = take_room(sizeof *field);
    if (!field)
        return &plain->spare_symbol;
    field->owner = plain->routine;
    field->name = (uint16_t)name;
    field->kind = KIND_LATER;
    if (last)
        last->before = field;
    else
        object->fields = field;
    return field;
}

/* An object's field of that name; 0: it has none. */
const struct symbol *plain_find_field(const struct symbol *object, uint32_t name)
{
    const struct symbol *field = object->fields;
    while (field && field->name != name)
        field = field->before;
    return field;
}

/* What file number `file` gives as `name`; 0: nothing that level 1 knows. */
const struct symbol *plain_exported(uint32_t file, uint32_t name)
{
    const struct exported *export = reader->files[file].exports;
    while (export && export->public_name != name)
        export = export->next;
    while (export && export->source)
        export = export->source;
    return export ? export->symbol : 0;
}
