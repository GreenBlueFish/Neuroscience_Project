// rk2 is the midpoint method and rk4 is the classic one.
#pragma once
#include "../cells.hpp"

namespace col {

struct Rk2 : Solver {
    Row k, middle, soma;
    double largest_step(Cells& cells) override { return 2 / cells.fastest(); }
    void step(Cells& cells) override {
        k.resize(cells.y.size());
        middle.resize(cells.y.size());
        cells.currents(0);
        cells.slope(cells.y.data(), k.data(), soma);
        for (std::size_t i = 0; i < k.size(); ++i) middle[i] = cells.y[i] + cells.h / 2 * k[i];
        cells.currents(0.5);
        cells.slope(middle.data(), k.data(), soma);
        for (std::size_t i = 0; i < k.size(); ++i) cells.y[i] += cells.h * k[i];
    }
};

struct Rk4 : Solver {
    Row k, at, sum, soma;
    double largest_step(Cells& cells) override { return 2.785 / cells.fastest(); }
    void step(Cells& cells) override {
        const std::size_t size = cells.y.size();
        k.assign(size, 0);
        at.resize(size);
        sum.assign(size, 0);
        const double when[] = {0, 0.5, 0.5, 1}, weight[] = {1, 2, 2, 1};
        for (int stage = 0; stage < 4; ++stage) {
            for (std::size_t i = 0; i < size; ++i) at[i] = cells.y[i] + when[stage] * cells.h * k[i];
            cells.currents(when[stage]);
            cells.slope(at.data(), k.data(), soma);
            for (std::size_t i = 0; i < size; ++i) sum[i] += weight[stage] * k[i];
        }
        for (std::size_t i = 0; i < size; ++i) cells.y[i] += cells.h / 6 * sum[i];
    }
};

}  // namespace col
