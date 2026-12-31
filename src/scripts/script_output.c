/*
 * SCRIPT's reader: writing level 2's operations, its constants, and what a value is before it has a place (2.13,
 * script_writer.h). In the first pass nothing here writes. Bank 2, leaf code, disk task only.
 */
#include "scripts/script_writer.h"

static const uint8_t operation_weights[FULL_COUNT] = {
#define SC_WEIGHT(name, weight) weight,
    FULL_OPERATIONS(SC_WEIGHT)
#undef SC_WEIGHT
};

/* ---- lines ---- */
enum { MOST_OPERATIONS = LINE_FILE - 1, MOST_LINES = 127 };

/* One entry of the table of lines. Full, it only knows less. */
static NEVER_INLINE void add_line_entry(struct line_table *table, unsigned operations, unsigned lines)
{
    if (table->length + 2u > table->room)
        return;
    table->bytes[table->length++] = (uint8_t)operations;
    table->bytes[table->length++] = (uint8_t)lines;
}

/* From this operation on, that line of that file. An entry can say so many operations and lines, more take several. */
void note_line(struct line_table *table, uint32_t operation, unsigned file, unsigned line)
{
    uint32_t operations = operation - table->operation;
    for (; operations > MOST_OPERATIONS; operations -= MOST_OPERATIONS)
        add_line_entry(table, MOST_OPERATIONS, 0);
    if (file != table->file) {
        add_line_entry(table, operations, 0);
        add_line_entry(table, LINE_FILE, file);
        operations = 0;
        table->line = 0;
        table->file = (uint8_t)file;
    }
    int lines = (int)line - table->line;
    for (; lines > MOST_LINES || lines < -MOST_LINES; operations = 0) {
        const int some = lines > 0 ? MOST_LINES : -MOST_LINES;
        add_line_entry(table, operations, (uint8_t)some);
        lines -= some;
    }
    add_line_entry(table, operations, (uint8_t)lines);
    table->operation = operation;
    table->line = (uint16_t)line;
}

/* ---- operations ---- */
/* The words from this one on are still needed: they are read later than what follows them -> what was held before. */
const uint8_t *hold_words(const struct bookmark *mark)
{
    const uint8_t *const before = writer->hold;
    if (!before || mark->start < before)
        writer->hold = mark->start;
    return before;
}

/* Is there space for one more, below the lowest word still needed? 0: no, and the script is refused. */
static int has_space(void)
{
    const uint8_t *lowest = reader->word.next;
    if (writer->hold && writer->hold < lowest)
        lowest = writer->hold;
    if (writer->unread < lowest)
        lowest = writer->unread;
    return is_free(reader->low, lowest, sizeof(struct operation));
}

/* -> its number; 0 in the first pass and after an error. */
NEVER_INLINE uint32_t emit(unsigned operation, unsigned a, unsigned b, unsigned c)
{
    if (reader->first_pass || reader->failed)
        return 0;
    if (!has_space())
        return 0;
    if (reader->word.previous_line != writer->lines.line || reader->file != writer->lines.file)
        note_line(&writer->lines, writer->next_operation, reader->file, reader->word.previous_line);
    writer->code[writer->next_operation] = (struct operation){
        (uint8_t)operation, 0, (uint16_t)a, (uint16_t)b, (uint16_t)c};
    reader->low += sizeof(struct operation);
    this_function->quarters += operation_weights[operation];
    return writer->next_operation++;
}

/* What the function was given, from the number `first` on, as a list. */
void emit_given(unsigned place, unsigned first)
{
    this_function->flags |= FUNCTION_WANTS_LIST;
    emit(FULL_ARGS, place, first, 0);
}

/* Operation 0 is END: whatever is noted there, in the first pass or after an error, does no harm. */
struct operation *operation_at(uint32_t at)
{
    return &writer->code[at];
}

/* The last operation is not needed after all. */
static void take_back_operation(void)
{
    writer->next_operation--;
    reader->low -= sizeof(struct operation);
    this_function->quarters -= operation_weights[operation_at(writer->next_operation)->kind];
}

/* Something jumps here: the operation before may not be changed any more. */
void start_label(void)
{
    writer->last_label = writer->next_operation;
}

/* What a jump holds. A function of over 32,767 operations: too big. */
static uint16_t jump_distance(uint32_t from, uint32_t to)
{
    const int32_t distance = (int32_t)(to - from - 1u);
    if (distance > 32767 || distance < -32767)
        refuse(SC_E_BIG, "", 0);
    return (uint16_t)distance;
}

/* All the jumps of a chain go there. */
void aim_jumps_at(uint32_t chain, uint32_t to)
{
    while (chain && !reader->failed) {
        struct operation *const jump = operation_at(chain);
        const uint32_t back = jump->a;
        jump->a = jump_distance(chain, to);
        chain = back ? chain - back : 0;
    }
}

/* .. to the next operation that is written. */
void aim_jumps_here(uint32_t chain)
{
    if (!chain)
        return;
    aim_jumps_at(chain, writer->next_operation);
    start_label();
}

/* A jump, or a chain written later, before what `chain` holds. */
uint32_t join_jumps(uint32_t chain, uint32_t later)
{
    uint32_t last = later;
    if (!later || reader->failed)
        return chain;
    if (!chain)
        return later;
    while (operation_at(last)->a)
        last -= operation_at(last)->a;
    if (last - chain > 0xffffu)
        refuse(SC_E_BIG, "", 0);
    operation_at(last)->a = (uint16_t)(last - chain);
    return later;
}

/* A loop's way back to `top`: a turn weighs what all its body weighs. */
void emit_loop_end(uint32_t top, uint32_t quarters_before)
{
    const uint32_t weight = this_function->quarters - quarters_before + operation_weights[FULL_TURN];
    const uint32_t at = emit(FULL_TURN, 0, weight > 0xffffu ? 0xffffu : weight, 0);
    if (at)
        operation_at(at)->a = jump_distance(at, top);
}

/* ---- places and constants ---- */
#define PLACES_MAX 400u

/* The next free value of the function. */
NEVER_INLINE unsigned new_place(void)
{
    struct function *const function = this_function;
    if (function->places >= PLACES_MAX) {
        refuse(SC_E_BIG, "", 0);
        return 0;
    }
    if (++function->places > function->most_places)
        function->most_places = function->places;
    return 8u * (function->places - 1u);
}

#define NEAR_CONSTANTS 0x2000u

/* The constant of a name's record; the first time it gets a number. Too far for 16 bits: into a value first. */
static NEVER_INLINE unsigned constant_place(struct name *name)
{
    if (!name->constant)
        name->constant = (uint16_t)++writer->constant_count;
    if (writer->constant_count >= 0xffffu - CONST_COUNT)
        refuse(SC_E_BIG, "", 0);
    const uint32_t number = CONST_COUNT + name->constant - 1u;
    if (number < NEAR_CONSTANTS)
        return PLACE_OF(number);
    const unsigned place = new_place();
    emit(FULL_LDK, place, number & 0xffffu, number >> 16);
    return place;
}

/* The constant of these 64 bits: a number, or a tag and what it is. */
unsigned tagged_constant(uint32_t low, uint32_t high)
{
    const uint32_t id = reader->first_pass ? 0 : intern_number(low, high);
    return id ? constant_place(name_record(id)) : 0;
}

/* The place of a number among the constants. The first pass makes its record: the second has no more space than what
   the first has counted. */
static NEVER_INLINE unsigned known_constant(double number)
{
    const union number_bits bits = {number};
    const uint32_t not_a_number = 0x7ff80000u;
    const uint32_t id = intern_number(bits.half[0], number != number ? not_a_number : bits.half[1]);
    return reader->first_pass || !id ? 0 : constant_place(name_record(id));
}

/* .. of a small one. */
unsigned number_constant(unsigned number)
{
    return known_constant((double)number);
}

static const uint16_t host_uses[] = {
#define SC_USES(whose, name, at, uses) [at] = uses,
    SC_HOST(SC_USES)
#undef SC_USES
};

/* Name `id` as an atom: the program holds its letters. */
unsigned atom_of(uint32_t id)
{
    if (reader->first_pass || !id)
        return 0;
    struct name *const name = name_record(id);
    if (id - W_PLAYING < sizeof host_uses / sizeof *host_uses)
        reader->uses |= host_uses[id - W_PLAYING];
    if (id < W_COUNT) {
        name->atom = 1;
        return id;
    }
    if (writer->atom_count >= 0xffffu - W_COUNT)
        refuse(SC_E_BIG, "", 0);
    if (!name->atom)
        name->atom = (uint16_t)++writer->atom_count;
    return W_COUNT + name->atom - 1u;
}

/* The constant that is text `id`: its number is in the text's own record. */
unsigned text_constant(uint32_t id)
{
    if (reader->first_pass || !id)
        return 0;
    atom_of(id);
    return constant_place(name_record(id));
}

/* ---- the value being read ---- */
NEVER_INLINE void set_value(struct value *value, unsigned kind, unsigned place, unsigned flags)
{
    value->kind = (uint8_t)kind;
    value->flags = (uint8_t)flags;
    value->hint = 0;
    value->place = (uint16_t)place;
    value->first_place = flags & IS_OWN ? (uint16_t)(place >> 3) : this_function->places;
    value->field = value->name = value->field_name = 0;
    value->made_at = value->if_false = value->if_true = 0;
    value->number = 0;
}

/* The value is a number the reader knows. */
void set_number(struct value *value, double number)
{
    set_value(value, VALUE_PLACE, 0, IS_FIXED | IS_KNOWN);
    value->number = number;
}

/* .. a text. */
void set_text(struct value *value, uint32_t id)
{
    set_value(value, VALUE_PLACE, text_constant(id), IS_FIXED);
}

/* .. undefined, null, true ..: CONST_*. */
void set_constant(struct value *value, unsigned constant)
{
    set_value(value, VALUE_PLACE, PLACE_OF(constant), IS_FIXED);
}

/* A known number is needed as a place. */
static NEVER_INLINE void place_number(struct value *value)
{
    value->place = (uint16_t)known_constant(value->number);
    value->flags &= (uint8_t)~IS_KNOWN;
}

/* A new place for what the value comes to: what it needed is free again. */
unsigned reuse_place(struct value *value)
{
    this_function->places = value->first_place;
    return new_place();
}

/* It is worked out: b operation c into `place`. */
NEVER_INLINE void emit_into(struct value *value, unsigned operation, unsigned place, unsigned b, unsigned c)
{
    value->made_at = emit(operation, place, b, c);
    value->kind = VALUE_PLACE;
    value->flags = IS_OWN;
    value->place = (uint16_t)place;
}

/* Not read yet: read now, into `place`. */
NEVER_INLINE void load_value(struct value *value, unsigned place)
{
    switch (value->kind) {
    case VALUE_PLACE: return;
    case VALUE_UPVALUE: emit_into(value, FULL_GETU, place, value->place, 0); return;
    case VALUE_BOX: emit_into(value, FULL_GETB, place, value->place, 0); return;
    case VALUE_FAR_GLOBAL: emit_into(value, FULL_GETG, place, value->place, 0); return;
    case VALUE_SUPER: emit_into(value, FULL_SUPER, place, value->field, 0); return;
    case VALUE_ELEMENT: emit_into(value, FULL_GETX, place, value->place, value->field); return;
    case VALUE_HOST: /* f(audio) */
        emit_into(value, FULL_MOV, place, tagged_constant(value->place, TAG_HOST), 0);
        return;
    case VALUE_MATH: /* const { sin } = Math */
        reader->uses |= name_record(W_RANDOM)->seen ? SC_U_RANDOM : 0u;
        emit_into(value, FULL_MOV, place, tagged_constant(W_MATH, TAG_NATIVE), 0);
        return;
    case VALUE_FILE: /* shapes[name], of import * as shapes */
        emit_into(value, FULL_GETG, place, file_object_place(value), 0);
        return;
    case VALUE_FIELD: {
        const uint8_t hint = value->hint;
        emit_into(value, FULL_GET, place, value->place, value->field);
        operation_at(value->made_at)->weight = hint;
        return;
    }
    }
    refuse_here(SC_E_SYNTAX);
}

/* The last operation made it: that one may still be changed. */
int is_just_made(const struct value *value)
{
    const int is_last = value->made_at && value->made_at + 1u == writer->next_operation;
    return value->flags & IS_OWN && is_last && writer->last_label <= value->made_at && !reader->failed;
}

/* .. into this place of the function. */
NEVER_INLINE void move_into(struct value *value, unsigned place)
{
    settle_tests(value);
    if (value->flags & IS_KNOWN && value->kind == VALUE_PLACE)
        place_number(value);
    if (value->kind != VALUE_PLACE)
        load_value(value, place);
    else if (is_just_made(value))
        operation_at(value->made_at)->a = (uint16_t)place;
    else if (value->place != place)
        value->made_at = emit(FULL_MOV, place, value->place, 0);
    value->place = (uint16_t)place;
    value->flags = IS_OWN;
}

/* .. into the place number `next`, which is the next free one then: what the value needed is above it, or it is no
   value of its own. */
void move_to_next_place(struct value *value, unsigned next)
{
    settle_tests(value);
    this_function->places = (uint16_t)next;
    move_into(value, new_place());
    this_function->places = (uint16_t)(next + 1u);
}

/* Tests that jump -> a value: what was worked out last, false or true. */
NEVER_INLINE void settle_tests(struct value *value)
{
    const uint32_t if_false = value->if_false, if_true = value->if_true;
    if (!if_false && !if_true)
        return;
    value->if_false = value->if_true = 0;
    move_into(value, reuse_place(value));
    uint32_t done = emit(FULL_JMP, 0, 0, 0);
    if (if_false) {
        aim_jumps_here(if_false);
        emit(FULL_MOV, value->place, PLACE_OF(CONST_FALSE), 0);
    }
    if (if_false && if_true)
        done = join_jumps(done, emit(FULL_JMP, 0, 0, 0));
    if (if_true) {
        aim_jumps_here(if_true);
        emit(FULL_MOV, value->place, PLACE_OF(CONST_TRUE), 0);
    }
    aim_jumps_here(done);
    value->made_at = 0;
}

/* The place to read it from. */
NEVER_INLINE unsigned value_place(struct value *value)
{
    settle_tests(value);
    if (value->kind != VALUE_PLACE)
        load_value(value, reuse_place(value));
    else if (value->flags & IS_KNOWN)
        place_number(value);
    return value->place;
}

/* Its result is true or false, and it can be turned into a jump. */
static int is_comparison(unsigned operation)
{
    return operation == FULL_NOT || (operation >= FULL_LT && operation <= FULL_NE);
}

/* True or false, and nothing else? Then a jump will do. */
int is_test(const struct value *value)
{
    if (value->kind != VALUE_PLACE)
        return 0;
    return value->if_false || value->if_true
           || (is_just_made(value) && is_comparison(operation_at(value->made_at)->kind));
}

/* The jump that takes a comparison's place. */
static unsigned jump_of(unsigned comparison, unsigned on)
{
    switch (comparison) {
    case FULL_NOT: return on ? FULL_JF : FULL_JT;
    case FULL_LT: return on ? FULL_JLT : FULL_JNLT;
    case FULL_LE: return on ? FULL_JLE : FULL_JNLE;
    case FULL_EQ: return on ? FULL_JEQ : FULL_JNE;
    }
    return on ? FULL_JNE : FULL_JEQ;
}

/* The jumps taken when the value is `on` -> a chain; the others come here. */
NEVER_INLINE uint32_t jump_if(struct value *value, unsigned on)
{
    uint32_t jump;
    if (value->kind != VALUE_PLACE)
        load_value(value, reuse_place(value));
    else if (value->flags & IS_KNOWN)
        place_number(value);
    if (is_just_made(value) && is_comparison(operation_at(value->made_at)->kind)) {
        const struct operation test = *operation_at(value->made_at);
        take_back_operation();
        jump = emit(jump_of(test.kind, on), 0, test.b, test.c);
    } else {
        jump = emit(on ? FULL_JT : FULL_JF, 0, value->place, 0);
    }
    const uint32_t taken = join_jumps(on ? value->if_true : value->if_false, jump);
    const uint32_t others = on ? value->if_false : value->if_true;
    value->if_false = value->if_true = 0;
    aim_jumps_here(others);
    return taken;
}

/* =, += and the like, ++, a call, an index: may what follows a name change a variable? */
static int may_change(uint32_t kind)
{
    uint32_t last = kind;
    while (last > 255u)
        last >>= 8;
    if ((kind >> 8 & 255u) == '=' && is_one_of(kind & 255u, "<>=!")) /* a comparison */
        return 0;
    return last == '=' || kind == SIGN_ARROW || kind == SIGN_INCREMENT || kind == SIGN_DECREMENT || kind == '('
           || kind == '[' || kind == '.' || kind == SIGN_MAYBE || kind == T_HEAD;
}

/* A name, and no word of the language's that begins something longer. */
static int is_plain_name(void)
{
    const unsigned known = reader->word.known;
    if (reader->word.kind != T_NAME)
        return 0;
    return !is_reserved(known) || known == W_THIS || known == W_TRUE || known == W_FALSE;
}

/* What comes next can't change a variable: a number, a text, names with points. */
int is_plain_next(void)
{
    const struct bookmark mark = bookmark_here();
    int is_plain = 1;
    while (reader->word.kind == '-' || reader->word.kind == '+' || reader->word.kind == '!')
        next_word();
    if (reader->word.kind == T_NUM || reader->word.kind == T_TEXT) {
        next_word();
    } else if (is_plain_name()) {
        next_word();
        while (reader->word.kind == '.' && !writer->has_accessors) {
            next_word();
            next_word();
        }
    } else {
        is_plain = 0;
    }
    is_plain = is_plain && !may_change(reader->word.kind);
    return_to(&mark);
    return is_plain;
}

/* It waits while the next one is read: a variable that may change until then is copied. */
NEVER_INLINE void protect_value(struct value *value)
{
    value_place(value);
    if (value->flags & CAN_CHANGE && !reader->first_pass && !is_plain_next())
        emit_into(value, FULL_MOV, reuse_place(value), value->place, 0);
}

/* What `to` stands for gets the value. */
NEVER_INLINE void store_value(struct value *to, struct value *value)
{
    const int is_place = to->kind == VALUE_PLACE && !(to->flags & (IS_OWN | IS_FIXED));
    if (is_place && (to->place & 3u) == FRAME) { /* a variable of the function */
        move_into(value, to->place);
        value->flags = to->flags & CAN_CHANGE; /* from here on it is that variable */
        value->made_at = 0;
        return;
    }
    const unsigned place = value_place(value);
    if (reader->first_pass)
        return;
    switch (to->kind) {
    case VALUE_PLACE:
        if (is_place && (to->place & 3u) == GLOBAL)
            emit(FULL_STO, to->place, place, 0);
        else
            refuse_here(SC_E_SYNTAX);
        break;
    case VALUE_FAR_GLOBAL: emit(FULL_SETG, place, to->place, 0); break;
    case VALUE_UPVALUE: emit(FULL_SETU, to->place, place, 0); break;
    case VALUE_BOX: emit(FULL_SETB, to->place, place, 0); break;
    case VALUE_FIELD: operation_at(emit(FULL_SET, to->place, to->field, place))->weight = to->hint; break;
    case VALUE_ELEMENT: emit(FULL_SETX, to->place, to->field, place); break;
    case VALUE_SUPER: emit(FULL_SETSUP, to->field, place, 0); break;
    default: refuse_here(SC_E_SYNTAX);
    }
    if (to->first_place < value->first_place)
        value->first_place = to->first_place;
    value->made_at = 0;
}
