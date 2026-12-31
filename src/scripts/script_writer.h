/*
 * What the files of the whole language's reader share: script_types.c, script_names.c, script_output.c,
 * script_values.c, script_operators.c, script_functions.c, script_classes.c, script_statements.c, script_modules.c
 * (2.13, script_reader.h).
 *
 * THE FIRST PASS (reader->first_pass) writes no operation. It tells the faults of the grammar and of the names; takes
 * TypeScript's types out of the words; marks which ( are an arrow function's and which [ and { are names to be filled;
 * and notes every block's own names (struct scope, struct declaration), which of them functions inside see, which are
 * changed.
 *
 * THE SECOND writes level 2's operations (script_op.h), if level 1 could not do with the script. It goes through the
 * same functions in the same order, so the blocks and the functions come by with the same numbers. It never goes back
 * further than writer->hold: the operations grow over the words already read.
 *
 * PLACES. A function's values are r0 (itself), r1 (`this`), what it was given, then its variables, block by block, then
 * what is being worked out (this_function->places: the next free one). A variable that a function inside sees too is in
 * a box of its own (DECL_CAPTURED). The files' own variables have fixed places in the instance.
 *
 * THE VALUE BEING READ is a struct value: a place, or something not read yet (a field, a box), or tests that jump
 * (if_false, if_true: chains of jumps taken when it is). A chain: each jump holds how far back the next one is; 0 ends
 * it.
 */
#ifndef SCRIPT_WRITER_H
#define SCRIPT_WRITER_H
#include "scripts/script_reader.h"

/* ---- names ---- */
enum {
    DECL_LET,
    DECL_CONST,
    DECL_VAR,
    DECL_FUNCTION,
    DECL_PARAM,
    DECL_IMPORT,
    DECL_FILE, /* import * as shapes */
    DECL_THIS,
    DECL_ARGUMENTS,
    DECL_ITSELF /* `function f` in an expression: f, inside it */
};

enum {                       /* a declaration's flags, a reference's */
    DECL_CAPTURED = 1,       /* a function inside sees it */
    DECL_CHANGED = 2,        /* it is set after its declaration, */
    DECL_CHANGED_INSIDE = 4, /* .. in the middle of an expression */
    DECL_USED = 8,
    DECL_EXPORTED = 16,
    DECL_HAS_FIELDS = 32, /* f.count: a function that needs an object for them */
    DECL_AS_VALUE = 64    /* no . comes after it: a file that has to be an object */
};

struct declaration {
    struct declaration *next;
    struct exported *export; /* IMPORT: what it is */
    uint32_t number;         /* first pass: how many names had been read before it; FUNCTION: its number; FILE: which */
    uint16_t name, line;
    uint8_t kind, flags;
    uint16_t place; /* second pass, FILE: the variable that holds its names as an object */
};

/* A block, a function or a file: its names. */
struct scope {
    struct scope *next;
    struct declaration *first, *last;
    uint16_t parameter_count;
    uint8_t has_rest; /* the last parameter takes all that is left */
    uint8_t mark;     /* a class's: its objects have fields; a try's: it has a `finally` */
};

/* A name read, not found yet. */
struct reference {
    uint16_t name, line, depth;
    uint16_t functions; /* how many functions it is read in, between it and here */
    uint8_t flags;
};

/* Second pass: a name that is there now. */
enum { BIND_PLACE, BIND_BOX, BIND_GLOBAL, BIND_HOST, BIND_FILE };

struct binding {
    uint32_t outer; /* what the name meant around */
    struct declaration *declaration;
    struct function *function;
    uint16_t place;
    uint8_t kind;
};

/* A variable from outside the function, that it sees. */
struct upvalue {
    struct upvalue *next;
    const struct binding *binding;
    uint16_t source;
};

/* A scope being read. */
enum { SCOPE_BLOCK, SCOPE_FUNCTION, SCOPE_FILE };

struct scope_level {
    struct scope_level *outer;
    struct scope *scope;
    uint32_t first_reference, first_binding, names_inside;
    uint16_t places, depth;
    uint8_t kind;
};

/* ---- functions ---- */
/* A loop, a switch or a block with a name: where `break` and `continue` go. */
enum { LOOP_BREAKS = 1, LOOP_CONTINUES = 2 };

struct loop {
    struct loop *outer;
    struct finally_block *finally; /* the innermost one around it */
    uint32_t breaks, continues;    /* chains of jumps */
    uint16_t label;
    uint8_t kind;
};

/* A `finally` around: what leaves goes through it, and then on to one of the exits. */
#define EXIT_MAX 6u

struct finally_block {
    struct finally_block *outer;
    uint32_t jumps;                  /* .. to it */
    uint16_t way_place, value_place; /* which way (LEFT_*, then the exits); the error, or what is returned */
    uint16_t exit_count;
    struct loop *exit_loop[EXIT_MAX]; /* 0: `return` */
    uint8_t exit_breaks[EXIT_MAX];
};

enum { LEFT_NORMALLY, LEFT_WITH_ERROR, LEFT_FIRST_EXIT };

/* constructor(private x: number) */
struct field_parameter {
    struct field_parameter *next;
    uint16_t name, place;
    uint8_t is_boxed;
};

struct function {
    struct function *outer;
    uint32_t number, start; /* .. its first operation */
    uint32_t quarters;      /* its operations' weights, each once */
    struct upvalue *upvalues, *last_upvalue;
    struct field_parameter *field_parameters;
    struct loop *loop;
    struct finally_block *finally;
    uint16_t places, most_places, upvalue_count, name, own_name;
    uint16_t parameter_count;
    uint16_t flags; /* FN_* */
    uint8_t returns_value;
    uint8_t has_fields; /* a class's: its fields need their first values */
};

/* ---- values ---- */
enum {
    VALUE_PLACE,
    VALUE_UPVALUE, /* the place-th of what this function sees from around it */
    VALUE_BOX,
    VALUE_FIELD,
    VALUE_ELEMENT,
    VALUE_SUPER, /* super.x */
    VALUE_MATH,
    VALUE_FILE,       /* import * as .. */
    VALUE_HOST,       /* audio, clock, note */
    VALUE_FAR_GLOBAL, /* a variable of the files past the 8,000th */
    VALUE_JUMPS       /* only its jumps are left */
};

enum {
    IS_OWN = 1,     /* worked out into a place of its own */
    CAN_CHANGE = 2, /* a variable that can change while the rest of the expression is read */
    IS_KNOWN = 4,   /* the number `number` */
    IS_FIXED = 8    /* it can't be set */
};

struct value {
    uint8_t kind, flags;
    uint8_t hint;                /* FIELD: which of its object's fields it was last */
    uint16_t place, first_place; /* .. ; the first of the function's places it needs */
    uint16_t field;              /* FIELD, SUPER: the field's atom; ELEMENT: the key's place */
    uint16_t name, field_name;   /* it is just this name; FIELD: the field's */
    uint32_t made_at;            /* the operation that worked it out */
    uint32_t if_false, if_true;
    double number;
};

/* A value that waits for the one on its right. */
struct pending {
    struct value left;
    uint32_t sign;
    uint8_t strength;
};

#define PENDING_MAX 96u

/* ---- the state of the two passes ---- */
struct level2 {
    struct scope *scopes, *last_scope, *next_scope;
    struct scope_level *scope; /* the innermost */
    struct function *function; /* .. */
    struct reference *references;
    struct binding *bindings;
    struct function_record *functions;
    struct try_record *tries;
    struct operation *code;
    struct declaration *main;            /* the function the engine calls, if nobody else uses it */
    const uint8_t *hold, *unread;        /* the lowest word still needed: here, in the files to come */
    uint32_t next_operation, last_label; /* no operation before that one may be changed any more */
    uint32_t reference_count, binding_count, binding_room;
    uint32_t function_count, try_count, upvalue_total, field_parameter_count;
    struct line_table lines;
    uint32_t global_count, constant_count, atom_count;
    uint16_t function_depth, level, pending_count;
    uint16_t next_function_name, next_label; /* what the function, the loop that comes next is called */
    uint8_t has_accessors;                   /* reading a field may run a function */
    uint8_t in_choice, no_in;                /* a : ends the value; `in` ends it */
    uint8_t main_follows;                    /* the next function is the one the engine calls */
    uint8_t value_unused;                    /* .. of the next expression */
    uint16_t library[LIBRARY_PLACES];
    char *tables, *tables_end;      /* what the second pass takes for its tables */
    struct function files_function; /* the lines outside any function */
    struct operation no_operation;
    struct pending pending[PENDING_MAX];
};

#define writer (reader->level2)
#define this_function (reader->level2->function)

/* ---- script_link.c ---- */
/* The operations are written: the rest of the program behind them. main_place: the variable that holds what the
   engine calls. */
void link_program(struct sc_prog *program, uint32_t main_place);

/* A name's number, by its letters. */
static inline uint32_t name_id(const char *text)
{
    return NAME_OF(text)->id;
}

/* .. of the name or the text the reader is at. */
static inline uint32_t id_here(void)
{
    return name_id(reader->word.text);
}

/* ---- script_types.c ---- */
void erase_words(const uint8_t *from);
void mark_bracket(const uint8_t *at, unsigned kind);
void any_type(void);
int try_type(void (*read_type)(void));
void type_arguments(void);
void generic_arguments(void);
void type_parameters(void);
void type_members(void);
void type_annotation(void);
void skip_return_type(void);

/* ---- script_output.c ---- */
enum { CONST_UNDEFINED, CONST_NULL, CONST_FALSE, CONST_TRUE, CONST_NONE, CONST_COUNT };

#define PLACE_OF(constant) (8u * (constant) | CONSTANT)
#define THIS_PLACE 8u
#define FIRST_PARAMETER 2u
#define NEAR_GLOBALS 0x2000u
uint32_t emit(unsigned operation, unsigned a, unsigned b, unsigned c);
void emit_given(unsigned place, unsigned first);
struct operation *operation_at(uint32_t at);
void start_label(void);
void aim_jumps_at(uint32_t chain, uint32_t to);
void aim_jumps_here(uint32_t chain);
uint32_t join_jumps(uint32_t chain, uint32_t later);
void emit_loop_end(uint32_t top, uint32_t quarters_before);
unsigned new_place(void);
unsigned tagged_constant(uint32_t low, uint32_t high);
unsigned number_constant(unsigned number);
unsigned text_constant(uint32_t id);
unsigned atom_of(uint32_t id);
void set_value(struct value *value, unsigned kind, unsigned place, unsigned flags);
void set_number(struct value *value, double number);
void set_text(struct value *value, uint32_t id);
void set_constant(struct value *value, unsigned constant);
unsigned reuse_place(struct value *value);
void emit_into(struct value *value, unsigned operation, unsigned place, unsigned b, unsigned c);
int is_just_made(const struct value *value);
void load_value(struct value *value, unsigned place);
void move_into(struct value *value, unsigned place);
void move_to_next_place(struct value *value, unsigned next);
void settle_tests(struct value *value);
unsigned value_place(struct value *value);
int is_test(const struct value *value);
uint32_t jump_if(struct value *value, unsigned on);
void protect_value(struct value *value);
int is_plain_next(void);
void store_value(struct value *to, struct value *value);
const uint8_t *hold_words(const struct bookmark *mark);

/* ---- script_names.c ---- */
struct declaration *declare_name(uint32_t name, unsigned kind);
void refer_to(uint32_t name, unsigned flags);
void refuse_name(unsigned code, uint32_t name, unsigned line);
struct binding *bind_name(struct declaration *declaration, unsigned kind, unsigned place);
void open_scope(struct scope_level *level, unsigned kind);
void close_scope(struct scope_level *level);
void set_this(struct value *value);
void set_named(struct value *value, uint32_t id);
void set_global(struct value *value, unsigned place, unsigned flags);
void store_first(uint32_t name, struct value *value);
void refuse_unless_settable(struct value *value, int inside);
unsigned export_place(const struct exported *export);
unsigned file_object_place(const struct value *value);
int is_reserved(unsigned known);
uint32_t new_name(void);

/* ---- script_modules.c ---- */
void settle_exports(void);

/* ---- script_values.c, script_operators.c ---- */
void postfix_value(struct value *value, int is_unused);
void property_key(struct value *key);
void prepare_callee(struct value *value);
void assignment(struct value *value);
void expression(struct value *value);
void step_value(struct value *value, uint32_t sign, int is_postfix, int is_unused);
void destructuring(struct value *value);
/* What is in `value` goes to the names, the pattern or whatever can be set that comes next. kind: DECL_*, or
   NOT_DECLARED. */
#define NOT_DECLARED (-1)
void fill_target(struct value *value, int kind);
void fill_pattern(struct value *value, int kind);
void default_value(struct value *value);

/* ---- script_functions.c, script_classes.c ---- */
/* A place in the words, with all that has been counted up to it: to read them once more. First pass only. */
struct position {
    struct bookmark word;
    struct scope *last_scope;
    uint32_t function_count, reference_count, try_count;
};

void save_position(struct position *position);
void read_again(const struct position *position);
int function_value(struct value *value, unsigned flags, unsigned name);
/* A function's words -> 1; 0: it has no body (TypeScript's overloads). `function` is the caller's, the innermost
   until it returns. */
int function_code(struct function *function, unsigned flags, uint32_t number, unsigned name);
void begin_function(struct function *function, unsigned flags, uint32_t number, unsigned name);
void end_function(struct function *function);
void set_first_fields(void);
void class_value(struct value *value, unsigned name);
void forget_overload(const struct position *start);

/* ---- script_statements.c ---- */
void statement(void);
void statements_until(uint32_t end);

/* ---- script_declarations.c ---- */
void variables(unsigned kind);
void function_statement(void);
void class_statement(void);
void enum_statement(void);
void namespace_statement(void);
/* First pass: is it a type, an interface, something declared? Then it is taken out. */
int skip_type_statement(void);

#endif
