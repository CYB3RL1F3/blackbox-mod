/*
 * What the files of SCRIPT's reader share. Nobody else includes this: script.h is for the others.
 *
 * THE ROOM, from its start to its end while a script is read:
 *     the program ->   free   the words | what the first pass found | <- the names | struct reader | its stack
 * The text is never held. It goes through a window of SC_PIECE bytes and stays as WORDS of one to three bytes (TK_*). A
 * name, a text or a number is kept once (struct name) and is a number from there on.
 *
 * WHO DOES WHAT
 *   script_files.c   the files, the room, the errors; it leads the others
 *   script_words.c   text -> words
 *   script_writer.h  the whole language, in two passes (script_types.c, _names.c, _output.c, _values.c, _operators.c,
 *                    _functions.c, _classes.c, _statements.c, _declarations.c, _modules.c, _link.c). The first writes
 *                    nothing: it tells the faults of the grammar, takes TypeScript's types out of the words and notes
 *                    what each function's variables are. The second writes level 2
 *   script_plain.h   between the two: level 1 (script_plain_*.c). It knows less of the language, and gives up at the
 *                    first word it does not know
 */
#ifndef SCRIPT_READER_H
#define SCRIPT_READER_H
#include "scripts/script_known_words.h"
#include "scripts/script_op.h"

/* ---- the words as bytes ---- */
/* PAD: nothing. LINE: a line more. LINES: 16 bits of lines more. END: the file's end. SMALL: a number 0 .. 255. Then
   16 bits of a name's number: a number, a text, a name, the three pieces of a template. Then the signs, in
   script_words.c's order, and the marked brackets. 0x80 and up: a name again, its number in 15 bits. */
enum {
    TK_PAD,
    TK_LINE,
    TK_LINES,
    TK_END,
    TK_SMALL,
    TK_NUM,
    TK_TEXT,
    TK_NAME,
    TK_HEAD,
    TK_MID,
    TK_TAIL,
    TK_SIGN = 0x10
};

#define SIGN_COUNT 57u
#define TK_ARROW (TK_SIGN + 11u)
#define TK_ROUND (TK_SIGN + 33u)
#define TK_BRACKET (TK_SIGN + 35u)
#define TK_BRACKET_END (TK_SIGN + 36u)
#define TK_BRACE (TK_SIGN + 37u)
#define TK_COLON (TK_SIGN + 41u)
#define TK_POINT (TK_SIGN + 42u)
#define TK_STAR (TK_SIGN + 46u)
#define TK_PARAMS (TK_SIGN + SIGN_COUNT)
#define TK_KNOWN_NAME 0x80u

/* .. and as next_word() gives them, reader->word.kind. A sign is its characters, the first one lowest. PARAMS: the (
   of an arrow function's parameters. LIST_PATTERN, OBJECT_PATTERN: the [ and { of names to be filled, as in [a, b] =
   c. The first pass finds these three and marks them. */
enum { T_END, T_NUM, T_NAME, T_TEXT, T_HEAD, T_MID, T_TAIL, T_PARAMS, T_LIST_PATTERN, T_OBJECT_PATTERN };

#define SIGN2(a, b) ((uint32_t)(a) | (uint32_t)(b) << 8)
#define SIGN3(a, b, c) (SIGN2(a, b) | (uint32_t)(c) << 16)
#define SIGN_ARROW SIGN2('=', '>')
#define SIGN_DOTS SIGN3('.', '.', '.')
#define SIGN_MAYBE SIGN2('?', '.')
#define SIGN_INCREMENT SIGN2('+', '+')
#define SIGN_DECREMENT SIGN2('-', '-')
#define SIGN_LOOSE 0x200000u /* with SIGN2('=', '=') and SIGN2('!', '='): == and !=. Without: === and !== */

/* A name, a text or (length IS_NUMBER) a number: kept once, for good, below the last one. */
struct name {
    uint16_t next; /* another one whose letters give the same head */
    uint16_t length, id;
    uint16_t atom, constant; /* level 2: its number in the program, its own among the constants; + 1. Before: together,
                                where it was read last */
    uint8_t seen, hint;      /* SEEN_*; the field of that name was this one of its object */
    uint32_t meaning;        /* what it stands for just now, each pass's own business; 0: nothing */
    char letters[];          /* a zero after them */
};

enum { SEEN_IN_TEXT = 1, SEEN_AS_TYPE = 2 };

#define IS_NUMBER 0xffffu
#define NAME_OF(text) ((struct name *)(void *)((char *)(uintptr_t)(text) - __builtin_offsetof(struct name, letters)))

/* The word the reader is at. */
struct word {
    uint32_t kind;                           /* T_*, or a sign's characters */
    uint32_t length;                         /* a name's or a text's letters */
    uint16_t known;                          /* a word of the list: W_*; 0: not one */
    uint8_t new_line;                        /* it starts a line */
    uint16_t next_line, line, previous_line; /* the line at `next`; the word's; the one's before */
    const char *text;                        /* a name's or a text's letters: one pointer a name */
    const uint8_t *start, *next;             /* where it starts; the next one */
    double number;
};

/* A word to come back to. */
struct bookmark {
    const uint8_t *start;
    uint16_t line, new_line;
};

struct declaration;
struct symbol;

/* A name a file gives to others: `public_name`, for its own `name` or another file's. */
struct exported {
    struct exported *next, *source;
    struct declaration *declaration;
    struct symbol *symbol;                   /* level 1: what it is */
    uint16_t public_name, name, line, place; /* place: level 2's */
    uint8_t is_type;                         /* nothing that is there while it runs */
};

/* "./shapes" in an import, and which file that is. */
struct import {
    const char *path;
    uint16_t line;
    uint8_t length, file;
};

struct file {
    char path[SC_PATH];
    const uint8_t *words;
    uint32_t word_bytes;
    struct exported *exports;
    uint8_t first_import, import_count, ordered;
};

#define ENGINE_GIVES 3u /* the function's parameters: audio, clock, note */
#define IMPORT_MAX 128u
#define NAME_HEADS 1024u
#define NAME_CHUNKS 256u
#define NAMES_A_CHUNK 256u
#define TEMPLATE_MAX 16u

/* The table of lines (script_op.h, LINE_FILE) while it is written. */
struct line_table {
    uint8_t *bytes;
    uint32_t length, room, operation; /* operation: the last one with an entry */
    uint16_t line;
    uint8_t file;
};

#define NO_FILE 0xffu

struct level1; /* script_plain.h's */
struct level2; /* script_writer.h's */

struct reader {
    uint8_t failed, first_pass;
    uint8_t is_trying;  /* words are read to find out what they are: not to be changed */
    uint8_t in_library; /* script_library.h's text is being read */
    uint8_t file_ended, template_depth;
    struct word word;
    struct level1 *level1;
    struct level2 *level2;
    char *low, *high; /* the free part of the room: words and operations up from low, names and tables down from high */
    char *floor;      /* .. not below this one; 0: not below low */
    char *room;       /* the room's start: where the program goes */
    int32_t patience; /* until the next card->work */
    const struct sc_card *card;
    void *task_stack;      /* the caller's */
    const char *stack_end; /* the reader's own stack may not go below this */
    struct sc_err *error;
    uint32_t file, file_count; /* the one being read; how many */
    uint32_t library_count;    /* 1: script_library.h's words are file number file_count */
    uint32_t import_count, name_count;
    uint32_t function_count; /* as many as the first pass found, or more */
    uint32_t open_braces, line_count, letter_count;
    uint16_t points, uses;
    uint16_t imports_seen;                  /* .. of this file, on the way through it */
    const struct exported *main_export;     /* what the script exports as its default */
    const char *letter, *letters_end;       /* the window: the next letter, the end of what is in it */
    uint8_t file_order[SC_FILES + 1u];      /* the files, each after those it imports */
    uint16_t template_braces[TEMPLATE_MAX]; /* the braces open at each ${ */
    struct name **name_chunks[NAME_CHUNKS]; /* the names, NAMES_A_CHUNK by NAMES_A_CHUNK */
    uint32_t signs[SIGN_COUNT];             /* the signs' characters */
    uint16_t name_heads[NAME_HEADS];
    struct file files[SC_FILES + 2u];
    struct import imports[IMPORT_MAX];
    char window[SC_PIECE + 8u];
};

/* The reader's state is in one register from sc_compile's first line to its last, for these files: 2 KB less code
   than handing it to each function. Other code keeps r7 as it found it, the card's functions too: that is in the
   ARM's calling rules. */
#ifdef __arm__
register struct reader *reader __asm__("r7");
#else
extern struct reader *reader;
#endif

/* ---- script_words.c ---- */
void next_word(void);
void return_to(const struct bookmark *mark);
void expect(uint32_t kind);
int skip_brackets(void);
unsigned byte_after(void);
int cut_word(void);
void list_signs(void);
int is_one_of(unsigned letter, const char *set);

/* ---- script_files.c ---- */
/* The script is refused: `text` is the word at fault. refuse_here: it is the one the reader is at; refuse_id: it is a
   name read before. */
void refuse(unsigned code, const char *text, uint32_t length);
void refuse_here(unsigned code);
void refuse_id(unsigned code, uint32_t id);

/* .. by these words, a constant text. */
INLINE void refuse_words(unsigned code, const char *words)
{
    refuse(code, words, (uint32_t)__builtin_strlen(words));
}

/* .. it was only an attempt. */
void forget_error(void);
/* So many instructions of work done, about: lets the other tasks in. */
void let_others_work(uint32_t work);

/* .. in a loop, i its number, `each` the instructions of one turn: asked every 256th time. */
INLINE void work_in_loop(uint32_t i, uint32_t each)
{
    if (!(i & 255u))
        let_others_work(256u * each);
}

/* .. over the letters of one text, most of them short: asked every 1,024th letter. */
INLINE void work_in_text(uint32_t i, uint32_t each)
{
    if ((i & 1023u) == 1023u)
        let_others_work(1024u * each);
}

/* The one check of the room, whatever is about to be written in it. */
int refuse_room(void);
#define ROOM_KEPT 64u /* .. a word or an operation may be this long: nobody asks twice for one */

/* Are there `bytes` between what grows up to `from` and what comes down to `to`? 0: no, and the script is refused. */
static inline int is_free(const void *from, const void *to, uint32_t bytes)
{
    const uintptr_t start = (uintptr_t)from, end = (uintptr_t)to;
    const int is_enough = end >= start + ROOM_KEPT && end - start - ROOM_KEPT >= bytes;
    return is_enough || refuse_room();
}

/* Bytes of the room, down from high, on a whole 8, all 0; 0: there are none left. */
void *take_room(uint32_t bytes);
#define TAKEN_FOR(type) (((uint32_t)sizeof(type) + 7u) & ~7u) /* .. what one of these takes, taken alone */
/* A name's number, new or not. */
uint32_t intern_name(const char *text, uint32_t length);
uint32_t intern_number(uint32_t low, uint32_t high);
double number_of(const struct name *name);
void refill_window(void);
void start_file(uint32_t file);
void cut_library(const char *text, uint32_t length);
const char *file_name(const char *path);

/* ---- of the others, for both levels ---- */
/* script_types.c */
/* Is there space for one more function call inside the others? 0: no, and the script is refused. */
int has_stack(void);
/* One level more of brackets or blocks; 0: too many, and the script is refused. */
int enter_level(void);
void leave_level(void);
/* script_functions.c: is a function's text next? */
int is_function_here(void);

/* script_statements.c: over the ; or what stands for it. */
void end_statement(void);
/* script_modules.c */
void forget_names(void);
/* The file of the next `from "./x"` of this file: they were listed in the same order. */
uint32_t next_imported_file(void);
/* Up to the ; of an import or an export, over it; over { a, b } from "./x" and * from "./x". */
void skip_import(void);
void skip_export_list(void);
/* export default lfo; a name and nothing else. */
int is_name_alone(void);
/* script_link.c: `bytes` more of the program, up to reader->floor, 0 where nothing is written; 0: it does not fit. */
void *add_part(uint32_t bytes);
void copy_part(const void *from, uint32_t bytes);
/* The last part: the files' names; then the program's size and magic. */
void finish_program(struct sc_prog *program);
/* script_output.c: from this operation on, that line of that file. */
void note_line(struct line_table *table, uint32_t operation, unsigned file, unsigned line);

/* ---- the passes ---- */
/* The first pass, script_modules.c. */
void first_reading(void);
/* Level 1, script_plain_files.c: the program at reader->room -> 1: it is made; 0: the script needs level 2. */
int level_1(void);
/* The second pass, script_modules.c: the program at reader->room. */
void level_2(void);

/* How deep the stack is. */
static inline const char *stack_now(void)
{
#ifdef __arm__
    const char *stack;
    __asm__("mov %0, sp" : "=r"(stack));
    return stack;
#else
    return __builtin_frame_address(0);
#endif
}

/* A name's record, by its number. */
static inline struct name *name_record(uint32_t id)
{
    return reader->name_chunks[id / NAMES_A_CHUNK][id % NAMES_A_CHUNK];
}

/* The letters of a word of the list, W_*. */
static inline const char *word_text(unsigned known)
{
    return name_record(known)->letters;
}

/* The word the reader is at, to come back to. */
static inline struct bookmark bookmark_here(void)
{
    return (struct bookmark){reader->word.start, reader->word.line, reader->word.new_line};
}

/* Over the word, if it is this one. */
static inline int accept(uint32_t kind)
{
    if (reader->word.kind != kind)
        return 0;
    next_word();
    return 1;
}

/* Over the word, if it is this one of the list. */
static inline int accept_word(unsigned known)
{
    if (reader->word.known != known)
        return 0;
    next_word();
    return 1;
}

/* The sizes audio.points() has. */
static inline int is_points_size(double size)
{
    return size == 8.0 || size == 16.0 || size == 32.0;
}

/* Is this word's first byte a name's? */
static inline int is_name_token(unsigned token)
{
    return token >= TK_KNOWN_NAME || token == TK_NAME;
}

/* +1, -1 or 0: what a sign does to how deep in brackets we are. */
static inline int nesting(uint32_t kind)
{
    if (kind == '(' || kind == '[' || kind == '{' || (kind >= T_PARAMS && kind <= T_OBJECT_PATTERN))
        return 1;
    return kind == ')' || kind == ']' || kind == '}' ? -1 : 0;
}

/* The words' bytes a token takes, its first one being `token`. */
static inline unsigned token_size(unsigned token)
{
    if (token >= TK_KNOWN_NAME || token == TK_SMALL)
        return 2u;
    return token == TK_LINES || (token >= TK_NUM && token < TK_SIGN) ? 3u : 1u;
}

#endif
