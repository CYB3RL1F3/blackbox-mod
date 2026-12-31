/*
 * SCRIPT's reader, level 1: the operations and the constants being written (2.13, script_plain.h). Bank 2, leaf code,
 * disk task only.
 */
#include "scripts/script_plain.h"

const uint8_t plain_operands[PLAIN_COUNT] = {
#define SC_OPERANDS(name, steps, operands) (operands),
    PLAIN_OPERATIONS(SC_OPERANDS)
#undef SC_OPERANDS
};
const uint8_t plain_steps[PLAIN_COUNT] = {
#define SC_STEPS(name, steps, operands) (steps),
    PLAIN_OPERATIONS(SC_STEPS)
#undef SC_STEPS
};

/* The script needs level 2: every word from here on is the end of the text. */
NEVER_INLINE void plain_give_up(void)
{
    refuse(SC_E_NOTSUP, "", 0);
}

/* ---- lines ---- */
static NEVER_INLINE struct line_chunk *new_line_chunk(void)
{
    struct line_chunk *const chunk = take_room(sizeof *chunk);
    if (!chunk)
        return 0;
    chunk->file = (uint16_t)reader->file;
    chunk->before = plain->last_lines;
    if (plain->last_lines)
        plain->last_lines->after = chunk;
    else
        plain->first_lines = chunk;
    plain->last_lines = chunk;
    return chunk;
}

/* The next operation is on the line of the word before. */
static NEVER_INLINE void mark_line(void)
{
    const uint16_t line = reader->word.previous_line;
    struct line_chunk *chunk = plain->last_lines;
    if (chunk && chunk->file == reader->file && chunk->count && chunk->marks[chunk->count - 1u].line == line)
        return;
    if (!chunk || chunk->file != reader->file || chunk->count == LINE_CHUNK)
        chunk = new_line_chunk();
    if (chunk)
        chunk->marks[chunk->count++] = (struct line_mark){(uint16_t)plain->count, line};
}

/* An operation more at `at`: the lines after it begin one later. */
static void shift_lines(uint32_t at)
{
    for (struct line_chunk *chunk = plain->last_lines; chunk; chunk = chunk->before)
        for (uint32_t i = chunk->count; i--;) {
            if (chunk->marks[i].operation <= at)
                return;
            chunk->marks[i].operation++;
        }
}

/* ---- operations ---- */
#define OPERATIONS_MAX 0xfff0u /* a jump says where to in 16 bits */

/* -> its number; 0 after a give-up. */
NEVER_INLINE unsigned plain_emit(unsigned operation, unsigned a, unsigned b, unsigned c)
{
    if (plain->count >= OPERATIONS_MAX)
        plain_give_up();
    if (reader->failed || !is_free(reader->low, reader->high, sizeof(struct operation)))
        return 0;
    mark_line();
    plain->code[plain->count] = (struct operation){(uint8_t)operation, 0, (uint16_t)a, (uint16_t)b, (uint16_t)c};
    reader->low += sizeof(struct operation);
    return plain->count++;
}

/* An operation before those from `at` on. Who jumps to `at` from before it meets the new one first; from after it
   does not. (Nobody before `at` jumps past it: it is where a value of the expression being read was named, and jumps
   are nested as the text is.) */
NEVER_INLINE void plain_insert(uint32_t at, const struct operation *operation)
{
    struct operation *const code = plain->code;
    plain_emit(PLAIN_END, 0, 0, 0);
    if (reader->failed)
        return;
    for (uint32_t i = plain->count - 1u; i > at; i--) {
        code[i] = code[i - 1u];
        if (plain_operands[code[i].kind] & A_TO && code[i].a >= at)
            code[i].a++;
    }
    code[at] = *operation;
    for (struct routine *routine = plain->last_read; routine && routine->start > at; routine = routine->read_before)
        routine->start++;
    for (struct array *array = plain->last_array; array && array->made_at >= at; array = array->before)
        array->made_at++;
    if (plain->label > at)
        plain->label++;
    shift_lines(at);
    let_others_work(16u * (plain->count - at));
}

/* Somebody jumps to the next operation: nothing before it may be changed any more. */
void plain_start_label(void)
{
    plain->label = plain->count;
}

/* All the jumps of a chain go there. After a give-up the value is an old one, and its chains are no chains any more. */
NEVER_INLINE void plain_aim_at(unsigned chain, unsigned to)
{
    while (chain && !reader->failed) {
        const unsigned next = plain->code[chain].a;
        plain->code[chain].a = (uint16_t)to;
        chain = next;
    }
}

/* .. to the next operation that is written. */
NEVER_INLINE void plain_aim_here(unsigned chain)
{
    if (!chain)
        return;
    plain_aim_at(chain, plain->count);
    plain_start_label();
}

/* `later` behind the last one of `chain`. */
NEVER_INLINE unsigned plain_join(unsigned chain, unsigned later)
{
    unsigned last = chain;
    if (!chain || reader->failed)
        return later;
    while (plain->code[last].a)
        last = plain->code[last].a;
    plain->code[last].a = (uint16_t)later;
    return chain;
}

/* ---- places and constants ---- */
NEVER_INLINE unsigned plain_new_place(void)
{
    if (plain->places >= PLACES_IN_ALL) {
        plain_give_up();
        return SC_HOSTS;
    }
    if (plain->places >= plain->most_places)
        plain->most_places = plain->places + 1u;
    return plain->places++;
}

union number_bits *plain_constant(unsigned operand)
{
    const uint32_t number = operand - PLAIN_CONSTANT;
    return &plain->constants[number / CONSTANT_CHUNK][number % CONSTANT_CHUNK];
}

/* One more -> its operand. */
static NEVER_INLINE unsigned add_constant(uint32_t low, uint32_t high)
{
    const uint32_t number = plain->constant_count;
    if (number >= PLACES_IN_ALL)
        plain_give_up();
    else if (number % CONSTANT_CHUNK == 0)
        plain->constants[number / CONSTANT_CHUNK] = take_room(CONSTANT_CHUNK * sizeof(union number_bits));
    if (reader->failed)
        return CONSTANT_ZERO;
    plain->constant_count++;
    *plain_constant(PLAIN_CONSTANT + number) = (union number_bits){.half = {low, high}};
    return PLAIN_CONSTANT + number;
}

/* Each number once: its name's record knows which constant it is. */
NEVER_INLINE unsigned plain_constant_of_bits(uint32_t low, uint32_t high)
{
    const uint32_t id = intern_number(low, high);
    if (!id)
        return CONSTANT_ZERO;
    struct name *const name = name_record(id);
    if (!name->meaning)
        name->meaning = add_constant(low, high);
    return name->meaning;
}

/* A number as an operand. */
NEVER_INLINE unsigned plain_number(double number)
{
    const union number_bits bits = {number};
    return number != number ? (unsigned)CONSTANT_NAN : plain_constant_of_bits(bits.half[0], bits.half[1]);
}

/* A list as an operand: a constant that says where its record is. */
unsigned plain_array_constant(const struct array *array)
{
    return add_constant((uint32_t)((const char *)array - reader->room), ARRAY_HIGH);
}

/* The number a constant is. */
double plain_known(unsigned operand)
{
    return plain_constant(operand)->number;
}
