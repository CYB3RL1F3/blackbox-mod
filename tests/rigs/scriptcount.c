/* Counts the instructions the emulator runs, for scriptrig.py: its block hook, in C, because 500 KB of script take the
   reader some 200 million of them. Built on this computer. */
#include <stdint.h>

#define BLOCKS 0x10000u /* starts of blocks that are remembered, a power of 2 */

struct counter {
    uint64_t instructions;
    int (*read_memory)(void *emulator, uint64_t address, void *to, uint64_t size); /* uc_mem_read */
    struct {
        uint32_t address, instructions;
    } blocks[BLOCKS];
};

/* How many instructions these bytes are: Thumb's are 2 or 4 bytes, the first five bits tell. */
static uint32_t count_in(const uint16_t *code, uint32_t halves)
{
    uint32_t count = 0;
    for (uint32_t at = 0; at < halves; count++)
        at += code[at] >= 0xe800u ? 2u : 1u;
    return count;
}

/* The emulator is about to run the `size` bytes at `address`. */
void count_block(void *emulator, uint64_t address, uint32_t size, struct counter *counter)
{
    const uint32_t place = (uint32_t)(address >> 1) % BLOCKS;
    uint16_t code[2048];
    if (counter->blocks[place].address != (uint32_t)address && size <= sizeof code) {
        counter->read_memory(emulator, address, code, size);
        counter->blocks[place].address = (uint32_t)address;
        counter->blocks[place].instructions = count_in(code, size / 2u);
    }
    counter->instructions += counter->blocks[place].instructions;
}
