/*
 * SCRIPT's reader: the text -> words, and the words again (2.13, script_reader.h). Bank 2, leaf code, run by the disk
 * task only.
 *
 * The text goes by once, through a window of SC_PIECE bytes. What stays of it is its words (a third of it, without the
 * remarks) and one copy of each name.
 *
 * THE FIRST ERROR ends it: from then on every word is the end of the text, so every loop of the reader has to stop at
 * T_END.
 */
#include "scripts/script_reader.h"

/* ---- letters ---- */
/* The letter `offset` further on (0 to 3); 0: the text's end. */
static inline unsigned letter_at(unsigned offset)
{
    return (uint8_t)reader->letter[offset];
}

/* So many are done with; the next piece of the file comes in time. */
static void skip_letters(unsigned count)
{
    reader->letter += count;
    work_in_loop((uint32_t)(uintptr_t)reader->letter, 45);
    if (reader->letters_end - reader->letter < 4 && !reader->file_ended)
        refill_window();
}

/* The file is over. */
static int text_ends(void)
{
    return reader->letter >= reader->letters_end;
}

/* 0 .. 9. */
static int is_digit(unsigned letter)
{
    return letter - '0' < 10u;
}

/* May it be in a name? */
static int is_letter(unsigned letter)
{
    return (letter | 32u) - 'a' < 26u || is_digit(letter) || letter == '_' || letter == '$' || letter >= 0x80u;
}

/* Is the letter one of these? */
int is_one_of(unsigned letter, const char *set)
{
    for (; *set; set++)
        if ((uint8_t)*set == letter)
            return 1;
    return 0;
}

/* ---- words being written ---- */
static void put_byte(unsigned byte)
{
    if (is_free(reader->low, reader->high, 1))
        *reader->low++ = (char)byte;
}

/* A name, a number or a text as its word: two bytes for most names, else three. */
static NEVER_INLINE void put_name_word(unsigned token, uint32_t id)
{
    if (token == TK_NAME && id < TK_KNOWN_NAME << 8) {
        put_byte(TK_KNOWN_NAME | id >> 8);
    } else {
        put_byte(token);
        put_byte(id >> 8);
    }
    put_byte(id & 255u);
}

/* The word that was being read is at fault: its letters are from `start` up. */
static void refuse_word(const char *start)
{
    reader->word.previous_line = reader->word.next_line;
    refuse(SC_E_SYNTAX, start, (uint32_t)(reader->low - start));
}

/* So many lines more. */
static NEVER_INLINE void put_lines(uint32_t count)
{
    const uint32_t line = reader->word.next_line + count;
    reader->word.next_line = (uint16_t)(line > 0xffffu ? 0xffffu : line);
    reader->line_count += count;
    while (count > 3u) {
        const uint32_t some = count > 0xffffu ? 0xffffu : count;
        put_byte(TK_LINES);
        put_byte(some >> 8);
        put_byte(some & 255u);
        count -= some;
    }
    while (count--)
        put_byte(TK_LINE);
}

/* ---- numbers ---- */
/* The sign in 1e-3: right after the e, and a digit after it. `last`: the letter before. */
static int is_exponent_sign(unsigned last)
{
    const unsigned letter = letter_at(0);
    return (last | 32u) == 'e' && (letter == '-' || letter == '+') && is_digit(letter_at(1));
}

/* The letters of a number of any form, without its _: as many as can belong to one. */
static NEVER_INLINE void copy_number(void)
{
    const int has_base = letter_at(0) == '0' && is_one_of(letter_at(1) | 32u, "xbo");
    int may_have_point = !has_base;
    unsigned last = 0;
    for (;; skip_letters(1)) {
        const unsigned letter = letter_at(0);
        const int is_point = letter == '.' && may_have_point;
        const int is_sign = !has_base && is_exponent_sign(last);
        if (!is_letter(letter) && !is_point && !is_sign)
            return;
        if (is_point || (letter | 32u) == 'e')
            may_have_point = 0;
        if (letter != '_')
            put_byte(letter);
        last = letter;
    }
}

#define NUMBER_AT_MOST 2000u /* letters: it is read in one go */

/* A number becomes the name with its bits. */
static NEVER_INLINE void cut_number(void)
{
    char *const start = reader->low;
    copy_number();
    const struct text text = {start, (uint32_t)(reader->low - start)};
    if (text.length > NUMBER_AT_MOST) {
        refuse(SC_E_NOTSUP, start, 8);
        return;
    }
    const union number_bits bits = {parse_number(text, 1)};
    if (bits.number != bits.number) { /* 12a */
        refuse_word(start);
        return;
    }
    reader->low = start;
    if (bits.number < 256.0 && bits.number == (double)(uint32_t)bits.number) {
        put_byte(TK_SMALL);
        put_byte((uint32_t)bits.number);
    } else {
        put_name_word(TK_NUM, intern_number(bits.half[0], bits.half[1]));
    }
}

/* ---- texts ---- */
#define NO_LETTER 0x10000u

/* `count` digits; 0: as many as there are, up to }. */
static NEVER_INLINE unsigned read_hex(unsigned count)
{
    unsigned value = 0;
    for (unsigned i = 0; count ? i < count : letter_at(0) != '}' && i < 7u; i++) {
        const unsigned letter = letter_at(0) | 32u;
        if (!is_digit(letter) && letter - 'a' > 5u)
            return NO_LETTER;
        value = value << 4 | (is_digit(letter) ? letter - '0' : letter - 'a' + 10u);
        skip_letters(1);
    }
    if (!count)
        skip_letters(1);
    return value;
}

/* What \ and the letter after it stand for; JOINS_LINES: nothing. */
#define JOINS_LINES 0x20000u

/* What \n, \x41, \u0041 stand for. */
static NEVER_INLINE unsigned escaped_letter(void)
{
    static const char written[] = "nrtbfv0", stands_for[] = "\n\r\t\b\f\v";
    const unsigned letter = letter_at(0);
    skip_letters(1);
    if (letter == '\n')
        reader->word.next_line++;
    if (letter == '\n' || letter == '\r')
        return JOINS_LINES;
    if (letter == 'x')
        return read_hex(2);
    if (letter == 'u') {
        const int in_braces = letter_at(0) == '{';
        skip_letters((unsigned)in_braces);
        return read_hex(in_braces ? 0 : 4);
    }
    for (unsigned i = 0; written[i]; i++)
        if ((uint8_t)written[i] == letter)
            return (uint8_t)stands_for[i];
    return letter;
}

/* The rest of a letter of UTF-8, whose first byte is `first`: this unit has the first 256. */
static NEVER_INLINE unsigned long_letter(unsigned first)
{
    const unsigned second = letter_at(0);
    if ((first & 0xfcu) != 0xc0u || (second & 0xc0u) != 0x80u)
        return NO_LETTER;
    skip_letters(1);
    return (first & 3u) << 6 | (second & 0x3fu);
}

/* The letters up to `quote` (in a template: up to ${ as well): kept as a name of 8-bit letters. */
static NEVER_INLINE uint32_t cut_text(unsigned quote)
{
    char *const start = reader->low;
    for (;;) {
        unsigned letter = letter_at(0);
        if (text_ends() || (letter == '\n' && quote != '`')) {
            reader->low = start;
            put_byte(quote);
            refuse_word(start);
            return 0;
        }
        if (letter == quote || (letter == '$' && quote == '`' && letter_at(1) == '{'))
            break;
        if (letter == '\n')
            reader->word.next_line++;
        skip_letters(1);
        if (letter == '\\')
            letter = escaped_letter();
        else if (letter >= 0x80u)
            letter = long_letter(letter);
        if (letter > 0xffu && letter != JOINS_LINES) {
            reader->low = start;
            reader->word.previous_line = reader->word.next_line;
            refuse_words(SC_E_LETTER, "?");
            return 0;
        }
        if (letter != JOINS_LINES)
            put_byte(letter);
    }
    const uint32_t id = intern_name(start, (uint32_t)(reader->low - start));
    reader->low = start;
    if (id)
        name_record(id)->seen |= SEEN_IN_TEXT;
    return id;
}

/* A text, or a piece of a template: `whole` if it ends at its quote, `opens` if it stops at a ${. */
static NEVER_INLINE void cut_quoted(unsigned quote, unsigned whole, unsigned opens)
{
    const uint16_t line = reader->word.next_line;
    const uint32_t id = cut_text(quote);
    const uint32_t lines = (uint32_t)(reader->word.next_line - line);
    const int stops = letter_at(0) == '$';
    skip_letters(stops ? 2 : 1);
    if (stops && whole == TK_TEXT) {
        if (reader->template_depth >= TEMPLATE_MAX) {
            refuse(SC_E_DEEP, "", 0);
            return;
        }
        reader->template_braces[reader->template_depth++] = (uint16_t)reader->open_braces;
    }
    if (!stops && whole == TK_TAIL)
        reader->template_depth--;
    put_name_word(stops ? opens : whole, id);
    if (lines) {
        reader->word.next_line = line;
        put_lines(lines);
    }
}

/* ---- signs ---- */
/* SIGN_LETTERS each, the longest first; a word's number is TK_SIGN + its place here. */
#define SIGN_LETTERS 4u
static const char sign_list[] =
    ">>>=...\0===\0!==\0**=\0<<=\0>>=\0>>>\0&&=\0||=\0?\?=\0"
    "=>\0\0==\0\0!=\0\0<=\0\0>=\0\0&&\0\0||\0\0?\?\0\0?.\0\0++\0\0--\0\0"
    "+=\0\0-=\0\0*=\0\0/=\0\0%=\0\0&=\0\0|=\0\0^=\0\0<<\0\0>>\0\0**\0\0"
    "(\0\0\0)\0\0\0[\0\0\0]\0\0\0{\0\0\0}\0\0\0,\0\0\0;\0\0\0:\0\0\0.\0\0\0=\0\0\0+\0\0\0-\0\0\0*\0\0\0/\0\0\0%\0\0\0"
    "<\0\0\0>\0\0\0!\0\0\0~\0\0\0?\0\0\0&\0\0\0|\0\0\0^\0\0";
_Static_assert(sizeof sign_list == SIGN_COUNT * SIGN_LETTERS, "four letters a sign");

enum { STRICT_EQUAL = 2, STRICT_UNEQUAL = 3, LOOSE_EQUAL = 12, LOOSE_UNEQUAL = 13 };

/* Fills reader->signs: each sign's characters as one number. */
void list_signs(void)
{
    for (unsigned i = 0; i < SIGN_COUNT; i++) {
        uint32_t letters = 0;
        for (unsigned k = SIGN_LETTERS; k--;)
            letters = letters << 8 | (uint8_t)sign_list[SIGN_LETTERS * i + k];
        if (i == STRICT_EQUAL || i == STRICT_UNEQUAL)
            letters &= 0xffffu;
        if (i == LOOSE_EQUAL || i == LOOSE_UNEQUAL)
            letters |= SIGN_LOOSE;
        reader->signs[i] = letters;
    }
}

/* How many letters of the text are this sign; 0: it is another one. */
static unsigned sign_length(const char *sign)
{
    unsigned length = 1;
    while (length < SIGN_LETTERS && sign[length] && sign[length] == (char)letter_at(length))
        length++;
    const int is_whole = length == SIGN_LETTERS || !sign[length];
    const int is_choice = sign[0] == '?' && sign[1] == '.' && is_digit(letter_at(2)); /* a ?.5 : 1 */
    return is_whole && !is_choice ? length : 0;
}

/* 1: there was a sign here, and it is a word now. */
static NEVER_INLINE int cut_sign(void)
{
    const char first = (char)letter_at(0);
    for (unsigned i = 0; i < SIGN_COUNT; i++) {
        const char *const sign = &sign_list[SIGN_LETTERS * i];
        const unsigned length = *sign == first ? sign_length(sign) : 0;
        if (!length)
            continue;
        reader->open_braces += first == '{';
        reader->open_braces -= first == '}';
        skip_letters(length);
        put_byte(TK_SIGN + i);
        return 1;
    }
    return 0;
}

/* ---- text -> words ---- */
static NEVER_INLINE void skip_remark(void)
{
    const uint16_t line = reader->word.next_line;
    uint32_t lines = 0;
    skip_letters(2);
    while (letter_at(0) != '*' || letter_at(1) != '/') {
        if (text_ends()) {
            reader->word.previous_line = line;
            refuse_words(SC_E_SYNTAX, "/*");
            return;
        }
        lines += letter_at(0) == '\n';
        skip_letters(1);
    }
    skip_letters(2);
    put_lines(lines);
}

/* The blank or the remark here -> 1: there was one. */
static NEVER_INLINE int skip_blank(void)
{
    const unsigned letter = letter_at(0), second = letter_at(1);
    if (letter == '\n') {
        uint32_t lines = 0;
        do {
            lines += letter_at(0) == '\n';
            skip_letters(1);
        } while (letter_at(0) && letter_at(0) <= ' ');
        put_lines(lines);
    } else if (letter == '/' && second == '/') {
        while (!text_ends() && letter_at(0) != '\n')
            skip_letters(1);
    } else if (letter == '/' && second == '*') {
        skip_remark();
    } else if (letter <= ' ') {
        skip_letters(1);
    } else if (letter == 0xc2u && second == 0xa0u) { /* a blank as web pages have them */
        skip_letters(2);
    } else if (letter == 0xefu && second == 0xbbu && letter_at(2) == 0xbfu) { /* a mark some editors put first */
        skip_letters(3);
    } else {
        return 0;
    }
    return 1;
}

/* One letter of a name: the same one as in a text, if this unit has it; one it does not have stays as it is. */
static void copy_name_letter(void)
{
    const unsigned first = letter_at(0);
    skip_letters(1);
    const unsigned letter = first < 0x80u ? first : long_letter(first);
    put_byte(letter == NO_LETTER ? first : letter);
}

/* A name's letters, looked up at once. */
static NEVER_INLINE void cut_name(void)
{
    char *const start = reader->low;
    do
        copy_name_letter();
    while (is_letter(letter_at(0)));
    const uint32_t id = intern_name(start, (uint32_t)(reader->low - start));
    reader->low = start;
    if (id)
        name_record(id)->seen |= SEEN_IN_TEXT;
    put_name_word(TK_NAME, id);
}

/* One word more; 0: the text ends. */
int cut_word(void)
{
    while (!text_ends() && skip_blank())
        let_others_work(200);
    if (text_ends())
        return 0;
    const unsigned letter = letter_at(0), second = letter_at(1);
    const unsigned depth = reader->template_depth;
    if (is_digit(letter) || (letter == '.' && is_digit(second))) {
        cut_number();
    } else if (is_letter(letter) || (letter == '#' && is_letter(second))) {
        cut_name();
    } else if (letter == '"' || letter == '\'' || letter == '`') {
        skip_letters(1);
        cut_quoted(letter, TK_TEXT, TK_HEAD);
    } else if (letter == '}' && depth && reader->template_braces[depth - 1u] == reader->open_braces) {
        skip_letters(1);
        cut_quoted('`', TK_TAIL, TK_MID);
    } else if (!cut_sign()) {
        char *const start = reader->low;
        put_byte(letter);
        reader->word.previous_line = reader->word.next_line;
        refuse(letter == '@' ? SC_E_NOTSUP : SC_E_SYNTAX, start, 1);
        return 0;
    }
    return 1;
}

/* ---- the words again ---- */
/* reader->word gets the name, text or number `id`. */
static void set_name_word(unsigned token, uint32_t id)
{
    static const uint8_t kinds[] = {T_NUM, T_TEXT, T_NAME, T_HEAD, T_MID, T_TAIL};
    struct word *const word = &reader->word;
    const struct name *name = name_record(id);
    word->kind = kinds[token - TK_NUM];
    word->text = name->letters;
    word->length = name->length;
    if (token == TK_NAME && id < W_COUNT)
        word->known = (uint16_t)id;
    if (token == TK_NUM) {
        word->number = number_of(name);
        word->length = 0;
    }
}

/* Over the holes and the ends of lines: the first byte of the word that follows. */
static const uint8_t *skip_lines(const uint8_t *next)
{
    struct word *const word = &reader->word;
    for (uint32_t i = 0; *next < TK_END; next += token_size(*next)) {
        work_in_text(++i, 30);
        if (*next == TK_LINE)
            word->next_line++;
        else if (*next == TK_LINES)
            word->next_line = (uint16_t)(word->next_line + (next[1] << 8 | next[2]));
        else
            continue;
        word->new_line = 1;
    }
    return next;
}

/* The next of the words, unpacked into reader->word. */
NEVER_INLINE void next_word(void)
{
    struct word *const word = &reader->word;
    word->previous_line = word->line;
    word->new_line = 0;
    word->known = 0;
    word->length = 0;
    word->text = "";
    const uint8_t *const start = skip_lines(word->next);
    const unsigned token = *start;
    word->start = start;
    word->line = word->next_line;
    word->next = start + (token == TK_END ? 0u : token_size(token));
    if (token >= TK_KNOWN_NAME) {
        set_name_word(TK_NAME, (token & 0x7fu) << 8 | start[1]);
    } else if (token >= TK_PARAMS) {
        word->kind = token - TK_PARAMS + T_PARAMS;
    } else if (token >= TK_SIGN) {
        word->kind = reader->signs[token - TK_SIGN];
    } else if (token >= TK_NUM) {
        set_name_word(token, (uint32_t)start[1] << 8 | start[2]);
    } else if (token == TK_SMALL) {
        word->kind = T_NUM;
        word->number = (double)start[1];
    } else {
        word->kind = T_END;
    }
    let_others_work(400); /* .. with what is done about it */
}

/* The first byte of the word after this one. */
unsigned byte_after(void)
{
    const uint8_t *next = reader->word.next;
    for (uint32_t i = 0; *next < TK_END; next += token_size(*next))
        work_in_text(++i, 25);
    return *next;
}

/* The word of this bookmark is the current one again. */
NEVER_INLINE void return_to(const struct bookmark *mark)
{
    if (reader->failed)
        return;
    reader->word.next = mark->start;
    reader->word.next_line = mark->line;
    next_word();
    reader->word.previous_line = reader->word.line;
    reader->word.new_line = (uint8_t)mark->new_line;
}

/* This word has to come next. */
NEVER_INLINE void expect(uint32_t kind)
{
    if (!accept(kind))
        refuse_here(SC_E_SYNTAX);
}

/* At an opening one: over all of it. One that is never closed is not told here: where it is read for good, the line
   is right. */
NEVER_INLINE int skip_brackets(void)
{
    int depth = 0;
    do {
        depth += nesting(reader->word.kind);
        next_word();
    } while (depth > 0 && reader->word.kind != T_END);
    return depth <= 0;
}
