/*
 * SCRIPT (2.13), the inside of the loader. What everybody else sees of it is scr.h.
 *  - scr_load.c   the table of the project's scripts: what the GUI asks, what a pass of the disk task does
 *  - scr_file.c   one script read from the card and made ready: a job beside the disk task's own work
 *  - scr_mem.c    the memory of the programs, the instances, the curves
 *  - scr_xml.c    the scripts' names in preset.xml, .clip, .seq ..
 *  - scr_pack.c   a project's own copies of its scripts: Pack, Save As
 * Flash bank 2: stock at fixed addresses, no memset / memcpy.
 */
#ifndef SCR_LOAD_H
#define SCR_LOAD_H
#include <stdint.h>
#include "scripts/scr.h"

/* ---- stock's places and functions */
#define DISK_MANAGER 0x2401f508u           /* the disk task's object: its file commands, its answers, its buffer */
#define COMMAND_READ (*(volatile uint32_t *)(DISK_MANAGER + 0x120u))
#define COMMAND_WRITE (*(volatile uint32_t *)(DISK_MANAGER + 0x124u))
#define COMMAND_KIND(at) (*(volatile uint8_t *)(DISK_MANAGER + 0x24u + ((at) & 15u) * 16u))
#define COMMAND_FLAG(at) (*(volatile uint8_t *)(DISK_MANAGER + 0x25u + ((at) & 15u) * 16u))
#define ANSWER_KIND(at) (*(volatile uint8_t *)(DISK_MANAGER + 0x128u + ((at) & 15u) * 24u))
#define ANSWER_READ (*(volatile uint32_t *)(DISK_MANAGER + 0x2a8u))
#define ANSWER_WRITE (*(volatile uint32_t *)(DISK_MANAGER + 0x2acu))
#define COMMAND_TEXTS(at) (DISK_MANAGER + 0x28u + ((at) & 15u) * 16u)      /* two of stock's string objects */
#define RUN_TEXTS (DISK_MANAGER + 0x18u)   /* .. those of the command that runs, or ran last */
#define TEXT_BYTES 4u                      /* one of them */
#define DISK_BUFFER (*(uint8_t *const *)(DISK_MANAGER + 0x2b0u))       /* 0xc400 bytes, uncached: the card's DMA */
#define CURRENT_TASK (*(volatile uint32_t *)0x2401f2a8u)
#define DISK_TASK (*(volatile uint32_t *)0x24002e70u)
#define AUDIO_BLOCKS (*(volatile uint32_t *)0x2400a58cu)               /* counted up by the audio task */

#define FW_FUNCTION(address) ((address) | 1u)
#define fw_critical_enter ((void (*)(void))FW_FUNCTION(0x08087fd8))
#define fw_critical_leave ((void (*)(void))FW_FUNCTION(0x08088024))
#define fw_memcpy ((void (*)(void *, const void *, uint32_t))FW_FUNCTION(0x080c8d0c))
#define fw_text ((const char *(*)(uint32_t))FW_FUNCTION(0x080460ba))       /* a string object's text */

/* The file commands that something here goes with. LOAD, PACK and CLEAN read a whole project. SAVE and SAVE_AS write an
   .als beside it if they are told to (COMMAND_FLAG): 73,264 bytes of the heap, whatever the project */
enum {
    COMMAND_RENAME = 0x14,
    COMMAND_SAVE = 0x20, COMMAND_SAVE_AS,
    COMMAND_LOAD, COMMAND_PACK, COMMAND_CLEAN
};

#define MEMORY_BARRIER() __asm__ volatile("dmb" ::: "memory")
#define READ_NOW(byte) (*(const volatile uint8_t *)&(byte))            /* what another task writes */

/* ---- the limits */
#define ROOM_LEFT 0x14000u                 /* always left free: 80 KB, so that an .als can be written (73,264 bytes) */
#define FIVE_SECONDS 1875                  /* audio blocks: the most a script may take to be read */
#define ONE_SECOND 375u                    /* .. without a pass: the disk task stands still in the card */
#define SCR_E_LATE 0x80u                   /* beside SC_E_*, for scr_own_error: over 5 s, but the card answers */
#define READ_BYTES 0x4000u                 /* read from the card at a time: half of one of the streamer's own reads */
#define JOB_STACK_BYTES 0x1000u            /* (scr_file.c; test_script_load.py measures what it takes of them) */
#define FIL_BYTES 0x58u                    /* FatFs's FIL, as stock was built */
#define SCR_TEXT 56u                       /* an error's words: SC_ERR_TEXT, on a whole 4 */
#define NAME_BYTES (SC_PATH + 4u)          /* a script's name in a file: "js:" and a path, on a whole 4 */
#define ALL_INSTANCES ((2u << SCR_ALL) - 1u)

/* A script's state goes on where scr.h's end. SCR_NONE with a path: no slot names it, its number is still its own */
enum {
    SCR_TAKEN = SCR_ERROR + 1,             /* its number is taken, its path is being written */
    SCR_STOPPED                            /* an error while it played: not yet in words */
};
enum { JOB_NONE, JOB_LOAD, JOB_INSTANCE, JOB_COPY };
/* What scr_frame has to tell: a slot was left out of what was read, as there were 16 scripts, or as its name is too
   long or there was no memory; Pack did not copy a script */
enum { TELL_NOTHING, TELL_SIXTEEN, TELL_LEFT_OUT, TELL_NOT_COPIED };

/* One of the project's scripts. Each change of its state is made in a critical section */
struct script {
    volatile uint8_t state;
    uint8_t generation;                    /* + 1 whenever something takes it away from a job */
    uint8_t named;                         /* a slot names it (scr_keep) */
    uint8_t fresh;                         /* asked for and not named since: scr_keep does not let it go */
    uint8_t old;                           /* the project before the one that is read had it: its number may be taken */
    uint8_t chosen;                        /* the GUI chose it: its 5 s run from then */
    uint8_t told;                          /* its error has been shown */
    uint8_t again;                         /* it plays, and the GUI chose it once more: its file may have changed */
    int8_t result;                         /* SCR_STOPPED: why */
    const struct sc_inst *stopped_in;      /* .. and in which instance */
    uint32_t since;                        /* AUDIO_BLOCKS when its 5 s began */
    uint32_t asked;                        /* .. when somebody last asked for it, or let it go */
    uint32_t denied, denied_room;          /* the instances there was no memory for, and how much there was */
    struct sc_prog *program;
    void *curve;
    char text[SCR_TEXT], path[SC_PATH], name[64];
};

/* What is done beside the disk task's own work (scr_file.c) */
struct job {
    volatile uint8_t kind;
    uint8_t number, pad;                   /* for which script; the instance's */
    uint8_t generation;                    /* the script's as it began */
    uint8_t stop;                          /* the heap is wanted by somebody else */
    uint32_t job_stack, task_stack;        /* the stack pointer of whichever stands still */
};

/* The file it reads */
struct file {
    uint8_t reading;                       /* the script's 5 s count */
    uint8_t open;
    uint8_t kept;                          /* the script itself, opened for its size: not opened again */
    uint8_t mounted;                       /* the card has been looked for again */
    uint8_t late;                          /* its 5 s were over */
    uint8_t *piece;                        /* READ_BYTES at the end of the reader's room */
    uint32_t left, have, at;               /* bytes still on the card; in `piece`; of those, given */
    uint32_t fil[FIL_BYTES / 4u];
};

/* Copies of the scripts in the project's own folder (scr_pack.c) */
struct tree;
struct pack {
    uint8_t state;
    uint8_t names;                         /* > 0: the project's file has name[number], not the table's paths */
    uint8_t first;                         /* Save As: the copies are made before its command. Pack: after it */
    uint8_t moved;                         /* some script has another name in the file now */
    uint32_t command;                      /* Save As: its place in the queue */
    struct tree *tree;                     /* while the job runs */
    char folder[SC_PATH];                  /* "\Presets\NAME\" of the project that gets them */
    char name[SCR_MAX][SC_PATH];
};

/* In the block of the hand-over (scr.h), after scr_eng.c's part */
struct loader {
    struct scr_ready ready;                /* first: scr.h */
    struct script script[SCR_MAX];
    struct held *leaving;                  /* memory on its way back to the heap (scr_mem.c) */
    uint32_t leaving_since;                /* AUDIO_BLOCKS when the last of it left */
    uint32_t last_pass;                    /* AUDIO_BLOCKS at the disk task's last pass */
    uint8_t chosen;                        /* 1 + the script the GUI chose last, until its turn comes */
    uint8_t project;                       /* a project's load waits or runs */
    uint8_t command;                       /* a file command runs: it may take long */
    uint8_t settled;                       /* scr_keep has nothing to do while it is asked `used` again */
    uint8_t tell;                          /* TELL_* */
    uint8_t arrived;                       /* a project was read that has scripts in its own folder */
    volatile uint8_t stopped;              /* a script was stopped while it played: its error is to be put in words */
    uint32_t used;
    uint32_t renames;                      /* 1 + the place in the queue of a project's renaming */
    char xml[NAME_BYTES];                  /* scr_xml_name's answer */
    struct pack pack;
    struct job job;
    struct file file;
    uint64_t stack[JOB_STACK_BYTES / 8u];  /* the job's */
};
#define BLOCK_BYTES (SCR_ENG_BYTES + sizeof(struct loader))
_Static_assert(BLOCK_BYTES % 4u == 0 && SCR_ENG_BYTES % 8u == 0, "zeroed by words, the stack starts on a whole 8");

/* ---- scr_load.c */
struct loader *scr_loader(void);           /* 0 before the first script ever */
void *scr_take_block(uint32_t bytes, uint32_t spare);
struct loader *scr_take_loader(void);      /* .. taken now, if there is room */
unsigned scr_copy_text(char *to, unsigned size, const char *from);
void scr_own_error(const struct script *script, unsigned code, char *text);
/* .. in the critical section: an error to show; its program and all it has go; it waits to be read */
void scr_failed(struct loader *loader, unsigned number, const char *text);
void scr_drop_program(struct loader *loader, unsigned number);
void scr_begin_wait(struct script *script, uint8_t chosen);
/* ---- scr_xml.c */
int scr_same_file(const char *one, const char *other);             /* .. as the card compares them */
unsigned scr_project_part(const char *path, const char *project);  /* "\Presets\NAME\" in it, letters; 0: none */
int scr_same_start(const char *one, const char *other, unsigned length);
unsigned scr_folder_of(char to[SC_PATH], const char *project);     /* "\Presets\NAME\" -> its length; 0: too long */
void scr_xml_look(struct loader *loader, uint32_t at, int command_waits);
/* ---- scr_pack.c, disk task */
int scr_pack_look(struct loader *loader, uint32_t at, int command_waits);
int scr_pack_next(struct loader *loader, uint8_t *wavetable);
void scr_pack_copy(struct loader *loader);                         /* JOB_COPY */
/* ---- scr_file.c, disk task */
int scr_halt(void *loader);                                        /* the three of struct sc_card */
int scr_open_file(void *loader, const char *path);
int scr_read_file(void *loader, char *to, uint32_t bytes);
int scr_compile(struct loader *loader, const char *path, const struct sc_card *card, void **room, struct sc_err *error);
void scr_job_start(struct loader *loader, unsigned kind, unsigned number, unsigned pad);
void scr_job_run(struct loader *loader);
/* ---- scr_mem.c. Disk task, with the heap in its hands (wt_heap_in) */
uint32_t scr_memory_free(void);            /* between the permanent memory and the heap (any task) */
uint32_t scr_memory_most(void);            /* the most scr_memory_take can give now */
void *scr_memory_take(uint32_t bytes);     /* on a whole 16, noise; 0: there is not that much */
void scr_memory_give(void *bytes);         /* back at once: nobody else has ever seen it */
struct sc_prog *scr_memory_settle(void *room, int (*halt)(void *), void *context, int *result);
void scr_memory_leave(struct loader *loader, void *bytes);     /* back once nobody can read it; critical section */
int scr_memory_left(const struct loader *loader);              /* .. nobody can now */
void scr_memory_collect(struct loader *loader);                /* .. so it goes */
#endif
