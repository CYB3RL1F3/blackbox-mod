/*
 * SCRIPT's reader on a computer, for test_script_rooms.py: `scripthost folder file.ts ..` reads each script in every
 * room there can be, in steps of 8 bytes, from none up to EXTRA bytes more than the first that is enough. The room
 * lies between two pages nobody may touch: once right after the first, once right before the second. For each change
 * of the answer it prints: the file, the size, the error's number and the program's sum.
 */
#include <signal.h>
#include <stdio.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>

#include "scripts/script.h"

enum { MOST = 0x100000, EXTRA = 0x6000, GUARD = 0x10000, PATH_MOST = 1024 };
static const char scripts[] = "\\Scripts\\";

static FILE *open_now;
static uint32_t tried;

/* context: the folder that is \Scripts */
static int open_file(void *context, const char *path)
{
    char name[PATH_MOST];
    snprintf(name, sizeof name, "%s/%s", (const char *)context, path + sizeof scripts - 1);
    for (char *letter = name; *letter; letter++)
        if (*letter == '\\')
            *letter = '/';
    if (open_now)
        fclose(open_now);
    open_now = fopen(name, "rb");
    return open_now ? SC_OK : SC_E_NOFILE;
}

static int read_file(void *context, char *to, uint32_t most)
{
    (void)context;
    return (int)fread(to, 1, most, open_now);
}

/* A write outside the room ends here: the size is what is wanted, and no report of a crash. */
static void tell_fault(int signal_number)
{
    char line[80];
    const int length = snprintf(line, sizeof line, "FAULT %d in a room of %u bytes\n", signal_number, tried);
    if (write(1, line, (size_t)length) < 0)
        _exit(2);
    _exit(1);
}

static uint32_t sum_of(const uint8_t *bytes, uint32_t count)
{
    uint32_t sum = 0;
    for (uint32_t i = 0; i < count; i++)
        sum = sum * 33u + bytes[i];
    return sum;
}

/* -> the error, and the program's sum. */
static int read_script(const char *folder, const char *name, char *room, uint32_t size, uint32_t *sum)
{
    const struct sc_card card = {(void *)(uintptr_t)folder, open_file, read_file, 0};
    char path[SC_PATH];
    struct sc_err error;
    snprintf(path, sizeof path, "%s%s", scripts, name);
    memset(room, 0xa5, size);
    const int result = sc_compile(room, size, path, &card, &error);
    const struct sc_prog *const program = (const void *)room;
    *sum = result == SC_OK ? sum_of((const uint8_t *)room, program->size) : 0;
    return result;
}

static void try_rooms(const char *folder, const char *name, char *pages)
{
    int last = -1;
    uint32_t last_sum = 0, enough = MOST - EXTRA;
    for (tried = 0; tried <= enough + EXTRA && tried <= MOST; tried += 8u) {
        uint32_t sum, other_sum;
        const int result = read_script(folder, name, pages, tried, &sum);
        const int other = read_script(folder, name, pages + MOST - tried, tried, &other_sum);
        if (result == SC_OK && last != SC_OK && enough == MOST - EXTRA)
            enough = tried;
        if (result != last || sum != last_sum || other != result || other_sum != sum)
            printf("%s %u %d %08x\n", name, tried, other == result && other_sum == sum ? result : 1000, sum);
        last = result;
        last_sum = sum;
    }
}

int main(int count, char **names)
{
    const int signals[] = {SIGSEGV, SIGBUS, SIGABRT, SIGILL, SIGTRAP, SIGFPE, SIGALRM};
    char *const pages = mmap((void *)0x10000000000, MOST + 2 * GUARD, PROT_NONE, MAP_PRIVATE | MAP_ANON, -1, 0);
    for (unsigned i = 0; i < sizeof signals / sizeof *signals; i++)
        signal(signals[i], tell_fault);
    alarm(120);
    if (pages == MAP_FAILED || mprotect(pages + GUARD, MOST, PROT_READ | PROT_WRITE))
        return 2;
    for (int i = 2; i < count; i++)
        try_rooms(names[1], names[i], pages + GUARD);
    return 0;
}
