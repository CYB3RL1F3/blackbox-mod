/*
 * Level 2: promises, what waits for them, and time (2.13, script_machine.h). A job is a function whose turn has come:
 * it runs while no other function does, in the same call of the engine's. Timers are looked at once a call, and a
 * timer's function sees the time it was due at, not the time of the call: one that starts the next one keeps its beat.
 * Bank 2, leaf code.
 */
#include "scripts/script_machine.h"

/* Still open, done or rejected. */
static unsigned state_of(const struct block *promise)
{
    return promise->aux & PROMISE_STATE;
}

/* ---- chains: each holds the next one, in its slot 0 ---- */
_Static_assert(REACTION_NEXT == 0 && TIMER_NEXT == 0, "the next one is in slot 0");

/* One more at the end of a chain: slot 0 names the next one. */
static void append(struct machine *machine, cell *first, cell one)
{
    cell *last = first;
    while (!is_nothing(*last)) {
        last = &block_of(machine, *last)->slot[0];
        count_quarters(machine, QUARTERS_A_LINK);
    }
    *last = one;
    block_of(machine, one)->slot[0] = UNDEFINED;
}

/* It is done after all that already wait. */
static void add_to_jobs(struct machine *machine, cell job)
{
    struct held *const held = &machine->held;
    if (is_nothing(held->jobs))
        held->jobs = job;
    else
        block_of(machine, held->last_job)->slot[REACTION_NEXT] = job;
    held->last_job = job;
    block_of(machine, job)->slot[REACTION_NEXT] = UNDEFINED;
}

/* ---- promises ---- */
int new_promise(struct machine *machine, cell *to)
{
    count_quarters(machine, QUARTERS_TO_MAKE_PROMISE);
    if (!reserve(machine, BLOCK_BYTES(PROMISE_SLOTS)))
        return 0;
    *to = new_values(machine, TAG_PROMISE, PROMISE_SLOTS, PROMISE_PENDING);
    return 1;
}

/* A reaction whose promise is settled is a job, with that promise's value. */
static void make_job(struct machine *machine, cell reaction, const struct block *promise)
{
    struct block *const job = block_of(machine, reaction);
    job->slot[REACTION_VALUE] = promise->slot[PROMISE_VALUE];
    if (state_of(promise) == PROMISE_REJECTED)
        job->aux |= REACTION_WAS_REJECTED;
    add_to_jobs(machine, reaction);
}

/* A promise is done or rejected: what waits for it becomes jobs. One that is done with a promise waits for that one. */
int settle(struct machine *machine, const cell *promise, const cell *value, unsigned state)
{
    struct block *const block = block_of(machine, *promise);
    if (state_of(block) != PROMISE_PENDING)
        return 1;
    if (state == PROMISE_DONE && tag_of(*value) == TAG_PROMISE) {
        const struct reaction follows = {0, 0, promise, REACTION_CALLS};
        block->aux |= PROMISE_FOLLOWS;
        return add_reaction(machine, value, &follows);
    }
    cell next = block->slot[PROMISE_REACTIONS];
    block->aux |= state;
    block->slot[PROMISE_VALUE] = *value;
    block->slot[PROMISE_REACTIONS] = UNDEFINED;
    while (!is_nothing(next)) {
        const cell reaction = next;
        next = block_of(machine, reaction)->slot[REACTION_NEXT];
        make_job(machine, reaction, block);
    }
    if (state == PROMISE_REJECTED && !(block->aux & PROMISE_HANDLED)) {
        block->slot[PROMISE_NEXT] = machine->held.rejected;
        machine->held.rejected = *promise;
    }
    return 1;
}

/* What is to happen when a promise is settled: now, if it is already. */
int add_reaction(struct machine *machine, const cell *promise, const struct reaction *reaction)
{
    if (!reserve(machine, BLOCK_BYTES(REACTION_SLOTS)))
        return 0;
    const cell one = new_values(machine, TAG_BLOCK, REACTION_SLOTS, reaction->kind);
    struct block *const block = block_of(machine, one), *const of = block_of(machine, *promise);
    block->slot[REACTION_DONE] = reaction->done ? *reaction->done : UNDEFINED;
    block->slot[REACTION_REJECTED] = reaction->rejected ? *reaction->rejected : UNDEFINED;
    block->slot[REACTION_PROMISE] = reaction->result ? *reaction->result : UNDEFINED;
    of->aux |= PROMISE_HANDLED;
    if (state_of(of) == PROMISE_PENDING)
        append(machine, &of->slot[PROMISE_REACTIONS], one);
    else
        make_job(machine, one, of);
    return 1;
}

/* The value in held.other becomes a promise, if it is none. */
static int make_promise(struct machine *machine)
{
    struct held *const held = &machine->held;
    if (tag_of(held->other) == TAG_PROMISE)
        return 1;
    if (!new_promise(machine, &held->made))
        return 0;
    block_of(machine, held->made)->slot[PROMISE_VALUE] = held->other;
    block_of(machine, held->made)->aux = PROMISE_DONE;
    held->other = held->made;
    return 1;
}

/* One of the two functions new Promise(f) gives to f. */
int bind_resolver(struct machine *machine, const cell *promise, unsigned kind, cell *to)
{
    if (!reserve(machine, BLOCK_BYTES(BOUND_SLOTS)))
        return 0;
    *to = new_values(machine, TAG_BOUND, BOUND_SLOTS, kind);
    block_of(machine, *to)->slot[BOUND_FUNCTION] = *promise;
    return 1;
}

/* One of the two functions a new Promise hands out has been called. */
int call_resolver(struct machine *machine, cell resolver, const cell *value)
{
    const struct block *const block = block_of(machine, resolver);
    const unsigned state = block->aux == BOUND_RESOLVE ? PROMISE_DONE : PROMISE_REJECTED;
    machine->held.other = block->slot[BOUND_FUNCTION];
    if (block_of(machine, machine->held.other)->aux & PROMISE_FOLLOWS)
        return 1;
    return settle(machine, &machine->held.other, value, state);
}

/* p.then(f, g), p.catch(g), Promise.resolve(x), Promise.reject(x) */
int promise_native(struct machine *machine, unsigned word, const struct native_call *call)
{
    struct held *const held = &machine->held;
    const int is_catch = word == W_CATCH;
    held->other = call->given[0];
    if (word == W_RESOLVE) {
        const int is_made = make_promise(machine);
        *call->to = held->other;
        return is_made;
    }
    if (!new_promise(machine, &held->list))
        return 0;
    note_place(machine);
    if (word == W_REJECT && !settle(machine, &held->list, &call->given[0], PROMISE_REJECTED))
        return 0;
    const struct reaction reaction = {
        is_catch ? 0 : &call->given[0], &call->given[!is_catch], &held->list, REACTION_CALLS};
    if (word != W_REJECT && !add_reaction(machine, &call->given[-1], &reaction))
        return 0;
    *call->to = held->list;
    return 1;
}

/* queueMicrotask(f) */
int add_job(struct machine *machine, const cell *function)
{
    if (!is_function(*function))
        return throw_error(machine, SC_E_NOTFUNC, WORD_VALUE(type_word(*function)));
    count_quarters(machine, QUARTERS_TO_MAKE_JOB);
    if (!reserve(machine, BLOCK_BYTES(REACTION_SLOTS)))
        return 0;
    const cell job = new_values(machine, TAG_BLOCK, REACTION_SLOTS, REACTION_CALLS);
    block_of(machine, job)->slot[REACTION_DONE] = *function;
    add_to_jobs(machine, job);
    return 1;
}

/* ---- await ---- */
/* The function's places are put away, and it goes on when the promise is settled; until then its caller does. */
int begin_wait(struct machine *machine, const struct operation *op)
{
    struct held *const held = &machine->held;
    struct call *const call = machine->call;
    const uint32_t places = op->c >> 3;
    held->other = *place_of(machine, op->b);
    if (!make_promise(machine) || (call->promise == NO_VALUE && !new_promise(machine, &call->promise)))
        return FAILED;
    if (!reserve(machine, BLOCK_BYTES(WAITING_FRAME + places)))
        return FAILED;
    held->made = new_values(machine, TAG_BLOCK, WAITING_FRAME + places,
        (uint32_t)(call->next - OPERATIONS_OF(machine->program)));
    struct block *const waiting = block_of(machine, held->made);
    waiting->slot[WAITING_PROMISE] = call->promise;
    waiting->slot[WAITING_FUNCTION] = from_number(call->function);
    for (uint32_t i = 0; i < places; i++)
        waiting->slot[WAITING_FRAME + i] = machine->stack[call->frame + i];
    const struct reaction resumes = {&held->made, 0, 0, REACTION_RESUMES};
    if (!take_quarters(machine, places) || !add_reaction(machine, &held->other, &resumes))
        return FAILED;
    held->list = call->promise;
    return end_call(machine, call->state & CALL_IS_ANSWERED ? 0 : &held->list);
}

/* .. it goes on, at stack[0]: with the value, or with an error. The next operation but one before is its `await`. */
static int resume(struct machine *machine, const struct block *job)
{
    const struct block *const waiting = block_of(machine, job->slot[REACTION_DONE]);
    const unsigned function = (unsigned)as_number(waiting->slot[WAITING_FUNCTION]);
    const struct operation *const next = OPERATIONS_OF(machine->program) + waiting->aux;
    const uint32_t places = slots_of(waiting) - WAITING_FRAME;
    for (uint32_t i = 0; i < places; i++)
        machine->stack[i] = waiting->slot[WAITING_FRAME + i];
    if (!put_frame(machine, 0, function, machine->functions[function].parameter_count))
        return FAILED;
    struct call *const call = machine->call;
    call->promise = waiting->slot[WAITING_PROMISE];
    call->next = next;
    call->result = 0;
    call->kind = CALL_ENTRY;
    call->state |= CALL_IS_ANSWERED;
    if (!(job->aux & REACTION_WAS_REJECTED)) {
        *own_place(machine, next[-1].a) = job->slot[REACTION_VALUE];
        return run_machine(machine);
    }
    machine->held.thrown = job->slot[REACTION_VALUE];
    const int is_caught = find_catch(machine);
    return is_caught == CALL_BEGUN ? run_machine(machine) : is_caught;
}

/* ---- jobs ---- */
/* The function of a reaction, with the value its promise got; what it gives settles the next promise. */
static int run_reaction(struct machine *machine)
{
    struct held *const held = &machine->held;
    const struct block *const job = block_of(machine, held->job);
    const int was_rejected = job->aux & REACTION_WAS_REJECTED;
    const cell function = job->slot[was_rejected ? REACTION_REJECTED : REACTION_DONE];
    unsigned state = was_rejected ? PROMISE_REJECTED : PROMISE_DONE;
    held->item = job->slot[REACTION_VALUE];
    if (is_function(function)) {
        machine->stack[0] = function;
        machine->stack[1] = UNDEFINED;
        machine->stack[2] = held->item;
        const int is_done = call_from_job(machine, 1);
        if (machine->error)
            return 0;
        held->item = is_done ? machine->stack[0] : held->thrown;
        state = is_done ? PROMISE_DONE : PROMISE_REJECTED;
    }
    held->other = block_of(machine, held->job)->slot[REACTION_PROMISE];
    if (!is_nothing(held->other))
        return settle(machine, &held->other, &held->item, state);
    if (state == PROMISE_DONE)
        return 1;
    held->thrown = held->item;
    return stop_with_words(machine);
}

/* All that wait for their turn, and those they make. */
int run_jobs(struct machine *machine)
{
    struct held *const held = &machine->held;
    while (!is_nothing(held->jobs)) {
        const struct block *const job = block_of(machine, held->jobs);
        held->job = held->jobs;
        held->jobs = job->slot[REACTION_NEXT];
        if (!take_quarters(machine, QUARTERS_A_JOB))
            return 0;
        if (!(job->aux & REACTION_RESUMES ? resume(machine, job) : run_reaction(machine)))
            return 0;
    }
    held->job = UNDEFINED;
    return 1;
}

/* A promise was rejected and nobody has asked for it until now: its error is the script's. */
int refuse_unheard(struct machine *machine)
{
    struct held *const held = &machine->held;
    while (!is_nothing(held->rejected)) {
        const struct block *const promise = block_of(machine, held->rejected);
        held->rejected = promise->slot[PROMISE_NEXT];
        if (promise->aux & PROMISE_HANDLED)
            continue;
        held->thrown = promise->slot[PROMISE_VALUE];
        return stop_with_words(machine);
    }
    return 1;
}

/* ---- timers ---- */
/* Into the chain, after those of its kind that are due before it. */
static void insert_timer(struct machine *machine, cell timer)
{
    struct block *const one = block_of(machine, timer);
    cell *place = &machine->held.timers;
    while (!is_nothing(*place)) {
        struct block *const other = block_of(machine, *place);
        if (other->aux == one->aux && as_number(other->slot[TIMER_DUE]) > as_number(one->slot[TIMER_DUE]))
            break;
        place = &other->slot[TIMER_NEXT];
        count_quarters(machine, QUARTERS_A_LINK);
    }
    one->slot[TIMER_NEXT] = *place;
    *place = timer;
}

/* setTimeout, setInterval, clock.wait: due so many seconds or beats from now. */
int add_timer(struct machine *machine, unsigned kind, double wait, double period, const cell *target)
{
    count_quarters(machine, QUARTERS_TO_MAKE_TIMER);
    if (!reserve(machine, BLOCK_BYTES(TIMER_SLOTS)))
        return 0;
    const cell timer = new_values(machine, TAG_BLOCK, TIMER_SLOTS, kind);
    struct block *const block = block_of(machine, timer);
    machine->timer_count++;
    block->slot[TIMER_DUE] = from_number(machine->now[kind] + wait);
    block->slot[TIMER_PERIOD] = from_number(period);
    block->slot[TIMER_TARGET] = *target;
    block->slot[TIMER_ID] = from_number(machine->timer_count);
    insert_timer(machine, timer);
    return 1;
}

/* clearTimeout, clearInterval. */
void drop_timer(struct machine *machine, double id)
{
    cell *place = &machine->held.timers;
    while (!is_nothing(*place) && as_number(block_of(machine, *place)->slot[TIMER_ID]) != id) {
        place = &block_of(machine, *place)->slot[TIMER_NEXT];
        count_quarters(machine, QUARTERS_A_LINK);
    }
    if (!is_nothing(*place))
        *place = block_of(machine, *place)->slot[TIMER_NEXT];
}

/* The first one that is due leaves the chain -> held.other; one with a period goes in again. */
static int take_due_timer(struct machine *machine, const double *now)
{
    const double nearly = 1e-9;     /* (beats are added up: a sum may be a little short) */
    const double most_behind = 8.0; /* periods: of a script that was not called for long the rest is left out */
    cell *place = &machine->held.timers;
    while (!is_nothing(*place)
           && as_number(block_of(machine, *place)->slot[TIMER_DUE]) > now[block_of(machine, *place)->aux] + nearly) {
        place = &block_of(machine, *place)->slot[TIMER_NEXT];
        count_quarters(machine, QUARTERS_A_LINK);
    }
    if (is_nothing(*place))
        return 0;
    const cell timer = *place;
    struct block *const block = block_of(machine, timer);
    const double due = as_number(block->slot[TIMER_DUE]), period = as_number(block->slot[TIMER_PERIOD]);
    *place = block->slot[TIMER_NEXT];
    machine->now[block->aux] = due;
    machine->held.other = block->slot[TIMER_TARGET];
    if (period > 0) {
        const double oldest = now[block->aux] - most_behind * period;
        block->slot[TIMER_DUE] = from_number(due + period > oldest ? due + period : oldest);
        insert_timer(machine, timer);
    }
    return 1;
}

/* Those that are due now, in the order they are due. */
int run_timers(struct machine *machine)
{
    struct held *const held = &machine->held;
    const double now[] = {machine->now[TIMER_SECONDS], machine->now[TIMER_BEATS]};
    int is_done = 1;
    while (is_done && take_due_timer(machine, now)) {
        if (!take_quarters(machine, QUARTERS_A_TIMER))
            return 0;
        if (tag_of(held->other) == TAG_PROMISE) {
            held->item = UNDEFINED;
            is_done = settle(machine, &held->other, &held->item, PROMISE_DONE);
        } else {
            machine->stack[0] = held->other;
            machine->stack[1] = UNDEFINED;
            is_done = call_from_job(machine, 0);
            if (!is_done && !machine->error)
                stop_with_words(machine);
        }
        is_done = is_done && run_jobs(machine);
        machine->now[TIMER_SECONDS] = now[TIMER_SECONDS];
        machine->now[TIMER_BEATS] = now[TIMER_BEATS];
    }
    return is_done;
}
