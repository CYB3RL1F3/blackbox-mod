/*
 * SCRIPT's reader: a level 2 program's tables behind its operations: constants, functions, names, lines (2.13,
 * script_op.h). The words are all read by now: the program may grow up to the second pass's tables. Bank 2, leaf code,
 * disk task only.
 */
#include "scripts/script_machine.h"
#include "scripts/script_writer.h"

/* The next part of the program: its space, all 0. */
NEVER_INLINE void *add_part(uint32_t bytes)
{
    char *const start = reader->low;
    if (reader->failed || !is_free(start, reader->floor, bytes))
        return 0;
    for (uint32_t i = 0; i < bytes; i++) {
        start[i] = 0;
        work_in_loop(i, 9);
    }
    reader->low += bytes;
    return start;
}

/* .. filled with what is there already. */
NEVER_INLINE void copy_part(const void *from, uint32_t bytes)
{
    char *const to = add_part(bytes);
    for (uint32_t i = 0; to && i < bytes; i++) {
        to[i] = ((const char *)from)[i];
        work_in_loop(i, 9);
    }
}

/* Undefined, null, false, true, none; then the numbers and texts, each at the number its name was given. */
static NEVER_INLINE void add_constants(struct sc_prog *program)
{
    static const uint32_t fixed[] = {0, TAG_UNDEFINED, 0, TAG_NULL, 0, TAG_BOOLEAN, 1, TAG_BOOLEAN, 0, TAG_NONE};
    program->constant_count = CONST_COUNT + writer->constant_count;
    copy_part(fixed, sizeof fixed);
    cell *const constants = add_part(8u * writer->constant_count);
    for (uint32_t id = 1; constants && id <= reader->name_count; id++) {
        const struct name *const name = name_record(id);
        work_in_loop(id, 70);
        if (!name->constant)
            continue;
        const int is_number = name->length == IS_NUMBER;
        const cell text = is_number ? UNDEFINED : tagged(TAG_ATOM, ATOM | atom_of(id));
        constants[name->constant - 1u] = is_number ? from_number(number_of(name)) : text;
    }
}

/* The names written in the script: records first, their letters are added last. */
static NEVER_INLINE void add_atoms(struct sc_prog *program)
{
    uint32_t own = 0;
    for (uint32_t id = 1; id < W_COUNT; id++)
        own += name_record(id)->atom != 0;
    program->atom_count = writer->atom_count;
    program->own_words = own;
    struct atom_record *const atoms = add_part((program->atom_count + own) * (uint32_t)sizeof *atoms);
    uint16_t *const heads = add_part(2u * ATOM_HEADS);
    if (!heads)
        return;
    for (unsigned i = 0; i < ATOM_HEADS; i++)
        heads[i] = NO_ATOM;
    own = program->atom_count;
    for (uint32_t id = 1; id <= reader->name_count; id++) {
        const struct name *const name = name_record(id);
        work_in_loop(id, 150);
        if (!name->atom)
            continue;
        const uint32_t number = id < W_COUNT ? own++ : name->atom - 1u;
        uint16_t *const head = &heads[text_head(name->letters, name->length)];
        atoms[number].at = ATOM_OWN | id;
        atoms[number].length = name->length;
        atoms[number].next = *head;
        *head = (uint16_t)number;
    }
}

/* The atoms' letters, one after the other. */
static NEVER_INLINE void add_letters(struct sc_prog *program)
{
    struct atom_record *const atoms = ATOMS_OF(program);
    const char *const start = reader->low;
    for (uint32_t i = 0; i < program->atom_count && !reader->failed; i++) {
        const char *const letters = word_text(atoms[i].at & ~ATOM_OWN);
        atoms[i].at = (uint32_t)(reader->low - start);
        work_in_loop(i, 80);
        copy_part(letters, atoms[i].length);
    }
    program->item_count = (uint32_t)(reader->low - start);
}

/* Both levels' last part: the files' names, then what makes the program valid. */
void finish_program(struct sc_prog *program)
{
    program->file_count = reader->file_count;
    for (uint32_t i = 0; i < reader->file_count; i++) {
        const char *const name = file_name(reader->files[i].path);
        copy_part(name, text_length(name) + 1u);
    }
    add_part((uint32_t)-(uintptr_t)reader->low & 7u);
    if (reader->failed)
        return;
    program->size = (uint32_t)(reader->low - reader->room);
    program->unused = 0;
    program->magic = SC_MAGIC;
}

/* Level 2's tables go behind the operations, in the order script_op.h has them; then the header. */
void link_program(struct sc_prog *program, uint32_t main_place)
{
    program->operation_count = writer->next_operation;
    program->function_count = writer->function_count;
    program->record_count = writer->try_count;
    program->line_bytes = writer->lines.length;
    program->variable_count = writer->global_count;
    program->initial_count = 0;
    add_constants(program);
    copy_part(writer->functions, program->function_count * (uint32_t)sizeof(struct function_record));
    add_atoms(program);
    copy_part(writer->library, sizeof writer->library);
    copy_part(writer->tries, program->record_count * (uint32_t)sizeof(struct try_record));
    copy_part(writer->lines.bytes, program->line_bytes);
    add_letters(program);
    program->inst = INSTANCE_SIZE(writer->global_count);
    program->uses = reader->uses;
    program->most = 0;
    program->points = reader->points;
    program->level = 2;
    program->array = 0;
    writer->code[0].kind = PLAIN_LEVEL_2;
    program->entry = program->steps = 0;
    program->result = RESULT_AT;
    program->way_back = SPARE_AT;
    program->main_place = main_place;
    finish_program(program);
}
