/*
 * What the unit has no instruction for: remainders, powers, sines and the like, for both of SCRIPT's interpreters
 * (2.13, script_math.h). + - * / %, whole powers and Math.sqrt, floor .. give a computer's numbers to the last bit or
 * nearly; sin and cos are within 1.5e-11 of them, the other functions within about 1e-6 of the value (single precision
 * inside, as the mod's own).
 * Bank 2, leaf code.
 */
#include "scripts/script_math.h"
#include "scripts/script_known_words.h"

#define NOT_INLINED __attribute__((noinline))
#define NO_NUMBER __builtin_nan("")

union double_bits {
    double number;
    uint32_t half[2]; /* the higher one: the sign, 11 bits of exponent, the mantissa's first 20 */
};

#define EXPONENT_SHIFT 20
#define EXPONENT_OF_ONE 1023
#define LOG2_OF_E 1.4426950408889634

/*
 * x % y as a computer gives it, for what the interpreters' own few instructions do not cover: x below 0, a quotient
 * rounded up to the next whole number or over 2 ** 53 (then a bigger y first, 2 ** 52 times at a go: the remainder's
 * remainder is the same).
 */
NOT_INLINED double remainder_of(double x, double y)
{
    const double step = 4503599627370496.0, divisor = without_sign(y);
    double left = without_sign(x), scaled = divisor;
    if (!(left < __builtin_inf()) || !(divisor > 0))
        return NO_NUMBER;
    if (divisor == __builtin_inf())
        return x;
    while (left / scaled >= step)
        scaled *= step;
    for (;; scaled *= 1.0 / step) {
        left = __builtin_fma(-round_to_zero(left / scaled), scaled, left);
        if (left < 0)
            left += scaled;
        if (scaled == divisor)
            return x < 0 ? -left : left;
    }
}

/* .. for a number that does not fit in 32 bits: its lowest 32, as a computer has it; 0 for NaN and infinite. */
NOT_INLINED int32_t far_whole_bits(double x)
{
    const double all = 4294967296.0;
    if (!(without_sign(x) < __builtin_inf()))
        return 0;
    x = round_to_zero(x);
    x -= round_down(x * (1.0 / all)) * all; /* (exact: 2 ** 32 only moves the exponent) */
    return (int32_t)(uint32_t)x;
}

/* 2 ** x */
static NOT_INLINED double exponential(double x)
{
    if (x >= 1024.0)
        return __builtin_inf();
    if (x < -1022.0)
        return 0;
    if (x != x)
        return x;
    const double whole = round_down(x + 0.5);
    const float part = (float)(x - whole);
    float sum = .00967151f + part * .00132647f;
    sum = .05550734f + part * sum;
    sum = .24022242f + part * sum;
    sum = .69314698f + part * sum;
    union double_bits result = {(double)(1.f + part * sum)};
    result.half[1] += (uint32_t)(int32_t)whole << EXPONENT_SHIFT;
    return result.number;
}

/* The logarithm to the base 2. */
static NOT_INLINED double logarithm(double x)
{
    if (!(x > 0))
        return x == 0 ? -__builtin_inf() : NO_NUMBER;
    if (x == __builtin_inf())
        return x;
    union double_bits bits = {x};
    int32_t exponent = (int32_t)(bits.half[1] >> EXPONENT_SHIFT) - EXPONENT_OF_ONE;
    bits.half[1] = (bits.half[1] & ((1u << EXPONENT_SHIFT) - 1u)) | (uint32_t)EXPONENT_OF_ONE << EXPONENT_SHIFT;
    float mantissa = (float)bits.number;
    if (mantissa > 1.41421356f) {
        mantissa *= .5f;
        exponent++;
    }
    const float ratio = (mantissa - 1.f) / (mantissa + 1.f), square = ratio * ratio;
    const float sum = 2.88539008f + square * (.96179885f + square * (.57671437f + square * .43173639f));
    return (double)exponent + (double)(ratio * sum);
}

/* To the base 10: whole for 10, 100, 1000 .., as in a computer. */
static double logarithm_of_ten(double x)
{
    const double near = 2e-6, result = logarithm(x) * 0.3010299956639812, whole = round_half_up(result);
    if (without_sign(result - whole) < near && power_of(10.0, whole) == x)
        return whole;
    return result;
}

/* atan, 7 decimals: a sum of six terms on 0 .. 1, the rest folded into it. */
static NOT_INLINED float arc_tangent(float x)
{
    const float size = x < 0.f ? -x : x;
    const float ratio = size > 1.f ? 1.f / size : size;
    const float square = ratio * ratio;
    float sum = -.03701267f + square * .00786326f;
    sum = .08387085f + square * sum;
    sum = -.13487176f + square * sum;
    sum = .19881479f + square * sum;
    sum = -.33326515f + square * sum;
    float angle = ratio * (.99999935f + square * sum);
    if (size > 1.f)
        angle = 1.5707963f - angle;
    return x < 0.f ? -angle : angle;
}

/* atan2(y, x), all four quarters and the axes. */
NOT_INLINED double angle_of(double y, double x)
{
    const double quarter = 1.5707963267948966, half = 3.141592653589793;
    if (x != x || y != y)
        return NO_NUMBER;
    if (x == 0 && y == 0)
        return 0;
    if (x == 0)
        return y > 0 ? quarter : -quarter;
    const double angle = (double)arc_tangent((float)(y / x));
    if (x > 0)
        return angle;
    return y >= 0 ? angle + half : angle - half;
}

/* A whole power: multiplied out, so that 10 ** 3 is 1000. */
static double whole_power(double x, int32_t power)
{
    double result = 1;
    for (uint32_t left = (uint32_t)(power < 0 ? -power : power); left; left >>= 1, x *= x)
        if (left & 1u)
            result *= x;
    return power < 0 ? 1.0 / result : result;
}

/* x ** y: by multiplying where y is a whole number, by a logarithm where not. */
NOT_INLINED double power_of(double x, double y)
{
    const double most = 2147483647.0;
    const int32_t whole = (int32_t)(y > -most && y < most ? y : 0);
    if ((double)whole == y)
        return whole_power(x, whole);
    if (x == 0 && y == y)
        return y > 0 ? 0 : __builtin_inf();
    const double result = exponential(y * logarithm(without_sign(x)));
    if (!(x < 0))
        return result;
    if (round_to_zero(y) != y) /* only a whole power has a value: its sign is the power's last bit's */
        return NO_NUMBER;
    return round_to_zero(y * 0.5) != y * 0.5 ? -result : result;
}

/* tanh; past 9 it is 1 to all the digits there are. */
static double hyperbolic_tangent(double x)
{
    if (x > 9.0 || x < -9.0)
        return x > 0 ? 1.0 : -1.0;
    const float power = (float)exponential(x * (2.0 * LOG2_OF_E));
    return (double)((power - 1.f) / (power + 1.f));
}

/* The arc sine; 1 / 0 is a quarter turn, as it should be. */
static double arc_sine(float x)
{
    return (double)arc_tangent(x / square_root_of_float((1.f - x) * (1.f + x)));
}

/* Math's functions of one number, by name. */
NOT_INLINED double math_of_one(uint32_t word, double x)
{
    switch (word) {
    case W_SIN: return sine_of_turns(x * TURNS_A_RADIAN);
    case W_COS: return sine_of_turns(x * TURNS_A_RADIAN + 0.25);
    case W_TAN: return sine_of_turns(x * TURNS_A_RADIAN) / sine_of_turns(x * TURNS_A_RADIAN + 0.25);
    case W_ASIN: return arc_sine((float)x);
    case W_ACOS: return 1.5707963267948966 - arc_sine((float)x);
    case W_ATAN: return (double)arc_tangent((float)x);
    case W_EXP: return exponential(x * LOG2_OF_E);
    case W_LOG: return logarithm(x) * 0.6931471805599453;
    case W_LOG2: return logarithm(x);
    case W_LOG10: return logarithm_of_ten(x);
    case W_TANH: return hyperbolic_tangent(x);
    case W_SQRT: return square_root(x);
    case W_ABS: return without_sign(x);
    case W_FLOOR: return round_down(x);
    case W_CEIL: return round_up_to(x);
    case W_ROUND: return round_half_up(x);
    case W_TRUNC: return round_to_zero(x);
    case W_SIGN: return sign_of(x);
    case W_FROUND: return (double)(float)x;
    case W_CLZ32: return whole_bits(x) ? __builtin_clz((uint32_t)whole_bits(x)) : 32.0;
    }
    return NO_NUMBER;
}

/* Math.PI .. Math.LOG10E. */
NOT_INLINED int math_constant(uint32_t word, double *number)
{
    static const double constants[] = {3.141592653589793, 2.718281828459045, 0.6931471805599453, 2.302585092994046,
        1.4142135623730951, 0.7071067811865476, 1.4426950408889634, 0.4342944819032518};
    if (word - W_PI > W_LOG10E - W_PI)
        return 0;
    *number = constants[word - W_PI];
    return 1;
}

/* .. of nothing. */
double math_of_nothing(uint32_t word)
{
    switch (word) {
    case W_MIN: return __builtin_inf();
    case W_MAX: return -__builtin_inf();
    case W_HYPOT: return 0;
    }
    return NO_NUMBER;
}

/* .. of two. */
double math_of_two(uint32_t word, double x, double y)
{
    switch (word) {
    case W_ATAN2: return angle_of(x, y);
    case W_POW: return power_of(x, y);
    case W_IMUL: return (double)(int32_t)((uint32_t)whole_bits(x) * (uint32_t)whole_bits(y));
    case W_MIN: return x < y || x != x ? x : y;
    case W_MAX: return x > y || x != x ? x : y;
    case W_HYPOT: return square_root(x * x + y * y);
    }
    return NO_NUMBER;
}
