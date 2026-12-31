/*
 * SCRIPT's errors as text (2.13, script.h). Bank 2, leaf code, any task.
 */
#include "scripts/script_machine.h"

/* What error `code` says; % is the word at fault. */
const char *error_text(unsigned code)
{
#define SC_SAY(name, text) text "\0"
    const char *words = "ok\0" SC_ERRORS(SC_SAY);
#undef SC_SAY
    if (code >= SC_E_N)
        code = SC_E_DAMAGED;
    while (code--)
        words += text_length(words) + 1u;
    return words;
}

/* A line of text being made: what does not fit is left out. */
struct message {
    char *text;
    uint32_t length, most;
};

/* As many of the letters as still fit; what the unit's font does not have is a ?. */
static void add_letters(struct message *message, const char *letters)
{
    for (; *letters && message->length < message->most; letters++) {
        const char letter = *letters;
        message->text[message->length++] = letter < ' ' || letter > '~' ? '?' : letter;
    }
}

/* An error as one line. The words and the name in it come first: the file's name takes what space is left. */
int sc_error_text(const struct sc_err *error, char *to)
{
    const int ends_early = error->code == SC_E_SYNTAX && !error->name[0];
    const char *words = ends_early ? "it ends too early" : error_text(error->code);
    char line[6], *digits = line + sizeof line - 1;
    *digits = 0;
    for (unsigned left = error->line; left; left /= 10u)
        *--digits = (char)('0' + left % 10u);
    /* The words and the name first: the file's name takes what is left, 8 letters at least. */
    const uint32_t most = SC_ERR_TEXT - 1u;
    const uint32_t needed = text_length(words) + text_length(error->name) + text_length(digits) + (*digits ? 8u : 2u);
    struct message message = {to, 0, needed + 8u < most ? most - needed : 8u};
    add_letters(&message, error->file);
    message.most = most;
    if (*digits) {
        add_letters(&message, " line ");
        add_letters(&message, digits);
    }
    if (message.length)
        add_letters(&message, ": ");
    for (; *words; words++) {
        const char letter[2] = {*words, 0};
        message.most = most - (*words == '%' ? text_length(words + 1) : 0u);
        add_letters(&message, *words == '%' ? error->name : letter);
        message.most = most;
    }
    to[message.length] = 0;
    return (int)message.length;
}
