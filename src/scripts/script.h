/*
 * SCRIPT (2.13): a modulation source written in TypeScript or JavaScript, a file in \Scripts on the card. This header
 * is all the other parts see of the language: the reader makes a program of the files, the interpreters run it. Bank 2,
 * leaf code: none of it calls stock, bank 1 or the card; none asks for memory or keeps any (every byte used is the
 * caller's); without BBEXTRA.BIN nothing here exists.
 *
 *     export default (audio, clock) => Math.sin(clock.beats * 2 * Math.PI);
 *
 * PROGRAM AND INSTANCE. A program (struct sc_prog) is what the files say: read-only once made, one a script, shared by
 * all that play it. An instance (struct sc_inst) is what one player of it owns: its variables, its arrays, its random
 * numbers. A script on four pads that keeps a value between calls is one program and four instances.
 *  - A program is program->size bytes, known when it is made; an instance of it program->inst bytes. Both are whole 8s
 *    and must start on one.
 *  - A program holds no address: it may be copied or moved while no instance of it is in use. An instance that has been
 *    fed sound (sc_feed) holds that sound's, and at level 2 its program's: from sc_init on neither may be moved
 *    (sc_call then says SC_E_DAMAGED); made anew elsewhere, yes.
 *
 * TWO LEVELS, program->level. The reader picks; the calls below are the same.
 *   1   numbers, arrays of fixed length, functions called by their name: every variable has a fixed place, nothing is
 *       looked for while it runs, no memory is taken. A small LFO: a program of 200 B, an instance of 250; a long one
 *       1.7 KB and 1 KB; 0.3 to 9 thousand cycles a call.
 *   2   the whole language: functions as values, objects, classes, text, try, async .. An instance has memory of its
 *       own for them, two halves of SC_HEAP bytes, all of it inside program->inst (about 40 KB): nothing is ever asked
 *       for while it plays. When a half is full, what is still in use moves to the other: 36,000 instructions if the
 *       half is full of it, almost none for a script that keeps little; counted in the steps. A step costs up to twice
 *       what it does at level 1, a line of script two to five times as many of them.
 *
 * WHO MAY CALL WHAT
 *   sc_compile   the disk task only. It runs on a stack inside `room`, card's functions on the task's own
 *   sc_init      any task but the audio's: it runs the files' own lines, up to SC_INIT_STEPS
 *   sc_call      the audio task (once a block), or another one (a curve made ahead): SC_CALL_STACK bytes of stack.
 *                Never two tasks at once on the SAME instance; on the same program, yes
 *   sc_where, sc_error_text   any task
 *
 * RAM is noise at power-on: every byte of a program or an instance that is read has been written by these calls first.
 */
#ifndef SCRIPT_H
#define SCRIPT_H
#include <stdint.h>

/* ---- the limits ---- */
#define SC_FILES 32u         /* files a script, itself and all it imports */
#define SC_TEXT_MAX 0x7d000u /* bytes, all of them together: 500 KB (512,000). One may be as long */
#define SC_PATH 128u         /* a path's bytes, its zero too */
#define SC_DEEP 64u          /* brackets and blocks inside each other */
#define SC_HEAP 0x4000u      /* level 2: half an instance's own memory */
#define SC_DEPTH 64u         /* .. functions waiting for each other */
#define SC_CALL_STACK 1536u  /* bytes of the caller's stack, at the very worst (level 2; level 1 takes under 200) */

/* A STEP is what the interpreters count: 12 to 30 instructions, 37 at the very most. 1 an operation, more for the dear
   ones; what goes through a text or a list takes more of them as it goes on, and stops in the middle when there are
   none left. At level 1 a loop counts its whole body each turn, a call the whole function: never less than what ran. So
   the steps bound the TIME of a call, whatever a script does. */
#define SC_CALL_STEPS 4000           /* the most for one call */
#define SC_CALL_INSTRUCTIONS 150000u /* .. and what they can come to, the cleaning of its memory included */
#define SC_INIT_STEPS 1000000        /* for the files' own lines, once: 0.1 s at the worst, card->work called in it */
#define SC_LIGHT 40u         /* at most this many: cheap enough for every block */

/* ---- what the function is given: the engine writes it into the instance before a call, inst->v[SC_BEATS] = .. ----
   A row: whose it is, its name, its place, what reading it means (SC_U_*). samples and points are arrays: sc_feed
   gives them. `note` is three rows less with SC_NOTE 0 (2.13): a script that asks for it is refused, by name. */
#ifndef SC_NOTE
#define SC_NOTE 0
#endif
#if SC_NOTE
#define SC_HOST_NOTE(X) \
    X(NOTE, number, SC_NUMBER, SC_U_NOTE)     /* 0 .. 127 */ \
    X(NOTE, velocity, SC_VELOCITY, SC_U_NOTE) /* 0 .. 1 */ \
    X(NOTE, gate, SC_GATE, SC_U_NOTE)         /* 1 while it is held */ \
    X(NOTE, age, SC_AGE, SC_U_NOTE)           /* seconds since it began */
#else
#define SC_HOST_NOTE(X)
#endif
#define SC_HOST(X) \
    X(CLOCK, playing, SC_PLAYING, SC_U_PLAYING) /* 1 or 0 */ \
    X(CLOCK, tempo, SC_TEMPO, SC_U_TEMPO)       /* BPM */ \
    X(CLOCK, beats, SC_BEATS, SC_U_BEATS)       /* the place, with its fraction; below 0 in a lead-in */ \
    X(CLOCK, bars, SC_BARS, SC_U_BEATS)         /* .. / 4 */ \
    X(CLOCK, steps, SC_STEPS, SC_U_BEATS)       /* .. x 4 */ \
    X(CLOCK, block, SC_BLOCK, SC_U_TEMPO)       /* a block's length in beats */ \
    X(CLOCK, seconds, SC_SECONDS, SC_U_TEMPO)   /* since Play */ \
    X(CLOCK, rate, SC_RATE, 0u)                 /* 48000: sc_init writes it, nobody else needs to */ \
    X(AUDIO, level, SC_LEVEL, SC_U_LEVEL)       /* RMS, 0 .. 1 */ \
    X(AUDIO, peak, SC_PEAK, SC_U_PEAK) \
    X(AUDIO, samples, SC_SAMPLES, SC_U_SAMPLES) /* samples(): the block, one channel */ \
    X(AUDIO, points, SC_POINTS, SC_U_POINTS)    /* points(8, 16 or 32), one size a script: program->points */ \
    SC_HOST_NOTE(X)

enum { /* their places in v[]: the same whatever SC_NOTE is */
    SC_PLAYING,
    SC_TEMPO,
    SC_BEATS,
    SC_BARS,
    SC_STEPS,
    SC_BLOCK,
    SC_SECONDS,
    SC_RATE,
    SC_LEVEL,
    SC_PEAK,
    SC_SAMPLES,
    SC_POINTS,
    SC_NUMBER,
    SC_VELOCITY,
    SC_GATE,
    SC_AGE,
    SC_NOW, /* seconds since anything (power-on), always going forward, Play or not: level 2's timers */
    SC_HOSTS
};

/* What the script reaches (program->uses): what is not in it need not be worked out. At level 1 what the function
   reaches, through every function it can call. At level 2 every one of these names it writes anywhere, and
   SC_U_STATE: a name put together while it runs (audio["sam" + "ples"]) finds nothing unless it is written somewhere
   too. */
enum {
    SC_U_BEATS = 1,
    SC_U_TEMPO = 2,
    SC_U_PLAYING = 4, /* TEMPO: a curve made ahead is wrong after a tempo change; PLAYING: after Play */
    SC_U_LEVEL = 8,
    SC_U_PEAK = 16,
    SC_U_POINTS = 32,
    SC_U_SAMPLES = 64,
    SC_U_NOTE = 128,   /* an instance a pad: each has its own last note */
    SC_U_STATE = 256,  /* it keeps a value from call to call: every call counts, in their order */
    SC_U_RANDOM = 512, /* Math.random() */
    SC_U_AUDIO = SC_U_LEVEL | SC_U_PEAK | SC_U_POINTS | SC_U_SAMPLES,
    SC_U_LIVE = SC_U_AUDIO | SC_U_NOTE | SC_U_STATE /* any of these: it can not be made ahead */
};

struct sc_prog {
    uint32_t magic;      /* SC_MAGIC once it is whole */
    uint32_t size, inst; /* bytes: the program, one instance of it */
    uint16_t uses;       /* SC_U_* */
    uint16_t most;       /* the most steps a call can count; 0: it has loops, or level 2: only running it tells */
    uint16_t points;     /* the size it asks of audio.points(): 8, 16, 32; 0: none */
    uint8_t level;       /* 1, 2 */
    uint8_t array;       /* level 1: the function returns an array */
    /* the rest is the reader's and the interpreters' */
    uint32_t entry, way_back, result, steps; /* level 1: the function's first operation, its places, its steps */
    uint32_t operation_count, constant_count, variable_count;
    uint32_t item_count;    /* level 1: the lists' numbers; 2: the texts' letters */
    uint32_t record_count;  /* .. lists; `try`s */
    uint32_t initial_count; /* level 1: the lists' first numbers that are written down */
    uint32_t line_bytes, file_count;
    uint32_t atom_count, function_count, own_words; /* level 2 */
    uint32_t main_place;                            /* .. the variable that holds the function */
    uint32_t unused;
    uint32_t code[]; /* then its tables (script_op.h) */
};

#define SC_MAGIC 0x32524353u /* "SCR2" */

struct sc_inst {
    uint32_t random; /* Math.random()'s last one */
    uint32_t used;   /* the steps its last run counted */
    uint32_t at;     /* where that run was stopped (sc_where) */
    uint32_t unused;
    double v[SC_HOSTS]; /* what it is given; its own come after */
};

_Static_assert(sizeof(struct sc_prog) == 88 && sizeof(struct sc_inst) == 16 + 8 * 17, "sizes other parts count on");

/* It is so cheap that every block may run it. */
static inline __attribute__((always_inline)) int sc_light(const struct sc_prog *program)
{
    return program->most && program->most <= SC_LIGHT;
}

/* Its values depend on the clock alone: they can be made ahead. */
static inline __attribute__((always_inline)) int sc_ahead(const struct sc_prog *program)
{
    return !(program->uses & SC_U_LIVE);
}

/* Gives an instance an array: host SC_SAMPLES (128 numbers) or SC_POINTS (program->points of them). `numbers` is
   read while it runs and never written, whatever the script does; doubles, on a whole 8. Not fed: an empty array,
   each place of it no number */
static inline __attribute__((always_inline)) void sc_feed(struct sc_inst *instance, unsigned host,
                                                          const double *numbers, uint32_t count)
{
    uint32_t *const place = (uint32_t *)(void *)&instance->v[host];
    place[0] = count; /* its length; the higher half, how many may be written: none */
    place[1] = (uint32_t)(uintptr_t)numbers - (uint32_t)(uintptr_t)instance->v;
}

/* ---- errors ---- */
/* X(name, what it says); % is the word at fault */
#define SC_ERRORS(X) \
    X(SYNTAX, "unexpected %") \
    X(NAME, "unknown name %") \
    X(LATER, "% is declared further down") \
    X(CONST, "% can't be changed") \
    X(TWICE, "% is there twice") \
    X(NOTSUP, "% can't be used in a script") \
    X(LETTER, "a letter this unit does not have: %") \
    X(NOFUNC, "no export default function") \
    X(DEFAULT, "it takes (audio, clock, note)") \
    X(NOVALUE, "the function returns nothing") \
    X(DEEP, "over 64 levels of brackets") \
    X(LENGTH, "the script is over 500 KB") \
    X(BIG, "the script is too big") \
    X(FIXED, "a fixed number is needed") \
    X(POINTS, "points() takes one of 8, 16, 32") \
    X(CLOCK, "clock has no %") /* CLOCK, AUDIO, NOTE: in this order */ \
    X(AUDIO, "audio has no %") \
    X(NOTE, "note has no %") \
    X(MATH, "Math has no %") \
    X(NOFILE, "no file %") \
    X(FILES, "over 32 files") \
    X(CIRCLE, "% imports this file too") \
    X(EXPORT, "% is not exported") \
    X(ROOM, "not enough memory")      /* the script does not fit in the room given */ \
    X(CARD, "the card can't be read") /* CARD, CANCEL: the caller's own, for its struct sc_card */ \
    X(CANCEL, "stopped") \
    X(LONG, "too long, or an endless loop") /* LONG to DAMAGED: a run's, no `catch` sees them */ \
    X(PLACE, "written outside an array") \
    X(MEMORY, "its memory is full") \
    X(CALLS, "too many calls inside each other") \
    X(RESULT, "it gives %, not a number") \
    X(DAMAGED, "the script is damaged") \
    X(THROWN, "%") /* thrown and not caught: its own words. The next ones: what the script itself can catch */ \
    X(NOTFUNC, "% is not a function") \
    X(NOTHING, "undefined has no %") \
    X(NOTNEW, "% can't be made with new") \
    X(NOTLIST, "% can't be gone through")
#define SC_ENUM(name, text) SC_E_##name,
enum { SC_OK = 0, SC_ERRORS(SC_ENUM) SC_E_N };
#undef SC_ENUM

struct sc_err {
    uint8_t code;
    uint8_t unused;
    uint16_t line; /* 0: none to name */
    char file[36]; /* the file's own name, no folder, cut; "" */
    char name[44]; /* the word at fault, or the words thrown, cut; "" */
};

#define SC_ERR_TEXT 53u /* a line of an error at most, its zero too */
/* "shapes.ts line 12: unknown name spede" -> its length, 52 at most */
int sc_error_text(const struct sc_err *error, char *to);

/* ---- the reader ---- */
/* How it gets at the files: three functions of the caller's. One file is open at a time, read from its start to its
   end in pieces (the script itself first, then what it imports, each once). A path is whole,
   "\Scripts\lfo\shapes.ts": folders worked out, ".ts" then ".js" where the import leaves it open. An answer other
   than SC_OK stops the reader with that error (SC_E_CARD, SC_E_CANCEL).
     open   SC_OK; SC_E_NOFILE: it is not there (the other ending is asked for next)
     read   up to `size` bytes, SC_PIECE at most -> how many, 0 at its end; or minus an error
     work   called at least every 100,000 instructions, between two of the others: let the other tasks in */
struct sc_card {
    void *ctx;
    int (*open)(void *ctx, const char *path);
    int (*read)(void *ctx, char *to, uint32_t size);
    int (*work)(void *ctx);
};

#define SC_PIECE 2048u

/* Reads `path` ("\Scripts\strange-lfo.ts") and what it imports -> SC_OK, or the error, which is in *error as well.
   room: `size` bytes on a whole 8, the reader's for the time of this call; on SC_OK the program is at its start,
   program->size bytes of it, and the rest is free again. How much it takes depends on what is written, not on its
   length alone: SC_ROOM(bytes of text) is an ESTIMATE, enough for most scripts; a text of nothing but classes or
   small functions takes up to 4.3 bytes a letter in place of its 2. What does not fit is refused (SC_E_ROOM) and may
   be read again with more. On an error nothing is there: magic is 0 */
#define SC_ROOM(text) (0x10000u + 2u * (text))
int sc_compile(void *room, uint32_t size, const char *path, const struct sc_card *card, struct sc_err *error);

/* ---- running ---- */
/* A result is SC_OK or one of a run's errors (SC_E_LONG ..). After an error the instance's values are whatever they
   were at that point; it is made anew (sc_init) before it is run again. */
/* program->inst bytes at *instance, noise or not. card: its `work` is called on the way as in sc_compile; 0: none to
   call */
int sc_init(const struct sc_prog *program, struct sc_inst *instance, uint32_t seed, int32_t limit,
            const struct sc_card *card);

/* One call -> *value: the curve's point, 1 = the slot's whole Amount. NaN and infinite are legal (1 / 0, nothing
   returned): the caller keeps the last good one. instance->used: the steps it counted. A function that returns an
   array: its last number.
   Level 2: first the timers that are due and the promises that wait for nothing more, then
   the function. An async one: while its promise is pending the function is not called again and *value is the last
   one; the call in which it resolves gives its value. */
int sc_call(const struct sc_prog *program, struct sc_inst *instance, int32_t limit, float *value);

/* A stopped run's file, line and words. */
void sc_where(const struct sc_prog *program, const struct sc_inst *instance, int result, struct sc_err *error);
#endif
