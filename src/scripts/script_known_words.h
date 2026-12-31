/*
 * The words known to SCRIPT's reader and to its level 2 interpreter (2.13): names 1, 2 .. in every script, by W_*.
 * Nobody else includes this.
 */
#ifndef SCRIPT_KNOWN_WORDS_H
#define SCRIPT_KNOWN_WORDS_H
#include <stdint.h>

#define KNOWN_WORDS(X) \
    /* the language's */ \
    X(if, IF) X(do, DO) X(of, OF) X(as, AS) X(in, IN) X(is, IS) X(for, FOR) X(let, LET) X(var, VAR) X(new, NEW) \
    X(try, TRY) X(else, ELSE) X(case, CASE) X(enum, ENUM) X(type, TYPE) X(true, TRUE) X(null, NULL) X(this, THIS) \
    X(void, VOID) X(from, FROM) X(with, WITH) X(const, CONST) X(while, WHILE) X(break, BREAK) X(class, CLASS) \
    X(async, ASYNC) X(await, AWAIT) X(yield, YIELD) X(throw, THROW) X(false, FALSE) X(super, SUPER) \
    X(return, RETURN) X(switch, SWITCH) X(export, EXPORT) X(import, IMPORT) X(typeof, TYPEOF) X(delete, DELETE) \
    X(static, STATIC) X(public, PUBLIC) X(default, DEFAULT) X(declare, DECLARE) X(extends, EXTENDS) \
    X(finally, FINALLY) X(private, PRIVATE) X(keyof, KEYOF) X(infer, INFER) X(out, OUT) X(unique, UNIQUE) \
    X(asserts, ASSERTS) \
    X(function, FUNCTION) X(continue, CONTINUE) X(readonly, READONLY) X(abstract, ABSTRACT) X(debugger, DEBUGGER) \
    X(override, OVERRIDE) X(accessor, ACCESSOR) X(satisfies, SATISFIES) X(interface, INTERFACE) \
    X(namespace, NAMESPACE) X(module, MODULE) X(protected, PROTECTED) X(instanceof, INSTANCEOF) \
    X(implements, IMPLEMENTS) X(catch, CATCH) X(get, GET) X(set, SET) X(constructor, CONSTRUCTOR) \
    X(prototype, PROTOTYPE) X(arguments, ARGUMENTS) \
    /* there without being declared */ \
    X(undefined, UNDEFINED) X(NaN, NAN) X(Infinity, INFINITY) X(Math, MATH) X(console, CONSOLE) X(Array, ARRAY) \
    X(Object, OBJECT) X(Number, NUMBER) X(String, STRING) X(Boolean, BOOLEAN) X(Map, MAP) X(Set, SET_) \
    X(Promise, PROMISE) X(Error, ERROR_) X(TypeError, TYPEERROR) X(RangeError, RANGEERROR) X(parseFloat, PARSEFLOAT) \
    X(parseInt, PARSEINT) X(isNaN, ISNAN) X(isFinite, ISFINITE) X(setTimeout, SETTIMEOUT) \
    X(clearTimeout, CLEARTIMEOUT) X(setInterval, SETINTERVAL) X(clearInterval, CLEARINTERVAL) \
    X(queueMicrotask, QUEUEMICROTASK) X(performance, PERFORMANCE) X(JSON, JSON) X(RegExp, REGEXP) X(Symbol, SYMBOL) \
    X(Date, DATE) X(eval, EVAL) X(globalThis, GLOBALTHIS) X(Function, FUNCTION_) \
    /* fields and methods built in: script_builtins.c */ \
    X(length, LENGTH) X(push, PUSH) X(pop, POP) X(shift, SHIFT) X(unshift, UNSHIFT) X(slice, SLICE) \
    X(splice, SPLICE) X(concat, CONCAT) X(indexOf, INDEXOF) X(lastIndexOf, LASTINDEXOF) X(includes, INCLUDES) \
    X(join, JOIN) X(reverse, REVERSE) X(at, AT) X(fill, FILL) X(sort_, SORT_) X(keys, KEYS) X(values, VALUES) \
    X(entries, ENTRIES) \
    X(charAt, CHARAT) X(charCodeAt, CHARCODEAT) X(codePointAt, CODEPOINTAT) X(substring, SUBSTRING) \
    X(substr, SUBSTR) X(toUpperCase, TOUPPERCASE) X(toLowerCase, TOLOWERCASE) X(trim, TRIM) X(trimStart, TRIMSTART) \
    X(trimEnd, TRIMEND) X(split, SPLIT) X(repeat, REPEAT) X(startsWith, STARTSWITH) X(endsWith, ENDSWITH) \
    X(toString, TOSTRING) X(toFixed, TOFIXED) X(has, HAS) X(add, ADD) X(clear, CLEAR) X(size, SIZE) X(then, THEN) \
    X(resolve, RESOLVE) X(reject, REJECT) X(now, NOW) X(wait, WAIT) X(log, LOG) X(warn, WARN) X(error, ERROR) \
    X(info, INFO) X(isArray, ISARRAY) X(isInteger, ISINTEGER) X(isSafeInteger, ISSAFEINTEGER) \
    X(fromCharCode, FROMCHARCODE) X(assign, ASSIGN) \
    X(freeze, FREEZE) X(hasOwnProperty, HASOWNPROPERTY) X(hasOwn, HASOWN) X(create, CREATE) \
    X(getPrototypeOf, GETPROTOTYPEOF) X(call, CALL) X(apply, APPLY) X(bind, BIND) X(name, NAME) X(message, MESSAGE) \
    X(EPSILON, EPSILON) X(MAX_SAFE_INTEGER, MAX_SAFE) X(MIN_SAFE_INTEGER, MIN_SAFE) X(MAX_VALUE, MAX_VALUE) \
    X(MIN_VALUE, MIN_VALUE) X(POSITIVE_INFINITY, POSITIVE) X(NEGATIVE_INFINITY, NEGATIVE) X(valueOf, VALUEOF) \
    /* .. in script_library.h: read with the script when it writes one of them */ \
    X(map, MAP_) X(filter, FILTER) X(reduce, REDUCE) X(reduceRight, REDUCERIGHT) X(forEach, FOREACH) X(some, SOME) \
    X(every, EVERY) X(find, FIND) X(findIndex, FINDINDEX) X(findLast, FINDLAST) X(findLastIndex, FINDLASTINDEX) \
    X(flatMap, FLATMAP) X(flat, FLAT) X(sort, SORT) X(toSorted, TOSORTED) X(padStart, PADSTART) X(padEnd, PADEND) \
    X(replace, REPLACE) X(replaceAll, REPLACEALL) X(all, ALL) X(race, RACE) X(allSettled, ALLSETTLED) X(any, ANY) \
    X(fromEntries, FROMENTRIES) X(from_, FROM_) X(join_, JOIN_) X(finally_, FINALLY_) \
    /* the engine's */ \
    X(audio, AUDIO) X(clock, CLOCK) X(note, NOTE) X(playing, PLAYING) X(tempo, TEMPO) X(beats, BEATS) X(bars, BARS) \
    X(steps, STEPS) X(block, BLOCK) X(seconds, SECONDS) X(rate, RATE) X(level, LEVEL) X(peak, PEAK) \
    X(samples, SAMPLES) X(points, POINTS) X(number, NUMBER_) X(velocity, VELOCITY) X(gate, GATE) X(age, AGE) \
    /* Math's: the functions level 1 and 2 both work out, then the rest */ \
    X(sin, SIN) X(cos, COS) X(tan, TAN) X(asin, ASIN) X(acos, ACOS) X(atan, ATAN) X(exp, EXP) X(log2, LOG2) \
    X(log10, LOG10) X(tanh, TANH) X(sqrt, SQRT) X(abs, ABS) X(floor, FLOOR) X(ceil, CEIL) X(round, ROUND) \
    X(trunc, TRUNC) X(sign, SIGN) X(fround, FROUND) X(clz32, CLZ32) X(random, RANDOM) X(atan2, ATAN2) X(pow, POW) \
    X(imul, IMUL) \
    X(min, MIN) X(max, MAX) X(hypot, HYPOT) X(PI, PI) X(E, E) X(LN2, LN2) X(LN10, LN10) X(SQRT2, SQRT2) \
    X(SQRT1_2, SQRT1_2) X(LOG2E, LOG2E) X(LOG10E, LOG10E) \
    /* what typeof says, and names nobody can write */ \
    X(string, STRING_) X(boolean, BOOLEAN_) X(object, OBJECT_) X(symbol, SYMBOL_) X(%init, INIT_) \
    X(%parent, PARENT_) X(%home, HOME_)
#define SC_ENUM(text, name) W_##name,
enum { W_NONE, KNOWN_WORDS(SC_ENUM) W_COUNT };
#undef SC_ENUM

/* Their letters, one after the other, a zero after each (script_text.c). */
const char *known_word_list(void);
#endif
