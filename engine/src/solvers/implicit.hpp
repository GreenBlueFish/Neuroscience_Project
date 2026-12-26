// Backward Euler over the whole cell. The dendrite is solved in one pass from tip to
// soma, and curved models use their slope at the start of the step.
#pragma once
#include "../cells.hpp"

namespace col {

struct Implicit : Solver {
    Row f, jac, soma, left, dt, share, push, matrix, change;
    std::vector<char> done;

    void check(const Cells& cells) const override {
        if (!cells.model->has_jacobian())
            throw std::invalid_argument("needs a model that says how its slope changes with voltage");
    }

    void step(Cells& cells) override {
        const std::size_t n = cells.n;
        const int m = cells.variables(), pieces = cells.pieces;
        f.resize(cells.y.size());
        jac.resize(m * (m + 1) * n);
        left.assign(n, cells.h);
        done.assign(n, 0);
        dt.resize(n);
        share.resize(pieces + 1); push.resize(pieces + 1);
        matrix.resize(m * m); change.resize(m);
        cells.average_currents();
        for (bool more = true; more;) {
            more = false;
            cells.slope(cells.y.data(), f.data(), soma);
            cells.model->jacobian(n, cells.y.data(), soma.data(), jac.data());
            for (std::size_t c = 0; c < n; ++c) {
                dt[c] = left[c];
                // Where the voltage is running away, go in smaller steps.
                if (jac[c] * dt[c] > 0.5) dt[c] = 0.5 / jac[c];
                left[c] -= dt[c];
                if (dt[c] > 0) one_cell(cells, c, dt[c]);
                if (left[c] > 0) more = true;
            }
            if (more) {                 // a cell that already spiked stops here
                cells.model->crossed(n, cells.y.data(), done.data());
                for (std::size_t c = 0; c < n; ++c) if (done[c]) left[c] = 0;
            }
        }
    }

    void one_cell(Cells& cells, std::size_t c, double t) {
        const std::size_t n = cells.n;
        const int m = cells.variables(), pieces = cells.pieces;
        // Change of piece p = push[p] + share[p] * (change of the part before it).
        double per = pieces ? t / cells.capacitance[c] : 0;
        for (int p = pieces - 1; p >= 0; --p) {
            double below = p ? cells.link[c] : cells.link_soma[c];
            double above = p + 1 < pieces ? cells.link[c] : 0;
            double diagonal = 1 + per * (cells.leak[c] + below + above);
            double right = t * f[(m + p) * n + c];
            if (above) {
                diagonal -= per * above * share[p + 1];
                right += per * above * push[p + 1];
            }
            share[p] = per * below / diagonal;
            push[p] = right / diagonal;
        }
        const bool held = cells.hold[c] > 0;
        for (int r = 0; r < m; ++r) {
            for (int s = 0; s < m; ++s)
                matrix[r * m + s] = (r == s) - t * jac[(r * (m + 1) + s) * n + c];
            change[r] = t * f[r * n + c];
            if (pieces) {
                double g = t * jac[(r * (m + 1) + m) * n + c] * cells.link_soma[c];
                matrix[r * m] += g * (1 - share[0]);
                change[r] += g * push[0];
            }
            if (held && r == 0) {
                for (int s = 0; s < m; ++s) matrix[s] = s == 0;
                change[0] = 0;
            }
        }
        for (int k = 0; k < m; ++k) {   // a small dense system, usually 1 by 1 or 2 by 2
            int best = k;
            for (int r = k + 1; r < m; ++r)
                if (std::fabs(matrix[r * m + k]) > std::fabs(matrix[best * m + k])) best = r;
            if (best != k) {
                for (int s = 0; s < m; ++s) std::swap(matrix[k * m + s], matrix[best * m + s]);
                std::swap(change[k], change[best]);
            }
            for (int r = k + 1; r < m; ++r) {
                double w = matrix[r * m + k] / matrix[k * m + k];
                for (int s = k; s < m; ++s) matrix[r * m + s] -= w * matrix[k * m + s];
                change[r] -= w * change[k];
            }
        }
        for (int k = m - 1; k >= 0; --k) {
            for (int s = k + 1; s < m; ++s) change[k] -= matrix[k * m + s] * change[s];
            change[k] /= matrix[k * m + k];
        }
        for (int r = 0; r < m; ++r) cells.y[r * n + c] += change[r];
        double before = change[0];
        for (int p = 0; p < pieces; ++p) {
            before = push[p] + share[p] * before;
            cells.y[(m + p) * n + c] += before;
        }
    }
};

}  // namespace col
