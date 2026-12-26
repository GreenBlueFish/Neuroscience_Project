// Each part fades towards where its neighbours and input would take it, all held still
// for one step. It is always stable. Only for linear models.
#pragma once
#include "../cells.hpp"

namespace col {

struct ExponentialEuler : Solver {
    Row a, c0, per, old;
    void check(const Cells& cells) const override {
        if (!cells.model->linear()) throw std::invalid_argument("only works for lif");
    }
    void prepare(Cells& cells) override {
        a.resize(cells.n); c0.resize(cells.n); per.resize(cells.n);
        cells.model->line(cells.n, a.data(), c0.data(), per.data());
    }
    void step(Cells& cells) override {
        const std::size_t n = cells.n;
        cells.average_currents();
        old = cells.y;
        auto move = [&](double& v, double rate, double push) {
            double fade = std::exp(-rate * cells.h);
            v = v * fade + push / rate * (1 - fade);
        };
        for (std::size_t c = 0; c < n; ++c) {
            double rate = -a[c], push = c0[c] + cells.now[c] * per[c];
            if (cells.pieces) {
                rate += cells.link_soma[c] * per[c];
                push += cells.link_soma[c] * per[c] * old[n + c];
            }
            if (!cells.hold[c]) move(cells.y[c], rate, push);
            for (int p = 0; p < cells.pieces; ++p) {
                double below = p ? cells.link[c] : cells.link_soma[c];
                double above = p + 1 < cells.pieces ? cells.link[c] : 0;
                rate = cells.leak[c] + below + above;
                push = cells.leak[c] * cells.rest[c] + below * old[p * n + c] + cells.now[(p + 1) * n + c];
                if (above) push += above * old[(p + 2) * n + c];
                move(cells.y[(p + 1) * n + c], rate / cells.capacitance[c], push / cells.capacitance[c]);
            }
        }
    }
};

}  // namespace col
