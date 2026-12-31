/*
 * SCRIPT (2.13), the table of the project's scripts: what the GUI asks of it, what a pass of the disk task does for
 * it (scr.h; the inside: scr_load.h). Nothing here runs, and nothing is taken, before the first script ever is asked
 * for.
 *
 * A script's state: scr_use -> WAIT -> (disk task) LOADING -> READY or ERROR; READY -> STOPPED (an error while it
 * plays) -> (disk task) ERROR; from anywhere -> NONE. There it has no memory any more, but the number stays its own as
 * long as no other script needs it: a clipboard and UNDO hold numbers. A slot that names it again wakes it (scr_keep).
 * The 17th different script takes the number that was let go longest ago, and whatever still held that loses the slot.
 * Not while a Save waits, whose copy of the project holds numbers too. The GUI and the disk task take turns, the audio
 * task comes in between either, so each change is made in a critical section. Whatever takes a script away from a job
 * counts its `generation` up: the job finds that at its next halt, and gives back what it has.
 *
 * A script that plays and is chosen again is read again, as its file may have been changed on a computer. The old one
 * plays until the new one is ready, and on for good if nothing has changed (scr_file.c).
 *
 * File commands wait for a job, which has the heap they need. A project's load ends the job instead, and gets back
 * all the memory of the scripts before stock's loader is let in, which so finds the heap as if there were no SCRIPT.
 * The scripts keep their numbers until the new project's slots are there (scr_keep) or its own scripts need them: a
 * project that can not be read leaves the old one, and its scripts are read again. Pack and Clean read a whole project
 * too: the scripts are read again after them.
 *
 * The 5 s of a script are counted in audio blocks: from when the GUI chose it, or, for those of a project, from when
 * its turn comes (one that plays and is read again: too). Card and reader together: a long script may be refused while
 * the pads leave little time. The job looks at each halt, the GUI at each look: a card that never answers holds no
 * screen.
 */
#include "scripts/scr_load.h"
#include "core/j3.h"
#include "midi/pgm.h"
#include "files/saveload.h"
#include "wavetable/wt_voice.h"

#define ALS_ROOM 0x14000u
#define ANSWER_LOADED 3u                   /* a project is there: the GUI has not copied it yet */
#define fw_take_permanent ((uint32_t *(*)(uint32_t, int))FW_FUNCTION(0x0804436c))   /* never 0: out of room, it hangs */
#define PERMANENT_SPARE 0x1000u            /* what a project's load leaves, once bigproj.c has counted the block in */
#define PAD_CLIPBOARD 0x24028e00u          /* two of stock's cells: the pad that Copy or Cut took, .. */
#define PAD_BEFORE 0x24028e30u             /* .. a pad as it was before its mode changed */
#define CELL_SLOTS 0x10u                   /* a cell's list of slots, and how many (16 bits) */
#define CELL_COUNT 0x14u

/* One of a cell's modulation slots, stock's */
struct slot {
    uint32_t amount;
    uint16_t source, setting, number, unused;
};

uint8_t *j3_block_b2(void);

/* ---- the block */
/* Its part after scr_eng.c's */
struct loader *scr_loader(void)
{
    const uint8_t *j3 = j3_block_b2();
    uint8_t *block = j3 ? scr_block(j3) : 0;
    return block ? (struct loader *)(void *)(block + SCR_ENG_BYTES) : 0;
}

/* For bigproj.c: a project that has scripts needs this much more */
uint32_t scr_takes(void)
{
    return scr_loader() ? 0u : BLOCK_BYTES;
}

/* scr_use has two callers */
static int in_disk_task(void)
{
    return DISK_TASK && CURRENT_TASK == DISK_TASK;
}

/* So much permanent memory, zeroed (the power-on leaves noise there), if `spare` stays free after it; else 0. The disk
   task takes from both ends of the memory while a project loads: the room is looked at and the block taken in one go */
__attribute__((noinline)) void *scr_take_block(uint32_t bytes, uint32_t spare)
{
    volatile uint32_t *block = 0;
    fw_critical_enter();
    if (scr_memory_free() >= bytes + spare)
        block = fw_take_permanent(bytes, 1);
    fw_critical_leave();
    for (uint32_t word = 0; block && word < bytes / 4u; word++)
        block[word] = 0;
    MEMORY_BARRIER();
    return (void *)block;
}

/* The block, taken now if there is none and it can be. The disk task asks in the middle of a project's file, whose
   tree is in the heap; the GUI not while that task has the heap */
struct loader *scr_take_loader(void)
{
    uint8_t *j3 = j3_block_b2();
    if (!j3)
        return 0;
    if (!scr_block(j3)) {
        const int disk = in_disk_task();
        if (!disk && READ_NOW(j3[J3_WT + WTA_HEAP]))
            return 0;
        uint8_t *block = scr_take_block(BLOCK_BYTES, disk ? PERMANENT_SPARE : ROOM_LEFT);
        if (!block)
            return 0;
        *(uint8_t *volatile *)(void *)(j3 + J3_SCR) = block;
        EQ_LOOK(j3) = 1;               /* from now on each frame looks at the slots and at what there is to tell */
    }
    return scr_loader();
}

/* ---- names */
/* A text, cut to `size` with its zero -> its length */
unsigned scr_copy_text(char *to, unsigned size, const char *from)
{
    unsigned length = 0;
    for (; from[length] && length + 1u < size; length++)
        to[length] = from[length];
    to[length] = 0;
    return length;
}

const char *scr_file_name(const char *path)
{
    const char *name = path;
    for (; *path; path++)
        if (*path == '\\' || *path == '/')
            name = path + 1;
    return name;
}

/* ---- a script goes, or goes wrong. All of these in the critical section */
/* The audio task gets nothing of it from now on; its memory goes back later */
void scr_drop_program(struct loader *loader, unsigned number)
{
    struct script *script = &loader->script[number];
    loader->ready.prog[number] = 0;
    MEMORY_BARRIER();
    for (unsigned pad = 0; pad <= SCR_ALL; pad++) {
        scr_memory_leave(loader, loader->ready.inst[number][pad]);
        loader->ready.inst[number][pad] = 0;
    }
    scr_memory_leave(loader, script->program);
    scr_memory_leave(loader, script->curve);
    script->program = 0;
    script->curve = 0;
    script->denied = 0;
    script->again = 0;
    script->generation++;
}

/* Nobody wants it any more: only its number and its path stay */
static void let_go(struct loader *loader, unsigned number)
{
    struct script *script = &loader->script[number];
    scr_drop_program(loader, number);
    script->named = 0;
    script->fresh = 0;
    script->old = 0;
    script->text[0] = 0;
    script->asked = AUDIO_BLOCKS;
    script->state = SCR_NONE;
}

/* An error to show: `text` */
void scr_failed(struct loader *loader, unsigned number, const char *text)
{
    struct script *script = &loader->script[number];
    scr_drop_program(loader, number);
    scr_copy_text(script->text, sizeof script->text, text);
    script->told = 0;
    MEMORY_BARRIER();
    script->state = SCR_ERROR;
}

/* The words of an error that is about the script's own file: no line, no word of it */
void scr_own_error(const struct script *script, unsigned code, char *text)
{
    static const char late[] = ": over 5 s to read";
    struct sc_err error;
    if (code == SCR_E_LATE) {
        const unsigned length = scr_copy_text(text, SCR_TEXT - sizeof late + 1u, scr_file_name(script->path));
        scr_copy_text(text + length, sizeof late, late);
        return;
    }
    error.code = (uint8_t)code;
    error.line = 0;
    error.file[0] = 0;
    error.name[0] = 0;
    if (code == SC_E_NOFILE)
        scr_copy_text(error.name, sizeof error.name, scr_file_name(script->path));
    else
        scr_copy_text(error.file, sizeof error.file, scr_file_name(script->path));
    sc_error_text(&error, text);
}

/* ---- GUI task */
/* A project's load is asked for, runs, or its answer waits for the GUI: the slots are still the old project's */
static int project_comes(const struct loader *loader)
{
    if (READ_NOW(loader->project))
        return 1;
    MEMORY_BARRIER();
    const uint32_t end = ANSWER_WRITE;
    for (uint32_t at = ANSWER_READ; at != end; at++)
        if (ANSWER_KIND(at) == ANSWER_LOADED)
            return 1;
    return 0;
}

/* When the 5 s of a script that is not there yet began. One of a project that waits for its turn has all the time
   the disk task takes for the others and for file commands: only a task that does not come by any more counts */
static uint32_t waits_since(const struct loader *loader, const struct script *script)
{
    if (script->state != SCR_WAIT || script->chosen)
        return script->since;
    if (READ_NOW(loader->command) || project_comes(loader))
        return AUDIO_BLOCKS;
    const uint32_t pass = loader->last_pass;
    return (int32_t)(pass - script->since) > 0 ? pass : script->since;
}

/* It plays, and is read again beside that */
static int is_read_again(const struct loader *loader, unsigned number)
{
    const struct job *job = &loader->job;
    return READ_NOW(loader->script[number].again) && job->kind == JOB_LOAD && READ_NOW(job->number) == number;
}

/* Its 5 s are over: an error, whatever the disk task still does */
static void look_at_time(struct loader *loader, unsigned number)
{
    struct script *script = &loader->script[number];
    const unsigned state = script->state;
    if (state != SCR_WAIT && state != SCR_LOADING && !is_read_again(loader, number))
        return;
    const uint32_t since = waits_since(loader, script);
    if ((int32_t)(AUDIO_BLOCKS - since) <= FIVE_SECONDS)
        return;
    const int silent = AUDIO_BLOCKS - loader->last_pass > ONE_SECOND;
    char text[SCR_TEXT];
    scr_own_error(script, silent ? SC_E_CARD : SCR_E_LATE, text);
    fw_critical_enter();
    if (script->state == state)
        scr_failed(loader, number, text);
    fw_critical_leave();
}

/* What the GUI shows of it: scr.h's five */
unsigned scr_state(unsigned number)
{
    struct loader *loader = scr_loader();
    if (!loader || number >= SCR_MAX)
        return SCR_NONE;
    look_at_time(loader, number);
    const unsigned state = loader->script[number].state;
    if (state == SCR_TAKEN)
        return SCR_WAIT;
    return state == SCR_STOPPED ? (unsigned)SCR_ERROR : state;
}

/* A script that has this number, or 0 */
static const struct script *script_of(unsigned number)
{
    const struct loader *loader = scr_loader();
    if (!loader || number >= SCR_MAX || loader->script[number].state == SCR_TAKEN)
        return 0;
    return &loader->script[number];
}

/* The texts of the script's row */
const char *scr_path(unsigned number)
{
    const struct script *script = script_of(number);
    return script ? script->path : "";
}

const char *scr_name(unsigned number)
{
    const struct script *script = script_of(number);
    return script ? script->name : "";
}

const char *scr_error(unsigned number)
{
    const struct script *script = script_of(number);
    return script ? script->text : "";
}

/* The next error to show, each once */
int scr_told(void)
{
    struct loader *loader = scr_loader();
    for (unsigned number = 0; loader && number < SCR_MAX; number++) {
        look_at_time(loader, number);
        struct script *script = &loader->script[number];
        const int has_words = (script->state == SCR_ERROR || script->state == SCR_READY) && script->text[0];
        if (has_words && !script->told) {
            script->told = 1;
            return (int)number;
        }
    }
    return -1;
}

/* The script of this file: one that is in use, else one that was let go; else -1 */
static int find_script(const struct loader *loader, const char *path)
{
    int idle = -1;
    for (unsigned number = 0; number < SCR_MAX; number++) {
        const struct script *script = &loader->script[number];
        if (script->state == SCR_TAKEN || !script->path[0] || !scr_same_file(script->path, path))
            continue;
        if (script->state != SCR_NONE)
            return (int)number;
        idle = (int)number;
    }
    return idle;
}

/* No project and no .clip, .seq .. is on its way: a script that no slot names now was asked for in vain */
static int slots_are_there(const struct loader *loader)
{
    return !in_disk_task() && !project_comes(loader) && !sl_loads();
}

/* How well a script may give its number to another one */
enum { NOT_AT_ALL, IF_NEEDED, GLADLY, NOBODY_HAS_IT };
static unsigned gives_number(const struct loader *loader, const struct script *script)
{
    if (script->state == SCR_NONE)
        return script->path[0] ? GLADLY : NOBODY_HAS_IT;
    if (script->old && loader->project)
        return IF_NEEDED;                  /* the project before the one that is read */
    return script->fresh && !script->named && slots_are_there(loader) ? IF_NEEDED : NOT_AT_ALL;
}

/* A Save, or a .clip, .seq .. of the GUI's, holds a copy of slots that waits to be written: no number may change its
   file */
static int copies_wait(void)
{
    const uint32_t end = COMMAND_WRITE;
    for (uint32_t at = COMMAND_READ; at != end; at++)
        if (COMMAND_KIND(at) == COMMAND_SAVE || COMMAND_KIND(at) == COMMAND_SAVE_AS)
            return 1;
    if (in_disk_task())
        return 0;
    const unsigned running = sl_running();
    return running == COMMAND_SAVE || running == COMMAND_SAVE_AS || sl_busy();
}

/* The number that is given most gladly, of those the one asked for longest ago; -1: 16 are in use. In the critical
   section */
static int free_number(struct loader *loader)
{
    const unsigned least = copies_wait() ? NOBODY_HAS_IT : IF_NEEDED;
    unsigned best = NOT_AT_ALL;
    int found = -1;
    for (unsigned number = 0; number < SCR_MAX; number++) {
        const struct script *script = &loader->script[number];
        const unsigned gives = gives_number(loader, script);
        if (gives < least || gives < best)
            continue;
        if (gives == best && (int32_t)(script->asked - loader->script[found].asked) >= 0)
            continue;
        best = gives;
        found = (int)number;
    }
    return found;
}

/* Every slot on this script goes from a list of slots -> how many stay */
unsigned scr_drop_slots(void *slots, unsigned count, unsigned code)
{
    struct slot *slot = slots, *stays = slots;
    for (unsigned i = 0; i < count; i++, slot++)
        if (slot->source != code)
            *stays++ = *slot;
    return (unsigned)(stays - (struct slot *)slots);
}

/* A cell of stock's that is no part of the project: a slot on this script goes from it */
static void drop_from_cell(uint32_t cell, unsigned code)
{
    void *slots = *(void *const *)(cell + CELL_SLOTS);
    uint16_t *count = (uint16_t *)(cell + CELL_COUNT);
    if (slots)
        *count = (uint16_t)scr_drop_slots(slots, *count, code);
}

/* The number is about to be another file's: whatever holds slots beside the project, and gives them back later, must
   not give one of the old file's a new meaning */
static void drop_held_slots(unsigned code)
{
    drop_from_cell(PAD_CLIPBOARD, code);
    drop_from_cell(PAD_BEFORE, code);
    sf_drop_source(code);
    sg_drop_source(code);
    fx_drop_source(code);
}

/* A number for a file that has none */
static int new_script(struct loader *loader, const char *path)
{
    fw_critical_enter();
    const int number = free_number(loader);
    if (number >= 0) {
        if (loader->script[number].state != SCR_NONE)
            let_go(loader, (unsigned)number);
        loader->script[number].state = SCR_TAKEN;
    }
    fw_critical_leave();
    if (number < 0)
        return -1;
    struct script *script = &loader->script[number];
    if (script->path[0])
        drop_held_slots(SCR_SRC + (unsigned)number);
    scr_copy_text(script->path, sizeof script->path, path);
    const unsigned length = scr_copy_text(script->name, sizeof script->name, scr_file_name(path));
    if (length > 3u && script->name[length - 3u] == '.')       /* .ts, .js */
        script->name[length - 3u] = 0;
    return number;
}

/* It waits to be read. In the critical section */
void scr_begin_wait(struct script *script, uint8_t chosen)
{
    script->text[0] = 0;
    script->told = 0;
    script->chosen = chosen;
    script->since = AUDIO_BLOCKS;
    script->generation++;
    MEMORY_BARRIER();
    script->state = SCR_WAIT;
}

/* Its loading, unless it is there or on its way. Chosen by the GUI it comes before those of the project */
static void ask_for(struct loader *loader, unsigned number)
{
    struct script *script = &loader->script[number];
    const uint8_t chosen = !in_disk_task();
    const uint32_t now = AUDIO_BLOCKS;
    fw_critical_enter();
    const unsigned state = script->state;
    const int under_way = state == SCR_WAIT || state == SCR_LOADING;
    loader->settled = 0;
    script->fresh = 1;
    script->old = 0;
    script->asked = now;
    if (!under_way && state != SCR_READY && state != SCR_STOPPED)
        scr_begin_wait(script, chosen);
    else if (under_way && chosen && !script->chosen) {
        script->chosen = 1;
        script->since = now;
    }
    script->again |= chosen && state == SCR_READY;
    if (chosen && script->state == SCR_WAIT)
        loader->chosen = (uint8_t)(number + 1u);
    fw_critical_leave();
}

/* The disk task asks too, while it reads a project, a .clip, a .seq */
int scr_use(const char *path)
{
    unsigned length = 0;
    while (path[length])
        length++;
    if (length >= SC_PATH || !scr_file_name(path)[0])
        return -1;
    struct loader *loader = scr_take_loader();
    if (!loader)
        return -1;
    int number = find_script(loader, path);
    if (number < 0)
        number = new_script(loader, path);
    if (number >= 0)
        ask_for(loader, (unsigned)number);
    return number;
}

/* A script that is chosen no more: it goes, or, if a slot names it, it keeps its row as an error */
void scr_cancel(unsigned number)
{
    struct loader *loader = scr_loader();
    if (!loader || number >= SCR_MAX)
        return;
    struct script *script = &loader->script[number];
    char text[SCR_TEXT];
    scr_own_error(script, SC_E_CANCEL, text);
    fw_critical_enter();
    const unsigned state = script->state;
    loader->settled = 0;
    script->fresh = 0;
    if (state != SCR_NONE && !script->named)
        let_go(loader, number);
    else if (state == SCR_WAIT || state == SCR_LOADING) {
        scr_failed(loader, number, text);
        script->told = 1;                  /* whoever stopped it knows */
    }
    fw_critical_leave();
}

/* One script: a slot names it, or none does. In the critical section */
static void keep_script(struct loader *loader, unsigned number, int named, int file_comes)
{
    struct script *script = &loader->script[number];
    const int there = script->state != SCR_NONE;
    if (script->state == SCR_TAKEN)
        return;
    script->named = (uint8_t)named;
    script->old = 0;
    if (named && !there && script->path[0])
        scr_begin_wait(script, 0);
    if (named)
        script->fresh = 0;
    else if (there && !script->fresh && !file_comes)
        let_go(loader, number);
}

/* What a .clip or a .seq under way holds is in no slot yet: nothing goes then, until it has ended. (settled comes
   first: the disk task may take it back on the way) */
void scr_keep(uint32_t used)
{
    struct loader *loader = scr_loader();
    if (!loader || (READ_NOW(loader->settled) && used == loader->used) || project_comes(loader))
        return;
    const int file_comes = sl_loads();
    loader->used = used;
    *(volatile uint8_t *)&loader->settled = !file_comes;
    for (unsigned number = 0; number < SCR_MAX; number++) {
        fw_critical_enter();
        keep_script(loader, number, used >> number & 1u, file_comes);
        fw_critical_leave();
    }
}

/* ---- audio or disk task */
/* A script that plays has gone wrong: nothing is taken away here, explain_stop has the rest */
void scr_stopped(unsigned number, const struct sc_inst *instance, int result)
{
    struct loader *loader = scr_loader();
    if (!loader || number >= SCR_MAX)
        return;
    struct script *script = &loader->script[number];
    fw_critical_enter();
    if (script->state == SCR_READY) {
        loader->ready.prog[number] = 0;
        script->stopped_in = instance;
        script->result = (int8_t)result;
        script->state = SCR_STOPPED;
        loader->stopped = 1;
    }
    fw_critical_leave();
}

/* ---- disk task */
/* A script that was stopped while it played: its error in words. If the GUI lets it go meanwhile its memory is still
   there */
static void explain_stop(struct loader *loader, unsigned number)
{
    struct script *script = &loader->script[number];
    const struct sc_prog *program = script->program;
    if (!program)
        return;
    struct sc_err error;
    char text[SCR_TEXT];
    sc_where(program, script->stopped_in, script->result, &error);
    sc_error_text(&error, text);
    fw_critical_enter();
    if (script->state == SCR_STOPPED)
        scr_failed(loader, number, text);
    fw_critical_leave();
}

/* .. each of those since the last pass. (The mark goes first: one that stops meanwhile sets it again) */
static void explain_stops(struct loader *loader)
{
    loader->stopped = 0;
    MEMORY_BARRIER();
    for (unsigned number = 0; number < SCR_MAX; number++)
        if (loader->script[number].state == SCR_STOPPED)
            explain_stop(loader, number);
}

/* The heap is wanted by a file command: the scripts wait, to be read again after it. A project's load: those that its
   slots do not name go then (scr_keep) */
static void free_memory(struct loader *loader, int project)
{
    loader->job.stop = 1;
    loader->settled = 0;
    for (unsigned number = 0; number < SCR_MAX; number++) {
        struct script *script = &loader->script[number];
        fw_critical_enter();
        if (project) {
            script->old = 1;
            script->fresh = 0;
        }
        const int plays = script->state == SCR_READY;
        if (plays) {
            scr_drop_program(loader, number);
            script->state = SCR_WAIT;
        }
        if (plays || project) {            /* its 5 s begin after that command: also when it was chosen before it */
            script->chosen = 0;
            script->since = AUDIO_BLOCKS;
        }
        fw_critical_leave();
    }
}

/* The instances a script that plays has: a bit each */
static uint32_t instances_there(const struct loader *loader, unsigned number)
{
    uint32_t there = 0;
    for (unsigned pad = 0; pad <= SCR_ALL; pad++)
        there |= (uint32_t)(loader->ready.inst[number][pad] != 0) << pad;
    return there;
}

/* The instances of a script that plays, as its slots are now: those no pad has any more go -> the next one to make,
   or -1. While no slot has it yet, the one it began with stays. The engine's answer and what goes by it are one step:
   a slot that came back in between would leave the audio task with an instance that is in the heap again */
static int look_at_instances(struct loader *loader, unsigned number)
{
    struct script *script = &loader->script[number];
    const struct sc_prog *program = loader->ready.prog[number];
    if (!program)
        return -1;
    fw_critical_enter();
    const uint32_t wanted = scr_insts(number, program) & ALL_INSTANCES, there = instances_there(loader, number);
    for (uint32_t extra = wanted ? there & ~wanted : 0u; extra; extra &= extra - 1u) {
        const unsigned pad = (unsigned)__builtin_ctz(extra);
        scr_memory_leave(loader, loader->ready.inst[number][pad]);
        loader->ready.inst[number][pad] = 0;
    }
    fw_critical_leave();
    if (!wanted)
        return -1;
    const uint32_t missing = wanted & ~there;
    if (!missing)
        script->text[0] = 0;               /* no "not enough memory" any more */
    if (scr_memory_free() > script->denied_room)
        script->denied = 0;
    const uint32_t next = missing & ~script->denied;
    return next ? __builtin_ctz(next) : -1;
}

/* The scripts in this state: a bit each */
static uint32_t scripts_in(const struct loader *loader, unsigned state)
{
    uint32_t scripts = 0;
    for (unsigned number = 0; number < SCR_MAX; number++)
        scripts |= (uint32_t)(loader->script[number].state == state) << number;
    return scripts;
}

/* A job for an instance that one of the scripts which play still lacks -> 1: there is one */
static int start_instance(struct loader *loader, uint32_t play)
{
    for (; play; play &= play - 1u) {
        const unsigned number = (unsigned)__builtin_ctz(play);
        const int pad = look_at_instances(loader, number);
        if (pad >= 0) {
            scr_job_start(loader, JOB_INSTANCE, number, (unsigned)pad);
            return 1;
        }
    }
    return 0;
}

/* The one the GUI chose last, if it still waits; else -1 */
static int chosen_script(struct loader *loader)
{
    fw_critical_enter();
    const unsigned chosen = loader->chosen;
    loader->chosen = 0;
    fw_critical_leave();
    return chosen && loader->script[chosen - 1u].state == SCR_WAIT ? (int)chosen - 1 : -1;
}

/* A job for the first of the scripts which play that was chosen again -> 1: it begins */
static int start_again(struct loader *loader, uint32_t play)
{
    while (play && !loader->script[__builtin_ctz(play)].again)
        play &= play - 1u;
    if (!play)
        return 0;
    const unsigned number = (unsigned)__builtin_ctz(play);
    struct script *script = &loader->script[number];
    fw_critical_enter();
    const int plays = script->state == SCR_READY;
    if (plays) {
        script->since = AUDIO_BLOCKS;
        scr_job_start(loader, JOB_LOAD, number, 0);
    }
    fw_critical_leave();
    return plays;
}

/* A job for a script that waits. The 5 s of a project's begin now */
static void start_load(struct loader *loader, unsigned number)
{
    struct script *script = &loader->script[number];
    fw_critical_enter();
    if (script->state == SCR_WAIT) {
        if (!script->chosen)
            script->since = AUDIO_BLOCKS;
        script->state = SCR_LOADING;
        scr_job_start(loader, JOB_LOAD, number, 0);
    }
    fw_critical_leave();
}

/* What comes next: the script the GUI chose, then the instances the slots wait for, then the one that it chose again,
   then the project's scripts */
static void start_next(struct loader *loader)
{
    const int chosen = chosen_script(loader);
    if (chosen >= 0) {
        start_load(loader, (unsigned)chosen);
        return;
    }
    const uint32_t play = scripts_in(loader, SCR_READY);
    if (start_instance(loader, play) || start_again(loader, play))
        return;
    const uint32_t wait = scripts_in(loader, SCR_WAIT);
    if (wait)
        start_load(loader, (unsigned)__builtin_ctz(wait));
}

/* The job goes one step on, with the heap in its hands from its start to its end */
static void step_job(struct loader *loader, uint8_t *wavetable)
{
    if (!wt_heap_in(wavetable))
        return;                            /* the Wavetable's drawing has it: the next pass */
    scr_job_run(loader);
    if (loader->job.kind == JOB_NONE)
        wt_fileop_idle(wavetable);
}

/* What went is given back once nobody can read it -> 1: not yet */
static int collect_memory(struct loader *loader, uint8_t *wavetable)
{
    if (!loader->leaving)
        return 0;
    if (!scr_memory_left(loader) || !wt_heap_in(wavetable))
        return 1;
    scr_memory_collect(loader);
    for (unsigned number = 0; number < SCR_MAX; number++)
        loader->script[number].denied = 0;
    wt_fileop_idle(wavetable);
    return 0;
}

/* The command that waits needs the memory of the scripts. An .als finds its own, but where something else has taken
   permanent memory since the scripts took theirs (ROOM_LEFT) */
static int needs_memory(uint32_t at)
{
    switch (COMMAND_KIND(at)) {
    case COMMAND_LOAD:
    case COMMAND_PACK:
    case COMMAND_CLEAN:
        return 1;
    case COMMAND_SAVE:
    case COMMAND_SAVE_AS:
        return COMMAND_FLAG(at) && scr_memory_free() < ALS_ROOM;
    default:
        return 0;
    }
}

/* The jobs, the memory, Pack's copies -> 1: the file command that waits, if any, goes on waiting */
static int do_work(struct loader *loader, uint8_t *wavetable, int command_waits)
{
    if (loader->job.kind != JOB_NONE) {
        step_job(loader, wavetable);
        return 1;
    }
    if (collect_memory(loader, wavetable) || scr_pack_next(loader, wavetable))
        return 1;
    loader->command = (uint8_t)command_waits;
    if (!command_waits && !project_comes(loader))
        start_next(loader);
    return loader->job.kind != JOB_NONE;
}

/* A pass of the disk task */
int scr_disk(void)
{
    struct loader *loader = scr_loader();
    const uint32_t at = COMMAND_READ;
    const int command_waits = at != COMMAND_WRITE;
    const int project = command_waits && COMMAND_KIND(at) == COMMAND_LOAD;
    loader->last_pass = AUDIO_BLOCKS;
    loader->command = 0;
    loader->project = (uint8_t)project;    /* (0 again after it: its answer is in the queue by then) */
    scr_xml_look(loader, at, command_waits);
    if (loader->stopped)
        explain_stops(loader);
    const int packs = loader->pack.state != 0, copies = scr_pack_look(loader, at, command_waits);
    if (copies ? !packs : command_waits && needs_memory(at))
        free_memory(loader, project && !copies);
    const int keeps_waiting = do_work(loader, j3_block_b2() + J3_WT, command_waits);
    scr_ahead();
    return keeps_waiting;
}
