// Pair-based, additive STDP with a cost per spike.
// Settings: a_plus, a_minus, tau_plus, tau_minus, w_max, spike_cost.
#pragma once
#include "rule.hpp"

namespace col {

struct Stdp : Rule {
    void prepare() override { tau_x = settings[2]; tau_y = settings[3]; w_max = settings[4]; }

    void arrives(Batch& b) override {
        const double down = settings[1] * w_max;
        for (std::size_t i = 0; i < b.n; ++i) b.w[i] -= down * b.y[i];
    }
    void fires(Batch& b) override {
        const double up = settings[0], cost = settings[5];
        for (std::size_t i = 0; i < b.n; ++i) b.w[i] += (up * b.x[i] - cost) * w_max;
    }
};

}  // namespace col
