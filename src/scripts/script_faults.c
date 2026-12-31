/*
 * Level 2: errors (2.13, script_machine.h). One that the script can catch is a value in held.thrown: it goes up through
 * the functions that wait for each other, to the first `catch` or the first async function, whose promise is then
 * rejected. One that it can not (too long, its memory full) is machine->error: the run ends. Bank 2, leaf code.
 */
#include "scripts/script_machine.h"

/* The operation a function is at. */
static uint32_t operation_number(const struct machine *machine, const struct call *call)
{
    return (uint32_t)(call->next - OPERATIONS_OF(machine->program)) - 1u;
}

/* The line to name: of the function that runs, or, if it is one of the library's, of the script's own that called it.
   If that one was called by a promise: the line noted last, where the error on its way was made. */
void note_place(struct machine *machine)
{
    const struct call *call = machine->call;
    while (call > machine->calls && machine->functions[call->function].file >= machine->program->file_count)
        call--;
    if (call > machine->calls)
        machine->error_at = operation_number(machine, call);
}

/* An error that no `catch` sees: it ends the run. */
int stop_run(struct machine *machine, unsigned code)
{
    if (!machine->error) {
        machine->error_at = 0;
        note_place(machine);
    }
    machine->error = code;
    return 0;
}

/* No step is left. While the files' own lines run there may be more, once the other tasks have had their turn. */
int refill_quarters(struct machine *machine)
{
    const int32_t at_once = 6000;
    if (machine->quarters_later <= 0)
        return stop_run(machine, SC_E_LONG);
    const int32_t some = machine->quarters_later < at_once ? machine->quarters_later : at_once;
    machine->quarters_later -= some;
    machine->quarters += some;
    const int result = machine->card ? machine->card->work(machine->card->ctx) : SC_OK;
    return result == SC_OK || stop_run(machine, (unsigned)result);
}

/* script_machine.h. */
NEVER_INLINE int take_quarters(struct machine *machine, uint32_t some)
{
    count_quarters(machine, some);
    return machine->quarters >= 0 || refill_quarters(machine);
}

/* throw x: it is on its way from here. */
int throw_value(struct machine *machine, cell value)
{
    note_place(machine);
    machine->held.thrown = value;
    return 0;
}

/* ---- the script's own errors, made here ---- */
static uint32_t add_words(char *to, uint32_t length, struct text words)
{
    for (uint32_t i = 0; i < words.length && length + 1u < FIXED_LETTERS; i++)
        to[length++] = words.letters[i];
    return length;
}

/* "undefined has no %" with the word at fault -> machine->letters, how many. */
static uint32_t write_message(struct machine *machine, unsigned code, cell word)
{
    char *const to = machine->letters;
    char number[NUMBER_LETTERS];
    struct text fault = letters_of(machine, word);
    uint32_t length = 0;
    if (is_number(word))
        fault = (struct text){number, (uint32_t)number_to_text(machine, as_number(word), number)};
    for (const char *words = error_text(code); *words; words++)
        length = add_words(to, length, *words == '%' ? fault : (struct text){words, 1});
    return length;
}

/* A TypeError with one of the errors' texts: the script may catch it. */
int throw_error(struct machine *machine, unsigned code, cell word)
{
    const cell prototype = NATIVE_VALUE(W_TYPEERROR), key = WORD_VALUE(W_MESSAGE);
    struct held *const held = &machine->held;
    if (!take_quarters(machine, QUARTERS_TO_MAKE_ERROR))
        return 0;
    const uint32_t length = write_message(machine, code, word);
    if (!new_object(machine, &prototype, 1, &held->made) || !reserve(machine, TEXT_BYTES(length)))
        return 0;
    held->other = new_text(machine, machine->letters, length);
    if (!put_field(machine, &held->made, &key, &held->other, 0))
        return 0;
    machine->error_at = 0;
    return throw_value(machine, held->made);
}

/* ---- on its way ---- */
/* A try { } the function is in, the innermost first: the error goes to its `catch`. */
static int is_caught_here(struct machine *machine)
{
    const struct sc_prog *const program = machine->program;
    const struct try_record *const tries = TRIES_OF(program);
    struct call *const call = machine->call;
    const uint32_t at = operation_number(machine, call);
    count_quarters(machine, QUARTERS_A_TRY * program->record_count);
    for (uint32_t i = 0; i < program->record_count; i++) {
        const struct try_record *const one = &tries[i];
        if (one->function != call->function || at < one->from || at >= one->to)
            continue;
        machine->stack[call->frame + (one->place >> 3)] = machine->held.thrown;
        machine->held.thrown = UNDEFINED;
        forget_operands(machine);
        call->next = OPERATIONS_OF(program) + one->at;
        return 1;
    }
    return 0;
}

/* An error goes from function to function until one has a `try` around it, or a promise to give it to. */
int find_catch(struct machine *machine)
{
    while (!machine->error && machine->call > machine->calls) {
        const struct call *const call = machine->call;
        const unsigned kind = call->kind;
        if (is_caught_here(machine))
            return CALL_BEGUN;
        if (machine->functions[call->function].flags & FUNCTION_ASYNC)
            return end_async_call(machine, &machine->held.thrown, PROMISE_REJECTED);
        if (kind == CALL_EXECUTOR) {
            const cell *const promise = &machine->stack[call->result];
            const int is_settled = settle(machine, promise, &machine->held.thrown, PROMISE_REJECTED);
            return is_settled ? end_call(machine, 0) : FAILED;
        }
        end_call(machine, 0);
        if (kind == CALL_ENTRY)
            break;
    }
    return FAILED;
}

/* ---- out of the script ---- */
/* Letters of a message or a type for the one who called: 43 at most. */
static void keep_words(struct machine *machine, struct text words)
{
    uint32_t i = 0;
    for (; i < words.length && i + 1u < ERROR_LETTERS; i++)
        machine->error_words[i] = words.letters[i];
    machine->error_words[i] = 0;
}

/* The script's own error ended the run: its text, for the message. */
int stop_with_words(struct machine *machine)
{
    struct held *const held = &machine->held;
    const uint32_t at = machine->error_at;
    held->item = held->thrown;
    if (tag_of(held->thrown) == TAG_OBJECT && is_instance(machine, held->thrown, NATIVE_VALUE(W_ERROR_)))
        get_member(machine, held->thrown, WORD_VALUE(W_MESSAGE), &held->item);
    if (!to_text(machine, &held->item))
        return 0;
    keep_words(machine, letters_of(machine, held->item));
    machine->error = SC_E_THROWN;
    machine->error_at = at;
    return 0;
}

/* The script's function gave this, which is no number: its type, for the message. */
int stop_with_type(struct machine *machine, cell value)
{
    machine->error = SC_E_RESULT;
    machine->error_at = 0;
    keep_words(machine, letters_of(machine, WORD_VALUE(type_word(value))));
    return 0;
}

/* The file and the line of an operation, both levels: the table is read from its start. */
void find_line(const struct sc_prog *program, const uint8_t *lines, const char *names, uint32_t operation,
    struct sc_err *error)
{
    uint32_t at = 0, file = 0;
    int32_t line = 0;
    for (uint32_t i = 0; i + 1u < program->line_bytes; i += 2u) {
        if (lines[i] == LINE_FILE) {
            file = lines[i + 1u];
            line = 0;
            continue;
        }
        at += lines[i];
        if (at > operation)
            break;
        line += (int8_t)lines[i + 1u];
    }
    error->line = (uint16_t)line;
    const char *name = file < program->file_count ? names : "";
    for (; file && *name; file--)
        while (*name++)
            ;
    uint32_t i = 0;
    for (; name[i] && i + 1u < sizeof error->file; i++)
        error->file[i] = name[i];
    error->file[i] = 0;
}

/* Level 2's part of sc_where. */
void where_full(const struct sc_prog *program, const struct sc_inst *instance, int result, struct sc_err *error)
{
    const struct machine *const machine = (const struct machine *)(const void *)((const char *)instance + MACHINE_AT);
    const int has_words = result == SC_E_THROWN || result == SC_E_RESULT;
    for (uint32_t i = 0; has_words && i < sizeof error->name; i++)
        error->name[i] = machine->error_words[i];
    if (!machine->error_at)
        return;
    const char *const names = FILE_NAMES_OF(program);
    find_line(program, LINES_OF(program), names, machine->error_at, error);
}
