/*
 * SCRIPT's reader: names, and the blocks they are in (2.13, script_writer.h).
 *
 * The first pass notes each name declared (struct declaration) and each one read (struct reference). When a block ends,
 * the names read in it that it declares are settled; the others go on to the block around. What is left when a file
 * ends is the language's own, or unknown. The second pass gives each declaration its place when its block begins. Bank
 * 2, leaf code, disk task only.
 */
#include "scripts/script_writer.h"

/* A word that is no name: all of the language's, but those that mean something only in their place. */
int is_reserved(unsigned known)
{
    static const uint16_t only_in_place[] = {W_OF, W_AS, W_IS, W_TYPE, W_FROM, W_ASYNC, W_GET, W_SET, W_DECLARE,
        W_ABSTRACT, W_NAMESPACE, W_MODULE, W_KEYOF, W_INFER, W_OUT, W_UNIQUE, W_ASSERTS, W_READONLY, W_OVERRIDE,
        W_ACCESSOR, W_SATISFIES, W_CONSTRUCTOR};
    if (!known || known >= W_PROTOTYPE)
        return 0;
    for (unsigned i = 0; i < sizeof only_in_place / sizeof *only_in_place; i++)
        if (only_in_place[i] == known)
            return 0;
    return 1;
}

/* A name about to be declared: over it. */
uint32_t new_name(void)
{
    const int is_name = reader->word.kind == T_NAME && !is_reserved(reader->word.known);
    const uint32_t id = is_name ? id_here() : 0;
    if (is_name)
        next_word();
    else
        refuse_here(SC_E_SYNTAX);
    return id;
}

/* The fault is a name that was read before, on that line. */
void refuse_name(unsigned code, uint32_t name, unsigned line)
{
    reader->word.previous_line = (uint16_t)line;
    reader->word.text = "";
    refuse_id(code, name);
}

/* ---- the first pass ---- */
static NEVER_INLINE struct scope *new_scope(void)
{
    struct scope *const scope = take_room(sizeof *scope);
    if (!scope)
        return 0;
    if (writer->last_scope)
        writer->last_scope->next = scope;
    else
        writer->scopes = scope;
    writer->last_scope = scope;
    return scope;
}

/* `var` twice, or the name of a parameter or a function: the same one. */
static struct declaration *same_variable(const struct scope *scope, uint32_t name, unsigned kind)
{
    struct declaration *other = kind == DECL_VAR ? scope->first : 0;
    while (other
           && (other->name != name
               || (other->kind != DECL_PARAM && other->kind != DECL_FUNCTION && other->kind != DECL_VAR)))
        other = other->next;
    return other;
}

/* The declaration of a name in the scope being read. First pass: it is made. Second: it is there. 0: an error. */
struct declaration *declare_name(uint32_t name, unsigned kind)
{
    if (!reader->first_pass) {
        const uint32_t meaning = name_record(name)->meaning;
        return meaning ? writer->bindings[meaning - 1u].declaration : 0;
    }
    const struct scope_level *level = writer->scope;
    while (kind == DECL_VAR && level->kind == SCOPE_BLOCK)
        level = level->outer;
    if (reader->failed)
        return 0;
    struct scope *const scope = level->scope;
    struct declaration *declaration = same_variable(scope, name, kind);
    if (declaration)
        return declaration;
    declaration = take_room(sizeof *declaration);
    if (!declaration)
        return 0;
    declaration->name = (uint16_t)name;
    declaration->line = reader->word.previous_line;
    declaration->kind = (uint8_t)kind;
    declaration->number = writer->reference_count;
    if (scope->last)
        scope->last->next = declaration;
    else
        scope->first = declaration;
    scope->last = declaration;
    return declaration;
}

/* The name was read in this block and this function already: once is enough, the first time says it all. Its record
   knows where that was, or is wrong about it. */
static int is_noted(const struct name *record, uint32_t name, unsigned flags)
{
    const uint32_t number = (uint32_t)record->atom << 16 | record->constant;
    struct reference *const one = &writer->references[number];
    if (number < writer->scope->first_reference || number >= writer->reference_count)
        return 0;
    if (one->name != name || one->depth != writer->function_depth)
        return 0;
    if (flags & DECL_CHANGED && !(one->flags & DECL_CHANGED)) /* the line where it is set matters */
        return 0;
    one->flags |= (uint8_t)flags;
    return 1;
}

/* A name is read (DECL_USED), or set. */
void refer_to(uint32_t name, unsigned flags)
{
    if (!reader->first_pass || reader->failed)
        return;
    struct name *const record = name_record(name);
    struct reference *const reference = &writer->references[writer->reference_count];
    if (is_noted(record, name, flags) || !is_free(reference, reader->high, sizeof *reference))
        return;
    record->atom = (uint16_t)(writer->reference_count >> 16);
    record->constant = (uint16_t)writer->reference_count;
    const int is_here = reader->word.kind == T_NAME && id_here() == name;
    reference->name = (uint16_t)name;
    reference->line = is_here ? reader->word.line : reader->word.previous_line;
    reference->depth = writer->function_depth;
    reference->flags = (uint8_t)flags;
    reference->functions = 0;
    writer->reference_count++;
    reader->low = (char *)(reference + 1);
}

/* `this` if an arrow function inside sees it, `arguments`, the function's own name: declared where the function
   ends, if it is read. */
static NEVER_INLINE void declare_own_names(struct scope_level *level)
{
    unsigned sees_this = 0, sees_arguments = 0;
    const unsigned own_name = this_function->own_name;
    for (uint32_t i = level->first_reference; i < writer->reference_count; i++) {
        const struct reference *const reference = &writer->references[i];
        sees_this |= reference->name == W_THIS && reference->depth > level->depth;
        sees_arguments |= reference->name == W_ARGUMENTS;
    }
    writer->scope = level;
    if (sees_this)
        declare_name(W_THIS, DECL_THIS);
    if (sees_arguments)
        declare_name(W_ARGUMENTS, DECL_ARGUMENTS);
    const struct declaration *other = level->scope->first;
    while (other && other->name != own_name)
        other = other->next;
    if (own_name && !other)
        declare_name(own_name, DECL_ITSELF);
    writer->scope = level->outer;
}

/* Each name declared in the scope: its record says where. */
static NEVER_INLINE void announce_names(const struct scope *scope)
{
    uint32_t count = 0;
    for (struct declaration *one = scope->first; one && !reader->failed; one = one->next) {
        struct name *const name = name_record(one->name);
        work_in_text(count++, 40);
        if (name->meaning)
            refuse_name(SC_E_TWICE, one->name, one->line);
        name->meaning = (uint32_t)((char *)one - reader->room);
    }
}

/* .. nothing any more. */
static NEVER_INLINE void forget_scope(const struct scope *scope)
{
    uint32_t count = 0;
    for (const struct declaration *one = scope->first; one; one = one->next) {
        name_record(one->name)->meaning = 0;
        work_in_text(count++, 20);
    }
}

/* Another file's f.count. */
static void note_fields(const struct exported *export, unsigned flags)
{
    while (export && export->source)
        export = export->source;
    if (export && export->declaration)
        export->declaration->flags |= flags & DECL_HAS_FIELDS;
}

/* A reference has found its declaration. */
static NEVER_INLINE void settle_reference(struct declaration *declaration, const struct reference *reference,
    uint32_t number, const struct scope_level *level)
{
    const unsigned kind = declaration->kind;
    const int is_fixed = kind == DECL_CONST || kind == DECL_IMPORT || kind == DECL_FILE || kind == DECL_ITSELF;
    if (reference->flags & DECL_CHANGED && is_fixed)
        refuse_name(SC_E_CONST, reference->name, reference->line);
    if (reference->depth == level->depth && number < declaration->number && kind <= DECL_CONST)
        refuse_name(SC_E_LATER, reference->name, reference->line);
    declaration->flags |= reference->flags;
    if (kind == DECL_IMPORT)
        note_fields(declaration->export, reference->flags);
    if (reference->depth > level->depth) {
        declaration->flags |= DECL_CAPTURED;
        writer->upvalue_total += level->kind == SCOPE_FILE ? 0u : reference->functions;
    }
}

/* The names read in the scope: those it declares are settled, the others stay. */
static NEVER_INLINE void settle_references(const struct scope_level *level)
{
    const int has_this = level->kind == SCOPE_FUNCTION && !(this_function->flags & FUNCTION_ARROW);
    uint32_t left = level->first_reference;
    for (uint32_t i = left; i < writer->reference_count && !reader->failed; i++) {
        const struct reference reference = writer->references[i];
        const uint32_t meaning = name_record(reference.name)->meaning;
        work_in_loop(i, 70);
        if (meaning)
            settle_reference((struct declaration *)(void *)(reader->room + meaning), &reference, i, level);
        else if (!has_this || (reference.name != W_THIS && reference.name != W_ARGUMENTS))
            writer->references[left++] = reference;
    }
    writer->reference_count = left;
}

/* Outside a function it is the same whether a name was read in it once or often. */
static NEVER_INLINE void merge_references(uint32_t first)
{
    uint32_t left = first;
    for (uint32_t i = first; i < writer->reference_count; i++) {
        struct reference reference = writer->references[i];
        struct name *const name = name_record(reference.name);
        if (name->meaning) {
            struct reference *const same = &writer->references[name->meaning - 1u];
            same->flags |= reference.flags;
            same->functions = (uint16_t)(same->functions + reference.functions);
            continue;
        }
        reference.functions++;
        reference.depth = 0xffffu;
        writer->references[left++] = reference;
        name->meaning = left;
    }
    writer->reference_count = left;
    while (left-- > first)
        name_record(writer->references[left].name)->meaning = 0;
}

/* How many names there are at once, in this scope and those inside it: the second pass has a place for each. */
static void count_names(const struct scope_level *level)
{
    uint32_t count = level->names_inside;
    for (const struct declaration *one = level->scope->first; one; one = one->next)
        work_in_text(count++, 8);
    uint32_t *const most = level->outer ? &level->outer->names_inside : &writer->binding_room;
    if (count > *most)
        *most = count;
}

/* First pass, a block ends: the names read in it are matched with those declared in it. The others are for the block
   around. */
static NEVER_INLINE void settle_scope(struct scope_level *level)
{
    if (level->kind == SCOPE_FUNCTION && !(this_function->flags & FUNCTION_ARROW))
        declare_own_names(level);
    count_names(level);
    announce_names(level->scope);
    if (level->kind == SCOPE_FILE)
        settle_exports();
    settle_references(level);
    forget_scope(level->scope);
    if (reader->failed)
        return;
    if (level->kind == SCOPE_FUNCTION)
        merge_references(level->first_reference);
    reader->low = (char *)&writer->references[writer->reference_count];
    let_others_work(1000);
}

/* ---- the second pass ---- */
/* A name means this from here on, until its scope ends. */
struct binding *bind_name(struct declaration *declaration, unsigned kind, unsigned place)
{
    if (writer->binding_count >= writer->binding_room) {
        refuse(SC_E_DAMAGED, "", 0);
        return writer->bindings;
    }
    struct name *const name = name_record(declaration->name);
    struct binding *const binding = &writer->bindings[writer->binding_count++];
    binding->outer = name->meaning;
    binding->declaration = declaration;
    binding->function = this_function;
    binding->place = (uint16_t)place;
    binding->kind = (uint8_t)kind;
    name->meaning = writer->binding_count;
    return binding;
}

/* Where the variable is that a name of another file stands for in the end. */
unsigned export_place(const struct exported *export)
{
    while (export && export->source)
        export = export->source;
    return export ? export->place : 0u;
}

/* Is this name before that one? */
static int comes_before(uint32_t one, uint32_t other)
{
    const char *a = name_record(one)->letters, *b = name_record(other)->letters;
    while (*a && *a == *b) {
        a++;
        b++;
    }
    return (uint8_t)*a < (uint8_t)*b;
}

/* The first of a file's exports, by its name, that comes after `last`; last 0: of all. 0: there is none left. */
static NEVER_INLINE const struct exported *next_by_name(const struct exported *export, uint32_t last)
{
    const struct exported *next = 0;
    for (; export; export = export->next) {
        const int is_left = !export->is_type && (!last || comes_before(last, export->public_name));
        if (is_left && (!next || comes_before(export->public_name, next->public_name)))
            next = export;
    }
    return next;
}

/* import * as shapes, where all of it is wanted: shapes[name], f(shapes). An object with what the file exports. */
static NEVER_INLINE void make_file_object(struct declaration *file)
{
    struct value from, to;
    const struct exported *const exports = reader->files[file->number].exports;
    const unsigned object = new_place(), places = this_function->places;
    file->place = (uint16_t)writer->global_count++;
    emit(FULL_OBJ, object, 0, 0);
    for (const struct exported *one = next_by_name(exports, 0); one && !reader->failed;
        one = next_by_name(exports, one->public_name)) {
        set_global(&from, export_place(one), 0);
        const unsigned place = value_place(&from);
        emit(FULL_PUT, object, text_constant(one->public_name), place);
        this_function->places = (uint16_t)places;
    }
    set_value(&from, VALUE_PLACE, object, IS_OWN);
    set_global(&to, file->place, 0);
    store_value(&to, &from);
    this_function->places--;
}

/* Where that object is; the value is just the file's name. */
unsigned file_object_place(const struct value *value)
{
    const uint32_t meaning = name_record(value->name)->meaning;
    return meaning ? writer->bindings[meaning - 1u].declaration->place : 0u;
}

/* A file's names: they stay in the instance. */
static NEVER_INLINE void bind_file_names(const struct scope *scope)
{
    for (struct declaration *one = scope->first; one && !reader->failed; one = one->next) {
        let_others_work(80);
        if (one->kind == DECL_FILE && one->flags & DECL_AS_VALUE)
            make_file_object(one);
        if (one->kind == DECL_FILE)
            bind_name(one, BIND_FILE, one->number);
        else if (one->kind == DECL_IMPORT)
            bind_name(one, BIND_GLOBAL, export_place(one->export));
        else
            bind_name(one, BIND_GLOBAL, writer->global_count++);
    }
    if (writer->global_count > 0xffffu)
        refuse(SC_E_BIG, "", 0);
}

/* What a name of a function holds before its own line comes: the place to take it from. */
static unsigned first_place_of(const struct declaration *declaration, unsigned place)
{
    switch (declaration->kind) {
    case DECL_THIS: return THIS_PLACE;
    case DECL_ARGUMENTS: return place;
    case DECL_ITSELF: return 0;
    }
    return PLACE_OF(CONST_UNDEFINED);
}

/* A block's or a function's names. Parameters are bound when they come by. */
static NEVER_INLINE void bind_local_names(const struct scope *scope)
{
    for (struct declaration *one = scope->first; one && !reader->failed; one = one->next) {
        if (one->kind == DECL_PARAM)
            continue;
        const unsigned place = new_place(), is_boxed = one->flags & DECL_CAPTURED;
        bind_name(one, is_boxed ? BIND_BOX : BIND_PLACE, place);
        if (one->kind == DECL_ARGUMENTS)
            emit_given(place, 0);
        if (is_boxed)
            emit(FULL_BOX, place, first_place_of(one, place), 0);
        else if (one->kind == DECL_VAR || one->kind == DECL_ITSELF)
            emit(FULL_MOV, place, first_place_of(one, place), 0);
    }
}

/* A block's functions are there from its start on. */
static NEVER_INLINE void make_functions(uint32_t first_binding)
{
    for (uint32_t i = first_binding; i < writer->binding_count && !reader->failed; i++) {
        const struct binding *const binding = &writer->bindings[i];
        const struct declaration *const declaration = binding->declaration;
        work_in_loop(i, 20);
        if (declaration->kind != DECL_FUNCTION)
            continue;
        let_others_work(400);
        if (binding->kind == BIND_PLACE) {
            emit(FULL_FUNC, binding->place, declaration->number, 0);
            continue;
        }
        const unsigned place = new_place();
        struct value function, name;
        emit(FULL_FUNC, place, declaration->number, 0);
        set_value(&function, VALUE_PLACE, place, 0);
        set_named(&name, declaration->name);
        store_value(&name, &function);
        this_function->places--;
    }
}

/* Second pass: a place for each parameter, an array for a ...rest. */
static NEVER_INLINE void place_parameters(const struct scope *scope)
{
    const unsigned count = scope->parameter_count;
    this_function->parameter_count = (uint16_t)count;
    while (this_function->places < FIRST_PARAMETER + count && !reader->failed)
        new_place();
    if (scope->has_rest)
        emit_given(8u * (FIRST_PARAMETER + count - 1u), count - 1u);
}

/* Second pass: the record the first has made of the block that begins. */
static struct scope *next_scope(void)
{
    struct scope *const scope = writer->next_scope;
    if (scope)
        writer->next_scope = scope->next;
    else
        refuse(SC_E_DAMAGED, "", 0);
    return scope;
}

/* ---- both ---- */
void open_scope(struct scope_level *level, unsigned kind)
{
    level->outer = writer->scope;
    level->scope = reader->first_pass ? new_scope() : next_scope();
    level->first_reference = writer->reference_count;
    level->first_binding = writer->binding_count;
    level->places = this_function->places;
    level->depth = writer->function_depth;
    level->kind = (uint8_t)kind;
    level->names_inside = 0;
    writer->scope = level;
    if (reader->first_pass || reader->failed)
        return;
    if (kind == SCOPE_FILE) {
        bind_file_names(level->scope);
    } else {
        if (kind == SCOPE_FUNCTION)
            place_parameters(level->scope);
        bind_local_names(level->scope);
    }
    make_functions(level->first_binding);
}

/* A block ends: its names are gone, their places free. */
void close_scope(struct scope_level *level)
{
    writer->scope = level->outer;
    if (reader->failed)
        return;
    if (reader->first_pass) {
        settle_scope(level);
        return;
    }
    while (writer->binding_count > level->first_binding) {
        const struct binding *const binding = &writer->bindings[--writer->binding_count];
        work_in_loop(writer->binding_count, 20);
        name_record(binding->declaration->name)->meaning = binding->outer;
    }
    if (level->kind == SCOPE_BLOCK)
        this_function->places = level->places;
}

/* ---- a name's value ---- */
/* Which of a function's upvalues is this variable of a function around it; a new one if it was not seen before. */
static NEVER_INLINE unsigned upvalue_of(struct function *function, const struct binding *binding)
{
    unsigned number = 0;
    for (const struct upvalue *one = function->upvalues; one; one = one->next, number++)
        if (one->binding == binding)
            return number;
    if (!function->outer || number >= 255u) {
        refuse(SC_E_BIG, "", 0);
        return 0;
    }
    const int is_near = binding->function == function->outer;
    const unsigned source = is_near ? binding->place >> 3 : PASSED_ON | upvalue_of(function->outer, binding);
    struct upvalue *const added = take_room(sizeof *added);
    if (!added)
        return 0;
    added->binding = binding;
    added->source = (uint16_t)source;
    if (function->last_upvalue)
        function->last_upvalue->next = added;
    else
        function->upvalues = added;
    function->last_upvalue = added;
    return function->upvalue_count++;
}

/* `this`: the function's own, or for an arrow function that of the function around. */
void set_this(struct value *value)
{
    const uint32_t meaning = name_record(W_THIS)->meaning;
    const struct binding *const binding = meaning && !reader->first_pass ? &writer->bindings[meaning - 1u] : 0;
    if (binding && binding->function != this_function)
        set_value(value, VALUE_UPVALUE, upvalue_of(this_function, binding), IS_FIXED);
    else if (this_function->flags & FUNCTION_ARROW || !this_function->outer) /* outside any function that has one */
        set_constant(value, CONST_UNDEFINED);
    else
        set_value(value, VALUE_PLACE, THIS_PLACE, IS_FIXED);
}

/* A variable of the files. */
void set_global(struct value *value, unsigned place, unsigned flags)
{
    if (place < NEAR_GLOBALS)
        set_value(value, VALUE_PLACE, 8u * place | GLOBAL, flags);
    else
        set_value(value, VALUE_FAR_GLOBAL, place, flags);
}

/* The value a name stands for: where it is, and whether it may be set. */
static NEVER_INLINE void set_bound(struct value *value, const struct binding *binding)
{
    const unsigned kind = binding->declaration->kind, uses = binding->declaration->flags;
    const unsigned fixed = kind == DECL_CONST || kind == DECL_IMPORT || kind == DECL_ITSELF ? IS_FIXED : 0u;
    switch (binding->kind) {
    case BIND_FILE: set_value(value, VALUE_FILE, binding->place, IS_FIXED); return;
    case BIND_HOST: set_value(value, VALUE_HOST, binding->place, IS_FIXED); return;
    case BIND_GLOBAL: set_global(value, binding->place, fixed | (uses & DECL_CHANGED ? CAN_CHANGE : 0u)); return;
    }
    if (binding->function != this_function)
        set_value(value, VALUE_UPVALUE, upvalue_of(this_function, binding), fixed);
    else if (binding->kind == BIND_BOX)
        set_value(value, VALUE_BOX, binding->place, fixed);
    else
        set_value(value, VALUE_PLACE, binding->place, fixed | (uses & DECL_CHANGED_INSIDE ? CAN_CHANGE : 0u));
}

/* What name `id` stands for. One that is not declared is the language's own: the first pass has seen to it. */
void set_named(struct value *value, uint32_t id)
{
    const uint32_t meaning = reader->first_pass ? 0 : name_record(id)->meaning;
    if (meaning)
        set_bound(value, &writer->bindings[meaning - 1u]);
    else if (id == W_MATH)
        set_value(value, VALUE_MATH, 0, IS_FIXED);
    else if (id == W_NAN || id == W_INFINITY)
        set_number(value, id == W_NAN ? __builtin_nan("") : __builtin_inf());
    else if (id == W_UNDEFINED)
        set_constant(value, CONST_UNDEFINED);
    else
        set_value(value, VALUE_PLACE, tagged_constant(id, TAG_NATIVE), IS_FIXED);
    if (meaning || reader->first_pass)
        value->name = (uint16_t)id;
}

/* A variable declared here gets its first value. */
void store_first(uint32_t name, struct value *value)
{
    struct value to;
    set_named(&to, name);
    to.flags &= (uint8_t)~IS_FIXED;
    if (!reader->first_pass)
        store_value(&to, value);
}

/* About to be set: if it is a name, it is noted; what can't be set is refused. */
void refuse_unless_settable(struct value *value, int inside)
{
    const unsigned kind = value->kind;
    if (value->name)
        refer_to(value->name, DECL_CHANGED | DECL_USED | (inside ? DECL_CHANGED_INSIDE : 0u));
    else if (kind != VALUE_FIELD && kind != VALUE_ELEMENT && kind != VALUE_SUPER)
        refuse_words(SC_E_CONST, "it");
}
