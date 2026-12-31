/*
 * SCRIPT's reader: the files, the room they are read in, the errors, and sc_compile, which leads all of it (2.13,
 * script.h, script_reader.h). Bank 2, leaf code, run by the disk task only: it calls nobody but the caller's card
 * functions.
 *
 * THE STACK. The disk task has 8 KB, too little for brackets 64 deep: the reader runs on one of its own at the room's
 * end, and goes back to the task's for each of the card's functions. Nothing minds: the switch between tasks,
 * 0x08088054, saves to PSP wherever it points, and 0x08088ff4 which picks the next one looks at no stack.
 */
#include "scripts/script_reader.h"

#ifndef __arm__
struct reader *reader;
#endif

/* ---- small things ---- */
uint32_t text_length(const char *text)
{
    uint32_t length = 0;
    while (text[length])
        length++;
    return length;
}

/* Either is allowed in a path. */
static int is_slash(char letter)
{
    return letter == '/' || letter == '\\';
}

/* The part of a path after its folders. */
const char *file_name(const char *path)
{
    const char *name = path;
    for (; *path; path++)
        if (is_slash(*path))
            name = path + 1;
    return name;
}

/* At most `room` bytes with the zero. */
static void copy_text(char *to, const char *from, uint32_t length, uint32_t room)
{
    uint32_t i = 0;
    for (; i < length && i + 1u < room && from[i]; i++)
        to[i] = from[i];
    to[i] = 0;
}

/* ---- errors ---- */
static const uint8_t the_end[1] = {TK_END};

/* Nothing has gone wrong yet. */
static void clear_error(struct sc_err *error)
{
    error->code = SC_OK;
    error->unused = 0;
    error->line = 0;
    error->file[0] = 0;
    error->name[0] = 0;
}

/* It was only an attempt. */
void forget_error(void)
{
    reader->failed = 0;
    clear_error(reader->error);
}

/* The script is refused, for good: the first fault is the one that is told. All words read as the end from here on, so
   whoever is reading comes back by itself. */
NEVER_INLINE void refuse(unsigned code, const char *text, uint32_t length)
{
    struct sc_err *const error = reader->error;
    if (!reader->failed) {
        const int is_this_word = text == reader->word.text && length;
        reader->failed = 1;
        error->code = (uint8_t)code;
        error->line = is_this_word ? reader->word.line : reader->word.previous_line;
        copy_text(error->name, text, length, sizeof error->name);
        copy_text(error->file, file_name(reader->files[reader->file].path), SC_PATH, sizeof error->file);
    }
    reader->word.next = reader->word.start = the_end;
    reader->word.kind = T_END;
    reader->word.known = 0;
    reader->letter = reader->letters_end;
    reader->file_ended = 1;
}

/* .. the word is a sign or a number: what stands for it in the message. */
static void refuse_sign(unsigned code, const char *text)
{
    reader->word.previous_line = reader->word.line;
    refuse(code, text, 4);
}

/* .. the word the reader is at is the one at fault. */
NEVER_INLINE void refuse_here(unsigned code)
{
    const uint32_t kind = reader->word.kind;
    char sign[5];
    switch (kind) {
    case T_END:
    case T_NAME:
    case T_TEXT: refuse(code, reader->word.text, reader->word.length); return;
    case T_NUM: refuse_sign(code, "123"); return;
    case T_PARAMS: refuse_sign(code, "("); return;
    case T_LIST_PATTERN: refuse_sign(code, "["); return;
    case T_OBJECT_PATTERN: refuse_sign(code, "{"); return;
    case T_HEAD:
    case T_MID:
    case T_TAIL: refuse_sign(code, "`"); return;
    }
    for (unsigned i = 0; i < 4u; i++)
        sign[i] = (char)(kind >> 8u * i);
    if (kind != SIGN_DOTS && kind & SIGN_LOOSE)
        sign[2] = 0;
    sign[4] = 0;
    refuse_sign(code, sign);
}

/* .. a name read before is. */
NEVER_INLINE void refuse_id(unsigned code, uint32_t id)
{
    const struct name *const name = name_record(id);
    refuse(code, name->letters, name->length);
}

/* ---- the caller's functions, on the caller's stack ---- */
typedef int (*card_function)(void *context, const void *data, uint32_t length);
#ifdef __arm__
/* function(context, data, length) with the stack at `stack`; back on this one afterwards. */
__attribute__((naked, noinline)) static int call_on_stack(void *stack, card_function function, void *context,
    const void *data, uint32_t length)
{
    (void)stack;
    (void)function;
    (void)context;
    (void)data;
    (void)length;
    __asm__("push {r4, lr}\n"
            "mov r4, sp\n"
            "ldr r12, [sp, #8]\n"
            "mov sp, r0\n"
            "mov lr, r1\n"
            "mov r0, r2\n"
            "mov r1, r3\n"
            "mov r2, r12\n"
            "blx lr\n"
            "mov sp, r4\n"
            "pop {r4, pc}\n");
}
#else
/* On a computer: the reader's own stack there is as big as anybody wants. */
static int call_on_stack(void *stack, card_function function, void *context, const void *data, uint32_t length)
{
    (void)stack;
    return function(context, data, length);
}
#endif

/* One of the caller's functions, on the task's own stack: nobody knows how deep it goes. */
static int call_card(void *function, const void *data, uint32_t length)
{
    return call_on_stack(reader->task_stack, (card_function)function, reader->card->ctx, data, length);
}

#define WORK_AT_ONCE 40000

/* Counts the reader's work, and calls card->work when there has been enough. It may tell the reader to stop. */
NEVER_INLINE void let_others_work(uint32_t work)
{
    if (reader->patience < 0) /* it has been told to stop */
        return;
    reader->patience -= (int32_t)work;
    if (reader->patience >= 0)
        return;
    reader->patience = WORK_AT_ONCE;
    const int stop = reader->card->work ? call_card((void *)reader->card->work, 0, 0) : 0;
    if (stop) {
        reader->failed = 0;
        refuse((unsigned)stop, "", 0);
        reader->patience = -1;
    }
}

/* ---- the room, the names ---- */
NEVER_INLINE int refuse_room(void)
{
    refuse(SC_E_ROOM, "", 0);
    return 0;
}

/* Bytes for a name or a table, down from the end of the room, all 0. */
NEVER_INLINE void *take_room(uint32_t bytes)
{
    const uint32_t lost_to_a_whole_8 = 7;
    if (!is_free(reader->floor ? reader->floor : reader->low, reader->high, bytes + lost_to_a_whole_8))
        return 0;
    char *const to = (char *)((uintptr_t)(reader->high - bytes) & ~(uintptr_t)7);
    reader->high = to;
    for (uint32_t *half = (uint32_t *)(void *)to; (char *)half < to + bytes; half++) {
        *half = 0;
        if (!((uintptr_t)half & 1023u))
            let_others_work(1024u * 2u);
    }
    let_others_work(60);
    return to;
}

/* Which of the lists of names these letters are in. */
static uint32_t head_of(const char *text, uint32_t size, uint32_t start)
{
    const uint32_t count = size < HEAD_LETTERS ? size : HEAD_LETTERS;
    uint32_t sum = start;
    for (uint32_t i = 0; i < count; i++)
        sum = sum * 33u + (uint8_t)text[i];
    return (sum ^ sum >> 11) % NAME_HEADS;
}

/* The name of these bytes, if there is one. */
static uint32_t find_name(uint32_t id, const char *text, uint32_t length, uint32_t size)
{
    uint32_t seen = 0;
    while (id) {
        const struct name *name = name_record(id);
        uint32_t i = 0;
        while (name->length == length && i < size && name->letters[i] == text[i])
            work_in_text(i++, 12);
        if (name->length == length && i == size)
            break;
        id = name->next;
        seen++;
    }
    let_others_work(200u + 40u * seen); /* .. with what intern_bytes does itself */
    return id;
}

/* A name, or (length IS_NUMBER) the 8 bytes of a number. */
static NEVER_INLINE uint32_t intern_bytes(const char *text, uint32_t length)
{
    const int is_number = length == IS_NUMBER;
    const uint32_t size = is_number ? 8u : length;
    uint16_t *const head = &reader->name_heads[head_of(text, size, length)];
    const uint32_t found = find_name(*head, text, length, size), id = reader->name_count + 1u;
    if (found)
        return found;
    if (id > 0xffffu)
        refuse(SC_E_BIG, "", 0);
    struct name *const name = reader->failed ? 0 : take_room(sizeof *name + size + !is_number);
    struct name ***const chunk = &reader->name_chunks[id / NAMES_A_CHUNK];
    if (name && !*chunk)
        *chunk = take_room(NAMES_A_CHUNK * sizeof(struct name *));
    if (reader->failed)
        return 0;
    reader->name_count = id;
    (*chunk)[id % NAMES_A_CHUNK] = name;
    name->next = *head;
    name->id = (uint16_t)id;
    name->length = (uint16_t)length;
    *head = (uint16_t)id;
    for (uint32_t i = 0; i < size; i++) {
        name->letters[i] = text[i];
        work_in_text(i, 8);
    }
    return id;
}

/* The names since there were `count` are given back, the last one first: what they are written in is about to be
   used again. */
static NEVER_INLINE void forget_names_after(uint32_t count)
{
    for (; reader->name_count > count; reader->name_count--) {
        const struct name *const name = name_record(reader->name_count);
        const uint32_t size = name->length == IS_NUMBER ? 8u : name->length;
        work_in_loop(reader->name_count, 100);
        reader->name_heads[head_of(name->letters, size, name->length)] = name->next;
    }
    for (uint32_t chunk = count / NAMES_A_CHUNK + 1u; chunk < NAME_CHUNKS; chunk++)
        reader->name_chunks[chunk] = 0;
}

/* A name's or a text's number: the one it has, or a new one. */
uint32_t intern_name(const char *text, uint32_t length)
{
    if (length < IS_NUMBER)
        return intern_bytes(text, length);
    refuse(SC_E_BIG, "", 0);
    return 0;
}

/* .. a number's, by its bits. */
uint32_t intern_number(uint32_t low, uint32_t high)
{
    const uint32_t halves[2] = {low, high};
    return intern_bytes((const char *)halves, IS_NUMBER);
}

/* The number a record of this kind holds. */
double number_of(const struct name *name)
{
    const uint32_t *const halves = (const uint32_t *)(const void *)name->letters;
    return (union number_bits){.half = {halves[0], halves[1]}}.number;
}

/* ---- the files' text ---- */
/* What is left in the window to its start, the next piece after it, zeros at the end. */
NEVER_INLINE void refill_window(void)
{
    uint32_t count = 0;
    while (reader->letter < reader->letters_end)
        reader->window[count++] = *reader->letter++;
    if (!reader->file_ended) {
        const int read = call_card((void *)reader->card->read, reader->window + count, SC_PIECE);
        if (read < 0 || read > (int)SC_PIECE) {
            refuse(read < 0 ? (unsigned)-read : SC_E_CARD, "", 0);
            return;
        }
        reader->file_ended = !read;
        count += (uint32_t)read;
        reader->letter_count += (uint32_t)read;
        if (reader->letter_count > SC_TEXT_MAX) {
            refuse(SC_E_LENGTH, "", 0);
            return;
        }
    }
    reader->letter = reader->window;
    reader->letters_end = reader->window + count;
    for (uint32_t i = 0; i < 4u; i++)
        reader->window[count + i] = 0;
}

/* Its first word is the next one. */
void start_file(uint32_t file)
{
    reader->file = file;
    reader->imports_seen = 0;
    reader->word.next = reader->files[file].words;
    reader->word.next_line = reader->word.line = 1;
    if (!reader->failed)
        next_word();
}

/* The text at the window, whole -> the words of `file`. */
static void cut_words(uint32_t file)
{
    struct file *const to = &reader->files[file];
    reader->file = file;
    reader->word.next_line = reader->word.line = reader->word.previous_line = 1;
    reader->template_depth = 0;
    reader->open_braces = 0;
    to->words = (const uint8_t *)reader->low;
    while (cut_word())
        let_others_work(400);
    if (reader->failed)
        return;
    *reader->low++ = TK_END;
    to->word_bytes = (uint32_t)((const uint8_t *)reader->low - to->words);
}

/* The file just opened. */
static void cut_open_file(uint32_t file)
{
    reader->letter = reader->letters_end = reader->window;
    reader->file_ended = 0;
    refill_window();
    cut_words(file);
}

/* A text in memory (one of script_library.h's), three zeros after it: they are one file more together, which nobody
   can import. */
void cut_library(const char *text, uint32_t length)
{
    const uint32_t file = reader->file_count;
    const uint8_t *const first_words = reader->files[file].words;
    const int is_first = !reader->library_count;
    reader->library_count = 1;
    reader->file_order[file] = (uint8_t)file;
    reader->letter = text;
    reader->letters_end = text + length;
    reader->file_ended = 1;
    if (!is_first)
        reader->low--; /* over the end of those before */
    cut_words(file);
    if (is_first)
        return;
    reader->files[file].word_bytes = (uint32_t)((const uint8_t *)reader->low - first_words);
    reader->files[file].words = first_words;
}

/* ---- the files' paths ---- */
/* The folder of path `from` -> to: its length. */
static uint32_t copy_folder(char *to, const char *from)
{
    uint32_t length = 0;
    for (uint32_t i = 0; from[i]; i++) {
        to[i] = from[i];
        if (is_slash(from[i]))
            length = i + 1u;
    }
    return length;
}

/* `path`, asked for by the file `from` (0: a whole path) -> to, whole, folders worked out: its length; 0: there is
   no such place. */
static NEVER_INLINE uint32_t join_path(char *to, const char *from, const char *path, uint32_t length)
{
    const int is_near = from && length && !is_slash(path[0]);
    uint32_t end = is_near ? copy_folder(to, from) : 0;
    if (!end)
        to[end++] = '\\';
    for (uint32_t i = 0, next; i < length; i = next + 1u) {
        next = i;
        while (next < length && !is_slash(path[next]))
            next++;
        const uint32_t size = next - i;
        const int is_here = size == 0 || (size == 1u && path[i] == '.');
        const int is_above = size == 2u && path[i] == '.' && path[i + 1u] == '.';
        if (is_here)
            continue;
        if (is_above) {
            if (end < 2u)
                return 0;
            do
                end--;
            while (!is_slash(to[end - 1u]));
            continue;
        }
        const int has_more = next < length;
        if (end + size + (uint32_t)has_more + 1u > SC_PATH) /* a \ after it, a zero */
            return 0;
        while (i < next)
            to[end++] = path[i++];
        if (has_more)
            to[end++] = '\\';
    }
    to[end] = 0;
    return end;
}

/* a for A. */
static int lower_case(char letter)
{
    return letter >= 'A' && letter <= 'Z' ? letter + 32 : letter;
}

/* The card does not tell capitals apart. */
static int is_same_path(const char *one, const char *other)
{
    while (*one && lower_case(*one) == lower_case(*other)) {
        one++;
        other++;
    }
    return !*one && !*other;
}

/* Which file it is already; file_count: a new one. */
static uint32_t known_path(const char *path)
{
    uint32_t file = 0;
    while (file < reader->file_count && !is_same_path(reader->files[file].path, path))
        file++;
    return file;
}

/* Asks the caller for the file, if there may be one more. */
static int open_path(const char *path)
{
    if (reader->file_count >= SC_FILES)
        return SC_E_FILES;
    return call_card((void *)reader->card->open, path, 0);
}

/* The file `path` that file `from` asks for -> its number, opened if it is a new one; -1: an error. The ending it
   names is tried first, then the others. */
static NEVER_INLINE int find_file(const char *from, const char *path, uint32_t length)
{
    static const char endings[3][6] = {".ts", ".js", ".d.ts"};
    char *const whole = reader->files[reader->file_count].path; /* one place more than there can be files */
    uint32_t end = join_path(whole, from, path, length), first = 0;
    int result = SC_E_NOFILE;
    if (end > 3u && whole[end - 3u] == '.' && lower_case(whole[end - 1u]) == 's') {
        const int kind = lower_case(whole[end - 2u]);
        first = kind == 'j';
        if (kind == 'j' || kind == 't')
            end -= 3u;
    }
    for (uint32_t i = 0; end && i < (from ? 3u : 1u) && result == SC_E_NOFILE; i++) {
        const char *const ending = endings[i < 2u ? i ^ first : i]; /* first: the first two change places */
        if (end + text_length(ending) >= SC_PATH)
            continue;
        copy_text(whole + end, ending, 6, 6);
        const uint32_t known = known_path(whole);
        if (known < reader->file_count)
            return (int)known;
        result = open_path(whole);
    }
    if (!result)
        return (int)reader->file_count++;
    refuse((unsigned)result, path, length);
    return -1;
}

/* ---- what the files ask for ---- */
/* After `import` or `export`: up to its "./x" -> 1: it is there, and brings more than types. */
static NEVER_INLINE int find_import_path(unsigned statement)
{
    int only_types = 0;
    if (accept_word(W_TYPE)) {
        const int is_name = reader->word.kind == T_NAME && reader->word.known != W_FROM;
        only_types = reader->word.kind == '{' || reader->word.kind == '*' || is_name;
    }
    if (statement == W_EXPORT && reader->word.kind != '{' && reader->word.kind != '*')
        return 0;
    for (;;) {
        const uint32_t kind = reader->word.kind;
        const int ends_line = reader->word.new_line && statement == W_EXPORT;
        if (kind == '{')
            skip_brackets();
        else if (kind == '*' || kind == ',' || (kind == T_NAME && reader->word.known != W_FROM && !ends_line))
            next_word();
        else
            break;
    }
    accept_word(W_FROM);
    return !only_types && reader->word.kind == T_TEXT;
}

/* At the "./x" of an import: the file, read at once if it is new, for one is open at a time. */
static NEVER_INLINE void add_import(uint32_t file)
{
    const struct word *const word = &reader->word;
    const struct bookmark back = bookmark_here();
    const uint32_t files = reader->file_count;
    struct import import = {word->text, word->line, (uint8_t)(word->length > 255u ? 255u : word->length), 0};
    if (reader->import_count >= IMPORT_MAX) {
        refuse(SC_E_FILES, "", 0);
        return;
    }
    const int found = find_file(reader->files[file].path, word->text, word->length);
    if (found < 0)
        return;
    import.file = (uint8_t)found;
    reader->imports[reader->import_count++] = import;
    if (reader->file_count > files) {
        cut_open_file((uint32_t)found);
        reader->file = file;
        return_to(&back);
    }
    next_word();
}

/* The files that `file` asks for: `import .. from "./x"`, `export .. from "./x"`. */
static NEVER_INLINE void find_imports(uint32_t file)
{
    int depth = 0;
    reader->files[file].first_import = (uint8_t)reader->import_count;
    start_file(file);
    while (reader->word.kind != T_END) {
        const unsigned statement = reader->word.known;
        depth += nesting(reader->word.kind);
        next_word();
        if (!depth && (statement == W_IMPORT || statement == W_EXPORT) && find_import_path(statement))
            add_import(file);
    }
    reader->files[file].import_count = (uint8_t)(reader->import_count - reader->files[file].first_import);
}

/* The first of a file's imports that has no place in the order yet; 0: all have. */
static const struct import *unread_import(uint32_t number)
{
    const struct file *file = &reader->files[number];
    for (uint32_t i = 0; i < file->import_count; i++) {
        const struct import *import = &reader->imports[file->first_import + i];
        if (!reader->files[import->file].ordered)
            return import;
    }
    return 0;
}

/* Every file left waits for another one: a circle is told, by one of its imports. */
static void refuse_circle(void)
{
    uint32_t file = 0;
    while (reader->files[file].ordered)
        file++;
    const struct import *import = unread_import(file);
    for (uint32_t i = 0; i < SC_FILES; i++) { /* from one to the next: into the circle */
        file = import->file;
        import = unread_import(file);
    }
    reader->file = file;
    reader->word.previous_line = import->line;
    refuse(SC_E_CIRCLE, import->path, import->length);
}

/* In which order the files are read: each after those it imports. */
static NEVER_INLINE void order_files(void)
{
    for (uint32_t i = 0; i < reader->file_count && !reader->failed; i++) {
        uint32_t file = 0;
        while (file < reader->file_count && (reader->files[file].ordered || unread_import(file)))
            file++;
        if (file == reader->file_count) {
            refuse_circle();
            return;
        }
        reader->files[file].ordered = 1;
        reader->file_order[i] = (uint8_t)file;
    }
}

/* The script, then all it imports, each cut into words once; then their order. */
static NEVER_INLINE void read_files(const char *path)
{
    const char *const name = file_name(path);
    if (find_file(0, path, text_length(path)) < 0) {
        copy_text(reader->error->name, name, SC_PATH, sizeof reader->error->name);
        reader->error->file[0] = 0;
        return;
    }
    cut_open_file(0);
    for (uint32_t file = 0; file < reader->file_count && !reader->failed; file++)
        find_imports(file);
    order_files();
}

/* ---- all of it ---- */
/* The words of all files, without the holes the first pass left, down to the room's start -> how many bytes. */
static uint32_t squeeze_words(uint32_t files)
{
    uint8_t *to = (uint8_t *)reader->room;
    for (uint32_t i = 0; i < files; i++) {
        struct file *const file = &reader->files[i];
        const uint8_t *from = file->words, *const end = from + file->word_bytes;
        file->words = to;
        while (from < end) {
            const unsigned token = *from, size = token_size(token); /* asked once: `to` may be right behind it */
            for (unsigned byte = 0; byte < size && token != TK_PAD; byte++)
                *to++ = from[byte];
            from += size;
            let_others_work(40);
        }
        file->word_bytes = (uint32_t)(to - file->words);
    }
    return (uint32_t)(to - (uint8_t *)reader->room);
}

/* .. and up against `high`: what is read is behind the operations being written. In the order they are read, when
   there is the space to sort them. */
static NEVER_INLINE void move_words_up(void)
{
    const uint32_t files = reader->file_count + reader->library_count, size = squeeze_words(files);
    const int is_sorted = (uint32_t)(reader->high - reader->room) > 2u * size;
    uint8_t *to = (uint8_t *)reader->high;
    for (uint32_t i = files; i--;) {
        struct file *const file = &reader->files[is_sorted ? reader->file_order[i] : i];
        for (uint32_t byte = file->word_bytes; byte--;) {
            *--to = file->words[byte];
            if (!(byte & 1023u))
                let_others_work(8192);
        }
        file->words = to;
    }
    reader->low = reader->room;
    reader->high = (char *)to;
}

#ifndef READER_STACK
#define READER_STACK 0x4000u
#endif
#define STACK_KEPT 0x600u /* what the deepest functions need, that look at nothing */

/* sc_compile's work, on its own stack. */
static int read_script(void *context, const void *path, uint32_t length)
{
    (void)context;
    (void)length;
    reader->stack_end = stack_now() - (READER_STACK - STACK_KEPT);
    for (const char *word = known_word_list(); *word; word += text_length(word) + 1u) {
        intern_name(word, text_length(word));
        let_others_work(300);
    }
    read_files(path);
    if (!reader->failed)
        first_reading();
    if (reader->failed)
        return 0;
    move_words_up();
    char *const high = reader->high;
    const uint32_t names = reader->name_count;
    const int is_done = level_1() || reader->patience < 0;
    if (is_done || reader->error->code == SC_E_ROOM) /* a program depends on its text, not on the room */
        return 0;
    forget_error();
    forget_names_after(names);
    reader->low = reader->room;
    reader->high = high;
    level_2();
    return 0;
}

#define LEAST_ROOM 0x2000u /* for the words' own names */
/* What the card's functions may not touch of the task's stack: call_on_stack's own registers and sc_compile's frame. */
#define TASK_STACK_USED 64u

/* The room is noise: the state, all but the window, starts at 0. */
static void clear_reader(void)
{
    for (uint32_t *half = (uint32_t *)(void *)reader; half < (uint32_t *)(void *)reader->window; half++)
        *half = 0;
}

/* The reader's state and stack go to the end of the room; the rest of the work is read_script()'s, on that stack. */
int sc_compile(void *room, uint32_t size, const char *path, const struct sc_card *card, struct sc_err *error)
{
    struct reader *const others = reader; /* r7 is the caller's */
    struct sc_prog *const program = room;
    clear_error(error);
    size &= ~7u;
    if (size >= sizeof *program)
        program->magic = 0;
    if (size < sizeof(struct reader) + READER_STACK + LEAST_ROOM)
        return error->code = SC_E_ROOM;
    char *const stack = (char *)room + size - READER_STACK;
    reader = (struct reader *)(void *)(stack - ((sizeof(struct reader) + 7u) & ~7u));
    clear_reader();
    reader->card = card;
    reader->error = error;
    reader->patience = WORK_AT_ONCE;
    reader->room = reader->low = room;
    reader->high = (char *)reader;
    reader->word.next = the_end;
    list_signs();
    reader->task_stack = (void *)(((uintptr_t)stack_now() - TASK_STACK_USED) & ~(uintptr_t)7);
    call_on_stack(stack + READER_STACK, read_script, 0, path, 0);
    if (error->code)
        program->magic = 0;
    reader = others;
    return error->code;
}
