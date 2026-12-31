/*
 * SCRIPT (2.13), a slot's script in the files: src="js:\Scripts\strange-lfo.ts" (scr_load.h).
 *
 * In a project's preset.xml a script of the project's own folder is written as a sample there is, from that folder on:
 * "js:.\Scripts\strange-lfo.ts". So the project may be renamed, or carried to another card. The other files (.clip,
 * .seq, .fx1 ..) always have the whole path: they are read into other projects. The table (scr_load.c) has whole paths
 * only. A project that is read may be another one than was asked for (stock goes on to the next one if it is damaged),
 * so its ".\" names are made whole on the pass after its load, when stock has written down which one it is, and before
 * any of its scripts is looked for.
 *
 * Pack and Clean read a project that nobody is going to play. Its scripts take no number of the table: Clean wants to
 * know its samples alone, and Pack gets back the names it has read, for the preset.xml it writes (scr_pack.c).
 */
#include "scripts/scr_card.h"
#include "files/saveload.h"

#define MARK_LETTERS 3u                    /* "js:" */
#define LOADING_PROJECT (DISK_MANAGER + 0x390u)    /* string objects: the project that a load has read, "" once the GUI
                                                      has taken it .. */
#define CURRENT_PROJECT (DISK_MANAGER + 0x394u)    /* .. then it is this one */

static const char presets[] = "\\Presets\\";

/* ---- paths */
/* A letter as the card compares it: no capitals, one kind of slash */
static uint32_t plain_letter(char letter)
{
    const uint32_t code = (uint8_t)letter;
    if (code - 'A' < 26u)
        return code + ('a' - 'A');
    return code == '/' ? '\\' : code;
}

/* Two paths begin with the same `length` letters */
int scr_same_start(const char *one, const char *other, unsigned length)
{
    for (; length; length--, one++, other++)
        if (!*one || plain_letter(*one) != plain_letter(*other))
            return 0;
    return 1;
}

/* Two paths of one file */
int scr_same_file(const char *one, const char *other)
{
    while (*one && plain_letter(*one) == plain_letter(*other)) {
        one++;
        other++;
    }
    return plain_letter(*one) == plain_letter(*other);
}

/* How much of a path is the folder of this project (0: of whichever project it lies in), its last \ too; 0: none */
unsigned scr_project_part(const char *path, const char *project)
{
    unsigned at = sizeof presets - 1u;
    if (!scr_same_start(path, presets, at))
        return 0;
    const unsigned name = at;
    while (path[at] && plain_letter(path[at]) != '\\')
        at++;
    if (!path[at] || at == name)
        return 0;
    if (project && (!scr_same_start(path + name, project, at - name) || project[at - name]))
        return 0;
    return at + 1u;
}

/* The folder of a project, its last \ too -> its length; 0: it is too long for a script's path */
unsigned scr_folder_of(char to[SC_PATH], const char *project)
{
    unsigned length = scr_copy_text(to, SC_PATH, presets);
    length += scr_copy_text(to + length, SC_PATH - length, project);
    if (length + 1u >= SC_PATH)
        return 0;
    to[length++] = '\\';
    to[length] = 0;
    return length;
}

/* ---- the names, as they are written */
/* The answer: "js:", a dot where it is wanted, `rest` */
static const char *name_with(struct loader *loader, int dot, const char *rest)
{
    unsigned length = scr_copy_text(loader->xml, NAME_BYTES, dot ? "js:." : "js:");
    scr_copy_text(loader->xml + length, NAME_BYTES - length, rest);
    return loader->xml;
}

/* The disk task, in the middle of a Save, a Save As or a Pack: the project it writes is its command's first text */
const char *scr_xml_name(unsigned code)
{
    struct loader *loader = scr_loader();
    if (!loader || !SCR_IS_SRC(code))
        return "js:";
    const unsigned number = SCR_NUM(code);
    if (loader->pack.names)
        return name_with(loader, 0, loader->pack.name[number]);
    const char *path = loader->script[number].path;
    const unsigned folder = scr_project_part(path, fw_text(RUN_TEXTS));
    return folder ? name_with(loader, 1, path + folder - 1u) : name_with(loader, 0, path);
}

const char *scr_xml_whole(unsigned code)
{
    struct loader *loader = scr_loader();
    return loader && SCR_IS_SRC(code) ? name_with(loader, 0, loader->script[SCR_NUM(code)].path) : "js:";
}

/* ---- .. and as they are read */
/* A slot of the project that Pack reads: a number of its own, for the name alone. The first one says that Pack has a
   project with scripts */
static uint32_t packed_code(const char *path)
{
    struct loader *loader = scr_take_loader();
    if (!loader)
        return 0;
    struct pack *pack = &loader->pack;
    unsigned length = 0;
    while (path[length])
        length++;
    unsigned number = 0;
    while (number < pack->names && !scr_same_file(pack->name[number], path))
        number++;
    if (length >= SC_PATH || number == SCR_MAX)
        return SCR_SRC_NONE;
    if (number == pack->names) {
        scr_copy_text(pack->name[number], SC_PATH, path);
        pack->names++;
        loader->ready.packs = 1;
    }
    return SCR_SRC + number;
}

/* A slot was left out: the reason, for scr_frame. Without a block there is nobody to tell it */
static uint32_t left_out(const char *path)
{
    struct loader *loader = scr_loader();
    unsigned length = 0;
    while (path[length])
        length++;
    if (loader)
        loader->tell = length < SC_PATH ? TELL_SIXTEEN : TELL_LEFT_OUT;
    return 0;
}

/* `name` is stock's: anything the file has there, "js:" at its start */
uint32_t scr_xml_code(const char *name)
{
    const char *path = name + MARK_LETTERS;
    const unsigned command = sl_running();
    if (!*path || command == COMMAND_CLEAN)
        return SCR_SRC_NONE;
    if (command == COMMAND_PACK)
        return packed_code(path);
    const int number = scr_use(path);
    if (number < 0)
        return left_out(path);
    if (path[0] == '.')
        scr_loader()->arrived = 1;
    return SCR_SRC + (unsigned)number;
}

/* ---- disk task, each pass: what a command has done to the paths */
/* Another path of the same file. The GUI may be looking at the row */
static void move_script(struct script *script, const char *folder, const char *rest)
{
    char path[SC_PATH];
    const unsigned length = scr_copy_text(path, SC_PATH, folder);
    if (length + scr_copy_text(path + length, SC_PATH - length, rest) == SC_PATH - 1u)
        return;                            /* it may have been cut: the file is not to be found then */
    fw_critical_enter();
    scr_copy_text(script->path, SC_PATH, path);
    fw_critical_leave();
}

/* A project has been read: the scripts in its own folder. Its name is taken from one object to the other by the GUI */
static void name_whole(struct loader *loader)
{
    char project[SC_PATH], folder[SC_PATH];
    fw_critical_enter();
    const char *loading = fw_text(LOADING_PROJECT);
    scr_copy_text(project, sizeof project, *loading ? loading : fw_text(CURRENT_PROJECT));
    fw_critical_leave();
    if (!scr_folder_of(folder, project))
        return;
    for (unsigned number = 0; number < SCR_MAX; number++) {
        struct script *script = &loader->script[number];
        if (script->path[0] == '.' && plain_letter(script->path[1]) == '\\')
            move_script(script, folder, script->path + 2);
    }
}

/* A project has another name now, if its old folder is gone: the scripts in it are where they were */
static void follow_renamed(struct loader *loader)
{
    char folder[SC_PATH];
    const char *old = fw_text(RUN_TEXTS);
    const unsigned length = scr_folder_of(folder, old);
    if (!length)
        return;
    folder[length - 1u] = 0;
    const int answer = fw_f_stat(folder, 0);
    const int gone = answer == FR_NO_FILE || answer == FR_NO_PATH;
    if (!gone || !scr_folder_of(folder, fw_text(RUN_TEXTS + TEXT_BYTES)))
        return;
    for (unsigned number = 0; number < SCR_MAX; number++) {
        struct script *script = &loader->script[number];
        const unsigned part = scr_project_part(script->path, old);
        if (part)
            move_script(script, folder, script->path + part);
    }
}

void scr_xml_look(struct loader *loader, uint32_t at, int command_waits)
{
    if (loader->arrived)
        name_whole(loader);
    loader->arrived = 0;
    if (loader->renames && loader->renames != at + 1u)
        follow_renamed(loader);
    loader->renames = command_waits && COMMAND_KIND(at) == COMMAND_RENAME ? at + 1u : 0u;
}

/* ---- GUI task */
/* Each message once, when there is a place for it (saveload_ui.c slu_tell) */
void scr_frame(void)
{
    static const char *const words[][2] = {
        [TELL_SIXTEEN] = {"16 scripts at most", "A slot was left out"},
        [TELL_LEFT_OUT] = {"A script's path is too long", "A slot was left out"},
        [TELL_NOT_COPIED] = {"A script was not packed", "It can't be read"},
    };
    struct loader *loader = scr_loader();
    const unsigned tell = loader ? READ_NOW(loader->tell) : (unsigned)TELL_NOTHING;
    if (tell != TELL_NOTHING && slu_tell(words[tell][0], words[tell][1]))
        loader->tell = TELL_NOTHING;
}
