/* ---------------------------------------------------------------- Clip Speed (2.12), in stretch_dsp.c: audio task
 * A Clip with Speed not x1, or any pad on Texture, is OURS: a bit in aud.spd, so every read of it comes to spd_any. Of a Clip of ours
 * stock still starts the notes, spawns the slices, fades and ends them; where each slice starts and how long it lasts is written into
 * its segment here, before stock plays it. A Slicer on Texture: only its reads change. No pad of ours: none of this runs (PF_SPD).
 *
 * THE PLAN. The clip's source, lo .. lo + len, is laid over Tp = T / Speed ticks (T: its beats, as stock worked them out: Beat Count,
 * Auto, the Waveform page's selection), in n equal slices (Sync) or at its markers (Sync = Slice). Tp is whole for every Speed (960
 * ticks a beat). Slice k starts at tick a + its share of Tp, a = where the present pass of the clip began. Stock rounds a slice to a
 * multiple of its length counted from the song's start: at x2/3 the clip does not begin on one, so stock's rounding is off for our
 * pads (0x208, 0x230 = 0) and the wait and the end of each segment come from the plan: exact to the frame, no drift.
 * They are worked out when a slice comes or goes and when the clock's tempo changes; in between stock counts them down (spd_calm).
 * Faster than x1, slices are joined g by g: they last about a Sync step still (a model starts afresh at every slice).
 * WITHOUT SYNC (or the transport stopped) there is no grid: the clip lasts its own length / Speed, one slice.
 * STRETCH STOCK: tape. The segment's own rate is the file's x Speed: an octave down at x1/2. A model: the pitch stays.
 * THE LAST SLICE fades out before the clip's end and the first starts at full, as stock's loops do.
 * A CHANGE while it plays: the bar the clip is in stays its bar, as if its present x1 pass had started at the new Speed. A new segment
 * starts there at once and stock's own 256-frame fade joins the two.
 * THE LENGTH told to the app is Tp (stock's message 0x8d): a Song's section lasts as long as its longest clip.
 */
#define PAD_LAY      0x260       /* + 0x410: the two layers (notes) */
#define LAY_STEP     0x410
#define LAY_LIST     0xc8        /* their segments (4 ints), + 0xd8 of them */
#define LAY_NOTE     0xe0        /* s64: when the note started */
#define SEG_WAIT     0x20        /* frames until it begins (Launch Quant) */
#define SEG_HOLD     0x28        /* frames until stock lets the slice go; 0: it goes */
static const uint8_t spd_num[SPD_STEPS] = {1, 1, 1, 2, 3, 1, 3, 2, 3, 4}, spd_den[SPD_STEPS] = {4, 3, 2, 3, 4, 1, 2, 1, 1, 1};
#define SEG_DONE 0x01
#define SEG_RATE 0x18
#define SEG_FIN  0x24
#define SEG_FOUT 0x2c
#define SEG_NEW  0x3c            /* the note's first segment, not begun yet */
#define SPD_FADE 0x100
#define SPD_MIN  1024            /* frames: the shortest slice */
#define PAD_ACT  0x28
#define PAD_RATE 0x1f0
#define PAD_LOOP 0x1f4
#define PAD_TPS  0x208           /* s64 */
#define PAD_QUANT_ 0x218         /* s64 */
#define PAD_ROUND 0x230          /* s64 */
#define PAD_CNT  0x240
#define PAD_CNT2 0x244
#define PAD_TICKS 0xba8          /* s64: the clip's length */
#define PAD_TELL 0xbb0           /* u8: tell the app */
#define LAY_CNT  0xd8
#define LAY_REL  0x09
#define LAY_TICK 0x140           /* s64: the note's first frame */
#define ENG_TEMPO_ 0x18
#define ENG_PLAY 0x38
#define fw_clk_at    ((void (*)(int64_t *out, const uint8_t *clk, int frames))FN(0x08069c44))
#define fw_clk_until ((int (*)(const uint8_t *clk, const int64_t *tick))FN(0x08069c64))
#define ENG_PTR      (*(const uint8_t *const volatile *)(0x2400a9c0u + 0x9a74u))
#define I32(p, o) (*(volatile int32_t *)((uint8_t *)(p) + (o)))
#define F32(p, o) (*(volatile float *)((uint8_t *)(p) + (o)))

static void spd_copy(struct spd_pad *d, const struct spd_pad *s)      /* (bank 2 has no memcpy: words, one by one) */
{
    for (unsigned i = 0; i < sizeof *d / 4u; i++) ((volatile uint32_t *)d)[i] = ((const uint32_t *)s)[i];
}
static int spd_floor(double x) { int i = (int)x; return (double)i > x ? i - 1 : i; }

/* frames from the block's start to tick x */
static float spd_until(const uint8_t *eng, double x)
{
    int64_t t = spd_floor(x);
    return (float)fw_clk_until(eng, &t) + (float)(x - (double)(int32_t)t) * (3000.0f / *(const float *)(eng + ENG_TEMPO_));
}
static int32_t spd_start(const struct spd_pad *z, const uint8_t *P, int k)      /* slice k's first frame, k 0 .. n */
{
    if (k >= z->n)
        return z->lo + z->len;
    return z->grid == 2 ? (*(const int32_t *const *)(P + PAD_SLICES))[k] : z->lo + (int32_t)((double)k * (double)z->len / (double)z->n);
}
static double spd_tick_of(const struct spd_pad *z, const uint8_t *P, const struct spd_lay *l, int k)
{
    int c = k / z->n;
    return (double)l->a + (double)z->Tp * ((double)c + (double)(spd_start(z, P, k - c * z->n) - z->lo) / (double)z->len);
}

/* the plan for speed sp from what stock's setup left in the pad */
static void spd_plan(struct spd_pad *z, uint8_t *P, const uint8_t *eng, int sp, int T, int n0)
{
    int32_t len = fw_src_len(*(void **)(P + PAD_SOURCE)), lo = I32(P, PAD_SEL_S), hi = I32(P, PAD_SEL_E);
    if (lo < 0 || hi > len || hi - lo < 2) { lo = 0; hi = len > 1 ? len : 1; }      /* (never 0: it divides) */
    z->lo = lo;
    z->len = hi - lo;
    z->T = T;
    z->Tp = T * spd_den[sp] / spd_num[sp];
    z->sp = (uint8_t)sp;
    z->n = 1;
    z->grid = 0;
    if (!P[PAD_SYNC_ON] || !eng[ENG_PLAY] || T <= 0)
        return;
    z->grid = 1;
    if (I32(P, PAD_STEP) == 0xf0000 && I32(P, PAD_NSLICES) > 0) {
        const int32_t m0 = (*(const int32_t *const *)(P + PAD_SLICES))[0];
        z->grid = 2;
        z->n = (uint16_t)I32(P, PAD_NSLICES);
        if (m0 > lo && m0 < hi) {                    /* stock plays from the first marker on: the clip is that much shorter */
            const double f = (double)(hi - m0) / (double)z->len;
            z->lo = m0;
            z->len = hi - m0;
            z->T = (int32_t)((double)T * f + 0.999);
            z->Tp = (int32_t)((double)z->Tp * f + 0.999);
        }
        return;
    }
    if (n0 < 1 || n0 > 0x4000) n0 = 1;
    const float frames = (float)z->Tp * (3000.0f / F32(eng, ENG_TEMPO_));
    int g = (spd_num[sp] + spd_den[sp] - 1) / spd_den[sp];
    while (g < n0 && (n0 % g || frames * (float)g < (float)SPD_MIN * (float)n0))
        g++;
    z->n = (uint16_t)(g < n0 ? n0 / g : 1);
}
/* the pad's own fields: stock counts our slices and rounds nothing */
static void spd_fields(const struct spd_pad *z, uint8_t *P, const uint8_t *eng)
{
    if (!z->grid)
        return;
    I32(P, PAD_TPS) = 0; I32(P, PAD_TPS + 4) = 0;
    I32(P, PAD_ROUND) = 0; I32(P, PAD_ROUND + 4) = 0;
    if (z->grid == 1) {
        I32(P, PAD_DIVS) = I32(P, PAD_CNT) = z->n;
        I32(P, PAD_CNT2) = 0;
        F32(P, PAD_SPS) = (float)z->len / (float)z->n;
        F32(P, PAD_SLOT) = (float)z->Tp * (3000.0f / F32(eng, ENG_TEMPO_)) / (float)z->n;
    }
}
/* the clip's length at speed sp, told to the app (stock's message 0x8d: a Song's section lasts as long as its longest clip); once */
static void spd_length(struct spd_pad *z, uint8_t *P, int sp)
{
    const int32_t ticks = z->nT * spd_den[sp] / spd_num[sp];
    I32(P, PAD_TICKS) = ticks; I32(P, PAD_TICKS + 4) = 0;
    P[PAD_TELL] = z->told != ticks;
}

/* stock has set the pad up again (clipsel.c sel_setup's end: a launch, the clip's loop, Sync, Quant, another file): our numbers in
   place of its own, at once; the notes that sound go over to them in spd_own */
void spd_setup(struct str_bank *b, unsigned q)
{
    struct spd_pad *z = &b->sp.p[q];
    uint8_t *P = b->clip[q].eng;
    const uint8_t *eng = ENG_PTR;
    if (!(F32(eng, ENG_TEMPO_) > 0.0f))
        return;
    struct spd_pad t;
    spd_copy(&t, z);
    z->nT = I32(P, PAD_TICKS);
    z->n0 = (uint16_t)I32(P, PAD_DIVS);
    z->set = z->have = 1;
    spd_plan(&t, P, eng, z->want, z->nT, z->n0);
    spd_fields(&t, P, eng);
    spd_length(z, P, z->want);
}

/* segment si plays the source from `pos` for `span` frames in `slot` output frames: its record, its rate */
static void spd_take(struct str_bank *b, struct spd_pad *z, unsigned q, uint8_t *P, int si, int32_t pos, int32_t span, float slot)
{
    uint8_t *s = P + PAD_SEG + si * 0x70;
    struct str_mark *m = &b->mk[q][si];
    for (int i = 0; i < STR_SLOTS; i++)
        if (b->own[i].seg == s) b->own[i].seg = 0;
    s[SEG_OURS] = 1;
    z->mine |= (uint8_t)(1u << si);
    m->start = pos;
    m->span = span > 1 ? span : 1;
    m->slot = slot > 1.0f ? (int32_t)(slot + 0.5f) : 1;
    m->folded = 0;
    m->spare[0] = z->tape;
    m->kind = MK_CLIP;
    I32(s, SEG_POS) = pos; I32(s, SEG_POS + 4) = 0;
    F32(s, SEG_RATE) = F32(P, PAD_RATE) * (z->tape ? (float)spd_num[z->sp] / (float)spd_den[z->sp] : 1.0f);
    if (z->grid || !z->tape) {                       /* (a tape without a grid: stock works its end out, live) */
        I32(s, SEG_END) = 0; I32(s, SEG_END + 4) = 0;
    }
    fw_hint(*(void **)(P + PAD_SOURCE), pos > 8 ? pos - 8 : 0);
}

/* the tick at the block's first frame, with its fraction */
static double spd_now(const uint8_t *eng)
{
    int64_t t;
    fw_clk_at(&t, eng, 0);
    return (double)(int32_t)t - (double)((float)fw_clk_until(eng, &t) * F32(eng, ENG_TEMPO_) * (1.0f / 3000.0f));
}
/* the tick x, on the slices' grid (markers: on a beat) */
static int32_t spd_near(const struct spd_pad *z, double x)
{
    const double st = z->grid == 1 ? (double)z->Tp / (double)z->n : 960.0;
    return (int32_t)(st * (double)spd_floor(x / st + 0.5));
}
/* where the clip is in the plan now: the bar it is in stays its bar, as if the present x1 pass had begun at this speed */
struct spd_at { int32_t a, pos, span; int idx; float slot; };
static void spd_where(const struct spd_pad *z, const uint8_t *P, const uint8_t *eng, const struct spd_lay *l, struct spd_at *w)
{
    const double x = spd_now(eng);
    int32_t a = l->g + spd_floor((x - (double)l->g) / (double)z->T) * z->T;
    a += spd_floor((x - (double)a) / (double)z->Tp) * z->Tp;
    w->a = a;
    w->pos = z->lo + (int32_t)((x - (double)a) / (double)z->Tp * (double)z->len);
    w->idx = 0;
    while (w->idx + 1 < z->n && spd_start(z, P, w->idx + 1) <= w->pos) w->idx++;
    w->span = spd_start(z, P, w->idx + 1) - w->pos;
    struct spd_lay t = {0, 0, a, a};
    w->slot = spd_until(eng, spd_tick_of(z, P, &t, w->idx + 1));
}

/* nothing has begun or ended in the pad since the last look: stock counts the waits and the lengths down by itself */
static int spd_calm(const struct spd_pad *z, const uint8_t *P)
{
    unsigned m = 0;
    for (unsigned y = 0; y < 2u; y++) {
        const uint8_t *L = P + PAD_LAY + y * LAY_STEP;
        const struct spd_lay *l = &z->l[y];
        const int n = L[0] ? I32(L, LAY_CNT) : 0;
        if (n < 1) {
            if (l->note)
                return 0;
            continue;
        }
        if (n > 2 || l->note != *(uint32_t *)(L + LAY_NOTE) * 2u + 1u || l->g == 0x7fffffff)
            return 0;
        for (int i = 0; i < n; i++) {
            const int k = I32(L, LAY_LIST + 4 * i);
            if (*(const uint16_t *)(P + PAD_SEG + k * 0x70) != 1u || !P[PAD_SEG + k * 0x70 + SEG_OURS])
                return 0;
            m |= 1u << k;
        }
    }
    return m == z->mine;
}

/* first: the segment whose first read asks (a note that began in this very block), else 0 */
static void spd_own(struct str_bank *b, unsigned q, const uint8_t *first)
{
    struct spd_pad *z = &b->sp.p[q];
    uint8_t *P = b->clip[q].eng;
    const uint8_t *eng = ENG_PTR;
    const int tape = z->want_m == STR_STOCK, change = z->sp != z->want || z->tape != tape;
    if (!(z->set | z->again | change) && z->have && !first) {
        if (!P[PAD_ACT] && !z->mine && !P[PAD_TELL])
            return;                                  /* it is silent */
        if (P[PAD_ACT] && z->grid && !b->sp.regrid && ((b->scan + q) & 63u) && spd_calm(z, P)) {     /* (once in 64: a look anyway) */
            if (!P[PAD_TELL])
                z->told = I32(P, PAD_TICKS);
            return;
        }
    }
    for (int i = 0; i < 4; i++)                      /* a segment of ours that is over: its record too */
        if ((z->mine >> i & 1u) && !(P[PAD_SEG + i * 0x70] && P[PAD_SEG + i * 0x70 + SEG_OURS])) {
            b->mk[q][i].kind = MK_NONE;
            z->mine &= (uint8_t)~(1u << i);
        }
    const float *tempo = (const float *)(eng + ENG_TEMPO_);
    if (P[PAD_SLICER] || !*(void **)(P + PAD_SOURCE) || !(*tempo > 0.0f))
        return;
    if (!z->have) {                                  /* ours from now on: what stock's last setup left; no plan yet (n 0) */
        z->nT = I32(P, PAD_TICKS);
        z->n0 = (uint16_t)I32(P, PAD_DIVS);
        z->told = z->nT;
        z->set = z->have = 1;
    }
    if (!z->grid && P[PAD_SYNC_ON] && eng[ENG_PLAY] && z->nT > 0)
        z->again = 1;                                /* PLAY, and a clip that was tried while stopped */
    if (!P[PAD_TELL])
        z->told = I32(P, PAD_TICKS);                 /* (sent) */
    if (!(z->set || z->again || change) && !P[PAD_ACT])
        return;
    const float fpt = 3000.0f / *tempo;
    struct spd_pad old;
    spd_copy(&old, z);
    struct spd_at at[2];
    int moved = 0, longer = 0;
    if (z->set || z->again || change) {
        spd_plan(z, P, eng, z->want, z->nT, z->n0);
        z->tape = (uint8_t)tape;
        longer = z->Tp != old.Tp || z->lo != old.lo || z->len != old.len;
        moved = longer || z->n != old.n || z->grid != old.grid || z->tape != old.tape;
        spd_fields(z, P, eng);
        spd_length(z, P, z->sp);
    }
    uint8_t *L[2], *s[2][2];
    int go[2] = {0, 0}, take[2] = {-1, -1}, wait = 0;
    /* each note: what sounds (s[0]), what waits (s[1]); does it go over now, and into which segment */
    for (unsigned y = 0; y < 2u; y++) {
        struct spd_lay *l = &z->l[y];
        L[y] = P + PAD_LAY + y * LAY_STEP;
        const int cnt = I32(L[y], LAY_CNT);
        if (!P[PAD_ACT] || !L[y][0] || cnt < 1 || cnt > 4) { l->note = 0; L[y] = 0; continue; }
        const uint32_t note = *(uint32_t *)(L[y] + LAY_NOTE) * 2u + 1u;
        if (l->note != note) {                       /* a note: its first segment, or one that plays when the pad becomes ours */
            l->note = note;
            l->k = -1;
            l->a = l->g = 0x7fffffff;                /* (not begun) */
        }
        s[y][0] = P + PAD_SEG + I32(L[y], LAY_LIST) * 0x70;
        s[y][1] = cnt > 1 ? P + PAD_SEG + I32(L[y], LAY_LIST + 4) * 0x70 : 0;
        if (L[y][LAY_REL] || s[y][0][1]) { L[y] = 0; continue; }                         /* let go: stock fades it out */
        if (l->g == 0x7fffffff && !s[y][0][SEG_NEW] && I32(s[y][0], SEG_WAIT) <= 0) {     /* begun: from this tick */
            int32_t t = I32(L[y], LAY_TICK), Q = I32(P, PAD_QUANT_), r = Q > 0 ? t % Q : 0;
            if (r * 2 > Q) r -= Q;
            l->a = l->g = (float)(r < 0 ? -r : r) * fpt <= 400.0f ? t - r : t;       /* (stock launches one 385 frames early at once) */
            uint8_t *nx = s[y][1];
            if (z->grid && z->n0 && !s[y][0][SEG_OURS] && nx && !nx[1] && !nx[SEG_OURS] && I32(nx, SEG_WAIT) > 0) {
                /* stock has played it so far: its next slice says where the clip is, should the clock have started anew since the note */
                const int k = I32(nx, SEG_SLICE);
                double at = spd_now(eng) + (double)((float)I32(nx, SEG_WAIT) / fpt) - (double)z->T *
                            (z->grid == 2 ? (double)(spd_start(z, P, k < z->n ? k : 0) - z->lo) / (double)z->len : (double)k / (double)z->n0);
                if (z->grid == 1) {                  /* on stock's grid: a tempo that changed within this slice left the wait at the old one */
                    const double st = (double)z->T / (double)z->n0;
                    at = st * (double)spd_floor(at / st + 0.5);
                }
                double d = (at - (double)l->g) / (double)z->T;
                d = (d - (double)spd_floor(d + 0.5)) * (double)z->T;
                if (d > 2.0 || d < -2.0) l->a = l->g = spd_floor(at + 0.5);
            }
        }
        if (b->sp.jump && z->grid && l->g != 0x7fffffff)      /* the clock has jumped (PLAY again): what sounds stays, on the new grid */
            l->a = l->g = spd_near(z, (double)l->a + (double)b->sp.jump);
        int wi = -1;
        if (s[y][1] && s[y][1][1]) {                 /* (Sync, Quant: stock has just dropped the one that waited) */
            if (s[y][1][SEG_OURS]) l->k--;
            wi = I32(L[y], LAY_LIST + 4);
            s[y][1] = 0;
        }
        const int sounds = I32(s[y][0], SEG_WAIT) <= 0 && !s[y][0][SEG_NEW] && s[y][0] != first;
        if (!sounds || !(moved || !s[y][0][SEG_OURS]))
            continue;
        if (longer && !change && z->set && old.grid && z->grid && s[y][1] && !s[y][1][SEG_OURS] && I32(s[y][1], SEG_SLICE) == 0) {
            l->a = l->g = (int32_t)spd_tick_of(&old, P, l, l->k + 1);      /* its loop, and another length: from there */
            l->k = -1;
            continue;
        }
        if (!z->grid && z->tape && old.tape && s[y][0][SEG_OURS] && !old.grid) {
            F32(s[y][0], SEG_RATE) = F32(P, PAD_RATE) * (float)spd_num[z->sp] / (float)spd_den[z->sp];      /* (a tape: it turns on) */
            continue;
        }
        if (z->grid && !old.grid && !change && s[y][0][SEG_OURS]) {      /* it ran free (Sync None, or the transport stopped): it */
            const int32_t pos = I32(s[y][0], SEG_POS);                   /* stays where it is, and its next slice is the clock's */
            int64_t t0;
            fw_clk_at(&t0, eng, 0);
            l->k = 0;
            while (l->k + 1 < z->n && spd_start(z, P, l->k + 1) <= pos) l->k++;
            l->a = l->g = spd_near(z, (double)(int32_t)t0 - (double)(pos - z->lo) / (double)z->len * (double)z->Tp);
            continue;
        }
        if (z->grid)
            spd_where(z, P, eng, l, &at[y]);
        else {
            at[y].a = l->a;
            at[y].idx = 0;
            at[y].pos = I32(s[y][0], SEG_POS);
            at[y].span = z->lo + z->len - at[y].pos;
            at[y].slot = (float)at[y].span * (float)spd_den[z->sp] / ((float)spd_num[z->sp] * F32(P, PAD_RATE));
        }
        if (cnt > 2 || (s[y][1] && I32(s[y][1], SEG_WAIT) <= 0) || at[y].slot < 3.0f * SPD_FADE) {
            wait |= z->grid || cnt > 2 || s[y][1];   /* two fade, or the next slice is near: in a moment */
            continue;
        }
        if (s[y][1]) wi = I32(L[y], LAY_LIST + 4);
        for (int i = 0; i < 4 && wi < 0; i++)
            if (!P[PAD_SEG + i * 0x70] && i != take[0]) wi = i;
        if (wi < 0) { wait = 1; continue; }
        take[y] = wi;
        go[y] = 1;
    }
    if (wait) {                                      /* the old plan (if there is one) stays until the new one can be heard */
        go[0] = go[1] = 0;
        if (old.n) {
            old.l[0] = z->l[0]; old.l[1] = z->l[1];
            old.mine = z->mine; old.told = z->told; old.set = z->set; old.have = 1;
            spd_copy(z, &old);
            spd_fields(z, P, eng);
        }
        z->again = 1;
    } else
        z->again = 0;
    z->set = 0;
    for (unsigned y = 0; y < 2u; y++) {
        struct spd_lay *l = &z->l[y];
        if (!L[y])
            continue;
        uint8_t *s0 = s[y][0], *s1 = s[y][1];
        if (go[y]) {                                 /* from its place in the new plan, as stock's 256 frames join them */
            uint8_t *w = P + PAD_SEG + take[y] * 0x70;
            for (int i = 0; i < 0x40; i += 4) I32(w, i) = 0;
            *(uint16_t *)w = 1;
            I32(w, 0x38) = I32(s0, 0x38);
            I32(L[y], LAY_LIST + 4) = take[y];
            I32(L[y], LAY_CNT) = 2;
            l->a = at[y].a;
            l->k = at[y].idx;
            spd_take(b, z, q, P, take[y], at[y].pos, at[y].span, at[y].slot);
            I32(w, SEG_SLICE) = at[y].idx;
            I32(w, SEG_FIN) = I32(w, SEG_FOUT) = SPD_FADE;
            I32(w, SEG_HOLD) = (int32_t)at[y].slot - SPD_FADE - (at[y].idx + 1 < z->n ? 0 : SPD_FADE);
            if (!s0[SEG_OURS]) s0[SEG_OURS] = 2;     /* (stock's own until now: not one it spawns next) */
            I32(s0, SEG_HOLD) = 0;
            I32(s0, SEG_END) = 0; I32(s0, SEG_END + 4) = 0;
            continue;
        }
        for (int i = 0; i < 2 && s[y][i]; i++) {     /* what stock has spawned since */
            uint8_t *w = s[y][i];
            if (w[SEG_OURS])
                continue;
            if (wait && w == s0 && w != first && I32(w, SEG_WAIT) <= 0 && !w[SEG_NEW])
                break;                               /* (stock's own, it sounds: as it is until then) */
            const int k = ++l->k, c = k % z->n;
            const int32_t pos = spd_start(z, P, c), span = spd_start(z, P, c + 1) - pos;
            const float slot = z->grid ? (float)z->Tp * fpt * (float)span / (float)z->len
                                       : (float)span * (float)spd_den[z->sp] / ((float)spd_num[z->sp] * F32(P, PAD_RATE));
            spd_take(b, z, q, P, I32(L[y], LAY_LIST + 4 * i), pos, span, slot);
            I32(w, SEG_SLICE) = c;
            if (z->grid || !z->tape)
                I32(w, SEG_HOLD) = (int32_t)slot - I32(w, SEG_FIN) - (c + 1 < z->n ? 0 : SPD_FADE);
            if (i && !z->grid && !z->tape)           /* (spawned with the first, from stock's own length of it) */
                I32(s1, SEG_WAIT) = I32(s0, SEG_WAIT) + I32(s0, SEG_FIN) + I32(s0, SEG_HOLD);
            if (z->grid) I32(w, 0x30) = 0;           /* (a marker slice's silent tail) */
        }
        if (z->grid && l->g != 0x7fffffff && s0[SEG_OURS] && (s1 || s0[SEG_OURS] == 1)) {     /* the grid, to the frame: the newest segment is slice k */
            uint8_t *w = s1 ? s1 : s0;
            const int waits = I32(w, SEG_WAIT) > 0 || (w == s1 && I32(w, SEG_FIN) == SPD_FADE);
            const float e = spd_until(eng, spd_tick_of(z, P, l, l->k + 1)), a = spd_until(eng, spd_tick_of(z, P, l, l->k));
            const int st = waits && a > 0.0f ? (int)(a + 0.5f) : 0;
            if (waits && w == s1) {
                const int h = st - I32(s0, SEG_FIN) - (l->k % z->n ? 0 : SPD_FADE);
                I32(w, SEG_WAIT) = st;
                if (I32(s0, SEG_HOLD) > 0)
                    I32(s0, SEG_HOLD) = h > 0 ? h : 0;
            }
            if (I32(w, SEG_HOLD) > 0 || waits) {
                const int h = (int)(e + 0.5f) - st - I32(w, SEG_FIN) - ((l->k + 1) % z->n ? 0 : SPD_FADE);
                I32(w, SEG_HOLD) = h > 0 ? h : 0;
            }
            I32(w, SEG_SLICE) = l->k % z->n;         /* (a new Sync, Quant: stock has just counted it again) */
        }
    }
}

/* segment si is the first of a note not seen yet */
static int spd_new(const struct spd_pad *z, uint8_t *P, int si)
{
    for (unsigned y = 0; y < 2u; y++) {
        uint8_t *L = P + PAD_LAY + y * LAY_STEP;
        if (L[0] && I32(L, LAY_CNT) > 0 && I32(L, LAY_LIST) == si)
            return z->l[y].note != *(uint32_t *)(L + LAY_NOTE) * 2u + 1u;
    }
    return 0;
}

/* a Slicer's slice still on Texture (it plays on through it to its end) */
static int tx_plays(const struct str_bank *b, unsigned q)
{
    const uint8_t *P = b->clip[q].eng;
    for (int i = 0; i < STR_SLOTS; i++)
        if (b->own[i].model == STR_TEXTURE && P && P[PAD_ACT] && (uint32_t)(b->own[i].seg - P) < 0xc00u && b->seq - b->own[i].seq < STR_STALE)
            return 1;
    return 0;
}

/* GUI (padfx.c read_pad): pad p's Speed (a Clip's; 5: none) and Stretch, heard from the next block */
int spd_want(unsigned p, int speed, int model, int ms, int scat)
{
    struct str_bank *b = str_bank_b2();
    if (!b)
        return 0;
    if (speed < 0 || speed >= SPD_STEPS) speed = SPD_X1;
    if (model < 0 || model >= STR_MODELS) model = 0;
    const unsigned w = speed != SPD_X1 || model == STR_TEXTURE, bit = 1u << p;
    if (b->sp.magic != SPD_MAGIC) {
        if (!w)
            return 0;
        for (unsigned i = 0; i < sizeof b->sp / 4u; i++) ((volatile uint32_t *)&b->sp)[i] = 0;     /* (noise since the power-on) */
        for (int i = 0; i < 16; i++) b->sp.p[i].want = b->sp.p[i].sp = SPD_X1;
        *(volatile uint32_t *)&b->sp.magic = SPD_MAGIC;
    }
    if (!w && !((b->sp.wants | b->aud.spd) & bit))
        return 0;
    *(volatile uint8_t *)&b->sp.p[p].ms = (uint8_t)(!ms ? 0 : ms < TX_SIZE_MIN ? TX_SIZE_MIN : ms > TX_SIZE_MAX ? TX_SIZE_MAX : ms);
    *(volatile uint16_t *)&b->sp.scat[p] = (uint16_t)(scat < 0 ? 0 : scat > 1000 ? 1000 : scat);
    *(volatile uint16_t *)&b->sp.p[p].want = (uint16_t)(speed | model << 8);
    *(volatile uint16_t *)&b->sp.wants = (uint16_t)(w ? b->sp.wants | bit : b->sp.wants & ~bit);     /* (this task's only) */
    return (int)w;
}

/* once a block with PF_SPD, before the pads play. -> 0: no pad has it and none that had still sounds */
int spd_tick(void)
{
    struct str_bank *b = str_bank_b2();
    if (!b || b->sp.magic != SPD_MAGIC)
        return 0;
    const unsigned wants = *(volatile uint16_t *)&b->sp.wants;
    if (!(wants | b->aud.spd))
        return 0;
    for (unsigned left = b->aud.spd & ~wants; left; left &= left - 1u) {
        const unsigned q = (unsigned)__builtin_ctz(left);
        struct spd_pad *z = &b->sp.p[q];
        if (z->mine || tx_plays(b, q))
            continue;
        uint8_t *P = b->clip[q].eng;                 /* stock's again; its next setup finds its own numbers */
        if (P && z->have) spd_length(z, P, SPD_X1);
        z->have = z->grid = 0;
        z->n = 0;
        b->aud.spd &= (uint16_t)~(1u << q);
    }
    const unsigned ran = b->aud.spd;                 /* 0: the first block with it, tick and tempo are old */
    b->aud.spd |= (uint16_t)wants;
    {
        const uint8_t *eng = ENG_PTR;
        const int32_t t = *(const volatile int32_t *)(eng + 0x30);      /* the clock's tick now (FUN_08069c38) */
        const int32_t d = t - b->sp.tick;
        b->sp.jump = ran && (d < -2 || d > 120) ? d : 0;
        b->sp.tick = t;
        const float tempo = *(const volatile float *)(eng + ENG_TEMPO_);
        b->sp.regrid = b->sp.jump || tempo != b->sp.tempo;      /* the grid moved: every pad looks */
        b->sp.tempo = tempo;
    }
    for (unsigned q = 0; q < 16u; q++)
        if (b->aud.spd >> q & 1u) {
            if (b->clip[q].eng)
                spd_own(b, q, 0);
        }
    b->sp.jump = 0;                                  /* (once: not in a read's own call) */
    return 1;
}

/* a grain is born: Texture's knobs, a load each, or what their slots say (txmod.c; -> 1) */
static __attribute__((noinline)) int tx_ask(struct str_seg *g)
{
    const uint8_t *pad = TX(g)->pad;
    const uint32_t id = *(const uint32_t *)(pad + 0x18), q = (id | id >> 6) & 15u;
    const struct spd_bank *s = TX(g)->sp;
    TX(g)->ms = *(const volatile uint8_t *)&s->p[q].ms;
    TX(g)->scat = *(const volatile uint16_t *)&s->scat[q];
    if (TX(g)->ms)
        return 0;
    txm_now(q, pad, TX(g)->seg, &TX(g)->ms, &TX(g)->scat);
    return 1;
}

/* past its end the clip turns back, under the last slice's fade: a model's last grain has no hole and no edge in it */
static void fetch_turn(const struct str_src *s, float *l, float *r, int n, int32_t pos)
{
    struct str_src p = *s;
    p.lo = 0;
    p.len = s->me;
    while (n > 0) {
        int run = n;
        if (pos >= s->ws && pos < s->we) {
            if (run > s->we - pos) run = s->we - pos;
            fw_src_fetch(&p, l, r, run, pos);
        } else {
            int32_t a = pos < s->ws ? 2 * s->ws - pos : 2 * s->we - 1 - pos;      /* the frame pos stands for; back from there */
            if (pos < s->ws && run > s->ws - pos) run = s->ws - pos;
            if (a >= s->ws && a - run + 1 < s->ws) run = a - s->ws + 1;
            if (a < s->ws || a >= s->we) {
                for (int i = 0; i < run; i++) { l[i] = 0.0f; if (r) r[i] = 0.0f; }
            } else {
                fw_src_fetch(&p, l, r, run, a - run + 1);
                for (int i = 0, k = run - 1; i < k; i++, k--) {
                    float t = l[i]; l[i] = l[k]; l[k] = t;
                    if (r) { t = r[i]; r[i] = r[k]; r[k] = t; }
                }
            }
        }
        l += run;
        if (r) r += run;
        n -= run;
        pos += run;
    }
}
