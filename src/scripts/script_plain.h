/*
 * What the files of level 1's reader share (2.13, script_reader.h): script_plain_files.c, _names.c, _output.c,
 * _values.c, _operators.c, _arrays.c, _calls.c, _functions.c, _statements.c, _link.c.
 *
 * PLAIN SCRIPTS: numbers, lists of a fixed length, functions called by their name. The words come by once, after the
 * first pass has told the faults and taken the types out. At the first thing that needs more than that plain_give_up()
 * ends it, and level 2 reads the script from its start: nothing here ever refuses a script.
 *
 * EVERY VALUE HAS A PLACE from here on, a function's own variables too, which is why a function may not call itself
 * here, nor be kept in a variable. An operand while reading: below PLAIN_CONSTANT a place (what the engine gives, then
 * the variables), from there up a constant. script_plain_link.c turns them into script_op.h's.
 *
 * THE VALUE (plain->value) is what the expression being read has come to: a place, and what may still be done about it.
 * Those that wait for the one on their right are in plain->waiting.
 *  - IS_TEMPORARY: worked out into a place of its own. If its operation is still the last one written, `x = a + b`
 *    makes that one write x (plain_last_operation, plain_move_into), and `if (a < b)` turns the comparison itself into
 *    the jump (plain_jump_if).
 *  - a && b, a || b of comparisons are never worked out: two chains of jumps, if_false and if_true, wait for where to
 *    go (plain_settle).
 *  - `x + f()` when f changes x: x has not been read yet when f is written. plain_protect() finds that something wrote
 *    x since, and puts a copy of x where it was named.
 * A CHAIN: jumps not placed yet, each holding the number of the next in its `a`; 0 ends it (operation 0 is no jump).
 */
#ifndef SCRIPT_PLAIN_H
#define SCRIPT_PLAIN_H
#include "scripts/script_reader.h"

/* ---- operands ---- */
#define PLAIN_CONSTANT 0x8000u

enum { CONSTANT_ZERO = PLAIN_CONSTANT, CONSTANT_ONE, CONSTANT_NAN }; /* always there */

/* A constant's higher word. UNDEFINED: undefined, null; no number, but `== undefined` knows it as written. ARRAY:
   the lower one says where its struct array is, in bytes from the room's start. */
#define SAMPLES_A_BLOCK 128u /* audio.samples() */

enum { NAN_HIGH = 0x7ff80000u, UNDEFINED_HIGH = 0x7ff80001u, ARRAY_HIGH = 0xfff80000u };

/* ---- names ---- */
/* ARRAYS: an array of arrays. ANY: a parameter nobody has used yet. FILE: import * as x. LATER: a name of the file,
   further down. */
enum {
    KIND_NUMBER,
    KIND_ARRAY,
    KIND_ARRAYS,
    KIND_ANY,
    KIND_AUDIO,
    KIND_CLOCK,
    KIND_NOTE,
    KIND_OBJECT,
    KIND_FUNCTION,
    KIND_FILE,
    KIND_MATH,
    KIND_LATER
};

enum { SYMBOL_FIXED = 1, SYMBOL_THEIRS = 2 }; /* it never changes once it is set; it may not be written here */

struct routine;

struct symbol {              /* a name, or a field of an object */
    uint32_t outer;          /* what the name meant around: name->meaning */
    struct symbol *before;   /* the one named before it; a field: the object's next one */
    struct symbol *fields;   /* OBJECT: the first one */
    struct routine *routine; /* FUNCTION: which */
    struct routine *owner;   /* the function it is in; 0: the file's own, it stays from call to call */
    uint16_t name, place;
    uint8_t kind, flags;
    uint8_t file; /* FILE: which */
};

#define PARAMETER_MAX 8u

enum { ROUTINE_NAMED, ROUTINE_BEING_READ, ROUTINE_READ, ROUTINE_WAITS, ROUTINE_LINKED };

#define NO_END 0xffffu

struct routine {                 /* a function */
    struct routine *read_before; /* the one whose reading began before its own */
    struct routine *caller;      /* linking: the one that waits for it */
    uint32_t start, length;      /* its operations */
    uint16_t result, way_back;   /* where it leaves its value, where it keeps the way back */
    uint16_t uses, steps, most;  /* most: with all it calls; NO_END: it, or one of them, has loops */
    uint16_t list_length;        /* how long the arrays it gives are; 0: not known, or not all the same */
    uint16_t places[PARAMETER_MAX];
    uint8_t kinds[PARAMETER_MAX];
    uint8_t parameter_count, result_kind, state;
    uint8_t is_inside, makes_list; /* it is in another function; the array it gives is one it made */
};

struct array {
    struct array *before;
    uint32_t *values;               /* its first numbers, as far as they are known now; 0: all 0 */
    uint32_t made_at;               /* the operation that makes it, or the next one */
    uint16_t number, first, length; /* its first number's place among all the arrays' */
    struct routine *owner;          /* the function it is made in; 0: the file */
    uint8_t is_remade;              /* there is a RESET at made_at */
    uint8_t is_filled_later;        /* not all of its numbers are known now */
    uint8_t is_written;             /* somebody writes in it later */
    uint8_t is_given;               /* its function returns it */
};

/* ---- values ---- */
/* TEMPORARY: a place of its own. RESULT: a function's, until it runs again. SETTABLE: a variable. ELEMENT: an
   array's number, not read yet: its flags are those of the place that says which. COPY: x++, the copy just made.
   OF_OUTER: a variable of the function around. */
enum {
    IS_TEMPORARY = 1,
    IS_RESULT = 2,
    IS_CONSTANT = 4,
    IS_GLOBAL = 8,
    IS_SETTABLE = 16,
    IS_ELEMENT = 32,
    IS_COPY = 64,
    IS_OF_OUTER = 128
};

struct plain_value {
    const struct symbol *symbol; /* the name it is, or whose value it is */
    uint8_t kind, flags;
    uint16_t place;             /* an operand; ELEMENT: the array's */
    uint16_t index;             /* ELEMENT: the operand that says which */
    uint16_t made_at;           /* the operation it was worked out before */
    uint16_t if_false, if_true; /* chains: jumps taken when it is */
};

/* A value waiting for the one on its right. */
struct waiting {
    struct plain_value left;
    uint32_t sign;
    uint16_t jump;
    uint8_t strength;
};

#define WAITING_MAX 120u

/* ---- the state ---- */
struct loop_state {
    uint16_t breaks, continues; /* chains */
    uint8_t allowed;            /* LOOP_* */
};

enum {
    LOOP_BREAKS = 1,
    LOOP_CONTINUES = 2,
    LOOP_CALLBACK = 4
}; /* CALLBACK: in a loop, but break and continue are not for it */

/* map((x) => ..): the function is read in place. Where `return` leaves its value, the chain of its jumps. */
struct callback_state {
    uint16_t result, returns;
    uint8_t is_on;
};

/* From this operation on: that line. One chunk is of one file. */
struct line_mark {
    uint16_t operation, line;
};

#define LINE_CHUNK 60u

struct line_chunk {
    struct line_chunk *before, *after;
    uint16_t count, file;
    struct line_mark marks[LINE_CHUNK];
};

#define CONSTANT_CHUNK 256u
#define PLACES_IN_ALL 0x2000u /* what 16 bits of an operand can say: bytes from v[] */
#define CONSTANT_CHUNKS (PLACES_IN_ALL / CONSTANT_CHUNK)

struct level1 {
    struct plain_value value; /* what the expression being read has come to */
    struct operation *code;
    uint32_t count; /* .. how many operations there are */
    uint32_t label; /* somebody jumps to this one: what is before it may not be changed */
    union number_bits *constants[CONSTANT_CHUNKS];
    uint32_t constant_count;
    struct symbol *last_symbol;
    struct array *last_array;
    uint32_t array_count, number_count; /* .. and all their numbers */
    struct line_chunk *first_lines, *last_lines;
    struct routine *routines, *last_read;
    struct routine *routine; /* the one being read; 0: the file's own lines */
    uint32_t routine_count, routine_room;
    uint32_t places, most_places; /* the next free one */
    uint32_t places_kept;         /* what a declaration has to leave */
    uint32_t blocks;              /* open in the function, or in the file's own lines */
    uint32_t waiting_count;
    struct loop_state loop;
    struct callback_state callback;
    uint8_t changes_outer;  /* a function has written another's variable */
    uint8_t writes_unknown; /* arrays are written by other names */
    struct waiting waiting[WAITING_MAX];
    struct symbol spare_symbol; /* after a give-up: whatever is written there does no harm */
    struct routine spare_routine;
    struct array spare_array;
};

#define plain (reader->level1)

void plain_give_up(void);

/* ---- script_plain_output.c ---- */
extern const uint8_t plain_operands[PLAIN_COUNT], plain_steps[PLAIN_COUNT];
unsigned plain_emit(unsigned operation, unsigned a, unsigned b, unsigned c);
void plain_insert(uint32_t at, const struct operation *operation);
void plain_start_label(void);
void plain_aim_at(unsigned chain, unsigned to);
void plain_aim_here(unsigned chain);
unsigned plain_join(unsigned chain, unsigned later);
unsigned plain_new_place(void);
union number_bits *plain_constant(unsigned operand);
unsigned plain_constant_of_bits(uint32_t low, uint32_t high);
unsigned plain_number(double number);
unsigned plain_array_constant(const struct array *array);
double plain_known(unsigned operand);

/* ---- script_plain_values.c ---- */
void plain_set(unsigned kind, unsigned operand, unsigned flags);
void plain_set_number(double number);
unsigned plain_work_out(unsigned operation, unsigned b, unsigned c);
int plain_is_array(unsigned kind);
int plain_is_known(const struct plain_value *value);
unsigned plain_last_operation(void);
int plain_is_test(void);
void plain_becomes(unsigned kind);
void plain_load(void);
unsigned plain_use(void);
unsigned plain_use_any(void);
void plain_move_into(unsigned place);
void plain_settle(void);
unsigned plain_jump_if(unsigned on);
void plain_protect(struct plain_value *value);
void plain_hold(void);
struct waiting *plain_push(uint32_t sign);
struct plain_value *plain_pop(void);

/* ---- script_plain_names.c ---- */
struct symbol *plain_find(uint32_t name);
struct symbol *plain_add(uint32_t name, unsigned kind, unsigned place);
struct symbol *plain_declare(uint32_t name);
void plain_forget_names(const struct symbol *last);
void plain_set_symbol(const struct symbol *symbol);
void plain_note_uses(unsigned uses);
void plain_note_write(void);
struct symbol *plain_add_field(struct symbol *object, struct symbol *last, uint32_t name);
const struct symbol *plain_find_field(const struct symbol *object, uint32_t name);
const struct symbol *plain_exported(uint32_t file, uint32_t name);
uint32_t plain_name_here(void);

/* ---- script_plain_arrays.c ---- */
/* A turn for each number of an array. */
struct turns {
    uint16_t index, count, item; /* places */
    uint16_t leaves, top;        /* the jump out before the first turn; the first operation of a turn */
};
struct array *plain_array_of(unsigned operand);
uint32_t plain_array_length(unsigned operand);
struct array *plain_new_array(uint32_t length, int is_listed);
void plain_array_written(unsigned operand);
void plain_begin_turns(struct turns *turns, unsigned array, unsigned first, int reads_items);
void plain_end_turns(const struct turns *turns);
void plain_list(void);
void plain_array_of_length(void);
void plain_array_member(uint32_t name);

/* ---- script_plain_calls.c ---- */
void plain_call(struct routine *routine);
void plain_math(uint32_t name);
void plain_host_member(uint32_t name);

/* ---- script_plain_operators.c ---- */
void plain_skip_value(void);
void plain_member(uint32_t name);
void plain_assignment(void);
void plain_expression(void);
void plain_unused(void);

/* ---- script_plain_functions.c ---- */
struct routine *plain_new_routine(void);
/* The function whose text is next, from `function` or its parameters on -> its record. known: the one it had from
   before, or 0. main: the engine calls it. */
struct routine *plain_function(struct routine *known, int is_main);
/* The file's own names, found before it is read. */
void plain_look_ahead(void);

/* ---- script_plain_statements.c ---- */
/* What follows is reached from what is before it. */
int plain_goes_on(void);
/* return x: the value is the function's, and it ends. */
void plain_return_value(void);
void plain_block(void);
void plain_statement(void);
/* script_plain_declarations.c */
void plain_variables(void);
void plain_pattern(int is_constant);
void plain_enum(void);
void plain_named_function(void);

/* ---- script_plain_link.c ---- */
/* The program's tables behind its operations. main: what the engine calls. */
void plain_link(const struct routine *main);
#endif
