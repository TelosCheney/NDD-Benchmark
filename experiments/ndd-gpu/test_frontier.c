#include "pndd.h"

#include <assert.h>
#include <stdio.h>
#include <stdlib.h>

enum { FIELD_COUNT = 4 };
#ifdef NDD_GPU_WIDE_BITS
enum { TAIL_WIDTH = 8 };
#else
enum { TAIL_WIDTH = 7 };
#endif
enum { TAIL_DOMAIN = 1 << TAIL_WIDTH };
static const pndd_field fields[FIELD_COUNT] = {
    {4, PNDD_BITSET}, {2, PNDD_BITSET}, {1, PNDD_BITSET}, {TAIL_WIDTH, PNDD_BITSET}
};
static uint64_t random_state = UINT64_C(0x324e70fd179be866);

static unsigned pick(unsigned limit)
{
    random_state ^= random_state << 13;
    random_state ^= random_state >> 7;
    random_state ^= random_state << 17;
    return (unsigned)(random_state % limit);
}

static pndd_handle combine(pndd_engine *engine, pndd_op op, pndd_handle a, pndd_handle b)
{
    pndd_handle result = pndd_apply(engine, op, a, b);
    assert(result != PNDD_INVALID);
    assert(pndd_release(engine, a));
    assert(pndd_release(engine, b));
    return result;
}

static pndd_handle constraint(pndd_engine *engine, unsigned iteration)
{
    pndd_handle result = pndd_constant(engine, 1);
    for (unsigned term = 0; term < 8; ++term) {
        unsigned first = pick(3), second = first + 1 + pick(3 - first);
        pndd_handle a = pndd_value(engine, first, pick(1u << fields[first].width));
        pndd_handle b = pndd_value(engine, second, pick(1u << fields[second].width));
        if ((term + iteration) % 2) {
            pndd_handle negated = pndd_not(engine, b);
            assert(pndd_release(engine, b));
            b = negated;
        }
        pndd_handle excluded = combine(engine, PNDD_AND, a, b);
        pndd_handle allowed = pndd_not(engine, excluded);
        assert(pndd_release(engine, excluded));
        result = combine(engine, PNDD_AND, result, allowed);
    }
    return result;
}

static void check_edges(pndd_engine *engine, pndd_handle root)
{
    uint32_t field;
    size_t count;
    pndd_handle *pairs;
    assert(pndd_snapshot(engine, root, &field, &count, &pairs));
    if (count) {
        assert(field < FIELD_COUNT);
        uint64_t values[FIELD_COUNT] = {0};
        for (values[field] = 0; values[field] < (1u << fields[field].width); ++values[field]) {
            unsigned hits = 0;
            for (size_t i = 0; i < count; ++i) {
                int hit = pndd_evaluate(engine, pairs[2 * i + 1], values, FIELD_COUNT);
                assert(hit >= 0);
                hits += hit;
            }
            assert(hits <= 1);
        }
        for (size_t i = 0; i < count; ++i) {
            check_edges(engine, pairs[2 * i]);
            assert(pndd_release(engine, pairs[2 * i]));
            assert(pndd_release(engine, pairs[2 * i + 1]));
        }
    }
    free(pairs);
}

static void check_truth(pndd_engine *engine, pndd_handle a, pndd_handle b, pndd_handle result)
{
    uint64_t values[FIELD_COUNT];
    unsigned expected = 0;
    for (values[0] = 0; values[0] < 16; ++values[0])
        for (values[1] = 0; values[1] < 4; ++values[1])
            for (values[2] = 0; values[2] < 2; ++values[2])
                for (values[3] = 0; values[3] < TAIL_DOMAIN; ++values[3]) {
                    int left = pndd_evaluate(engine, a, values, FIELD_COUNT);
                    int right = pndd_evaluate(engine, b, values, FIELD_COUNT);
                    int actual = pndd_evaluate(engine, result, values, FIELD_COUNT);
                    assert(left >= 0 && right >= 0 && actual == (left && right));
                    expected += actual;
                }
    assert(pndd_satcount(engine, result) == expected);
    check_edges(engine, result);
}

static void check_upper_words(pndd_engine *engine)
{
    unsigned first = TAIL_DOMAIN - 65, second = TAIL_DOMAIN - 1;
    pndd_handle overlap = combine(engine, PNDD_OR, pndd_value(engine, 3, first),
                                  pndd_value(engine, 3, second));
    pndd_handle a = combine(engine, PNDD_OR, pndd_retain(engine, overlap), pndd_value(engine, 3, 7));
    pndd_handle b = combine(engine, PNDD_OR, pndd_retain(engine, overlap), pndd_value(engine, 3, 8));
    assert(pndd_collect(engine));
    pndd_handle result = pndd_apply(engine, PNDD_AND, a, b);
    assert(result == overlap);
    check_truth(engine, a, b, result);
    assert(pndd_release(engine, a) && pndd_release(engine, b));
    assert(pndd_release(engine, result) && pndd_release(engine, overlap));
}

int main(void)
{
    pndd_config config = pndd_default_config();
    config.workers = 6;
    config.gc_interval = 0;
    pndd_engine *engine = pndd_open(&config, fields, FIELD_COUNT);
    assert(engine);
    check_upper_words(engine);
    pndd_handle zero = pndd_constant(engine, 0), ones = pndd_constant(engine, 1);
    pndd_handle a = pndd_value(engine, 0, 5), b = pndd_value(engine, 0, 6);
    pndd_handle tail = pndd_value(engine, 3, TAIL_DOMAIN - 1);
    pndd_handle disjoint = pndd_apply(engine, PNDD_AND, a, b);
    assert(disjoint == zero);
    pndd_handle skipped = pndd_apply(engine, PNDD_AND, b, tail);
    pndd_handle terminal = pndd_apply(engine, PNDD_AND, ones, skipped);
    assert(terminal == skipped);
    check_truth(engine, b, tail, skipped);
    assert(pndd_release(engine, disjoint) && pndd_release(engine, skipped) && pndd_release(engine, terminal));
    assert(pndd_release(engine, zero) && pndd_release(engine, a) && pndd_release(engine, b) && pndd_release(engine, tail));

    pndd_handle prefix = pndd_constant(engine, 0);
    for (unsigned value = 0; value < 9; ++value)
        prefix = combine(engine, PNDD_OR, prefix, pndd_value(engine, 0, value));
    for (uint64_t value = 0; value < 16; ++value) {
        uint64_t assignment[] = {value, 0, 0, 0};
        assert(pndd_evaluate(engine, prefix, assignment, FIELD_COUNT) == (value < 9));
    }
    assert(pndd_release(engine, ones));
    for (unsigned i = 0; i < 10; ++i) {
        pndd_handle next = constraint(engine, i), result, reference;
        pndd_handle args[] = {prefix, next};
        assert(pndd_collect(engine));
        if (i % 2) result = pndd_reduce(engine, PNDD_AND, args, 2, 0);
        else result = pndd_apply(engine, PNDD_AND, prefix, next);
        assert(result != PNDD_INVALID);
        check_truth(engine, prefix, next, result);
        assert(pndd_collect(engine));
        assert(pndd_apply_batch(engine, PNDD_AND, &prefix, &next, 1, &reference));
        assert(result == reference);
        assert(pndd_release(engine, prefix) && pndd_release(engine, next) && pndd_release(engine, reference));
        prefix = result;
    }
    assert(pndd_release(engine, prefix));
    pndd_close(engine);
    printf("Checked all %u assignments for each intermediate AND, canonical IDs, disjoint outgoing masks and post-GC Apply\n",
           16 * 4 * 2 * TAIL_DOMAIN);
    return 0;
}
