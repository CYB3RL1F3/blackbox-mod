/*
 * Level 2: every operation, one by one (2.13, script_op.h, script_machine.h). The interpreter's own loop
 * (script_machine.c) does the quick cases of the most common ones by itself; what is left comes here. Bank 2, leaf
 * code.
 */
#include "scripts/script_machine.h"

/* ---- what values are ---- */
int is_true(const struct machine *machine, cell value)
{
    switch (tag_of(value)) {
    case TAG_UNDEFINED:
    case TAG_NULL: return 0;
    case TAG_BOOLEAN: return low_of(value) != 0;
    case TAG_ATOM:
    case TAG_TEXT: return letters_of(machine, value).length != 0;
    }
    return !is_number(value) || as_number(value) < 0 || as_number(value) > 0;
}

/* === */
int is_equal(struct machine *machine, cell one, cell other)
{
    if (is_number(one) || is_number(other))
        return as_number(one) == as_number(other);
    return one == other || (is_text(one) && is_text(other) && is_same_text(machine, one, other));
}

/* == */
static int is_loosely_equal(struct machine *machine, cell one, cell other)
{
    const int is_same_kind = is_text(one) == is_text(other) && is_number(one) == is_number(other);
    const int is_simple = tag_of(one) < TAG_NATIVE && tag_of(other) < TAG_NATIVE;
    if (is_nothing(one) || is_nothing(other))
        return is_nothing(one) && is_nothing(other);
    if (is_same_kind || !(is_simple || is_text(one) || is_text(other)))
        return is_equal(machine, one, other);
    return to_number(machine, one) == to_number(machine, other);
}

/* What typeof says. */
static cell name_of_type(cell value)
{
    switch (tag_of(value)) {
    case TAG_UNDEFINED: return WORD_VALUE(W_UNDEFINED);
    case TAG_BOOLEAN: return WORD_VALUE(W_BOOLEAN_);
    case TAG_ATOM:
    case TAG_TEXT: return WORD_VALUE(W_STRING_);
    }
    if (is_function(value) && type_word(value) == W_FUNCTION_) /* (Math is no function) */
        return WORD_VALUE(W_FUNCTION);
    return WORD_VALUE(is_number(value) ? W_NUMBER_ : W_OBJECT_);
}

/* The operation that read the function is among the last ones: the name of the field it took it from. */
cell called_name(struct machine *machine, cell value)
{
    const struct operation *const call = machine->call->next - 1;
    const uint32_t look_back = 48;
    for (uint32_t i = 1; i < look_back && call - i > OPERATIONS_OF(machine->program); i++) {
        const struct operation *const op = call - i;
        if (op->a != call->a || op->kind == FULL_JNIL)
            continue;
        if (op->kind == FULL_GETM || op->kind == FULL_GET)
            return WORD_VALUE(op->c);
        break;
    }
    return WORD_VALUE(type_word(value));
}

/* ---- numbers ---- */
static int32_t shifted(unsigned operation, int32_t left, int32_t right)
{
    switch (operation) {
    case FULL_AND: return left & right;
    case FULL_OR: return left | right;
    case FULL_XOR: return left ^ right;
    case FULL_SHL: return (int32_t)((uint32_t)left << (right & 31));
    case FULL_SHR: return left >> (right & 31);
    }
    return (int32_t)((uint32_t)left >> (right & 31));
}

/* The operations on two numbers. */
static double calculate(unsigned operation, double left, double right)
{
    switch (operation) {
    case FULL_ADD: return left + right;
    case FULL_SUB: return left - right;
    case FULL_MUL: return left * right;
    case FULL_DIV: return left / right;
    case FULL_MOD: return remainder_of(left, right);
    case FULL_POW: return power_of(left, right);
    case FULL_MIN: return math_of_two(W_MIN, left, right);
    case FULL_MAX: return math_of_two(W_MAX, left, right);
    case FULL_ATAN2: return angle_of(left, right);
    case FULL_HYPOT: return math_of_two(W_HYPOT, left, right);
    case FULL_IMUL: return math_of_two(W_IMUL, left, right);
    }
    const int32_t bits = shifted(operation, whole_bits(left), whole_bits(right));
    return operation == FULL_USHR ? (double)(uint32_t)bits : (double)bits;
}

/* Every NaN is the same one: another could look like a tag. */
static cell clean_number(double number)
{
    return number == number ? from_number(number) : NOT_A_NUMBER;
}

/* a = b - c and the like, whatever b and c are. */
static int do_numbers(struct machine *machine, const struct operation *op)
{
    const double left = to_number(machine, *place_of(machine, op->b));
    const double right = to_number(machine, *place_of(machine, op->c));
    if (op->kind == FULL_MOD)
        count_quarters(machine, (uint32_t)remainder_quarters(left, right));
    *own_place(machine, op->a) = clean_number(calculate(op->kind, left, right));
    return DONE;
}

/* == compares these by their numbers. */
static int is_plain(cell value)
{
    return is_number(value) || is_nothing(value) || tag_of(value) == TAG_BOOLEAN;
}

/* a + b: text, if one of them is no number, boolean, undefined, null. */
static int do_add(struct machine *machine, const struct operation *op)
{
    const cell *const left = place_of(machine, op->b), *const right = place_of(machine, op->c);
    if (is_plain(*left) && is_plain(*right))
        return do_numbers(machine, op);
    return add_texts(machine, left, right, own_place(machine, op->a));
}

/* < and <=: two texts letter by letter, anything else as numbers. */
static int is_less(struct machine *machine, const struct operation *op, int or_equal)
{
    const cell left = *place_of(machine, op->b), right = *place_of(machine, op->c);
    if (is_text(left) && is_text(right))
        return compare_text(machine, left, right) < or_equal;
    const double one = to_number(machine, left), other = to_number(machine, right);
    return or_equal ? one <= other : one < other;
}

/* The operations that compare, and the jumps that do: true or not. */
static int do_compare(struct machine *machine, const struct operation *op)
{
    const cell left = *place_of(machine, op->b), right = *place_of(machine, op->c);
    switch (op->kind) {
    case FULL_LT:
    case FULL_JLT: return is_less(machine, op, 0);
    case FULL_JNLT: return !is_less(machine, op, 0);
    case FULL_LE:
    case FULL_JLE: return is_less(machine, op, 1);
    case FULL_JNLE: return !is_less(machine, op, 1);
    case FULL_EQ:
    case FULL_JEQ: return is_equal(machine, left, right);
    case FULL_NE:
    case FULL_JNE: return !is_equal(machine, left, right);
    case FULL_LQ: return is_loosely_equal(machine, left, right);
    case FULL_LN: return !is_loosely_equal(machine, left, right);
    case FULL_JT: return is_true(machine, left);
    case FULL_JF:
    case FULL_NOT: return !is_true(machine, left);
    case FULL_JDEF: return tag_of(left) != TAG_UNDEFINED;
    case FULL_JUNDEF: return tag_of(left) == TAG_UNDEFINED;
    case FULL_JNIL: return is_nothing(left);
    }
    return !is_nothing(left); /* JNNIL */
}

/* A jump's distance is from the operation after it. */
static int jump(struct machine *machine, const struct operation *op)
{
    machine->call->next += (int16_t)op->a;
    return CALL_BEGUN; /* (the interpreter looks up where it goes on) */
}

/* ---- fields ---- */
/* a = owner.key: its value, or what the `get` that begins here gives. */
static int get_field(struct machine *machine, const struct operation *op, cell key)
{
    const uint32_t to = machine->call->frame + (op->a >> 3);
    const cell owner = *place_of(machine, op->b);
    count_quarters(machine, QUARTERS_A_FIELD);
    const int found = get_member(machine, owner, key, &machine->held.item);
    if (found == CALLS_FUNCTION) {
        const cell getter = machine->held.item;
        return begin_member_call(machine, &getter, &owner, 0, to, CALL_PLAIN);
    }
    machine->stack[to] = machine->held.item;
    return found;
}

/* a[b]: the key is worked out in held.other. */
static int get_element(struct machine *machine, const struct operation *op)
{
    machine->held.other = *place_of(machine, op->c);
    return to_key(machine, &machine->held.other) && get_field(machine, op, machine->held.other);
}

/* owner.key = value: at once, or by the `set` that begins here. */
static int set_field(struct machine *machine, const cell *owner, const cell *key, const cell *value)
{
    cell setter;
    count_quarters(machine, QUARTERS_A_FIELD);
    const int found = set_member(machine, owner, key, value, &setter);
    if (found == CALLS_FUNCTION)
        return begin_member_call(machine, &setter, owner, value, 0, CALL_SETTER);
    return found;
}

/* a[b] = c. */
static int set_element(struct machine *machine, const struct operation *op)
{
    const cell *const owner = place_of(machine, op->a);
    const int32_t number = item_number(*place_of(machine, op->b));
    if (tag_of(*owner) == TAG_LIST && number >= 0)
        return set_item(machine, owner, (uint32_t)number, place_of(machine, op->c));
    machine->held.other = *place_of(machine, op->b);
    if (!to_key(machine, &machine->held.other))
        return FAILED;
    return set_field(machine, owner, &machine->held.other, place_of(machine, op->c));
}

/* a, a + 1 = a method and whose it is. */
static int get_method(struct machine *machine, const struct operation *op)
{
    const cell owner = *place_of(machine, op->b);
    own_place(machine, op->a)[1] = owner;
    return get_field(machine, op, WORD_VALUE(op->c));
}

/* The prototype that the running function was made in. */
static cell home_of_function(const struct machine *machine)
{
    const cell function = *own_place(machine, 0);
    return tag_of(function) == TAG_CLOSURE ? block_of(machine, function)->slot[CLOSURE_HOME] : UNDEFINED;
}

/* a = super.b, with this function's own `this`. */
static int get_super(struct machine *machine, const struct operation *op)
{
    const cell that = *own_place(machine, 8);
    const uint32_t to = machine->call->frame + (op->a >> 3);
    const int found = get_super_member(machine, home_of_function(machine), WORD_VALUE(op->b), &machine->held.item);
    if (found == CALLS_FUNCTION) {
        const cell getter = machine->held.item;
        return begin_member_call(machine, &getter, &that, 0, to, CALL_PLAIN);
    }
    machine->stack[to] = machine->held.item;
    return found;
}

/* super.a = b. */
static int set_super(struct machine *machine, const struct operation *op)
{
    cell setter;
    const cell *const that = own_place(machine, 8), *const value = place_of(machine, op->b), key = WORD_VALUE(op->a);
    const int found = set_super_member(machine, home_of_function(machine), that, &key, value, &setter);
    if (found == CALLS_FUNCTION)
        return begin_member_call(machine, &setter, that, value, 0, CALL_SETTER);
    return found;
}

/* a = delete b[c]. */
static int delete_field(struct machine *machine, const struct operation *op)
{
    machine->held.other = *place_of(machine, op->c);
    if (!to_key(machine, &machine->held.other)
        || !delete_member(machine, *place_of(machine, op->b), machine->held.other))
        return FAILED;
    *own_place(machine, op->a) = from_boolean(1);
    return DONE;
}

/* a = b in c. */
static int has_field(struct machine *machine, const struct operation *op)
{
    machine->held.other = *place_of(machine, op->b);
    if (!to_key(machine, &machine->held.other))
        return FAILED;
    *own_place(machine, op->a) = from_boolean(has_member(machine, *place_of(machine, op->c), machine->held.other));
    return DONE;
}

/* a = b instanceof c. */
static int test_instance(struct machine *machine, const struct operation *op)
{
    const cell class = *place_of(machine, op->c);
    if (!is_function(class))
        return throw_error(machine, SC_E_NOTFUNC, WORD_VALUE(type_word(class)));
    *own_place(machine, op->a) = from_boolean(is_instance(machine, *place_of(machine, op->b), class));
    return DONE;
}

/* a[key] = value in { .. }, a method of a class. */
static int put(struct machine *machine, const struct operation *op)
{
    machine->held.other = *place_of(machine, op->b);
    if (!to_key(machine, &machine->held.other))
        return FAILED;
    return put_field(machine, own_place(machine, op->a), &machine->held.other, place_of(machine, op->c), op->weight);
}

/* A method, a `get` or a `set` of a class or an object. A closure is told whose it is, for super. */
static int define(struct machine *machine, const struct operation *op)
{
    const cell *const owner = own_place(machine, op->a), *const function = place_of(machine, op->c);
    if (tag_of(*function) == TAG_CLOSURE && op->weight != DEF_HIDDEN)
        block_of(machine, *function)->slot[CLOSURE_HOME] = *owner;
    machine->held.other = *place_of(machine, op->b);
    if (!to_key(machine, &machine->held.other))
        return FAILED;
    if (op->weight == DEF_GET || op->weight == DEF_SET)
        return define_accessor(machine, owner, &machine->held.other, function,
            op->weight == DEF_GET ? ACCESSOR_GET : ACCESSOR_SET);
    return put_field(machine, owner, &machine->held.other, function, 0);
}

/* ---- functions ---- */
/* One that needs nothing from around it is only its number. */
static int make_function(struct machine *machine, const struct operation *op)
{
    const struct function_record *const record = &machine->functions[op->b];
    const struct operation *const captures = OPERATIONS_OF(machine->program) + record->captures;
    const uint16_t *const sources = (const uint16_t *)(const void *)captures;
    machine->call->next += op->c; /* over its operations */
    if (!record->capture_count && !(record->flags & (FUNCTION_CLASS | FUNCTION_NEEDS_HOME | FUNCTION_HAS_FIELDS))) {
        *own_place(machine, op->a) = tagged(TAG_FUNCTION, op->b);
        return CALL_BEGUN;
    }
    if (!reserve(machine, BLOCK_BYTES(CLOSURE_SEES + record->capture_count)))
        return FAILED;
    const cell function = new_values(machine, TAG_CLOSURE, CLOSURE_SEES + record->capture_count, (uint32_t)op->b << 16);
    cell *const sees = &block_of(machine, function)->slot[CLOSURE_SEES];
    const cell itself = *own_place(machine, 0);
    for (uint32_t i = 0; i < record->capture_count; i++) {
        const uint32_t from = sources[i] & (PASSED_ON - 1u);
        const int is_passed_on = sources[i] & PASSED_ON;
        sees[i] = is_passed_on ? block_of(machine, itself)->slot[CLOSURE_SEES + from] : *own_place(machine, 8u * from);
    }
    *own_place(machine, op->a) = function;
    return CALL_BEGUN;
}

/* a(a + 2 ..), new a(..); V: with the items of the list a + 2. */
static int call(struct machine *machine, const struct operation *op)
{
    const uint32_t at = machine->call->frame + (op->a >> 3);
    if (op->kind == FULL_CALL && tag_of(machine->stack[at]) == TAG_NATIVE) {
        const int asked = ask_given(machine, at, op->b);
        count_quarters(machine, QUARTERS_TO_ASK_VALUES);
        if (asked != DONE)
            return asked;
    }
    const int is_spread = op->kind == FULL_CALLV || op->kind == FULL_NEWV;
    const int32_t count = is_spread ? spread_given(machine, at) : op->b;
    if (count < 0)
        return FAILED;
    if (op->kind == FULL_NEW || op->kind == FULL_NEWV)
        return begin_new(machine, at, (uint32_t)count);
    return begin_call(machine, at, (uint32_t)count, at, CALL_PLAIN);
}

/* a, a + 1 = the function that gives an object its class's fields, the object. */
static int get_first_fields(struct machine *machine, const struct operation *op)
{
    const cell *const function = own_field(machine, *own_place(machine, 0), WORD_VALUE(W_INIT_));
    own_place(machine, op->a)[0] = function ? *function : UNDEFINED;
    own_place(machine, op->a)[1] = *own_place(machine, 8);
    return DONE;
}

/* a = the class this one extends, for super(..). */
static int get_parent(struct machine *machine, const struct operation *op)
{
    const cell *const parent = own_field(machine, *own_place(machine, 0), WORD_VALUE(W_PARENT_));
    *own_place(machine, op->a) = parent ? *parent : UNDEFINED;
    return DONE;
}

/* What this function was given, from the b-th on (put_frame keeps it). */
static int list_given(struct machine *machine, const struct operation *op)
{
    const struct call *const call = machine->call;
    const uint32_t count = call->given > op->b ? (uint32_t)call->given - op->b : 0;
    const uint32_t first = call->frame + machine->functions[call->function].place_count + op->b;
    if (!new_list(machine, count, &machine->held.made))
        return FAILED;
    struct block *const list = block_of(machine, machine->held.made);
    for (uint32_t i = 0; i < count; i++)
        inside_of(machine, list)[i] = machine->stack[first + i];
    list->aux = count;
    *own_place(machine, op->a) = machine->held.made;
    return DONE;
}

/* ---- lists ---- */
static int new_literal(struct machine *machine, const struct operation *op)
{
    const cell nothing = UNDEFINED;
    cell *const to = &machine->held.made;
    if (!(op->kind == FULL_ARR ? new_list(machine, op->c, to) : new_object(machine, &nothing, op->c, to)))
        return FAILED;
    *own_place(machine, op->a) = *to;
    return DONE;
}

/* for of, ...x: this can't be gone through. */
static int refuse_walk(struct machine *machine, cell value)
{
    return throw_error(machine, SC_E_NOTLIST, WORD_VALUE(type_word(value)));
}

/* a = b as something with items: itself, or a list made of it. */
static int make_walkable(struct machine *machine, const struct operation *op)
{
    const cell *const from = place_of(machine, op->b);
    if (!can_be_walked(*from))
        return refuse_walk(machine, *from);
    machine->held.list = *from;
    const int is_table = tag_of(*from) == TAG_MAP || tag_of(*from) == TAG_SET;
    if (is_table
        && (!new_list(machine, 0, &machine->held.list)
            || !add_entries(machine, &machine->held.list, from, walk_takes(*from))))
        return FAILED;
    own_place(machine, op->a)[0] = machine->held.list;
    if (op->kind == FULL_ITER)
        own_place(machine, op->a)[1] = from_number(0);
    return DONE;
}

/* [...b] */
static int append_all(struct machine *machine, const struct operation *op)
{
    const cell *const from = place_of(machine, op->b);
    if (!can_be_walked(*from))
        return refuse_walk(machine, *from);
    return add_entries(machine, own_place(machine, op->a), from, walk_takes(*from));
}

/* [a, ...b]: what is left of the list from its c-th on. */
static int take_rest(struct machine *machine, const struct operation *op)
{
    const cell *const from = place_of(machine, op->b);
    const uint32_t length = length_of(machine, *from), start = op->c < length ? op->c : length;
    if (!is_text(*from))
        return list_part(machine, from, start, length - start, own_place(machine, op->a));
    if (!new_list(machine, length, &machine->held.list)
        || !add_entries(machine, &machine->held.list, from, TAKE_VALUES))
        return FAILED;
    return list_part(machine, &machine->held.list, start, length - start, own_place(machine, op->a));
}

/* The next item of a walk; at its end the jump. */
static int next_item(struct machine *machine, const struct operation *op)
{
    cell *const walk = own_place(machine, op->c);
    const double number = as_number(walk[1]);
    if (number >= (double)length_of(machine, walk[0]))
        return jump(machine, op);
    walk[1] = from_number(number + 1.0);
    if (!get_member(machine, walk[0], from_number(number), &machine->held.item))
        return FAILED;
    *place_of(machine, op->b) = machine->held.item;
    return DONE;
}

/* for (x in b) */
static int list_names(struct machine *machine, const struct operation *op)
{
    const cell *const from = place_of(machine, op->b);
    cell *const list = &machine->held.list;
    if (!new_list(machine, 0, list)
        || (!is_nothing(*from) && !add_entries(machine, list, from, TAKE_KEYS | TAKE_NAMES)))
        return FAILED;
    *own_place(machine, op->a) = *list;
    return DONE;
}

/* `a${b}c`: an object with a toString of its own is asked for its text first, then the operation comes once more. */
static int join(struct machine *machine, const struct operation *op)
{
    const uint32_t first = machine->call->frame + (op->b >> 3);
    for (uint32_t i = first; i < first + op->c; i++) {
        cell function;
        if (!own_text_function(machine, machine->stack[i], &function))
            continue;
        machine->call->next--;
        return begin_member_call(machine, &function, &machine->stack[i], 0, i, CALL_PLAIN);
    }
    return join_texts(machine, &machine->stack[first], op->c, own_place(machine, op->a));
}

/* ---- variables that other functions see ---- */
static int make_box(struct machine *machine, const struct operation *op)
{
    if (!reserve(machine, BLOCK_BYTES(1)))
        return FAILED;
    const cell box = new_values(machine, TAG_BOX, 1, 0);
    block_of(machine, box)->slot[0] = *place_of(machine, op->b);
    *own_place(machine, op->a) = box;
    return DONE;
}

/* The box of one from outside this function. */
static cell *seen_from(const struct machine *machine, unsigned number)
{
    const struct block *const function = block_of(machine, *own_place(machine, 0));
    return block_of(machine, function->slot[CLOSURE_SEES + number])->slot;
}

/* ---- all of them ---- */
/* Those that make one number, or only read a place. */
static cell simple_result(struct machine *machine, const struct operation *op)
{
    const uint32_t far = op->b | (uint32_t)op->c << 16;
    switch (op->kind) {
    case FULL_LDK: return program_constants(machine->program)[far];
    case FULL_GETG: return machine->globals[far];
    case FULL_GETU: return *seen_from(machine, op->b);
    case FULL_RAND: return from_number(next_random(&machine->instance->random));
    }
    const cell value = *place_of(machine, op->b);
    switch (op->kind) {
    case FULL_GETB: return block_of(machine, value)->slot[0];
    case FULL_TYPE: return name_of_type(value);
    }
    return value; /* MOV */
}

/* -a, +a, Math.sin(a). */
static int do_one_number(struct machine *machine, const struct operation *op)
{
    double number = to_number(machine, *place_of(machine, op->b));
    if (op->kind == FULL_NEG)
        number = -number;
    if (op->kind == FULL_FN)
        number = math_of_one(op->c, number);
    *own_place(machine, op->a) = clean_number(number);
    return DONE;
}

/* The operations on numbers and texts, on just those. */
static int do_plain(struct machine *machine, const struct operation *op)
{
    switch (op->kind) {
    case FULL_ADD: return do_add(machine, op);
    case FULL_NEG:
    case FULL_NUM:
    case FULL_FN: return do_one_number(machine, op);
    case FULL_LT:
    case FULL_LE:
    case FULL_LQ:
    case FULL_LN: *own_place(machine, op->a) = from_boolean(do_compare(machine, op)); return DONE;
    case FULL_JLT ... FULL_JNLE: return do_compare(machine, op) ? jump(machine, op) : DONE;
    }
    return do_numbers(machine, op);
}

/* .. on any values: an object is asked what it stands for first. */
static int do_plain_of_any(struct machine *machine, const struct operation *op)
{
    struct operation plain;
    const int asked = ask_operands(machine, op, &plain);
    if (asked != DONE)
        return asked;
    const int result = do_plain(machine, &plain);
    forget_operands(machine);
    return result;
}

/* What the function gives; its promise's, if it is an async one. */
static int give_result(struct machine *machine, const struct operation *op)
{
    const cell value = *place_of(machine, op->b);
    return op->kind == FULL_RET ? end_call(machine, &value) : end_async_call(machine, &value, PROMISE_DONE);
}

/* The end of a `finally`: the error that led to it goes on. */
static int end_finally(struct machine *machine, const struct operation *op)
{
    const int has_error = as_number(*place_of(machine, op->b)) == 1.0;
    return has_error ? throw_value(machine, *place_of(machine, op->c)) : DONE;
}

/* a.b = c. */
static int set_named_field(struct machine *machine, const struct operation *op)
{
    machine->held.other = WORD_VALUE(op->b);
    return set_field(machine, place_of(machine, op->a), &machine->held.other, place_of(machine, op->c));
}

/* {...b}: b's fields go to a. */
static int add_fields(struct machine *machine, const struct operation *op)
{
    const cell *const from = place_of(machine, op->b);
    return is_nothing(*from) || copy_fields(machine, own_place(machine, op->a), from);
}

/* Any operation, whatever its values are. */
static NEVER_INLINE int do_operation(struct machine *machine, const struct operation *op)
{
    switch (op->kind) {
    case FULL_STO: *place_of(machine, op->a) = *place_of(machine, op->b); return DONE;
    case FULL_SETG: machine->globals[op->b | (uint32_t)op->c << 16] = *place_of(machine, op->a); return DONE;
    case FULL_BOX: return make_box(machine, op);
    case FULL_SETB: block_of(machine, *place_of(machine, op->a))->slot[0] = *place_of(machine, op->b); return DONE;
    case FULL_SETU: *seen_from(machine, op->a) = *place_of(machine, op->b); return DONE;
    case FULL_ADD ... FULL_NUM:
    case FULL_AND ... FULL_IMUL:
    case FULL_FN ... FULL_HYPOT:
    case FULL_LT:
    case FULL_LE:
    case FULL_LQ:
    case FULL_LN:
    case FULL_JLT ... FULL_JNLE: return do_plain_of_any(machine, op);
    case FULL_EQ:
    case FULL_NE:
    case FULL_NOT: *own_place(machine, op->a) = from_boolean(do_compare(machine, op)); return DONE;
    case FULL_GET: return get_field(machine, op, WORD_VALUE(op->c));
    case FULL_GETX: return get_element(machine, op);
    case FULL_GETM: return get_method(machine, op);
    case FULL_SET: return set_named_field(machine, op);
    case FULL_SETX: return set_element(machine, op);
    case FULL_DEL: return delete_field(machine, op);
    case FULL_HAS: return has_field(machine, op);
    case FULL_INST: return test_instance(machine, op);
    case FULL_CALL:
    case FULL_CALLV:
    case FULL_NEW:
    case FULL_NEWV: return call(machine, op);
    case FULL_RET:
    case FULL_RETA: return give_result(machine, op);
    case FULL_AWAIT: return begin_wait(machine, op);
    case FULL_ARR:
    case FULL_OBJ: return new_literal(machine, op);
    case FULL_ADDA: return push_item(machine, own_place(machine, op->a), place_of(machine, op->b));
    case FULL_ADDL: return append_all(machine, op);
    case FULL_ADDO: return add_fields(machine, op);
    case FULL_PUT: return put(machine, op);
    case FULL_LIST:
    case FULL_ITER: return make_walkable(machine, op);
    case FULL_REST: return take_rest(machine, op);
    case FULL_ARGS: return list_given(machine, op);
    case FULL_FUNC: return make_function(machine, op);
    case FULL_CLASS: return make_class(machine, own_place(machine, op->a));
    case FULL_DEF: return define(machine, op);
    case FULL_SUPER: return get_super(machine, op);
    case FULL_SETSUP: return set_super(machine, op);
    case FULL_PARENT: return get_parent(machine, op);
    case FULL_INIT: return get_first_fields(machine, op);
    case FULL_NEXT: return next_item(machine, op);
    case FULL_KEYS: return list_names(machine, op);
    case FULL_CAT: return join(machine, op);
    case FULL_THROW: return throw_value(machine, *place_of(machine, op->b));
    case FULL_ENDF: return end_finally(machine, op);
    case FULL_TURN: return take_quarters(machine, op->b) ? jump(machine, op) : FAILED;
    case FULL_JMP: return jump(machine, op);
    case FULL_JF:
    case FULL_JT:
    case FULL_JEQ ... FULL_JNNIL: return do_compare(machine, op) ? jump(machine, op) : DONE;
    case FULL_END: return stop_run(machine, SC_E_DAMAGED);
    }
    if (op->kind >= FULL_COUNT)
        return stop_run(machine, SC_E_DAMAGED);
    *own_place(machine, op->a) = simple_result(machine, op);
    return DONE;
}

/* .. The loop in script_machine.c does the common cases itself: here it takes longer, and is counted. */
int run_operation(struct machine *machine, const struct operation *op)
{
    const int result = do_operation(machine, op), goes_on = result == DONE || result == CALL_BEGUN;
    count_quarters(machine, QUARTERS_TO_DO_SLOWLY);
    return machine->quarters >= 0 || !goes_on || refill_quarters(machine) ? result : FAILED;
}
