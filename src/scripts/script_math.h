/*
 * Numbers for both of SCRIPT's interpreters (2.13): the unit's own instructions, and what they do not cover
 * (script_math.c). Nobody else includes this.
 */
#ifndef SCRIPT_MATH_H
#define SCRIPT_MATH_H
#include "scripts/script_op.h"

#ifdef __arm__
#define ONE_INSTRUCTION(name, instruction) \
    INLINE double name(double x) \
    { \
        __asm__(instruction ".f64 %P0, %P0" : "+w"(x)); \
        return x; \
    }

/* The unit's own instruction. */
INLINE float square_root_of_float(float x)
{
    __asm__("vsqrt.f32 %0, %0" : "+t"(x));
    return x;
}
#else /* (the tests run these files on a computer too) */
#define ONE_INSTRUCTION(name, instruction) \
    INLINE double name(double x) \
    { \
        return computer_##name(x); \
    }
#define computer_without_sign __builtin_fabs
#define computer_round_down __builtin_floor
#define computer_round_up_to __builtin_ceil
#define computer_round_to_zero __builtin_trunc
#define computer_square_root __builtin_sqrt
#define square_root_of_float __builtin_sqrtf
#endif
ONE_INSTRUCTION(without_sign, "vabs")
ONE_INSTRUCTION(round_down, "vrintm")
ONE_INSTRUCTION(round_up_to, "vrintp")
ONE_INSTRUCTION(round_to_zero, "vrintz")
ONE_INSTRUCTION(square_root, "vsqrt")

#define TURNS_A_RADIAN 0.15915494309189535      /* 1 / (2 pi) */
#define SMALLEST_NUMBER 2.2250738585072014e-308 /* the unit has none between it and 0 */

/* x in turns -> its sine: 6 terms, 1.5e-11 at most from it; 1 at a quarter, never over it. */
INLINE double sine_of_turns(double x)
{
    x -= round_down(x + 0.5);
    if (x > 0.25)
        x = 0.5 - x;
    else if (x < -0.25)
        x = -0.5 - x;
    const double square = x * x;
    double sum = __builtin_fma(square, -14.326104655300833, 41.998271484718295);
    sum = __builtin_fma(sum, square, -76.70357049087302);
    sum = __builtin_fma(sum, square, 81.605207048785317);
    sum = __builtin_fma(sum, square, -41.341701906348696);
    sum = __builtin_fma(sum, square, 6.2831853064243379);
    return sum * x;
}

/* Halves are rounded up, as in a computer's Math.round. */
INLINE double round_half_up(double x)
{
    const double low = round_down(x);
    return x - low >= 0.5 ? low + 1.0 : low;
}

/* 1, -1, or x itself: 0, no number. */
INLINE double sign_of(double x)
{
    if (x > 0)
        return 1.0;
    return x < 0 ? -1.0 : x;
}

int32_t far_whole_bits(double x); /* whole_bits() for a number that does not fit in 32 */

/* A number as the 32 bits & | ^ << >> work on: whole, modulo 2 ** 32. */
INLINE int32_t whole_bits(double x)
{
    if (x > -2147483649.0 && x < 2147483648.0)
        return (int32_t)x;
    return far_whole_bits(x);
}

/* Which item of a list a number names. It names none unless it is equal to what this gives. */
INLINE uint32_t as_index(double x)
{
#ifdef __arm__
    return (uint32_t)x; /* (vcvt: 0 for those, the most there is for what is too big) */
#else
    return x >= 0 && x < 4294967295.0 ? (uint32_t)x : 0xffffffffu;
#endif
}

/* The next one of a row that looks like chance, 0 .. below 1. */
INLINE double next_random(uint32_t *state)
{
    uint32_t bits = *state;
    bits ^= bits << 13;
    bits ^= bits >> 17;
    bits ^= bits << 5;
    *state = bits;
    return (double)bits * (1.0 / 4294967296.0);
}

double remainder_of(double x, double y); /* x % y */

/* What that takes when x is far bigger than y, over the operation's weight: it goes 52 powers of two at a time. */
INLINE int32_t remainder_quarters(double x, double y)
{
    const union number_bits top = {without_sign(x)}, bottom = {without_sign(y)};
    const int32_t powers = (int32_t)(top.half[1] >> 20) - (int32_t)(bottom.half[1] >> 20), at_a_time = 52;
    return powers > at_a_time ? powers >> 3 : 0;
}

double power_of(double x, double y);
double angle_of(double y, double x); /* atan2 */
/* Math's function `word` (script_known_words.h, W_SIN ..) of one number, of two. */
double math_of_one(uint32_t word, double x);
double math_of_two(uint32_t word, double x, double y);
double math_of_nothing(uint32_t word);            /* Math.max() */
int math_constant(uint32_t word, double *number); /* Math.PI: 1 */
#endif
