// What a learning rule is. Each rule has a file of its own beside this one.
#pragma once
#include <string>
#include <vector>
#include "../random.hpp"

namespace col {

// What a rule looks at in one call: some connections, or some cells. Every row has `n` values.
struct Batch {
    std::size_t n = 0;
    double* w = nullptr;                // the weights. The rule changes these
    const double *x = nullptr;          // how recently the input arrived at each connection
    const double *y = nullptr;          // how recently the cell it goes to fired
    std::vector<double*> notes;         // more memories of each connection, if the rule asked for any
    std::vector<double*> cell;          // more memories of the cell. Only `cell_fired` may change them
};

struct Rule {
    std::vector<double> settings;
    double tau_x = 20, tau_y = 20;      // how fast x and y fade, in ms
    double w_max = INFINITY;
    std::vector<double> notes, cell;    // how fast each extra memory fades, in ms. 0 is never

    virtual ~Rule() = default;
    virtual void prepare() {}                       // after the settings changed
    virtual void arrives(Batch&) {}                 // a spike reached these connections
    virtual void fires(Batch&) {}                   // the cells these connections go to fired
    virtual void cell_fired(Batch&) {}              // the same, once for each cell. There is no w or x
    virtual void signal(const std::string&, double, Batch&) {}  // news from elsewhere, for all connections
};

}  // namespace col
