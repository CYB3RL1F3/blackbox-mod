/*
 * Level 2: numbers as text, text as numbers (2.13, script_machine.h). A number becomes the shortest text that reads as
 * that number again, as in a computer: worked out in whole numbers of any length (machine->digits), so it is exact.
 * Bank 2, leaf code.
 */
#include "scripts/script_machine.h"
#include "scripts/script_math.h"

/* ---- text -> number ---- */
static int is_digit(struct text text, uint32_t at)
{
    return at < text.length && text.letters[at] >= '0' && text.letters[at] <= '9';
}

/* 0 past the end. */
static char letter_at(struct text text, uint32_t at)
{
    return at < text.length ? text.letters[at] : 0;
}

/* What " 12 " has around it. */
static uint32_t skip_blanks(struct text text, uint32_t at)
{
    while (at < text.length && is_blank(text.letters[at]))
        at++;
    return at;
}

/* 0 .. 9, a .. z as 10 .. 35; more: no digit. */
static unsigned digit_at(struct text text, uint32_t at)
{
    if (is_digit(text, at))
        return (unsigned)text.letters[at] - '0';
    const unsigned letter = ((uint8_t)letter_at(text, at) | 32u) - 'a';
    return letter < 26u ? letter + 10u : 99u;
}

/* 0xff, 0b11, 0o17, at the letter after the 0. */
static NEVER_INLINE double parse_base(struct text text, uint32_t *at)
{
    const unsigned mark = (unsigned)letter_at(text, *at) | 32u;
    const uint32_t start = ++*at;
    unsigned base = mark == 'b' ? 2u : 8u;
    double value = 0;
    if (mark == 'x')
        base = 16u;
    for (; *at < text.length; ++*at) {
        const unsigned digit = digit_at(text, *at);
        if (digit >= base)
            break;
        value = value * (double)base + (double)digit;
    }
    return *at == start ? NO_NUMBER : value;
}

/* A number of 32 digits: the sum of two, the second one less than the first one's last place. */
struct long_number {
    double value, rest;
};

/* number * factor + digit */
static void multiply_and_add(struct long_number *number, double factor, double digit)
{
    const double product = number->value * factor;
    const double rest = __builtin_fma(number->value, factor, -product) + number->rest * factor + digit;
    number->value = product;
    if (product == __builtin_inf())
        return;
    number->value += rest;
    number->rest = rest - (number->value - product);
}

/* number / divisor */
static void divide(struct long_number *number, double divisor)
{
    const double quotient = number->value / divisor;
    const double rest = (__builtin_fma(-quotient, divisor, number->value) + number->rest) / divisor;
    number->value = quotient + rest;
    number->rest = rest - (number->value - quotient);
}

/* number * 10 ** tens: by 22 places at once as long as it can, the most that is exact. */
static double move_point(struct long_number number, int tens)
{
    const double far = 1e22;
    const int far_places = 22;
    while (tens && number.value > 0 && number.value < __builtin_inf()) {
        const int is_far = tens >= far_places || tens <= -far_places;
        const int places = is_far ? far_places : 1;
        const double factor = is_far ? far : 10.0;
        if (tens > 0)
            multiply_and_add(&number, factor, 0);
        else
            divide(&number, factor);
        tens += tens > 0 ? -places : places;
    }
    return number.value;
}

/* The e-3 of 12.5e-3, at the e; 0: there is none. */
static int parse_exponent(struct text text, uint32_t *at)
{
    const int most = 1000, minus = letter_at(text, *at + 1u) == '-';
    const uint32_t first = *at + 1u + (uint32_t)(minus || letter_at(text, *at + 1u) == '+');
    int exponent = 0;
    if ((letter_at(text, *at) | 32) != 'e' || !is_digit(text, first))
        return 0;
    for (*at = first; is_digit(text, *at); ++*at)
        exponent = exponent < most ? exponent * 10 + (text.letters[*at] - '0') : exponent;
    return minus ? -exponent : exponent;
}

/* 12.5e-3: the number a computer reads. The first 32 digits count, twice what a number holds. */
static NEVER_INLINE double parse_decimal(struct text text, uint32_t *at)
{
    const double most = 1e31;
    struct long_number number = {0, 0};
    int tens = 0, after_point = 0;
    uint32_t i = *at, digits = 0;
    for (; is_digit(text, i) || (letter_at(text, i) == '.' && !after_point); i++) {
        if (text.letters[i] == '.') {
            after_point = 1;
            continue;
        }
        digits++;
        if (number.value < most) {
            multiply_and_add(&number, 10.0, (double)(text.letters[i] - '0'));
            tens -= after_point;
        } else {
            tens += !after_point;
        }
    }
    *at = i;
    if (!digits)
        return NO_NUMBER;
    tens += parse_exponent(text, at);
    return move_point(number, tens);
}

/* Is it "Infinity" from there on? */
static int is_infinity(struct text text, uint32_t at)
{
    static const char infinity[] = "Infinity";
    uint32_t i = 0;
    while (infinity[i] && letter_at(text, at + i) == infinity[i])
        i++;
    return !infinity[i];
}

/* is_whole_text: Number("12px") is no number; 0: parseFloat("12px") is 12. */
double parse_number(struct text text, int is_whole_text)
{
    uint32_t at = skip_blanks(text, 0);
    const int minus = letter_at(text, at) == '-';
    double value;
    if (is_whole_text && at == text.length)
        return 0;
    at += minus || letter_at(text, at) == '+';
    const char second = (char)(letter_at(text, at + 1u) | 32);
    if (is_infinity(text, at)) {
        value = __builtin_inf();
        at += 8u;
    } else if (is_whole_text && letter_at(text, at) == '0' && (second == 'x' || second == 'b' || second == 'o')) {
        at++;
        value = parse_base(text, &at);
    } else {
        value = parse_decimal(text, &at);
    }
    if (is_whole_text && skip_blanks(text, at) != text.length)
        return NO_NUMBER;
    return minus ? -value : value;
}

/* Number(value). */
double to_number(struct machine *machine, cell value)
{
    const struct text text = letters_of(machine, value);
    switch (tag_of(value)) {
    case TAG_NULL: return 0;
    case TAG_BOOLEAN: return (double)low_of(value);
    case TAG_ATOM:
    case TAG_TEXT:
        if (!take_quarters(machine, QUARTERS_TO_READ_NUMBER + QUARTERS_A_LETTER * text.length))
            return NO_NUMBER;
        return parse_number(text, 1);
    }
    return is_number(value) ? as_number(value) : NO_NUMBER;
}

/* parseInt("ff", 16); base 0: 10, or 16 after 0x. */
double parse_whole_number(struct text text, double base)
{
    uint32_t at = skip_blanks(text, 0);
    const int minus = letter_at(text, at) == '-';
    double value = 0;
    at += minus || letter_at(text, at) == '+';
    const int is_hex = letter_at(text, at) == '0' && (letter_at(text, at + 1u) | 32) == 'x';
    base = (double)whole_bits(base);
    if (is_hex && (base == 0 || base == 16.0)) {
        at += 2u;
        base = 16.0;
    }
    if (base == 0)
        base = 10.0;
    if (base < 2.0 || base > 36.0)
        return NO_NUMBER;
    const uint32_t start = at;
    for (; at < text.length; at++) {
        const unsigned digit = digit_at(text, at);
        if ((double)digit >= base)
            break;
        value = value * base + (double)digit;
    }
    if (at == start)
        return NO_NUMBER;
    return minus ? -value : value;
}

/* ---- numbers of any length: up to DIGIT_WORDS times 32 bits, the lowest first ---- */
struct digits {
    struct machine *machine;
    uint32_t *remainder, *scale; /* the value is remainder / scale */
    uint32_t *half_step;         /* half the way to the next number, as a part of scale too */
    uint32_t used;               /* words: the last one of scale is 0, the one before is not */
};

/* So many times over all the words of one of them: one and a third for a word, five words' worth to begin. */
static void take_word_quarters(const struct digits *digits, uint32_t times)
{
    take_quarters(digits->machine, times * (digits->used + 5u) * 4u / 3u);
}

/* words *= factor. The long numbers: 32 bits a word, the lowest first. */
static void multiply(uint32_t *words, uint32_t used, uint32_t factor)
{
    uint32_t carry = 0;
    for (uint32_t i = 0; i < used; i++) {
        const uint64_t product = (uint64_t)words[i] * factor + carry;
        words[i] = (uint32_t)product;
        carry = (uint32_t)(product >> 32);
    }
}

/* words *= 10 ** tens */
static void multiply_by_tens(uint32_t *words, uint32_t used, int tens)
{
    const uint32_t most = 1000000000u; /* of these powers, in 32 bits */
    const int most_tens = 9;
    for (; tens >= most_tens; tens -= most_tens)
        multiply(words, used, most);
    uint32_t factor = 1;
    while (tens--)
        factor *= 10u;
    multiply(words, used, factor);
}

/* words = low + high * 2 ** 32, 2 ** bits times. */
static void set_words(uint32_t *words, uint32_t used, uint32_t low, uint32_t high, uint32_t bits)
{
    const uint32_t whole = bits >> 5, rest = bits & 31u;
    for (uint32_t i = 0; i < used; i++)
        words[i] = 0;
    words[whole] = low << rest;
    words[whole + 1u] = high << rest | (rest ? low >> (32u - rest) : 0);
    if (rest)
        words[whole + 2u] = high >> (32u - rest);
}

/* one + other against scale: below 0, 0, above 0. From the highest word on: the first ones tell most of the time. */
static int compare_sum(const uint32_t *one, const uint32_t *other, const uint32_t *scale, uint32_t used)
{
    int64_t left = 0;
    for (uint32_t i = used; i-- && left >= -1 && left < 1;) /* (what comes after it is more than -1, less than 2) */
        left = left * 0x100000000 + (int64_t)one[i] + (other ? other[i] : 0u) - scale[i];
    return left ? (left < 0 ? -1 : 1) : 0;
}

/* words -= less * times; it is not below it. */
static void subtract(uint32_t *words, const uint32_t *less, uint32_t used, uint32_t times)
{
    int64_t borrow = 0;
    for (uint32_t i = 0; i < used; i++) {
        borrow += (int64_t)words[i] - (int64_t)((uint64_t)less[i] * times);
        words[i] = (uint32_t)borrow;
        borrow >>= 32;
    }
}

/* number (above 0) = remainder / scale * 10 ** tens, below 1 and not below 0.1 -> tens. */
static NEVER_INLINE int begin_digits(struct machine *machine, struct digits *digits, double number)
{
    /* number = its 53 bits as a whole number * 2 ** binary */
    const uint32_t words_at_least = 5, highest_bit = 0x100000u;
    const int bits_after_first = 52, no_power = 1023 + bits_after_first;
    const double tens_a_power = 0.30102999566398; /* log10(2) */
    const cell bits = from_number(number);
    const int binary = (int)(tag_of(bits) >> 20) - no_power, power = binary + bits_after_first;
    const uint32_t up = binary > 0 ? (uint32_t)binary : 0;
    const uint32_t down = binary < 0 ? (uint32_t)-binary : 0;
    int tens = (int)((double)power * tens_a_power) - (power < 0);
    uint32_t used = (up + down) / 32u + words_at_least;
    if (used > DIGIT_WORDS)
        used = DIGIT_WORDS;
    *digits = (struct digits){machine, machine->digits[0], machine->digits[1], machine->digits[2], used};
    take_quarters(machine, QUARTERS_TO_BEGIN_DIGITS);
    take_word_quarters(digits, 4u + (uint32_t)(tens < 0 ? -tens : tens) / 4u);
    set_words(digits->remainder, used, low_of(bits), (tag_of(bits) & (highest_bit - 1u)) | highest_bit, up + 1u);
    set_words(digits->half_step, used, 1, 0, up);
    set_words(digits->scale, used, 1, 0, down + 1u);
    if (tens > 0)
        multiply_by_tens(digits->scale, used, tens);
    if (tens < 0) {
        multiply_by_tens(digits->remainder, used, -tens);
        multiply_by_tens(digits->half_step, used, -tens);
    }
    while (compare_sum(digits->remainder, 0, digits->scale, used) >= 0) {
        multiply(digits->scale, used, 10);
        tens++;
    }
    while (!digits->scale[digits->used - 2u])
        digits->used--;
    return tens;
}

/* The first three words of `used`, as one number. */
static double first_words(const uint32_t *words, uint32_t used)
{
    const double word = 4294967296.0;
    return ((double)words[used - 1u] * word + (double)words[used - 2u]) * word + (double)words[used - 3u];
}

/* The next digit, 0 .. 9; what is left stays in the remainder. */
static unsigned next_digit(struct digits *digits)
{
    const double hardly_less = 1.0 - 1e-9; /* the first words tell the digit, or one less */
    const uint32_t used = digits->used;
    take_word_quarters(digits, 5);
    multiply(digits->remainder, used, 10);
    const double about = first_words(digits->remainder, used) / first_words(digits->scale, used);
    unsigned digit = (unsigned)(about * hardly_less);
    subtract(digits->remainder, digits->scale, used, digit);
    while (compare_sum(digits->remainder, 0, digits->scale, used) >= 0) {
        subtract(digits->remainder, digits->scale, used, 1);
        digit++;
    }
    return digit;
}

/* 199 + 1: -> 1: there is one digit more before them now. */
static int round_up(char *digits, unsigned count)
{
    unsigned i = count;
    while (i && digits[i - 1u] == '9')
        digits[--i] = '0';
    if (i) {
        digits[i - 1u]++;
        return 0;
    }
    for (i = count; i; i--)
        digits[i] = digits[i - 1u];
    digits[0] = '1';
    return 1;
}

/* The fewest digits that are this number and no other one -> how many; *tens: 0.digits times 10 ** that. */
static NEVER_INLINE unsigned shortest_digits(struct machine *machine, double number, char *to, int *tens)
{
    const unsigned most_digits = 17; /* so many always tell two numbers apart */
    struct digits digits;
    unsigned count = 0;
    *tens = begin_digits(machine, &digits, number);
    const int is_even = !(low_of(from_number(number)) & 1u);
    for (;;) {
        const unsigned digit = next_digit(&digits);
        multiply(digits.half_step, digits.used, 10);
        const int below = compare_sum(digits.half_step, 0, digits.remainder, digits.used);
        const int above = compare_sum(digits.remainder, digits.half_step, digits.scale, digits.used);
        const int is_low = below > 0 || (!below && is_even), is_high = above > 0 || (!above && is_even);
        to[count++] = (char)('0' + digit);
        if (!is_low && !is_high && count < most_digits && machine->quarters >= 0)
            continue;
        const int is_over_half = compare_sum(digits.remainder, digits.remainder, digits.scale, digits.used) >= 0;
        if (is_high && (!is_low || is_over_half))
            *tens += round_up(to, count);
        return count;
    }
}

/* ---- number -> text ---- */
static unsigned add_text(char *to, const char *letters)
{
    unsigned length = 0;
    for (; letters[length]; length++)
        to[length] = letters[length];
    return length;
}

/* `count` digits with the point after the first `whole` of them; 0 where there are none. */
static NEVER_INLINE unsigned place_point(char *to, const char *digits, int count, int whole)
{
    unsigned length = 0;
    if (whole <= 0) {
        length = add_text(to, "0.");
        for (int i = whole; i < 0; i++)
            to[length++] = '0';
    }
    for (int i = 0; i < count || i < whole; i++) {
        if (i == whole && i)
            to[length++] = '.';
        to[length++] = i < count ? digits[i] : '0';
    }
    return length;
}

/* The e+21 of 1e+21. */
static NEVER_INLINE unsigned add_exponent(char *to, int tens)
{
    unsigned length = 0, value = (unsigned)(tens < 0 ? -tens : tens);
    to[length++] = 'e';
    to[length++] = tens < 0 ? '-' : '+';
    if (value >= 100u)
        to[length++] = (char)('0' + value / 100u);
    if (value >= 10u)
        to[length++] = (char)('0' + value / 10u % 10u);
    to[length++] = (char)('0' + value % 10u);
    return length;
}

/* A whole number below 2 ** 32. */
static unsigned add_whole(char *to, uint32_t number)
{
    char digits[10];
    unsigned count = 0, length = 0;
    for (; number || !count; number /= 10u)
        digits[count++] = (char)('0' + number % 10u);
    while (count)
        to[length++] = digits[--count];
    return length;
}

/* -> its length, below NUMBER_LETTERS. */
int number_to_text(struct machine *machine, double number, char *to)
{
    char digits[20];
    int tens;
    unsigned length = 0;
    if (number != number)
        return (int)add_text(to, "NaN");
    if (number < 0) {
        to[length++] = '-';
        number = -number;
    }
    if (number == __builtin_inf())
        return (int)(length + add_text(to + length, "Infinity"));
    if (number < SMALLEST_NUMBER)
        number = 0;
    const uint32_t whole = as_index(number);
    if ((double)whole == number)
        return (int)(length + add_whole(to + length, whole));
    const unsigned count = shortest_digits(machine, number, digits, &tens);
    if (tens > -6 && tens <= 21)
        return (int)(length + place_point(to + length, digits, (int)count, tens));
    length += place_point(to + length, digits, (int)count, 1);
    return (int)(length + add_exponent(to + length, tens - 1));
}

/* x.toFixed(decimals), decimals 0 .. 100, x from 0 to 1e21 -> machine->letters, how many. */
int number_to_fixed(struct machine *machine, double number, unsigned decimals)
{
    struct digits digits;
    char *const written = (char *)machine->digits[2]; /* (the half step is not needed) */
    unsigned count = 0;
    int tens = -(int)decimals - 1;
    const int is_zero = number < SMALLEST_NUMBER;
    if (!is_zero)
        tens = begin_digits(machine, &digits, number);
    const int wanted = tens + (int)decimals;
    while ((int)count < wanted && machine->quarters >= 0)
        written[count++] = (char)('0' + next_digit(&digits));
    if (wanted >= 0 && compare_sum(digits.remainder, digits.remainder, digits.scale, digits.used) >= 0) {
        if (count) {
            tens += round_up(written, count);
            count = (unsigned)(tens + (int)decimals);
        } else {
            written[count++] = '1';
            tens++;
        }
    }
    if (!count && !decimals)
        return (int)add_text(machine->letters, "0");
    return (int)place_point(machine->letters, written, (int)count, count ? tens : -(int)decimals);
}

/* 0 .. 9, a .. z. */
static char digit_letter(double digit)
{
    const unsigned value = (unsigned)digit;
    return (char)(value < 10u ? '0' + value : 'a' + value - 10u);
}

/* One more in the last digit, without what comes after it: the zeros it leaves go. from: the first digit -> where
   the digits end; 0: the whole number before them is one more. */
static unsigned round_digits_up(char *digits, unsigned from, unsigned end, unsigned base)
{
    while (end > from) {
        const char letter = digits[end - 1u];
        const unsigned digit = (unsigned)(letter > '9' ? letter - 'a' + 10 : letter - '0');
        if (digit + 1u < base) {
            digits[end - 1u] = digit_letter(digit + 1u);
            return end;
        }
        end--;
    }
    return 0;
}

/* Half the way to the next number up: a text that is nearer than that reads as the same number. */
static double half_step(double number)
{
    union number_bits next = {number};
    next.half[1] += ++next.half[0] == 0;
    return 0.5 * (next.number - number);
}

/* The digits of `part`, 0 .. below 1, from `at` on, as few as tell it from its neighbours -> where they end; 0: it
   is 1 after all. */
static unsigned part_digits(char *digits, unsigned at, double part, double step, unsigned base)
{
    unsigned end = at;
    while (part > 0 && part >= step && end < FIXED_LETTERS) {
        const double digit = round_to_zero(part * base);
        part = part * base - digit;
        step *= base;
        digits[end++] = digit_letter(digit);
        const int is_nearer_up = part > 0.5 || (part == 0.5 && (unsigned)digit & 1u);
        if (is_nearer_up && part + step > 1.0)
            return round_digits_up(digits, at, end, base);
    }
    return end;
}

/* x.toString(2 .. 36) -> machine->letters. The whole number goes before the point's place there, the last digit
   first. */
int number_to_base(struct machine *machine, double number, unsigned base)
{
    enum { EXACT_BITS = 53, MOST_BITS = 100 };

    const double exact = 9007199254740992.0, limit = 1267650600228229401496703205376.0; /* 2 to these powers */
    const double size = without_sign(number);
    const unsigned most = size < exact ? EXACT_BITS : MOST_BITS; /* from `exact` on nothing is behind the point */
    const unsigned point = most + 1u;                            /* a sign before it */
    char *const letters = machine->letters;
    double whole = round_to_zero(size);
    unsigned start = point;
    if (!(size < limit))
        return number_to_text(machine, number, letters);
    count_quarters(machine, size < exact ? QUARTERS_TO_WRITE_BASE : 2u * QUARTERS_TO_WRITE_BASE);
    unsigned end = part_digits(letters, point + 1u, size - whole, half_step(size), base);
    whole += !end;
    if (end <= point + 1u)
        end = point;
    else
        letters[point] = '.';
    for (; whole >= exact; whole /= base)
        letters[--start] = '0';
    do {
        const double digit = remainder_of(whole, base);
        letters[--start] = digit_letter(digit);
        whole = (whole - digit) / base;
    } while (whole > 0);
    if (number < 0)
        letters[--start] = '-';
    for (unsigned i = start; i < end; i++)
        letters[i - start] = letters[i];
    return (int)(end - start);
}
