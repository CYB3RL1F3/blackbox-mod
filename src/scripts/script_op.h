/*
 * SCRIPT's operations (2.13): what the reader writes and the interpreters run, both levels, and how a program is laid
 * out. Nobody else includes this: script.h is for the others.
 *
 * AN OPERATION is 8 bytes: its number, its weight, and three operands a, b, c. Nothing is looked for while it runs.
 *
 * LEVEL 1 (script_plain_*.c writes it, script_run.c runs it). Every value has a fixed place in the instance's v[],
 * given while the text is read: what the engine gives (SC_HOSTS), the constants, the variables, the lists' numbers. An
 * operand is that place in bytes from v[]; a jump's is the operation's in bytes from code[]. The weight is a loop's
 * (TURN). A place holds a number (64 bits) or a list's: its length, how many may be written, where it is in bytes from
 * v[]. No number (NaN) read as a list is an empty one.
 *
 * LEVEL 2 (script_writer.h's files write it, script_machine.h's run it). An operand's two lowest bits say from where it
 * is counted (FRAME ..), the rest how many bytes on. `a`, where a result goes, is always one of the function's own
 * places and has no such bits, but STO's. A jump: how many operations on from the next one, 16 bits with a sign. A
 * name: its number (atom), below W_COUNT the reader's own words. The weight is a hint (GET, SET, PUT) or what kind of
 * thing it is (DEF).
 *
 * A LEVEL 2 VALUE is 64 bits: a number as it is, or a higher word from TAG_LOW up and what it is in the lower one. No
 * number has such a higher word: every task runs with "default NaN" set (0x080403e4, 0x080403fe), so arithmetic makes
 * no NaN but 0x7ff80000.
 */
#ifndef SCRIPT_OP_H
#define SCRIPT_OP_H
#include "scripts/script.h"

/* Loops stay loops: bank 2 has no memset and no memcpy. And no a * b + c in one go where the script says two: a
   computer rounds twice. */
#ifdef __arm__
#pragma GCC optimize("no-tree-loop-distribute-patterns", "fp-contract=off")
#else
#pragma STDC FP_CONTRACT OFF
#endif

/* A function kept apart: its variables take no stack while its caller waits for another one. */
#define NEVER_INLINE __attribute__((noinline))
#define INLINE static inline __attribute__((always_inline))

union number_bits {
    double number;
    uint32_t half[2]; /* the lower one first */
};

struct operation {
    uint8_t kind, weight;
    uint16_t a, b, c;
};

/* ==== LEVEL 1 ==== */
/* A list: the place of its first number among all the lists', how many; `initial`: the program's first numbers for it,
   or ALL_ZERO. */
struct array_record {
    uint16_t first, length, initial, unused;
};
#define ALL_ZERO 0xffffu

/* What a, b and c are. */
#define A_SET 1u /* a place, written */
#define A_GET 2u /* .. read */
#define B_GET 4u
#define C_GET 8u
#define A_TO 16u /* an operation, jumped to */
#define TURN 32u /* .. backwards: the weight is a turn's steps; the _16 one after it in the list: in 16s */
#define FROM_B (A_SET | B_GET)
#define FROM_B_AND_C (A_SET | B_GET | C_GET)
#define JUMP_ON_B_AND_C (A_TO | B_GET | C_GET)

/* X(name, steps, operands). Kept in this order: those that set a from b (and c) up to LDX; pairs that are each other's
   opposite from JF on (number ^ 1); BT .. LOOP with their _16 right after.
     FN      a = Math's function c (W_*) of b
     MADD    a += b * c, rounded twice as written
     STX     b[c] = a
     RESET   list number a gets its first numbers again; b: its steps
     CALL    a: the function's first operation, b: its steps, c: where the way back is kept
     SKIP    over a function's own operations; JMP once the program is made
     LOOP    b++, back while b < c */
#define PLAIN_OPERATIONS(X) \
    X(END, 1, 0) \
    X(MOV, 1, FROM_B) \
    X(ADD, 1, FROM_B_AND_C) \
    X(SUB, 1, FROM_B_AND_C) \
    X(MUL, 1, FROM_B_AND_C) \
    X(DIV, 1, FROM_B_AND_C) \
    X(MOD, 3, FROM_B_AND_C) \
    X(POW, 8, FROM_B_AND_C) \
    X(NEG, 1, FROM_B) \
    X(NOT, 1, FROM_B) \
    X(LT, 1, FROM_B_AND_C) \
    X(LE, 1, FROM_B_AND_C) \
    X(EQ, 1, FROM_B_AND_C) \
    X(NE, 1, FROM_B_AND_C) \
    X(ABS, 1, FROM_B) \
    X(MIN, 1, FROM_B_AND_C) \
    X(MAX, 1, FROM_B_AND_C) \
    X(FLOOR, 1, FROM_B) \
    X(CEIL, 1, FROM_B) \
    X(ROUND, 1, FROM_B) \
    X(TRUNC, 1, FROM_B) \
    X(SQRT, 2, FROM_B) \
    X(SIGN, 1, FROM_B) \
    X(SIN, 4, FROM_B) \
    X(COS, 4, FROM_B) \
    X(FN, 5, FROM_B) \
    X(ATAN2, 6, FROM_B_AND_C) \
    X(RAND, 1, A_SET) \
    X(AND, 2, FROM_B_AND_C) \
    X(OR, 2, FROM_B_AND_C) \
    X(XOR, 2, FROM_B_AND_C) \
    X(SHL, 2, FROM_B_AND_C) \
    X(SHR, 2, FROM_B_AND_C) \
    X(USHR, 2, FROM_B_AND_C) \
    X(IMUL, 2, FROM_B_AND_C) \
    X(LEN, 1, FROM_B) \
    X(LDX, 2, FROM_B_AND_C) \
    X(MADD, 2, A_SET | A_GET | B_GET | C_GET) \
    X(STX, 2, A_GET | B_GET | C_GET) \
    X(RESET, 2, 0) \
    X(CALL, 2, C_GET) \
    X(RET, 1, B_GET) \
    X(JMP, 1, A_TO) \
    X(SKIP, 1, A_TO) \
    X(JF, 1, A_TO | B_GET) \
    X(JT, 1, A_TO | B_GET) \
    X(JLT, 1, JUMP_ON_B_AND_C) \
    X(JNLT, 1, JUMP_ON_B_AND_C) \
    X(JLE, 1, JUMP_ON_B_AND_C) \
    X(JNLE, 1, JUMP_ON_B_AND_C) \
    X(JEQ, 1, JUMP_ON_B_AND_C) \
    X(JNE, 1, JUMP_ON_B_AND_C) \
    X(BACK, 1, TURN | A_TO) \
    X(BACK_16, 1, TURN | A_TO) \
    X(BT, 1, TURN | A_TO | B_GET) \
    X(BT_16, 1, TURN | A_TO | B_GET) \
    X(BLT, 1, TURN | JUMP_ON_B_AND_C) \
    X(BLT_16, 1, TURN | JUMP_ON_B_AND_C) \
    X(BLE, 1, TURN | JUMP_ON_B_AND_C) \
    X(BLE_16, 1, TURN | JUMP_ON_B_AND_C) \
    X(LOOP, 1, TURN | JUMP_ON_B_AND_C) \
    X(LOOP_16, 1, TURN | JUMP_ON_B_AND_C)
#define SC_ENUM(name, steps, operands) PLAIN_##name,
enum { PLAIN_OPERATIONS(SC_ENUM) PLAIN_COUNT };
#undef SC_ENUM
#define PLAIN_LEVEL_2 63 /* a level 2 program's first one: its interpreter takes over */
_Static_assert(PLAIN_COUNT < PLAIN_LEVEL_2, "script_run.c's table");
_Static_assert(PLAIN_JF % 2 == 0 && PLAIN_BACK % 2 == 0, "the pairs: number ^ 1");

/* ==== LEVEL 2 ==== */
/* An operand's two lowest bits. */
#define FRAME 0u    /* the function's own: r0 itself, r1 `this`, r2 .. what it was given, its variables, the rest */
#define GLOBAL 1u   /* the files' variables, in the instance */
#define CONSTANT 2u /* in the program */
#define HOST 3u     /* what the engine gives: v[] */

/* A value's higher word. From TAG_HEAP up the lower one is a block in the instance's memory.
     ATOM      a text of the program
     NATIVE    a function built in: W_*
     FUNCTION  one of the program's that needs nothing from around it; CLOSURE: one that does
     HOST      audio, clock, note
     SOUND     samples, points
     NONE      no value there
     BOX       a variable that inner functions see
     BLOCK     the inside of another one
     BOUND     f.bind(x), and the two functions a new Promise hands out */
enum {
    TAG_LOW = 0xffffffe0u,
    TAG_UNDEFINED = TAG_LOW,
    TAG_NULL,
    TAG_BOOLEAN,
    TAG_ATOM,
    TAG_NATIVE,
    TAG_FUNCTION,
    TAG_HOST,
    TAG_SOUND,
    TAG_NONE,
    TAG_HEAP = 0xfffffff0u,
    TAG_TEXT = TAG_HEAP,
    TAG_LIST,
    TAG_OBJECT,
    TAG_CLOSURE,
    TAG_MAP,
    TAG_SET,
    TAG_PROMISE,
    TAG_BOX,
    TAG_BLOCK,
    TAG_BOUND,
    TAG_ACCESSOR
};
#define ATOM 0x80000000u /* with an atom's number, in the lower word: no place in memory has this bit */

/* The interpreter counts in quarters of a step: 7 instructions, 8 or 9 at most. An operation weighs what it takes, its
   way to the next one included; what it does over a length it takes as it goes (take_quarters()). */
#define QUARTERS 4
#define TO_STEPS(quarters) (((quarters) + 3u) / 4u)

/* X(name, weight). What those take that the interpreter's loop does by itself. For the others, and for every other way
   of the same operation, run_operation() takes 16 more.
   Values:
     MOV a = b              STO any place a = b          LDK a = constant b | c << 16
     GETG, SETG  the files' variable b | c << 16, past what 16 bits of a place can say
     BOX a = a new box holding b                         GETB a = what box b holds         SETB box a holds b
     GETU a = the b-th box this function sees            SETU the a-th holds b
     ADD .. a = b + c       NUM a = +b                   LQ, LN  == and !=
     FN a = Math's function c (W_*) of b
   Fields and lists:
     GET a = b.c            SET a.b = c                  GETX a = b[c]                      SETX a[b] = c
     GETM a = b.c and a + 1 = b                          DEL delete b[c]                    HAS b in c
     INST b instanceof c    TYPE typeof b                ARR, OBJ  a = [], {} with room for c
     ADDA a.push(b)         ADDL .. all of b             ADDO b's fields into a
     PUT a gets field b = c, its weight-th
     LIST a = b as a list   REST a = b from the c-th on  ARGS a = what this function was given from the b-th on
   Functions and classes:
     CALL a(a + 2 ..), a + 1 is `this`, b values         CALLV, NEWV  .. they are in the list a + 2
     RET b                  RETA of an async function    AWAIT a = await b; c bytes of this frame are in use
     FUNC a = function b, which is c operations long     CLASS a, its parent in a + 1, which becomes its prototype
     DEF a method (weight: DEF_*) of a, named b, c       SUPER a = super.b                  SETSUP super.a = b
     PARENT a = super       INIT the fields' first values
   Loops, text, errors:
     ITER a, a + 1 walk through b                        NEXT b = the next one of walk c; a: the jump at its end
     KEYS for (.. in ..)    CAT a = b .. c of them as text
     THROW b                ENDF throw c if b is 1: a `finally` ends
     JDEF, JUNDEF b is not undefined, is                 JNIL, JNNIL  b is undefined or null, is not
     TURN a loop's way back, which weighs b */
#define FULL_OPERATIONS(X) \
    X(END, 1) \
    X(MOV, 2) X(STO, 3) X(LDK, 3) X(GETG, 3) X(SETG, 3) X(BOX, 1) X(GETB, 2) X(SETB, 3) X(GETU, 2) X(SETU, 3) \
    X(ADD, 4) X(SUB, 4) X(MUL, 4) X(DIV, 4) X(MOD, 12) X(POW, 32) X(MIN, 4) X(MAX, 4) X(NEG, 4) X(NUM, 4) X(NOT, 4) \
    X(AND, 20) X(OR, 20) X(XOR, 20) X(SHL, 20) X(SHR, 20) X(USHR, 20) X(IMUL, 20) \
    X(LT, 4) X(LE, 4) X(EQ, 4) X(NE, 4) X(LQ, 8) X(LN, 8) \
    X(FN, 14) X(ATAN2, 20) X(HYPOT, 18) X(RAND, 3) \
    X(GET, 6) X(SET, 6) X(GETX, 6) X(SETX, 6) X(GETM, 4) X(DEL, 14) X(HAS, 14) X(INST, 8) X(TYPE, 1) \
    X(CALL, 14) X(CALLV, 36) X(NEW, 28) X(NEWV, 36) X(RET, 8) X(RETA, 14) X(AWAIT, 48) \
    X(ARR, 6) X(OBJ, 12) X(ADDA, 1) X(ADDL, 18) X(ADDO, 14) X(PUT, 16) X(LIST, 1) X(REST, 8) X(ARGS, 14) \
    X(FUNC, 4) X(CLASS, 56) X(DEF, 20) X(SUPER, 1) X(SETSUP, 10) X(PARENT, 1) X(INIT, 1) \
    X(ITER, 1) X(NEXT, 12) X(KEYS, 24) X(CAT, 8) X(THROW, 4) X(ENDF, 1) \
    X(JMP, 1) X(JF, 4) X(JT, 4) X(JLT, 4) X(JNLT, 4) X(JLE, 4) X(JNLE, 4) X(JEQ, 4) X(JNE, 4) \
    X(JDEF, 3) X(JUNDEF, 3) X(JNIL, 3) X(JNNIL, 3) X(TURN, 3)
#define SC_ENUM(name, weight) FULL_##name,
enum { FULL_OPERATIONS(SC_ENUM) FULL_COUNT };
#undef SC_ENUM
_Static_assert(FULL_JF % 2 == 0 && FULL_LT % 2 == FULL_EQ % 2, "pairs that are each other's opposite: number ^ 1");
enum { DEF_GET = 1, DEF_SET = 2, DEF_HIDDEN = 4 };

/* A function of the program. */
struct function_record {
    uint32_t start;                        /* its first operation */
    uint32_t captures;                     /* where the list of the boxes it needs from around it is; */
    uint16_t place_count, parameter_count; /* its places, r0 on; how many of them it is given */
    uint16_t quarters;                     /* its operations' weights, each once */
    uint16_t name;                         /* atom */
    uint16_t flags;                        /* FUNCTION_* */
    uint8_t capture_count, file;
};
enum {
    FUNCTION_ASYNC = 1,
    FUNCTION_CLASS = 2,
    FUNCTION_DERIVED = 4,
    FUNCTION_ARROW = 8,
    FUNCTION_METHOD = 16,
    FUNCTION_WANTS_LIST = 32,  /* it asks for all it is given, as a list */
    FUNCTION_DECLARED = 64,    /* the reader's own: `function f` as a line */
    FUNCTION_LOOSE = 128,      /* the reader's own: it may have no body */
    FUNCTION_NEEDS_HOME = 256, /* it says super.x: it has to know whose it is */
    FUNCTION_HAS_FIELDS = 512  /* the script writes f.x: it needs an object to have some */
};
#define PASSED_ON 0x8000u /* one of `captures`: this function's own n-th, not a place of the frame around */

/* An error in [from, to) goes on at `at`, itself in that place. */
struct try_record {
    uint32_t from, to, at;
    uint16_t place, function;
};

/* A text of the program; next: another one with the same head. */
struct atom_record {
    uint32_t at;
    uint16_t length, next;
};

/* ==== WHERE A PROGRAM'S PARTS ARE, one after the other ==== */
#define OPERATIONS_OF(program) ((struct operation *)(void *)(program)->code)
/* Two words each. */
#define CONSTANTS_OF(program) ((uint32_t *)(void *)(OPERATIONS_OF(program) + (program)->operation_count))
#define AFTER_CONSTANTS(program) ((void *)(CONSTANTS_OF(program) + 2u * (program)->constant_count))

/* Level 1. The table of lines: two bytes an entry, so many operations on, so many lines on. LINE_FILE instead of the
   first: file number .., its line 0. The files' names: a zero after each. */
#define LINE_FILE 255u
#define ARRAYS_OF(program) ((struct array_record *)AFTER_CONSTANTS(program))
/* Two words each. */
#define INITIAL_NUMBERS_OF(program) ((uint32_t *)(void *)(ARRAYS_OF(program) + (program)->record_count))
#define PLAIN_LINES_OF(program) ((uint8_t *)(INITIAL_NUMBERS_OF(program) + 2u * (program)->initial_count))
#define PLAIN_FILE_NAMES_OF(program) ((char *)(PLAIN_LINES_OF(program) + (program)->line_bytes))

/* Level 2. The atoms are number W_COUNT on, then `own_words` of the reader's own words written in the script (at:
   ATOM_OWN | the word). */
#define FUNCTIONS_OF(program) ((struct function_record *)AFTER_CONSTANTS(program))
#define ATOMS_OF(program) ((struct atom_record *)(void *)(FUNCTIONS_OF(program) + (program)->function_count))
#define ATOM_OWN 0x80000000u
/* Every name written in it, by the head of its letters: which atom_record; NO_ATOM: none. */
#define ATOM_HEADS_OF(program) ((uint16_t *)(void *)(ATOMS_OF(program) + (program)->atom_count + (program)->own_words))
#define ATOM_HEADS 64u
#define NO_ATOM 0xffffu
/* script_library.h's functions, by word; 0xffff: not there. */
#define LIBRARY_OF(program) (ATOM_HEADS_OF(program) + ATOM_HEADS)
#define LIBRARY_COUNT 27u
#define LIBRARY_PLACES ((LIBRARY_COUNT + 1u) & ~1u)
#define TRIES_OF(program) ((struct try_record *)(void *)(LIBRARY_OF(program) + LIBRARY_PLACES))
#define LINES_OF(program) ((uint8_t *)(TRIES_OF(program) + (program)->record_count))
#define LETTERS_OF(program) ((char *)(LINES_OF(program) + (program)->line_bytes))
#define FILE_NAMES_OF(program) (LETTERS_OF(program) + (program)->item_count)

/* script_files.c: how many letters there are before the zero. */
uint32_t text_length(const char *text);

struct text {
    const char *letters;
    uint32_t length;
};

/* script_numbers.c: the number these letters are, or NaN. is_whole_text: with nothing after it, and 0x, 0b, 0o. */
double parse_number(struct text text, int is_whole_text);

#define HEAD_LETTERS 32u /* the first letters are enough to tell texts apart, and a long text costs no more */

/* Which list of names these letters are in: the reader makes them, level 2 looks in them. */
static inline uint32_t text_head(const char *letters, uint32_t length)
{
    const uint32_t count = length < HEAD_LETTERS ? length : HEAD_LETTERS;
    uint32_t sum = length;
    for (uint32_t i = 0; i < count; i++)
        sum = sum * 31u + (uint8_t)letters[i];
    return (sum ^ sum >> 7) & (ATOM_HEADS - 1u);
}

#endif
