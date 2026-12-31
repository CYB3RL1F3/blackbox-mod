/*
 * What level 2 takes of a run's budget besides its operations' own weights (2.13, script_op.h, FULL_OPERATIONS), in
 * quarters of a step. They bound the TIME of a call (script.h, SC_CALL_INSTRUCTIONS): each was measured in the unit's
 * code, so that a quarter stands for 7 instructions, 9 at most, whatever a script does (test_script_time.py).
 *   QUARTERS_TO_ ..  once        QUARTERS_A_ ..  for each
 */
#ifndef SCRIPT_COSTS_H
#define SCRIPT_COSTS_H

enum {
    /* operations and calls */
    QUARTERS_TO_DO_SLOWLY = 16,   /* an operation that the interpreter's loop does not do itself */
    QUARTERS_TO_ASK_VALUES = 6,   /* does a function built in want an object of the script's as a number, a text? */
    QUARTERS_TO_FIND_MEMBER = 16, /* a function that belongs to what `this` is */
    QUARTERS_TO_FIND_OWN = 15,    /* .. the script's own valueOf, toString */
    QUARTERS_TO_CALL_MEMBER = 40, /* a `get`, a `set`, one of those two */
    QUARTERS_TO_CALL_OTHER = 16,  /* call, apply, what bind gave: the function behind it */
    QUARTERS_A_GIVEN = 2,         /* value put in its place for a function */
    QUARTERS_A_NUMBER_GIVEN = 8,  /* .. to Math.max */
    QUARTERS_A_TRY = 2,           /* looked at when there is an error */
    QUARTERS_TO_MAKE_ERROR = 600, /* one of the script's own kinds, with its words */
    BYTES_MOVED = 3,              /* in one quarter, by the collector; a value that names one: 1 */

    /* fields and maps */
    QUARTERS_TO_MAKE_KEY = 7,
    QUARTERS_TO_FIND_PAIR = 6,  /* and one and a quarter for each that is looked at */
    QUARTERS_A_TEXT_PAIR = 7,   /* .. whose key has to be read */
    QUARTERS_A_PROTOTYPE = 18,  /* gone through for a field */
    QUARTERS_A_FIELD = 8,       /* read or written, besides looking for it */
    QUARTERS_A_FIELD_COPY = 45, /* { ...it } */
    QUARTERS_A_PAIR_MOVED = 2,  /* because one was taken out */
    QUARTERS_TO_ASK_OWN = 12,   /* hasOwn */
    QUARTERS_TO_MAKE_MAP = 12,
    QUARTERS_A_MAP_ITEM = 60, /* it begins with */
    QUARTERS_A_LINK = 4,      /* of a chain: prototypes, timers, promises, texts */

    /* lists. A value that is only copied: 1 */
    QUARTERS_A_SOUND_ITEM = 4, /* one of the engine's numbers */
    QUARTERS_TO_SET_ITEM = 8,
    QUARTERS_TO_CUT_LIST = 24, /* a part of one as another */
    QUARTERS_TO_MOVE_ITEMS = 8,
    QUARTERS_TO_SPLICE = 16,
    QUARTERS_AN_ITEM_PUSHED = 7,
    QUARTERS_A_CONCAT = 50, /* value that concat() is given */
    QUARTERS_AN_ITEM_SOUGHT = 10,
    QUARTERS_A_TEXT_SOUGHT = 24,
    QUARTERS_AN_ITEM_SORTED = 6, /* each time through them */
    QUARTERS_TO_MAKE_ARRAY = 26,
    QUARTERS_TO_LIST = 16,  /* keys(), values(), entries() */
    QUARTERS_AN_ENTRY = 45, /* .. on that list */
    QUARTERS_A_PAIR_SEEN = 7,
    QUARTERS_A_NUMBER_KEY = 3, /* those come first, the lowest before the others: seen each time */

    /* text */
    QUARTERS_TO_COMPARE_TEXT = 24,
    QUARTERS_A_PART_COMPARED = 16, /* PART_COMPARED letters */
    PART_COMPARED = 32,
    QUARTERS_TO_KNOW_TEXT = 30, /* does the script write it somewhere? */
    QUARTERS_TO_CUT_TEXT = 24,
    LETTERS_COPIED = 2,    /* in one quarter */
    QUARTERS_A_LETTER = 2, /* that is worked out, or read */
    QUARTERS_A_CHARACTER_CODE = 10,
    QUARTERS_TO_LOOK_FOR_TEXT = 7, /* at one place */
    QUARTERS_A_PART_SOUGHT = 18,   /* PART_SOUGHT letters */
    PART_SOUGHT = 8,
    QUARTERS_A_SPLIT = 45,
    QUARTERS_A_VALUE_WRITTEN = 30,
    QUARTERS_AN_ITEM_WRITTEN = 22, /* .. of a list */
    QUARTERS_TO_WRITE_ERROR = 36,

    /* numbers as text, text as numbers */
    QUARTERS_TO_READ_NUMBER = 125, /* and QUARTERS_A_LETTER */
    QUARTERS_TO_BEGIN_DIGITS = 45, /* and by the words of the long numbers: take_word_quarters() */
    QUARTERS_TO_WRITE_BASE = 480,  /* twice as many for a number past 2 ** 53 */

    /* promises and timers */
    QUARTERS_TO_MAKE_PROMISE = 9,
    QUARTERS_TO_MAKE_JOB = 9,
    QUARTERS_TO_MAKE_TIMER = 18,
    QUARTERS_A_JOB = 45, /* .. to its function */
    QUARTERS_A_TIMER = 45
};
#endif
