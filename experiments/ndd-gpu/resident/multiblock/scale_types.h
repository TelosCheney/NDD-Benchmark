#pragma once

// A local NDD field assigns three Boolean inputs. Each gate computes an
// eight-value label whose edge goes to the true terminal.
struct LocalGate {
    unsigned char args[3], arity, table;
};
struct LocalJob {
    unsigned char size, roots[4];
    LocalGate gates[16];
};

struct ClauseMask {
    unsigned mask, rejected;
};

struct SwitchInput {
    unsigned start, source, target;
};
