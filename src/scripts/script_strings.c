/*
 * Level 2: the functions built in that work on text (2.13, script_machine.h). A letter is one place, 8 bits of it. Bank
 * 2, leaf code.
 */
#include "scripts/script_machine.h"

/* ---- what they are given ---- */
double given_number(struct machine *machine, const struct native_call *call, unsigned which, double otherwise)
{
    if (which >= call->count || tag_of(call->given[which]) == TAG_UNDEFINED)
        return otherwise;
    const double number = to_number(machine, call->given[which]);
    return number == number ? number : 0;
}

/* -1 is the last of `length`; what is outside is moved to its end. */
uint32_t place_in(double number, uint32_t length)
{
    const double place = number < 0 ? number + (double)length : number;
    if (place >= (double)length)
        return length;
    return place > 0 ? (uint32_t)place : 0;
}

/* slice(-3, 5): the first letter or item, and the one after the last. */
uint32_t part_bounds(struct machine *machine, const struct native_call *call, uint32_t length, uint32_t *end)
{
    const uint32_t start = place_in(given_number(machine, call, 0, 0), length);
    const uint32_t after = place_in(given_number(machine, call, 1, (double)length), length);
    *end = after > start ? after : start;
    return start;
}

/* The text whose function runs. */
static struct text this_text(const struct machine *machine, const struct native_call *call)
{
    return letters_of(machine, call->given[-1]);
}

/* A part of it is the result. */
static int this_part(struct machine *machine, const struct native_call *call, uint32_t start, uint32_t end)
{
    return part_of_text(machine, &call->given[-1], start, end - start, call->to);
}

/* ---- looking for text ---- */
static int is_text_at(struct machine *machine, struct text text, struct text part, uint32_t at)
{
    count_quarters(machine, QUARTERS_TO_LOOK_FOR_TEXT);
    return at + part.length <= text.length
           && is_same_letters(machine, (struct text){text.letters + at, part.length}, part);
}

/* From `start` on; step -1: towards the first letter. -1: it is not there. */
static int32_t find_text(struct machine *machine, struct text text, struct text part, uint32_t start, int step)
{
    const int32_t last = (int32_t)text.length - (int32_t)part.length;
    int32_t at = (int32_t)start < last ? (int32_t)start : last;
    if (step > 0 && (int32_t)start > last)
        return -1;
    for (; at >= 0 && at <= last; at += step) {
        const int may_be_here = !part.length || text.letters[at] == part.letters[0];
        if (may_be_here && is_text_at(machine, text, part, (uint32_t)at))
            return at;
        if (at % PART_SOUGHT == 0 && !take_quarters(machine, QUARTERS_A_PART_SOUGHT))
            break;
    }
    return -1;
}

/* indexOf, includes, startsWith .. */
static int find_native(struct machine *machine, unsigned word, const struct native_call *call)
{
    cell *const wanted = &call->given[0]; /* (undefined if it is not given: call_native) */
    if (!to_text(machine, wanted))
        return 0;
    const struct text text = this_text(machine, call), part = letters_of(machine, *wanted);
    const double given = given_number(machine, call, 1,
        word == W_ENDSWITH || word == W_LASTINDEXOF ? (double)text.length : 0);
    const uint32_t start = place_in(given > 0 ? given : 0, text.length);
    switch (word) {
    case W_INDEXOF: *call->to = from_number(find_text(machine, text, part, start, 1)); return 1;
    case W_LASTINDEXOF: *call->to = from_number(find_text(machine, text, part, start, -1)); return 1;
    case W_INCLUDES: *call->to = from_boolean(find_text(machine, text, part, start, 1) >= 0); return 1;
    case W_STARTSWITH: *call->to = from_boolean(is_text_at(machine, text, part, start)); return 1;
    }
    const int is_long_enough = start >= part.length; /* endsWith */
    *call->to = from_boolean(is_long_enough && is_text_at(machine, text, part, start - part.length));
    return 1;
}

/* ---- parts ---- */
/* charAt, at, charCodeAt */
static int letter_native(struct machine *machine, unsigned word, const struct native_call *call)
{
    const struct text text = this_text(machine, call);
    const double given = given_number(machine, call, 0, 0);
    const double number = word == W_AT && given < 0 ? given + (double)text.length : given;
    const int is_inside = number > -1.0 && number < (double)text.length;
    const uint32_t at = is_inside && number > 0 ? (uint32_t)number : 0;
    if (word == W_CHARCODEAT || word == W_CODEPOINTAT) {
        *call->to = is_inside ? from_number((uint8_t)text.letters[at]) : NOT_A_NUMBER;
        return 1;
    }
    if (is_inside)
        return this_part(machine, call, at, at + 1u);
    *call->to = word == W_AT ? UNDEFINED : EMPTY_TEXT;
    return 1;
}

/* trim, trimStart, trimEnd. */
static int trim(struct machine *machine, unsigned word, const struct native_call *call)
{
    const struct text text = this_text(machine, call);
    uint32_t start = 0, end = text.length;
    while (word != W_TRIMEND && start < end && is_blank(text.letters[start]))
        start++;
    while (word != W_TRIMSTART && end > start && is_blank(text.letters[end - 1u]))
        end--;
    count_quarters(machine, QUARTERS_A_LETTER * (text.length - (end - start)));
    return this_part(machine, call, start, end);
}

/* slice, substring, substr */
static int part_native(struct machine *machine, unsigned word, const struct native_call *call)
{
    const uint32_t length = this_text(machine, call).length;
    const double first = given_number(machine, call, 0, 0), second = given_number(machine, call, 1, (double)length);
    uint32_t start = place_in(word == W_SUBSTRING && first < 0 ? 0 : first, length), end;
    if (word == W_SUBSTR) {
        end = place_in(second > 0 ? second + (double)start : (double)start, length);
    } else if (word == W_SLICE) {
        start = part_bounds(machine, call, length, &end);
    } else {
        end = place_in(second > 0 ? second : 0, length);
        if (end < start) {
            const uint32_t other = start;
            start = end;
            end = other;
        }
    }
    return this_part(machine, call, start, end);
}

/* ---- new text ---- */
/* Space for `length` letters, all of them to be written -> where they go; 0: there is none. */
static char *blank_text(struct machine *machine, uint32_t length, cell *to)
{
    if (length > SC_HEAP) {
        stop_run(machine, SC_E_MEMORY);
        return 0;
    }
    if (!reserve(machine, TEXT_BYTES(length)) || !take_quarters(machine, QUARTERS_A_LETTER * length))
        return 0;
    *to = new_text(machine, 0, length);
    return (char *)block_of(machine, *to)->slot;
}

/* a .. z and the letters with accents, 32 places after their capitals; 0xd7 and 0xf7 are signs. */
static int has_other_case(uint8_t letter, int is_small)
{
    if (letter < 0x80u)
        return (uint8_t)(letter - (is_small ? 'a' : 'A')) < 26u;
    return (uint8_t)(letter - (is_small ? 0xe0 : 0xc0)) < 31u && (letter & 31u) != 0x17u;
}

/* toUpperCase, toLowerCase. */
static int change_case(struct machine *machine, unsigned word, const struct native_call *call)
{
    char *const to = blank_text(machine, this_text(machine, call).length, &machine->held.made);
    const struct text text = this_text(machine, call);
    for (uint32_t i = 0; to && i < text.length; i++) {
        const uint8_t letter = (uint8_t)text.letters[i];
        to[i] = (char)(has_other_case(letter, word == W_TOUPPERCASE) ? letter ^ 32u : letter);
    }
    *call->to = machine->held.made;
    return to != 0;
}

/* text.repeat(count). */
static int repeat(struct machine *machine, const struct native_call *call)
{
    const double count = given_number(machine, call, 0, 0), length = (double)this_text(machine, call).length;
    if (count < 0 || count * length > (double)SC_HEAP)
        return stop_run(machine, SC_E_MEMORY);
    const uint32_t all = (uint32_t)count * (uint32_t)length;
    char *const to = blank_text(machine, all, &machine->held.made);
    const struct text text = this_text(machine, call);
    for (uint32_t i = 0; to && i < all; i++)
        to[i] = text.letters[i % text.length];
    *call->to = machine->held.made;
    return to != 0;
}

/* "a,b".split(","); of "" each letter is a part, of nothing all of it is one. */
static int split(struct machine *machine, const struct native_call *call)
{
    struct held *const held = &machine->held;
    const int is_given = call->count && tag_of(call->given[0]) != TAG_UNDEFINED;
    const double most = given_number(machine, call, 1, 1e9);
    uint32_t start = 0;
    if ((is_given && !to_text(machine, &call->given[0])) || !new_list(machine, 0, &held->list))
        return 0;
    const uint32_t gap = is_given ? letters_of(machine, call->given[0]).length : 0;
    while ((double)length_of(machine, held->list) < most) {
        if (!take_quarters(machine, QUARTERS_A_SPLIT))
            return 0;
        const struct text text = this_text(machine, call);
        int32_t end = (int32_t)text.length;
        if (gap)
            end = find_text(machine, text, letters_of(machine, call->given[0]), start, 1);
        else if (is_given)
            end = start < text.length ? (int32_t)start + 1 : -1;
        const int is_last = end < 0 || !is_given;
        if (is_given && !gap && is_last)
            break;
        const uint32_t after = is_last ? text.length : (uint32_t)end;
        if (!part_of_text(machine, &call->given[-1], start, after - start, &held->item)
            || !push_item(machine, &held->list, &held->item))
            return 0;
        if (is_last)
            break;
        start = after + gap;
    }
    *call->to = held->list;
    return 1;
}

/* A text's own functions, by name. */
int text_native(struct machine *machine, unsigned word, const struct native_call *call)
{
    switch (word) {
    case W_INDEXOF:
    case W_LASTINDEXOF:
    case W_INCLUDES:
    case W_STARTSWITH:
    case W_ENDSWITH: return find_native(machine, word, call);
    case W_CHARAT:
    case W_AT:
    case W_CHARCODEAT:
    case W_CODEPOINTAT: return letter_native(machine, word, call);
    case W_SLICE:
    case W_SUBSTRING:
    case W_SUBSTR: return part_native(machine, word, call);
    case W_TRIM:
    case W_TRIMSTART:
    case W_TRIMEND: return trim(machine, word, call);
    case W_TOUPPERCASE:
    case W_TOLOWERCASE: return change_case(machine, word, call);
    case W_REPEAT: return repeat(machine, call);
    case W_SPLIT: return split(machine, call);
    case W_CONCAT: return join_texts(machine, &call->given[-1], call->count + 1u, call->to);
    }
    *call->to = call->given[-1]; /* toString */
    return 1;
}
