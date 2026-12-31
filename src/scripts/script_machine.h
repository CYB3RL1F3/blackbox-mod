/*
 * Level 2's interpreter: what its files share, and how an instance is laid out (2.13, script_op.h).
 *   script_machine.c     the quick operations; an instance, a call of the engine's
 *   script_operations.c  the others
 *   script_primitives.c  objects where a number or a text is wanted
 *   script_calls.c       functions that begin and end
 *   script_faults.c      errors on their way
 *   script_heap.c        blocks, and the collector
 *   script_text.c        text
 *   script_numbers.c     numbers as text, text as numbers
 *   script_objects.c     fields, classes, maps
 *   script_lists.c       lists, and the functions built in that work on them
 *   script_strings.c     the functions built in that work on text
 *   script_builtins.c    all the other functions built in, and whose they are
 *   script_promises.c    promises, timers, await
 *   script_costs.h       what all this takes of a call's budget
 * The reader takes the instance's size from here.
 *
 * AN INSTANCE is struct sc_inst, struct machine, the files' variables, then its memory: two halves of SC_HEAP bytes.
 * All that a script makes while it runs is a BLOCK in one half; when that is full, what is still in use is copied to
 * the other.
 *
 * A VALUE is 64 bits (cell): a number, or a tag and what it is (script_op.h). A block is named by its distance in bytes
 * from the machine. Only the collector moves blocks, and only reserve() calls it. So: a function calls reserve() first,
 * for all it is about to make, and reads the values it needs after that, from places the collector knows (the stack,
 * machine->kept).
 */
#ifndef SCRIPT_MACHINE_H
#define SCRIPT_MACHINE_H
#include "scripts/script_costs.h"
#include "scripts/script_known_words.h"
#include "scripts/script_math.h"
#include "scripts/script_op.h"

/* ---- values ---- */
typedef uint64_t cell;
typedef double __attribute__((may_alias)) number_cell; /* the same 64 bits, read as a number */

/* A value's higher word: TAG_*, or a number's. */
INLINE uint32_t tag_of(cell value)
{
    return (uint32_t)(value >> 32);
}

/* .. its lower one: what it is. */
INLINE uint32_t low_of(cell value)
{
    return (uint32_t)value;
}

/* A value that is no number. */
INLINE cell tagged(uint32_t tag, uint32_t low)
{
    return (cell)tag << 32 | low;
}

/* A number is a value as it is. */
INLINE cell from_number(double number)
{
    const union {
        double number;
        cell bits;
    } both = {number};

    return both.bits;
}

/* .. and back. */
INLINE double as_number(cell value)
{
    const union {
        cell bits;
        double number;
    } both = {value};

    return both.number;
}

#define UNDEFINED tagged(TAG_UNDEFINED, 0)
#define NULL_VALUE tagged(TAG_NULL, 0)
#define NO_VALUE tagged(TAG_NONE, 0)
#define NOT_A_NUMBER tagged(0x7ff80000u, 0)
#define NO_NUMBER __builtin_nan("")
#define EMPTY_TEXT WORD_VALUE(W_NONE)
#define WORD_VALUE(word) tagged(TAG_ATOM, ATOM | (word))
#define NATIVE_VALUE(word) tagged(TAG_NATIVE, (word))

/* true, false. */
INLINE cell from_boolean(int is_true)
{
    return tagged(TAG_BOOLEAN, is_true != 0);
}

/* Numbers are all that is below the tags, NaN too. */
INLINE int is_number(cell value)
{
    return tag_of(value) < TAG_LOW;
}

/* A text of the program's or one made while it runs. */
INLINE int is_text(cell value)
{
    return tag_of(value) == TAG_ATOM || tag_of(value) == TAG_TEXT;
}

/* undefined or null. */
INLINE int is_nothing(cell value)
{
    return tag_of(value) == TAG_UNDEFINED || tag_of(value) == TAG_NULL;
}

/* What trim() takes away, and Number() goes over. */
INLINE int is_blank(char letter)
{
    const uint8_t no_break_space = 0xa0;
    return (uint8_t)letter <= ' ' || (uint8_t)letter == no_break_space;
}

/* ---- blocks ---- */
/* `slots` values after its 8 bytes. TEXT: aux letters instead. */
struct block {
    uint32_t kind_slots; /* BLOCK_*, slots << 8; MOVED: it is in the other half, at aux */
    uint32_t aux;
    cell slot[];
};

#define MOVED 0xffffffffu

enum { BLOCK_VALUES, BLOCK_TEXT }; /* a text has letters, all others have values */

/* The slots of each. */
enum { INSIDE }; /* the first one of those that grow: the block with what they hold, or undefined */

enum { LIST_SLOTS = 1 }; /* aux: its length */

enum { OBJECT_PROTOTYPE = 1, OBJECT_SLOTS }; /* aux: how many fields; inside: pairs of a key and a value */

enum { CLOSURE_HOME = 1, CLOSURE_SEES }; /* aux: fields | its number << 16; then the boxes it sees from around it */

enum {
    MAP_COUNT = 1,
    MAP_SLOTS
}; /* aux: how many pairs there have been, taken out ones too; a set: each key is its value */

enum { ACCESSOR_GET, ACCESSOR_SET, ACCESSOR_SLOTS }; /* a field with functions */

enum { PROMISE_VALUE, PROMISE_REACTIONS, PROMISE_NEXT, PROMISE_SLOTS }; /* aux: PROMISE_*; NEXT: of the rejected ones */

enum {
    PROMISE_PENDING,
    PROMISE_DONE,
    PROMISE_REJECTED,
    PROMISE_STATE = 3,
    PROMISE_HANDLED = 4,
    PROMISE_FOLLOWS = 8
}; /* FOLLOWS: it waits for another one */

enum {
    WAITING_PROMISE,
    WAITING_FUNCTION,
    WAITING_FRAME
}; /* a function at its `await`: aux is the next operation; then its places */

enum { BOUND_FUNCTION, BOUND_THIS, BOUND_SLOTS }; /* aux: BOUND_*; CALL: then what it is given first */

enum { BOUND_CALL, BOUND_RESOLVE, BOUND_REJECT };

/* What is to be done when a promise is settled: aux REACTION_*. A job is the same, with the promise's value and
   state in it. */
enum { REACTION_NEXT, REACTION_DONE, REACTION_REJECTED, REACTION_PROMISE, REACTION_VALUE, REACTION_SLOTS };

enum { REACTION_CALLS, REACTION_RESUMES, REACTION_WAS_REJECTED = 4 };

enum {
    TIMER_NEXT,
    TIMER_DUE,
    TIMER_PERIOD,
    TIMER_TARGET,
    TIMER_ID,
    TIMER_SLOTS
}; /* aux: TIMER_*; TARGET: a function, a promise */

enum { TIMER_SECONDS, TIMER_BEATS };

/* How many values a block has. */
INLINE unsigned slots_of(const struct block *block)
{
    return block->kind_slots >> 8;
}

/* ---- the machine ---- */
/* A function that has begun. */
struct call {
    cell promise;                 /* of an async function; NO_VALUE: it has none yet */
    const struct operation *next; /* where it goes on */
    uint16_t frame, top;          /* its first place on the stack, the first one after its own */
    uint16_t function;
    uint16_t given;  /* how many values */
    uint16_t result; /* the place of the stack its result goes to */
    uint8_t kind;    /* CALL_PLAIN .. */
    uint8_t state;   /* CALL_IS_ANSWERED .. */
};

enum {
    CALL_IS_ANSWERED = 1, /* async: the caller has its promise */
    CALL_HAS_LEFT = 2,    /* what an object in the operation it is at stands for: script_primitives.c */
    CALL_HAS_RIGHT = 4
};

enum {
    CALL_PLAIN,
    CALL_NEW,      /* its result is its `this`, if it returns no object */
    CALL_SETTER,   /* nobody looks at its result */
    CALL_EXECUTOR, /* new Promise(this one): .. and an error is the promise's */
    CALL_ENTRY     /* it was begun by a job: the interpreter stops when it ends */
};

#define STACK_PLACES 512u
#define DIGIT_WORDS 38u /* the longest number: 2 ** 1074 and some */
#define ERROR_LETTERS 44u
#define NUMBER_LETTERS 32u
#define FIXED_LETTERS 128u

/* What the collector looks at besides the stack and the variables: values only. */
struct held {
    cell thrown;                  /* the error on its way to a `catch` */
    cell jobs, last_job;          /* what waits for its turn */
    cell timers;                  /* a chain, those that are due first before the others */
    cell job;                     /* the one that runs */
    cell rejected;                /* a chain of promises nobody has looked at */
    cell pending;                 /* the promise the script's function has given */
    cell text;                    /* the one being written (script_text.c) */
    cell lists[3];                /* .. a list in it, a list in that */
    cell list, made, other, item; /* what a function in C needs after something is made */
};

struct machine {
    cell result;    /* what sc_call gives: a number */
    cell spare;     /* level 1's sc_call writes here */
    char *bases[4]; /* where an operand's place is, by its two lowest bits */
    const struct sc_prog *program;
    const struct function_record *functions;
    struct sc_inst *instance;
    struct call *call;            /* the function that runs: one of calls[], the first is nobody's */
    uint32_t heap_free, heap_end; /* the half in use, what is free of it: bytes from here */
    uint32_t half_start, other_start;
    int32_t quarters, quarters_later; /* left for this run; .. after the card's `work` has been called */
    const struct sc_card *card;
    uint32_t error;    /* SC_E_* that no `catch` sees; 0: held.thrown is on its way */
    uint32_t error_at; /* the operation */
    uint32_t top;      /* the stack's first free place */
    uint32_t timer_count;
    double beats, last_beats; /* the beats that went by while it played */
    double start;             /* SC_NOW at the first call */
    double now[2];            /* TIMER_SECONDS, TIMER_BEATS: `now` for the job that runs is when it was due */
    struct held held;
    cell stack[STACK_PLACES];
    struct call calls[SC_DEPTH + 1u];
    uint32_t digits[3][DIGIT_WORDS]; /* a number on its way to text */
    char letters[FIXED_LETTERS];     /* .. and as text */
    char error_words[ERROR_LETTERS];
    uint32_t _pad2;
    cell globals[];
};

_Static_assert(__builtin_offsetof(struct machine, globals) % 8 == 0, "values on whole 8s");

#define MACHINE_AT (sizeof(struct sc_inst))
#define INSTANCE_SIZE(global_count) (MACHINE_AT + sizeof(struct machine) + 8u * (global_count) + 2u * SC_HEAP)
/* Where level 1's sc_call finds and writes its own (bytes from v[]). */
#define RESULT_AT \
    (sizeof(struct sc_inst) - __builtin_offsetof(struct sc_inst, v) + __builtin_offsetof(struct machine, result))
#define SPARE_AT \
    (sizeof(struct sc_inst) - __builtin_offsetof(struct sc_inst, v) + __builtin_offsetof(struct machine, spare))

/* A block, by its distance from the machine. */
INLINE struct block *block_at(const struct machine *machine, uint32_t offset)
{
    return (struct block *)(void *)((char *)(uintptr_t)machine + offset);
}

/* The block a value names. Good until the next reserve(). */
INLINE struct block *block_of(const struct machine *machine, cell value)
{
    return block_at(machine, low_of(value));
}

/* An operand's value. */
INLINE cell *place_of(const struct machine *machine, unsigned operand)
{
    return (cell *)(void *)(machine->bases[operand & 3u] + (operand & ~3u));
}

/* A place of the function that runs. */
INLINE cell *own_place(const struct machine *machine, unsigned operand)
{
    return (cell *)(void *)(machine->bases[FRAME] + operand);
}

/* ---- script_heap.c ---- */
void clear_heap(struct machine *machine);
void collect(struct machine *machine);
int out_of_memory(struct machine *machine, uint32_t bytes);

/* Space for blocks of `bytes` in all; what was read from the memory before is no longer good. 0: there is none, the
   run ends. */
INLINE int reserve(struct machine *machine, uint32_t bytes)
{
    return machine->heap_end - machine->heap_free >= bytes || out_of_memory(machine, bytes);
}

#define BLOCK_BYTES(slots) (8u + 8u * (slots))
#define TEXT_BYTES(length) (8u + (((length) + 7u) & ~7u))
/* A new one, its slots undefined; the space was reserved. -> where it is */
uint32_t new_block(struct machine *machine, uint32_t slots, uint32_t aux);
cell new_values(struct machine *machine, uint32_t tag, uint32_t slots, uint32_t aux);
/* What `owner` holds gets space for `slots` values at least. */
int grow_inside(struct machine *machine, const cell *owner, uint32_t slots);

/* How many values fit in what `owner` holds before it has to grow. */
INLINE uint32_t room_inside(const struct machine *machine, const struct block *owner)
{
    return tag_of(owner->slot[INSIDE]) == TAG_BLOCK ? slots_of(block_of(machine, owner->slot[INSIDE])) : 0;
}

/* Those values. */
INLINE cell *inside_of(const struct machine *machine, const struct block *owner)
{
    return block_of(machine, owner->slot[INSIDE])->slot;
}

/* ---- script_text.c ---- */
/* A text's letters: good until the next reserve(). */
struct text letters_of(const struct machine *machine, cell value);
cell new_text(struct machine *machine, const char *letters, uint32_t length); /* the space was reserved */
/* `length` letters of *from -> *to. */
int part_of_text(struct machine *machine, const cell *from, uint32_t start, uint32_t length, cell *to);
/* *value becomes text. 0: it failed. */
int to_text(struct machine *machine, cell *value);
int is_same_letters(struct machine *machine, struct text one, struct text other);
int is_same_text(struct machine *machine, cell one, cell other);
int compare_text(struct machine *machine, cell one, cell other);
cell known_text(struct machine *machine, cell text);
/* `count` values one after the other, two values, a list's items with a text between them -> *to. All at places the
   collector knows. */
int join_texts(struct machine *machine, const cell *first, unsigned count, cell *to);
int add_texts(struct machine *machine, const cell *one, const cell *other, cell *to);
int join_list(struct machine *machine, const cell *list, const cell *between, cell *to);

/* ---- script_numbers.c ---- */
double to_number(struct machine *machine, cell value);
double parse_whole_number(struct text text, double base);
/* -> how many letters. to: NUMBER_LETTERS; fixed, base: machine->letters. */
int number_to_text(struct machine *machine, double number, char *to);
int number_to_fixed(struct machine *machine, double number, unsigned decimals);
int number_to_base(struct machine *machine, double number, unsigned base);

/* ---- script_objects.c ---- */
enum { FAILED, DONE, CALLS_FUNCTION }; /* CALLS_FUNCTION: a `get` or a `set` has to run for it: it is in *value */

int get_member(struct machine *machine, cell owner, cell key, cell *value);
/* .. from the prototype of `home` on, for super.x. */
int get_super_member(struct machine *machine, cell home, cell key, cell *value);
int set_super_member(struct machine *machine, cell home, const cell *that, const cell *key, const cell *value,
    cell *setter);
int set_member(struct machine *machine, const cell *owner, const cell *key, const cell *value, cell *setter);
/* A field of its own, whatever its prototypes have. hint: which of its fields it probably is. */
int put_field(struct machine *machine, const cell *owner, const cell *key, const cell *value, unsigned hint);
int define_accessor(struct machine *machine, const cell *owner, const cell *key, const cell *function, unsigned slot);
int delete_member(struct machine *machine, cell owner, cell key);
int has_member(struct machine *machine, cell owner, cell key);
/* A number for "12", the script's own text for one it writes: what names a field. */
int to_key(struct machine *machine, cell *value);
int is_hidden(const struct machine *machine, cell key);
uint32_t find_pair(struct machine *machine, const cell *pairs, uint32_t count, cell key);
cell *own_field(struct machine *machine, cell owner, cell key);
cell prototype_of(struct machine *machine, cell value);
int is_instance(struct machine *machine, cell value, cell of);
int new_object(struct machine *machine, const cell *prototype, uint32_t fields, cell *to);
int copy_fields(struct machine *machine, const cell *to, const cell *from);
void freeze(struct machine *machine, cell owner);
int make_class(struct machine *machine, cell *class_and_parent);
cell to_map_key(struct machine *machine, cell value);
int map_set(struct machine *machine, const cell *map, const cell *key, const cell *value);
cell *map_find(struct machine *machine, cell map, cell key);
int map_delete(struct machine *machine, cell map, cell key);

/* Error and its two kinds. */
INLINE int is_error_word(uint32_t word)
{
    return word == W_ERROR_ || word == W_TYPEERROR || word == W_RANGEERROR;
}

/* ---- script_lists.c ---- */
int new_list(struct machine *machine, uint32_t room, cell *to); /* empty, with space for `room` */
int push_item(struct machine *machine, const cell *list, const cell *value);

/* What of each thing `from` holds goes to the list. A list's and a text's keys are numbers, an object's are text. */
enum { TAKE_KEYS = 1, TAKE_VALUES = 2, TAKE_PAIRS = 3, TAKE_NAMES = 4 }; /* NAMES: keys, all of them as text */

int add_entries(struct machine *machine, const cell *list, const cell *from, unsigned what);
int can_be_walked(cell value);
unsigned walk_takes(cell value); /* TAKE_*: what `for (x of value)` gives */
int list_part(struct machine *machine, const cell *from, uint32_t start, uint32_t length, cell *to);
int set_length(struct machine *machine, const cell *list, double length);
#define NUMBER_KEYS 1e9        /* a whole number below it names a field or an item as it is */
int32_t item_number(cell key); /* -1: it names no item */
uint32_t length_of(const struct machine *machine, cell value);
cell item_of(const struct machine *machine, cell value, uint32_t number);
void copy_items(struct machine *machine, cell *to, cell from, uint32_t start, uint32_t length);
int set_item(struct machine *machine, const cell *list, uint32_t number, const cell *value);

/* A function built in, `word`: given[-1] is the list, given[0] on what it is given. */
struct native_call {
    cell *given;
    unsigned count;
    cell *to; /* its result */
};

int entries_native(struct machine *machine, unsigned word, const struct native_call *call);
int list_native(struct machine *machine, unsigned word, const struct native_call *call);

/* ---- script_strings.c ---- */
int text_native(struct machine *machine, unsigned word, const struct native_call *call);
/* slice(-3, 5) and the like, on `length` things -> the first; *end: the one after the last. */
uint32_t part_bounds(struct machine *machine, const struct native_call *call, uint32_t length, uint32_t *end);
double given_number(struct machine *machine, const struct native_call *call, unsigned which, double otherwise);
uint32_t place_in(double number, uint32_t length);

/* ---- script_builtins.c ---- */
int call_native(struct machine *machine, cell native, const struct native_call *call);
#define GIVEN_AT_LEAST 2u /* values there are at given[], undefined past call->count */
int new_native(struct machine *machine, unsigned word, const struct native_call *call);
/* What a value has without having been given it: list.push, text.length; undefined: nothing of that name. */
cell native_member(const struct machine *machine, cell owner, cell key);
unsigned type_word(cell value);

/* ---- script_promises.c ---- */
int new_promise(struct machine *machine, cell *to);
/* PROMISE_DONE, PROMISE_REJECTED; one that is done with another promise follows that one. */
int settle(struct machine *machine, const cell *promise, const cell *value, unsigned state);

struct reaction {
    const cell *done, *rejected; /* the functions, or the one that waits; 0: none */
    const cell *result;          /* the promise their result goes to; 0: none */
    unsigned kind;               /* REACTION_CALLS, REACTION_RESUMES */
};

int add_reaction(struct machine *machine, const cell *promise, const struct reaction *reaction);
int bind_resolver(struct machine *machine, const cell *promise, unsigned kind, cell *to);
int call_resolver(struct machine *machine, cell resolver, const cell *value);
int promise_native(struct machine *machine, unsigned word, const struct native_call *call);
int add_job(struct machine *machine, const cell *function);
/* target: the function to be called, or the promise to be done; period 0: once. */
int add_timer(struct machine *machine, unsigned kind, double wait, double period, const cell *target);
void drop_timer(struct machine *machine, double id);
int begin_wait(struct machine *machine, const struct operation *op);
int run_jobs(struct machine *machine);
int run_timers(struct machine *machine);
int refuse_unheard(struct machine *machine);

/* ---- script_calls.c ---- */
enum {
    CALL_BEGUN = 2,
    RUN_ENDED
}; /* after FAILED and DONE: another function runs now; the one a job began has ended */

#define FIRST_GIVEN 2u /* a function's places: itself, `this`, then what it is given */
/* A function, its `this` and `count` values are at stack[at] on; its result goes to stack[to]. */
int begin_call(struct machine *machine, uint32_t at, uint32_t count, uint32_t to, unsigned kind);
/* .. if it is one of the script's own. */
int begin_script_function(struct machine *machine, uint32_t at, uint32_t count, uint32_t to, unsigned kind);
int begin_new(struct machine *machine, uint32_t at, uint32_t count);
/* A `get`, a `set`, a toString: `function` with this owner and at most one value. */
int begin_member_call(struct machine *machine, const cell *function, const cell *owner, const cell *value, uint32_t to,
    unsigned kind);
/* The items of the list at stack[at + 2] take its place -> how many; -1: too many. */
int32_t spread_given(struct machine *machine, uint32_t at);
int put_frame(struct machine *machine, uint32_t at, unsigned function, uint32_t given);
int end_call(struct machine *machine, const cell *value); /* value 0: its result has been given before */
int end_async_call(struct machine *machine, const cell *value, unsigned state);
/* What stack[0] on holds is called by nobody of the script's -> its result is at stack[0]; 0: an error. */
int call_from_job(struct machine *machine, uint32_t count);

/* ---- script_primitives.c ---- */
/* The toString the script has written for this value -> *function. */
int own_text_function(struct machine *machine, cell value, cell *function);
/* What an operation, a function built in works with: DONE, or the script's own valueOf or toString has begun, and the
   same operation comes once more after it. */
int ask_operands(struct machine *machine, const struct operation *op, struct operation *plain);
void forget_operands(struct machine *machine);
int ask_given(struct machine *machine, uint32_t at, uint32_t count);

/* ---- script_faults.c ---- */
int stop_run(struct machine *machine, unsigned code);
/* An error the script can catch: SC_E_NOTFUNC .. with the word at fault. */
int throw_error(struct machine *machine, unsigned code, cell word);
int throw_value(struct machine *machine, cell value);
void note_place(struct machine *machine); /* an error is made here: this line is named if nobody catches it */
/* An error on its way: to a `catch` or a promise -> CALL_BEGUN, RUN_ENDED; 0: nobody wants it. */
int find_catch(struct machine *machine);
int refill_quarters(struct machine *machine);
int stop_with_words(struct machine *machine);            /* held.thrown was caught by nobody */
int stop_with_type(struct machine *machine, cell value); /* .. the script's function gave this, which is no number */
/* The file and the line of an operation, both levels: the program's table of lines, its files' names. */
void find_line(const struct sc_prog *program, const uint8_t *lines, const char *names, uint32_t operation,
    struct sc_err *error);
void where_full(const struct sc_prog *program, const struct sc_inst *instance, int result, struct sc_err *error);

/* What costs more than its operation's weight takes it as it goes (script_costs.h) -> 0: nothing is left, the run
   ends. */
int take_quarters(struct machine *machine, uint32_t some);

/* .. where only a little is done, or the operation is nearly over: run_operation() looks at what is left. */
INLINE void count_quarters(struct machine *machine, uint32_t some)
{
    machine->quarters -= (int32_t)some;
}

/* ---- script_operations.c ---- */
int run_operation(struct machine *machine, const struct operation *op); /* FAILED, DONE, CALL_BEGUN, RUN_ENDED */
/* What the script calls a value that can't be called: list.pusch; or what it is. */
cell called_name(struct machine *machine, cell value);
int is_true(const struct machine *machine, cell value);
int is_equal(struct machine *machine, cell one, cell other);

/* One of the script's own: which of its functions. */
INLINE uint32_t function_number(const struct machine *machine, cell function)
{
    return tag_of(function) == TAG_FUNCTION ? low_of(function) : block_of(machine, function)->aux >> 16;
}

/* Can it be called? */
INLINE int is_function(cell value)
{
    const uint32_t tag = tag_of(value);
    return tag == TAG_FUNCTION || tag == TAG_CLOSURE || tag == TAG_BOUND || tag == TAG_NATIVE;
}

/* The program's constants are values. */
INLINE const cell *program_constants(const struct sc_prog *program)
{
    return (const cell *)(const void *)CONSTANTS_OF(program);
}

/* ---- script_machine.c ---- */
/* -> RUN_ENDED; FAILED: an error nobody caught, held.thrown or machine->error */
int run_machine(struct machine *machine);
int run_full(const struct sc_prog *program, struct sc_inst *instance, int32_t limit);
int init_full(const struct sc_prog *program, struct sc_inst *instance, int32_t limit, const struct sc_card *card);

/* ---- script_errors.c ---- */
/* What error `code` says; % is the word at fault. */
const char *error_text(unsigned code);
#endif
