// Reclaim the scratch, node and packed-edge arenas at a command boundary.
// Inputs and intermediates remain accessible through their logical root slots.
extern "C" __global__ void set_pending_cap(State* s, Id cap)
{
    s->pending_cap = cap;
}

extern "C" __global__ void collect_live(State* s, Id recover, GcRecord* records, Id index)
{
    if (s->error || recover) return;
    WideState* w = wide(s);
    GcRecord record{};
    record.step = s->completed;
    record.before = s->nodes;
    Id published = s->inputs + s->completed + 2;
    Id* map = s->remap;
    for (Id i = 0; i < published; ++i) {
        Id root = s->roots[i];
        if (root == Missing) continue;
        if (i < 2 || i + 1 == published || s->retained[i] >= s->completed) {
            map[root] = 1;
            ++record.roots_kept;
        } else {
            s->roots[i] = Missing;
            ++record.roots_released;
        }
    }
    for (Id id = s->nodes; id-- > 2;) if (map[id]) {
        const auto node = nodes(s)[id];
        record.live_edges += node.degree;
        for (Id j = 0; j < node.degree; ++j) map[edge_target(s, node.offset + j)] = 1;
    }
    if (record.live_edges > w->scratch_capacity) {
        fail(s, EdgesFull, s->fields);
        return;
    }
    map[0] = 0;
    map[1] = 1;
    Id next_node = 2, next_edge = 0;
    for (Id id = 2; id < s->nodes; ++id) if (map[id]) {
        auto node = nodes(s)[id];
        for (Id j = 0; j < node.degree; ++j) {
            auto edge = read_edge(s, node.offset + j);
            edge.target = map[edge.target];
            scratch(s)[next_edge + j] = edge;
        }
        map[id] = next_node;
        node.offset = next_edge;
        nodes(s)[next_node++] = node;
        next_edge += node.degree;
    }
    for (Id i = 0; i < published; ++i)
        if (s->roots[i] != Missing) s->roots[i] = map[s->roots[i]];
    s->nodes = next_node;
    w->edge_used = next_edge;
    s->cached_pairs = 0;
    record.after = next_node;
    s->live_peak = max(s->live_peak, record.before);
    records[index] = record;
}
