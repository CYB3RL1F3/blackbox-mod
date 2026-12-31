/*
 * SCRIPT (2.13): a project's own copies of its scripts, in its folder beside its samples (scr_load.h). Two of stock's
 * commands make them:
 *   Pack      a project that can be carried to another card: every script it uses that lies elsewhere
 *   Save As   the scripts in the old project's folder, as stock copies the samples there
 *
 * WHERE. Stock puts all samples side by side into \Presets\NAME and gives a second one of the same name another name. A
 * script is named by others ("./shapes" in an import): it must keep its name, and its place beside what it imports. So
 * a copy keeps the whole path it had from the card's root: \Scripts\lfo\wave.ts is \Presets\NAME\Scripts\lfo\wave.ts
 * then, and .\Scripts\lfo\wave.ts in preset.xml. What lay in another project's folder already leaves that part of the
 * path out. If one of the files is there with something else in it, the script goes with all it imports into a folder
 * more: \Presets\NAME\2\Scripts\.., then 3 .. What it imports is what the reader itself opens (sc_compile).
 *
 * A script that can not be read whole (an error, a file that is not there) is not copied: its slot stays on the file
 * where it is, and after Pack the GUI says so. Nothing is ever written over or taken away.
 *
 * WHEN. Save As: before its command, which waits, so that it writes the new names. Pack: after it. Which scripts the
 * project has is known once stock has read it, and that is still where stock put it, so its preset.xml is written once
 * more, with the new names, by stock's own Save. Until then the file has the old ones, which are as good. Only a card
 * taken out while that Save writes can harm the file, as with any Save of stock's. The commands after it wait, the GUI
 * keeps off as while Pack runs (scr_packs).
 */
#include "scripts/scr_card.h"
#include "liverec/liverec.h"
#include "wavetable/wt_voice.h"

#define fw_make_folder ((void (*)(void *, const char *))FW_FUNCTION(0x08042e3a))
#define fw_copy_file ((int (*)(uint32_t, const char *, const char *))FW_FUNCTION(0x08091d80))
#define fw_save_project ((void (*)(void *, const char *, const char *))FW_FUNCTION(0x08091e80))

/* What stock's Save takes from the disk task's object, and where it puts its answer (words): a copy of it answers to
   nobody */
#define MANAGER_WORDS (0x2c4u / 4u)
#define MANAGER_LOADED (0x2bcu / 4u)       /* the project a load, Pack or Clean has read */
#define MANAGER_SAVED (0x2c0u / 4u)        /* the one that Save writes */
#define CANCELLED (*(volatile uint8_t *)(DISK_MANAGER + 0x398u))
#define ANSWER_RESULT(at) (*(volatile uint32_t *)(DISK_MANAGER + 0x138u + ((at) & 15u) * 24u))
#define ANSWER_COPIED 0x26u                /* Pack's last answer; result 0: all went well */

#define MOST_FOLDERS 9u                    /* the project's folder itself, 2 .. 9 in it */

enum { PACK_NONE, PACK_WAITS, PACK_COPIES, PACK_COMMAND };

/* A script and the files it imports */
struct tree {
    uint32_t files;
    uint32_t left_out;                     /* letters at the start of each path that the copies' have not */
    char path[SC_FILES][SC_PATH];
    char copy[SC_PATH];                    /* where one of them goes */
    uint32_t from[FIL_BYTES / 4u], to[FIL_BYTES / 4u];
};

/* ---- which files, the job */
/* struct sc_card's open: the reader's, and the file is noted down */
static int note_file(void *context, const char *path)
{
    struct loader *loader = context;
    struct tree *tree = loader->pack.tree;
    const int result = scr_open_file(loader, path);
    for (unsigned file = 0; file < tree->files; file++)
        if (scr_same_file(tree->path[file], path))
            return result;
    if (result == SC_OK && tree->files < SC_FILES)
        scr_copy_text(tree->path[tree->files++], SC_PATH, path);
    return result;
}

/* The reader goes through the script: what it opens -> SC_OK, or why it could not */
static int list_files(struct loader *loader, const char *path)
{
    struct tree *tree = loader->pack.tree;
    const struct sc_card card = {loader, note_file, scr_read_file, scr_halt};
    struct sc_err error;
    void *room;
    tree->files = 0;
    const int result = scr_compile(loader, path, &card, &room, &error);
    if (result != SC_OK)
        return result;
    scr_memory_give(room);
    tree->left_out = scr_project_part(tree->path[0], 0);
    for (unsigned file = 1; file < tree->files; file++)
        if (!scr_same_start(tree->path[file], tree->path[0], tree->left_out))
            tree->left_out = 0;            /* it imports something from outside that project */
    if (!tree->left_out)
        tree->left_out = 1;                /* the first \ */
    return SC_OK;
}

/* ---- the copies */
/* Where this file goes -> 0: the path would be too long */
static int copy_path(struct loader *loader, unsigned file, unsigned folder)
{
    struct tree *tree = loader->pack.tree;
    unsigned length = scr_copy_text(tree->copy, SC_PATH, loader->pack.folder);
    if (folder > 1u && length + 2u < SC_PATH) {
        tree->copy[length++] = (char)('0' + folder);
        tree->copy[length++] = '\\';
    }
    length += scr_copy_text(tree->copy + length, SC_PATH - length, tree->path[file] + tree->left_out);
    return length + 1u < SC_PATH;
}

/* One of the two, to be compared -> FatFs's answer */
static int open_one(uint32_t fil[FIL_BYTES / 4u], const char *path)
{
    for (unsigned word = 0; word < FIL_BYTES / 4u; word++)
        *(volatile uint32_t *)&fil[word] = 0;
    return fw_f_open(fil, path, FA_READ);
}

/* The next piece of both, side by side in the disk task's buffer -> 1: it is the same */
static int same_piece(struct tree *tree, uint32_t bytes)
{
    uint8_t *one = DISK_BUFFER, *other = one + READ_BYTES;
    uint32_t got = 0, got_other = 0;
    if (fw_f_read(tree->from, one, bytes, &got) != FR_OK || fw_f_read(tree->to, other, bytes, &got_other) != FR_OK)
        return 0;
    if (got != bytes || got_other != bytes)
        return 0;
    for (uint32_t i = 0; i < bytes; i++)
        if (one[i] != other[i])
            return 0;
    return 1;
}

/* Both files are open: the same in both? */
static int same_content(struct loader *loader)
{
    struct tree *tree = loader->pack.tree;
    uint32_t left = tree->from[FIL_SIZE_LOW];
    if (left != tree->to[FIL_SIZE_LOW])
        return 0;
    while (left) {
        const uint32_t bytes = left < READ_BYTES ? left : READ_BYTES;
        if (!same_piece(tree, bytes))
            return 0;
        left -= bytes;
        scr_halt(loader);
    }
    return 1;
}

/* What is where a copy is to go */
enum { NOTHING, THE_SAME, ANOTHER };
static int look_at_copy(struct loader *loader, unsigned file)
{
    struct tree *tree = loader->pack.tree;
    const int answer = open_one(tree->to, tree->copy);
    if (answer != FR_OK)
        return answer == FR_NO_FILE || answer == FR_NO_PATH ? NOTHING : ANOTHER;
    int found = ANOTHER;
    if (open_one(tree->from, tree->path[file]) == FR_OK) {
        found = same_content(loader) ? THE_SAME : ANOTHER;
        fw_f_close(tree->from);
    }
    fw_f_close(tree->to);
    return found;
}

/* None of the files finds another one in its place there */
static int all_fit(struct loader *loader, unsigned folder)
{
    for (unsigned file = 0; file < loader->pack.tree->files; file++) {
        if (!copy_path(loader, file, folder) || look_at_copy(loader, file) == ANOTHER)
            return 0;
        scr_halt(loader);
    }
    return 1;
}

/* Every folder on the way to the copy. Those that are there answer so, and stay */
static void make_folders(char *path)
{
    for (unsigned at = 1; path[at]; at++) {
        if (path[at] != '\\')
            continue;
        path[at] = 0;
        fw_make_folder(CARD, path);
        path[at] = '\\';
    }
}

/* All of them, each read back once it is written -> 1: they are there */
static int copy_all(struct loader *loader, unsigned folder)
{
    struct tree *tree = loader->pack.tree;
    for (unsigned file = 0; file < tree->files; file++) {
        copy_path(loader, file, folder);
        if (look_at_copy(loader, file) == THE_SAME)
            continue;
        make_folders(tree->copy);
        fw_copy_file(DISK_MANAGER, tree->path[file], tree->copy);
        scr_halt(loader);
        if (look_at_copy(loader, file) != THE_SAME)
            return 0;
    }
    return 1;
}

/* One script with all it imports, into the first folder where it fits. Its name in the project is the copy's then */
static int copy_script(struct loader *loader, char *name)
{
    struct pack *pack = &loader->pack;
    if (list_files(loader, name) != SC_OK)
        return 0;
    unsigned folder = 1;
    while (folder <= MOST_FOLDERS && !all_fit(loader, folder))
        folder++;
    if (folder > MOST_FOLDERS || !copy_all(loader, folder))
        return 0;
    unsigned own = 0;
    while (pack->folder[own])
        own++;
    copy_path(loader, 0, folder);
    name[0] = '.';
    scr_copy_text(name + 1, SC_PATH - 1u, pack->tree->copy + own - 1u);
    pack->moved = 1;
    return 1;
}

/* A script that this command copies. Pack: all that are not the project's own yet; Save As: the old project's own */
static int to_copy(const struct pack *pack, const char *name, const char *old)
{
    if (pack->first)
        return scr_project_part(name, old) != 0;
    return name[0] && name[0] != '.';
}

/* JOB_COPY: on the job's stack, with the heap in its hands */
void scr_pack_copy(struct loader *loader)
{
    struct pack *pack = &loader->pack;
    const char *old = pack->first ? fw_text(COMMAND_TEXTS(pack->command) + TEXT_BYTES) : 0;
    pack->tree = scr_memory_take(sizeof(struct tree));
    for (unsigned number = 0; number < pack->names; number++) {
        char *name = pack->name[number];
        if (!to_copy(pack, name, old))
            continue;
        const int copied = pack->tree && copy_script(loader, name);
        if (!copied && !pack->first)
            loader->tell = TELL_NOT_COPIED;
    }
    scr_memory_give(pack->tree);
}

/* ---- the disk task's passes */
/* Pack has ended, and has read its project to the end: it says so when it could not, or was stopped */
static int went_well(void)
{
    const uint32_t last = ANSWER_WRITE - 1u;
    return ANSWER_KIND(last) == ANSWER_COPIED && !ANSWER_RESULT(last) && !CANCELLED;
}

/* It is over: names are the table's again, the takes that were kept go before the next command (liverec_xml.c) */
static void end_pack(struct loader *loader)
{
    loader->pack.state = PACK_NONE;
    loader->pack.names = 0;
    MEMORY_BARRIER();
    loader->ready.packs = 0;
    lr_xml_pass(lr_state());
}

/* The project's names in its new folder, from the table: the copies change some of them -> 1: there is one to copy */
static int names_for_save_as(struct loader *loader, uint32_t at)
{
    struct pack *pack = &loader->pack;
    const char *old = fw_text(COMMAND_TEXTS(at) + TEXT_BYTES);
    int any = 0;
    for (unsigned number = 0; number < SCR_MAX; number++) {
        const struct script *script = &loader->script[number];
        any |= script->named && scr_project_part(script->path, old);
        scr_copy_text(pack->name[number], SC_PATH, script->path);
    }
    return any;
}

/* The copies are asked for: into which folder. 0: its name is too long */
static int begin_pack(struct loader *loader, uint32_t project, int first)
{
    struct pack *pack = &loader->pack;
    if (!scr_folder_of(pack->folder, fw_text(project)))
        return 0;
    pack->first = (uint8_t)first;
    pack->moved = 0;
    pack->state = PACK_WAITS;
    return 1;
}

/* 1: from this pass on, or from an earlier one, the copies come first */
int scr_pack_look(struct loader *loader, uint32_t at, int command_waits)
{
    struct pack *pack = &loader->pack;
    if (pack->state == PACK_COMMAND && at != pack->command)
        end_pack(loader);
    if (pack->state != PACK_NONE)
        return 1;
    if (pack->names) {
        if (!went_well() || !begin_pack(loader, RUN_TEXTS, 0))
            end_pack(loader);
    } else if (command_waits && COMMAND_KIND(at) == COMMAND_SAVE_AS && names_for_save_as(loader, at)) {
        if (begin_pack(loader, COMMAND_TEXTS(at), 1))
            pack->names = SCR_MAX;
        pack->command = at;
    }
    return pack->state != PACK_NONE;
}

/* The packed project once more, by stock's Save, from where Pack has read it to */
static void write_project(struct loader *loader)
{
    uint32_t *manager = (uint32_t *)(void *)loader->stack;         /* (the job has ended) */
    fw_memcpy(manager, (const void *)DISK_MANAGER, MANAGER_WORDS * 4u);
    manager[MANAGER_SAVED] = manager[MANAGER_LOADED];
    fw_save_project(manager, fw_text(RUN_TEXTS), 0);
}

/* No job runs, no memory is on its way back -> 1: the command that waits goes on waiting */
int scr_pack_next(struct loader *loader, uint8_t *wavetable)
{
    struct pack *pack = &loader->pack;
    switch (pack->state) {
    case PACK_WAITS:
        pack->state = PACK_COPIES;
        scr_job_start(loader, JOB_COPY, 0, 0);
        return 1;
    case PACK_COPIES:
        if (pack->first) {
            pack->state = PACK_COMMAND;
            return 0;
        }
        if (pack->moved) {
            if (!wt_heap_in(wavetable))
                return 1;
            write_project(loader);
            wt_fileop_idle(wavetable);
        }
        end_pack(loader);
        return 1;
    default:
        return 0;
    }
}
