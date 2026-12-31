/*
 * SCRIPT (2.13), one script read from the card and made ready to play (scr_load.h).
 *
 * It is a job beside the disk task's own work, on a stack of its own. The reader comes by at least every 100,000
 * instructions (struct sc_card's `work`), and so does the job after each opening and each READ_BYTES of the card:
 * there it stands still and the task's loop goes round. The streams' reads, the WAVs' openings, the exchanges of
 * clips and sequences all come before its next step, as between two file commands. The GUI has its half of the time
 * as ever: one priority, a slice a millisecond.
 */
#include "scripts/scr_card.h"

#define fw_look_for_card ((void (*)(void *))FW_FUNCTION(0x08042c90))   /* mounted again if it does not answer */

#define ROOM_LEAST (0x6000u + READ_BYTES)  /* with less than this nothing is tried */
#define IMPORTS_BYTES 0x4000u              /* room for imports, beside as much as the script itself */
#define SAVED_WORDS 26u                    /* what switch_stack keeps */

/* Keeps this stack in *save and goes on where the other one stood still */
__attribute__((naked, noinline)) static void switch_stack(uint32_t *save, uint32_t other)
{
    (void)save;
    (void)other;
    __asm__("push {r3-r11, lr}\n\t"
            "vpush {d8-d15}\n\t"
            "mov r2, sp\n\t"
            "str r2, [r0]\n\t"
            "mov sp, r1\n\t"
            "vpop {d8-d15}\n\t"
            "pop {r3-r11, pc}");
}

/* The GUI has chosen another script since this one began */
static int another_chosen(const struct loader *loader)
{
    const unsigned chosen = READ_NOW(loader->chosen);
    return chosen && chosen != loader->job.number + 1u && loader->script[chosen - 1u].state == SCR_WAIT;
}

/* The disk task's loop goes round once -> SC_OK: go on; SC_E_CANCEL: nobody waits for this any more, or something
   else comes first; SC_E_CARD: its 5 s are over, card and reader together */
int scr_halt(void *context)
{
    struct loader *loader = context;
    switch_stack(&loader->job.job_stack, loader->job.task_stack);
    if (loader->job.kind == JOB_COPY)
        return SC_OK;                      /* it comes before everything else, and takes the time it takes */
    const struct script *script = &loader->script[loader->job.number];
    if (loader->job.stop || READ_NOW(script->generation) != loader->job.generation)
        return SC_E_CANCEL;
    if (loader->job.kind != JOB_LOAD)
        return SC_OK;
    if (another_chosen(loader))
        return SC_E_CANCEL;
    loader->file.late = loader->file.reading && (int32_t)(AUDIO_BLOCKS - script->since) > FIVE_SECONDS;
    return loader->file.late ? SC_E_CARD : SC_OK;
}

/* ---- the card, as the reader sees it (script.h struct sc_card) */
/* Whatever is open is closed */
static void close_file(struct file *file)
{
    if (file->open)
        fw_f_close(file->fil);
    file->open = 0;
    file->kept = 0;
}

/* One try -> FatFs's answer */
static int try_open(struct file *file, const char *path)
{
    close_file(file);
    for (unsigned word = 0; word < FIL_BYTES / 4u; word++)
        *(volatile uint32_t *)&file->fil[word] = 0;
    const int answer = fw_f_open(file->fil, path, FA_READ);
    file->open = answer == FR_OK;
    return answer;
}

/* Opens a file of the script. A card that does not answer is looked for again, once a script: it may have been taken
   out and put back */
int scr_open_file(void *context, const char *path)
{
    struct loader *loader = context;
    struct file *file = &loader->file;
    if (file->kept) {
        file->kept = 0;
        return SC_OK;
    }
    for (;;) {
        const int answer = try_open(file, path), result = scr_halt(loader);
        if (result != SC_OK)
            return result;
        if (answer == FR_OK)
            break;
        if (answer >= FR_NO_FILE && answer <= FR_DENIED)   /* (DENIED: it is a folder) */
            return SC_E_NOFILE;
        if (file->mounted)
            return SC_E_CARD;
        file->mounted = 1;
        fw_look_for_card(CARD);
    }
    file->left = file->fil[FIL_SIZE_LOW];
    file->have = 0;
    file->at = 0;
    return file->fil[FIL_SIZE_HIGH] || file->left > SC_TEXT_MAX ? SC_E_LENGTH : SC_OK;
}

/* The next piece of the file, through the disk task's buffer. It is copied before anybody else has that */
static int next_piece(struct loader *loader)
{
    struct file *file = &loader->file;
    const uint32_t bytes = file->left < READ_BYTES ? file->left : READ_BYTES;
    uint32_t got = 0;
    const int answer = fw_f_read(file->fil, DISK_BUFFER, bytes, &got);
    const int whole = answer == FR_OK && got == bytes;
    if (whole)
        fw_memcpy(file->piece, DISK_BUFFER, bytes);
    const int result = scr_halt(loader);
    if (result != SC_OK)
        return result;
    file->left -= bytes;
    file->have = bytes;
    file->at = 0;
    return whole ? SC_OK : SC_E_CARD;
}

/* Up to `bytes` of the file -> how many; 0 at its end */
int scr_read_file(void *context, char *to, uint32_t bytes)
{
    struct loader *loader = context;
    struct file *file = &loader->file;
    if (file->at == file->have) {
        if (!file->left)
            return 0;
        const int result = next_piece(loader);
        if (result != SC_OK)
            return -result;
    }
    if (bytes > file->have - file->at)
        bytes = file->have - file->at;
    fw_memcpy(to, file->piece + file->at, bytes);
    file->at += bytes;
    return (int)bytes;
}

/* ---- the job's work. An error is answered, its words in `text` */
/* The reader's room: `bytes` of it, its end for the card's pieces -> the program at its start */
static int compile_in(struct loader *loader, const char *path, uint32_t bytes, const struct sc_card *card,
                      void **room, struct sc_err *error)
{
    *room = bytes >= ROOM_LEAST ? scr_memory_take(bytes) : 0;
    if (!*room)
        return SC_E_ROOM;
    const uint32_t reader = bytes - READ_BYTES;
    loader->file.piece = (uint8_t *)*room + reader;
    const int result = sc_compile(*room, reader, path, card, error);
    if (result != SC_OK) {
        scr_memory_give(*room);
        *room = 0;
    }
    return result;
}

/* The files of the script at `path` -> SC_OK: its program is at the start of *room, which the caller gives back. Else
   *error has the words, if its code is not 0. The first room is ample for a file of this size and as much again that
   it imports, so that the rest of the memory is there for whatever else wants some meanwhile. If the reader needs more
   (a text of classes and nothing else takes 2.7 bytes a letter) it gets the most there is, and so does a long one at
   once */
int scr_compile(struct loader *loader, const char *path, const struct sc_card *card, void **room, struct sc_err *error)
{
    error->code = 0;
    int result = scr_open_file(loader, path);
    if (result != SC_OK)
        return result;
    loader->file.kept = 1;
    const uint32_t ample = (SC_ROOM(2u * loader->file.left + IMPORTS_BYTES) + READ_BYTES + 15u) & ~15u;
    const uint32_t most = scr_memory_most();
    result = compile_in(loader, path, ample < most ? ample : most, card, room, error);
    if (result == SC_E_ROOM && ample < most)
        result = compile_in(loader, path, most, card, room, error);
    return result;
}

/* The program of the script's files, in its own place */
static int read_program(struct loader *loader, const struct sc_card *card, struct sc_prog **program,
                        char text[SCR_TEXT])
{
    const struct script *script = &loader->script[loader->job.number];
    struct sc_err error;
    void *room;
    int result = scr_compile(loader, script->path, card, &room, &error);
    if (result == SC_OK) {
        *program = scr_memory_settle(room, scr_halt, loader, &result);
        if (result != SC_OK)
            scr_own_error(script, (unsigned)result, text);
    } else if (error.code)
        sc_error_text(&error, text);
    else
        scr_own_error(script, (unsigned)result, text);
    return result;
}

/* An instance, run up to its first call */
static int make_instance(struct loader *loader, const struct sc_prog *program, const struct sc_card *card,
                         struct sc_inst **made, char text[SCR_TEXT])
{
    const struct job *job = &loader->job;
    struct sc_inst *instance = scr_memory_take(program->inst);
    if (!instance) {
        scr_own_error(&loader->script[job->number], SC_E_ROOM, text);
        return SC_E_ROOM;
    }
    const uint32_t seed = AUDIO_BLOCKS * 0x9e3779b1u + job->number * 17u + job->pad;
    const int result = sc_init(program, instance, seed | 1u, SC_INIT_STEPS, card);
    if (result == SC_OK) {
        *made = instance;
        return result;
    }
    if (result != SC_E_CANCEL) {
        struct sc_err error;
        sc_where(program, instance, result, &error);
        sc_error_text(&error, text);
    }
    scr_memory_give(instance);
    return result;
}

/* What a script is made of, or why there is nothing of it: SC_E_* and the words for it */
struct parts {
    struct sc_prog *program;
    void *curve;
    struct sc_inst *instance;
    int result;
    char text[SCR_TEXT];
};

/* All of it but its other instances. The first one belongs to the load: an error in the files' own lines is the
   load's */
static int make_parts(struct loader *loader, const struct sc_card *card, struct parts *parts)
{
    const unsigned number = loader->job.number;
    loader->file.reading = 1;
    const int result = read_program(loader, card, &parts->program, parts->text);
    close_file(&loader->file);
    loader->file.reading = 0;
    if (result != SC_OK)
        return result;
    if (scr_curved(parts->program)) {
        parts->curve = scr_memory_take(SCR_CURVE_BYTES);
        if (!parts->curve) {
            scr_own_error(&loader->script[number], SC_E_ROOM, parts->text);
            return SC_E_ROOM;
        }
    }
    const uint32_t wanted = scr_insts(number, parts->program) & ALL_INSTANCES;
    loader->job.pad = wanted ? (uint8_t)__builtin_ctz(wanted) : SCR_ALL;
    return make_instance(loader, parts->program, card, &parts->instance, parts->text);
}

/* The script begins to play. In the critical section: the audio task finds all of it */
static void hand_over(struct loader *loader, struct script *script, const struct parts *parts)
{
    const struct job *job = &loader->job;
    scr_begins(job->number, parts->program, parts->curve);
    script->program = parts->program;
    script->curve = parts->curve;
    script->text[0] = 0;
    loader->ready.inst[job->number][job->pad] = parts->instance;
    MEMORY_BARRIER();
    script->state = SCR_READY;
    loader->ready.prog[job->number] = parts->program;
}

/* The files say what they said when the program that plays was made of them. That one stays in memory as long as a job
   runs */
static int same_program(const struct sc_prog *old, const struct sc_prog *new)
{
    if (!old || !new || old->size != new->size)
        return 0;
    const uint32_t *one = (const void *)old, *other = (const void *)new;
    for (uint32_t word = 0; word < old->size / 4u; word++)
        if (one[word] != other[word])
            return 0;
    return 1;
}

/* A script that waited is ready, or an error. In the critical section -> 1: the parts are its own now */
static int end_load(struct loader *loader, struct script *script, const struct parts *parts)
{
    if (parts->result == SC_OK)
        hand_over(loader, script, parts);
    else if (parts->result == SC_E_CANCEL)
        script->state = SCR_WAIT;
    else
        scr_failed(loader, loader->job.number, parts->text);
    return parts->result == SC_OK;
}

/* A script that plays was read once more: what the files say now, or its error, takes its place, unless it is the same.
   No memory for both: it is read as one that is not there, in what is left of its 5 s. In the critical section -> 1:
   the parts are its own now */
static int end_again(struct loader *loader, struct script *script, const struct parts *parts, int same)
{
    const uint32_t since = script->since;
    if (parts->result == SC_E_CANCEL)
        return 0;                          /* (`again` stays: later) */
    script->again = 0;
    if (same)
        return 0;
    scr_drop_program(loader, loader->job.number);
    if (parts->result == SC_E_ROOM) {
        scr_begin_wait(script, 1);
        script->since = since;
        return 0;
    }
    return end_load(loader, script, parts);
}

/* JOB_LOAD: a script that waits becomes ready, or an error; one that plays is brought up to date. Called off, it waits
   again, unless nobody wants it any more */
static void load_script(struct loader *loader, const struct sc_card *card)
{
    const struct job *job = &loader->job;
    struct script *script = &loader->script[job->number];
    struct parts parts;
    parts.program = 0;
    parts.curve = 0;
    parts.instance = 0;
    parts.text[0] = 0;
    parts.result = make_parts(loader, card, &parts);
    if (loader->file.late)
        scr_own_error(script, SCR_E_LATE, parts.text);
    const int same = parts.result == SC_OK && same_program(script->program, parts.program);
    int taken = 0;
    fw_critical_enter();
    if (script->generation == job->generation && script->state == SCR_LOADING)
        taken = end_load(loader, script, &parts);
    else if (script->generation == job->generation && script->state == SCR_READY)
        taken = end_again(loader, script, &parts, same);
    fw_critical_leave();
    if (taken)
        return;
    scr_memory_give(parts.instance);
    scr_memory_give(parts.curve);
    scr_memory_give(parts.program);
}

/* No memory for one more instance: the script plays on where it does, and says so once. In the critical section */
static void deny_instance(struct loader *loader, struct script *script, uint32_t room, const char *text)
{
    script->denied |= 1u << loader->job.pad;
    script->denied_room = room;
    if (script->text[0])
        return;
    scr_copy_text(script->text, sizeof script->text, text);
    script->told = 0;
}

/* JOB_INSTANCE: one more pad follows a script that plays. Its program stays in memory as long as a job runs */
static void add_instance(struct loader *loader, const struct sc_card *card)
{
    const struct job *job = &loader->job;
    struct script *script = &loader->script[job->number];
    const struct sc_prog *program = script->program;
    if (!program)                          /* the GUI has let it go since */
        return;
    struct sc_inst *instance = 0;
    char text[SCR_TEXT];
    text[0] = 0;
    const uint32_t room = scr_memory_free();
    const int result = make_instance(loader, program, card, &instance, text);
    fw_critical_enter();
    const int wanted = script->generation == job->generation && script->state == SCR_READY;
    if (wanted && result == SC_OK)
        loader->ready.inst[job->number][job->pad] = instance;
    else if (wanted && result == SC_E_ROOM)
        deny_instance(loader, script, room, text);
    else if (wanted && result != SC_E_CANCEL)
        scr_failed(loader, job->number, text);
    fw_critical_leave();
    if (!wanted)
        scr_memory_give(instance);
}

/* Where a job's stack begins. It never returns: once it has ended it halts for good */
static void job_main(void)
{
    struct loader *loader = scr_loader();
    const struct sc_card card = {loader, scr_open_file, scr_read_file, scr_halt};
    if (loader->job.kind == JOB_LOAD)
        load_script(loader, &card);
    else if (loader->job.kind == JOB_INSTANCE)
        add_instance(loader, &card);
    else
        scr_pack_copy(loader);
    loader->job.kind = JOB_NONE;
    for (;;)
        switch_stack(&loader->job.job_stack, loader->job.task_stack);
}

/* The next scr_job_run begins it */
void scr_job_start(struct loader *loader, unsigned kind, unsigned number, unsigned pad)
{
    struct job *job = &loader->job;
    job->number = (uint8_t)number;
    job->pad = (uint8_t)pad;
    job->generation = loader->script[number].generation;
    job->stop = 0;
    loader->file.reading = 0;
    loader->file.open = 0;
    loader->file.kept = 0;
    loader->file.mounted = 0;
    loader->file.late = 0;
    uint32_t *stack = (uint32_t *)(void *)(loader->stack + JOB_STACK_BYTES / 8u) - SAVED_WORDS;
    stack[SAVED_WORDS - 1u] = FW_FUNCTION((uint32_t)job_main);     /* where switch_stack's pop goes */
    job->job_stack = (uint32_t)stack;
    job->kind = (uint8_t)kind;
}

/* It goes on to its next halt, or to its end (JOB_NONE) */
void scr_job_run(struct loader *loader)
{
    switch_stack(&loader->job.task_stack, loader->job.job_stack);
}
